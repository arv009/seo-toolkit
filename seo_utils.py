"""Shared helpers for the SEO Toolkit: fetching pages and analysing HTML."""

import hashlib
import json
import re
from urllib.parse import urldefrag, urljoin, urlparse

import requests
from bs4 import BeautifulSoup

USER_AGENT = "Mozilla/5.0 (compatible; SEOToolkit/1.0; +local-tool)"
HEADERS = {"User-Agent": USER_AGENT, "Accept-Language": "en-US,en;q=0.9"}
TIMEOUT = 15


# ---------------------------------------------------------------- URLs
def normalize_url(url: str) -> str:
    """Add https:// when missing and strip whitespace and #fragments."""
    url = (url or "").strip()
    if not url:
        return ""
    if not re.match(r"^https?://", url, re.I):
        url = "https://" + url
    return urldefrag(url)[0]


def same_site(url: str, root: str) -> bool:
    """True when url is on the same host as root (ignores a leading www.)."""
    a = urlparse(url).netloc.lower().removeprefix("www.")
    b = urlparse(root).netloc.lower().removeprefix("www.")
    return a == b


def make_session() -> requests.Session:
    s = requests.Session()
    s.headers.update(HEADERS)
    return s


def fetch(url: str, session: requests.Session | None = None) -> requests.Response:
    """GET a URL, following redirects. Raises requests exceptions on failure."""
    s = session or make_session()
    return s.get(url, timeout=TIMEOUT, allow_redirects=True)


# ---------------------------------------------------------------- HTML analysis
def _meta(soup: BeautifulSoup, **attrs) -> str:
    tag = soup.find("meta", attrs=attrs)
    return (tag.get("content") or "").strip() if tag else ""


def extract_links(soup: BeautifulSoup, base_url: str) -> list[str]:
    """All http(s) links on the page, absolute and without #fragments."""
    links = []
    for a in soup.find_all("a", href=True):
        href = a["href"].strip()
        if href.startswith(("mailto:", "tel:", "javascript:", "#", "data:")):
            continue
        absolute = urldefrag(urljoin(base_url, href))[0]
        if absolute.startswith(("http://", "https://")):
            links.append(absolute)
    return links


def schema_types(soup: BeautifulSoup) -> list[str]:
    """@type values found in JSON-LD blocks."""
    found = []

    def walk(node):
        if isinstance(node, dict):
            t = node.get("@type")
            if isinstance(t, str):
                found.append(t)
            elif isinstance(t, list):
                found.extend(str(x) for x in t)
            for v in node.values():
                walk(v)
        elif isinstance(node, list):
            for v in node:
                walk(v)

    for tag in soup.find_all("script", type="application/ld+json"):
        try:
            walk(json.loads(tag.string or tag.get_text() or "{}"))
        except (json.JSONDecodeError, TypeError):
            found.append("(invalid JSON-LD)")
    return sorted(set(found))


def analyze_html(html: str, url: str) -> dict:
    """Pull the on-page SEO elements out of an HTML document."""
    soup = BeautifulSoup(html, "lxml")

    title = soup.title.get_text(strip=True) if soup.title else ""
    headings = []
    for level in range(1, 7):
        for h in soup.find_all(f"h{level}"):
            headings.append((f"H{level}", h.get_text(" ", strip=True)))

    images = soup.find_all("img")
    missing_alt = [img.get("src", "") for img in images if not (img.get("alt") or "").strip()]

    canonical_tag = soup.find("link", rel=lambda r: r and "canonical" in r)
    canonical = canonical_tag.get("href", "").strip() if canonical_tag else ""

    links = extract_links(soup, url)
    internal = [l for l in links if same_site(l, url)]
    external = [l for l in links if not same_site(l, url)]

    # Link details (anchor text + nofollow) for the site audit.
    link_details = []
    for a in soup.find_all("a", href=True):
        href = a["href"].strip()
        if href.startswith(("mailto:", "tel:", "javascript:", "#", "data:")):
            continue
        absolute = urldefrag(urljoin(url, href))[0]
        if absolute.startswith(("http://", "https://")):
            anchor = a.get_text(" ", strip=True) or (a.find("img") or {}).get("alt", "") or ""
            link_details.append({"target": absolute, "anchor": anchor[:200],
                                 "nofollow": "nofollow" in (a.get("rel") or []),
                                 "internal": same_site(absolute, url)})

    image_srcs = [urljoin(url, img["src"]) for img in images if img.get("src") and
                  not img["src"].startswith("data:")]
    long_alt = sum(1 for img in images if len((img.get("alt") or "").strip()) > 100)
    mixed = []
    if url.startswith("https://"):
        for tag, attr in (("img", "src"), ("script", "src"), ("link", "href"), ("iframe", "src"),
                          ("source", "src"), ("video", "src"), ("audio", "src")):
            for t in soup.find_all(tag):
                v = (t.get(attr) or "").strip()
                rel = " ".join(t.get("rel") or [])
                if tag == "link" and "stylesheet" not in rel and "icon" not in rel:
                    continue  # only <link> tags that load a resource count as mixed content
                if v.startswith("http://"):
                    mixed.append(v)
    hreflang = [l.get("hreflang") for l in soup.find_all("link", hreflang=True)]
    refresh = soup.find("meta", attrs={"http-equiv": lambda v: v and v.lower() == "refresh"})

    html_tag = soup.find("html")
    lang = (html_tag.get("lang") or "").strip() if html_tag else ""

    script_count = len(soup.find_all("script"))
    # Visible text (scripts/styles removed). Done last because it modifies the parsed tree.
    word_count, text = 0, ""
    if soup.body:
        for t in soup.body(["script", "style", "noscript", "template", "svg"]):
            t.decompose()
        text = " ".join(soup.body.get_text(" ").split())
        word_count = len(re.findall(r"\b\w+\b", text))

    return {
        "title_count": len(soup.find_all("title")),
        "meta_description_count": len(soup.find_all("meta", attrs={"name": "description"})),
        "link_details": link_details,
        "image_srcs": list(dict.fromkeys(image_srcs)),
        "images_long_alt": long_alt,
        "mixed_content": mixed,
        "hreflang": hreflang,
        "meta_refresh": bool(refresh),
        "text_hash": hashlib.md5(text.lower().encode()).hexdigest() if word_count else "",
        "url": url,
        "title": title,
        "meta_description": _meta(soup, name="description"),
        "meta_robots": _meta(soup, name="robots"),
        "viewport": _meta(soup, name="viewport"),
        "canonical": canonical,
        "lang": lang,
        "headings": headings,
        "h1": [text for lvl, text in headings if lvl == "H1"],
        "images_total": len(images),
        "images_missing_alt": missing_alt,
        "word_count": word_count,
        "script_count": script_count,
        "internal_links": internal,
        "external_links": external,
        "og_title": _meta(soup, property="og:title"),
        "og_description": _meta(soup, property="og:description"),
        "og_image": _meta(soup, property="og:image"),
        "twitter_card": _meta(soup, name="twitter:card"),
        "schema_types": schema_types(soup),
    }


# ---------------------------------------------------------------- scoring
PASS, WARN, FAIL = "pass", "warn", "fail"
ICONS = {PASS: "Passed", WARN: "Warning", FAIL: "Error"}


def run_checks(data: dict, final_url: str, status_code: int) -> list[dict]:
    """Turn analysed page data into a list of pass/warn/fail checks."""
    checks = []

    def add(name, status, detail, tip=""):
        checks.append({"check": name, "status": status, "detail": detail, "tip": tip})

    # HTTP & HTTPS
    add("HTTP status", PASS if status_code == 200 else FAIL, f"Returned {status_code}",
        "The page should return 200 OK.")
    add("HTTPS", PASS if final_url.startswith("https://") else FAIL,
        "Served over HTTPS" if final_url.startswith("https://") else "Not served over HTTPS",
        "Move the site to HTTPS; it's a ranking signal and browsers flag HTTP as insecure.")

    # Title
    t = data["title"]
    n = len(t)
    if not t:
        add("Title tag", FAIL, "Missing", "Add a unique <title> of 30–60 characters with the main keyword near the start.")
    elif 30 <= n <= 60:
        add("Title tag", PASS, f"{n} characters: “{t}”")
    else:
        add("Title tag", WARN, f"{n} characters: “{t}”",
            "Aim for 30–60 characters so it isn't cut off or too thin in search results.")

    # Meta description
    d = data["meta_description"]
    n = len(d)
    if not d:
        add("Meta description", FAIL, "Missing",
            "Write a 120–160 character summary that sells the click.")
    elif 120 <= n <= 160:
        add("Meta description", PASS, f"{n} characters")
    else:
        add("Meta description", WARN, f"{n} characters", "Aim for 120–160 characters: long enough to sell the click, "
            "short enough not to be cut off.")

    # H1
    h1 = data["h1"]
    if len(h1) == 1:
        add("H1 heading", PASS, f"“{h1[0]}”")
    elif not h1:
        add("H1 heading", FAIL, "No H1 found", "Add one H1 that states the page topic.")
    else:
        add("H1 heading", WARN, f"{len(h1)} H1s found", "Use a single H1; make the others H2s.")

    # Subheadings
    h2_count = sum(1 for lvl, _ in data["headings"] if lvl == "H2")
    add("Subheadings (H2)", PASS if h2_count else WARN, f"{h2_count} H2 headings",
        "" if h2_count else "Break the content into sections with H2s.")

    # Content length
    wc = data["word_count"]
    add("Content length", PASS if wc >= 300 else WARN, f"{wc:,} words",
        "" if wc >= 300 else "This page has little text. Word count isn't a ranking factor, but check that the page "
        "fully answers the search it targets.")

    # JavaScript-built pages: almost no text in the HTML but plenty of scripts
    if wc < 60 and data.get("script_count", 0) >= 3:
        add("Content in the HTML", WARN, f"Only {wc} words in the HTML, {data['script_count']} scripts",
            "The text is probably added by JavaScript, so this check (and Google's first look) sees an almost "
            "empty page. Results here may be incomplete; make sure the main content is in the server-rendered HTML.")

    # Images
    total, missing = data["images_total"], len(data["images_missing_alt"])
    if total == 0:
        add("Image alt text", PASS, "No images on the page")
    elif missing == 0:
        add("Image alt text", PASS, f"All {total} images have alt text")
    else:
        add("Image alt text", FAIL if missing / total > 0.5 else WARN,
            f"{missing} of {total} images missing alt text",
            "Describe each meaningful image in its alt attribute.")

    # Canonical
    add("Canonical tag", PASS if data["canonical"] else WARN,
        data["canonical"] or "Missing",
        "" if data["canonical"] else "Add <link rel=\"canonical\"> to avoid duplicate-content issues.")

    # Robots
    robots = data["meta_robots"].lower()
    if "noindex" in robots:
        add("Indexable", FAIL, f"meta robots = “{data['meta_robots']}”",
            "This page tells Google NOT to index it. Remove noindex if it should rank.")
    else:
        add("Indexable", PASS, data["meta_robots"] or "No robots restrictions")

    # Mobile & language
    add("Mobile viewport", PASS if data["viewport"] else FAIL, data["viewport"] or "Missing",
        "" if data["viewport"] else "Add <meta name=\"viewport\" content=\"width=device-width, initial-scale=1\">.")
    add("Language attribute", PASS if data["lang"] else WARN, data["lang"] or "Missing",
        "" if data["lang"] else "Add lang=\"en\" (or your language) to the <html> tag.")

    # Social
    og_ok = data["og_title"] and data["og_image"]
    add("Open Graph tags", PASS if og_ok else WARN,
        "og:title and og:image present" if og_ok else "og:title or og:image missing",
        "" if og_ok else "Add Open Graph tags so links look good when shared on social media.")

    # Structured data
    st_types = data["schema_types"]
    add("Structured data", PASS if st_types else WARN,
        ", ".join(st_types) if st_types else "No JSON-LD found",
        "" if st_types else "Add schema markup (see the Schema Generator page).")

    # Links
    n_int = len(data["internal_links"])
    add("Internal links", PASS if n_int >= 3 else WARN, f"{n_int} internal links",
        "" if n_int >= 3 else "Link to related pages on your site to spread authority.")

    return checks


def score(checks: list[dict]) -> int:
    pts = {PASS: 1.0, WARN: 0.5, FAIL: 0.0}
    return round(100 * sum(pts[c["status"]] for c in checks) / max(len(checks), 1))


# ---------------------------------------------------------------- saved history
# Stored in Supabase when SUPABASE_URL and SUPABASE_KEY are set (in .streamlit/secrets.toml, Streamlit
# Cloud secrets or environment variables); otherwise in CSV files in data/ (local use only, because
# Streamlit Cloud wipes files on restart).
import os  # noqa: E402
from pathlib import Path  # noqa: E402

DATA_DIR = Path(__file__).resolve().parent / "data"
_HISTORY_TABLE = "history"


# Keys that belong to each user. With sign-in on, these come only from the user's own saved settings,
# never from the app secrets, so nobody uses the owner's keys by accident.
USER_KEYS = {"ANTHROPIC_API_KEY", "GSC_SERVICE_ACCOUNT", "GSC_DEFAULT_SITE", "GSC_REFRESH_TOKEN", "GSC_ACCOUNT",
             "BRAND_PROFILE", "CLIENTS", "ACTIVE_CLIENT", "REPORT_BRAND",
             "OPENAI_API_KEY", "PERPLEXITY_API_KEY", "GEMINI_API_KEY", "SERPAPI_API_KEY",
             "OPENAI_MODEL", "PERPLEXITY_MODEL", "GEMINI_MODEL",
             "GA_REFRESH_TOKEN", "GA_ACCOUNT", "GA_PROPERTY"}
# Settings that aren't secret: in local single-user mode these are also kept in data/local_settings.json so
# clients and branding survive a restart. API keys and tokens never are.
LOCAL_PERSISTED = {"BRAND_PROFILE", "CLIENTS", "ACTIVE_CLIENT", "REPORT_BRAND", "GSC_DEFAULT_SITE", "GA_PROPERTY"}


def _secret(name: str):
    """A setting. User keys: the user's saved settings (plus secrets/env in local single-user mode).
    App settings (Supabase, admin list...): app secrets, then environment variables."""
    try:
        import streamlit as st
        state = st.session_state
        if name in USER_KEYS:
            value = state.get("user_settings", {}).get(name)
            if value or state.get("multi_user"):
                return value or ""
        value = st.secrets.get(name, "")
    except Exception:
        value = ""
    return value or os.environ.get(name, "")


def current_owner() -> str:
    try:
        import streamlit as st
        return st.session_state.get("user_email", "local")
    except Exception:
        return "local"


def on_streamlit_cloud() -> bool:
    return Path("/mount/src").exists()


def _supabase() -> tuple[str, dict] | None:
    """(REST endpoint, headers) for the history table, or None when Supabase isn't configured."""
    url, key = _secret("SUPABASE_URL").rstrip("/"), _secret("SUPABASE_KEY")
    if not (url and key):
        return None
    headers = {"apikey": key, "Content-Type": "application/json"}
    if key.startswith("eyJ"):  # legacy JWT keys also go in the Authorization header
        headers["Authorization"] = f"Bearer {key}"
    return f"{url}/rest/v1/{_HISTORY_TABLE}", headers


def history_location(name: str) -> str:
    """Where history for `name` is kept, for showing in the app."""
    return "Supabase (history table)" if _supabase() else str(DATA_DIR / name)


def load_history(name: str, owner: str | None = None):
    """All saved rows for `name` (e.g. "ai_visibility_history.csv") as a DataFrame, oldest first."""
    import pandas as pd
    owner = owner or current_owner()
    sb = _supabase()
    if not sb:
        path = DATA_DIR / name
        df = pd.read_csv(path) if path.exists() else pd.DataFrame()
        if "owner" in df:
            df = df[df["owner"].fillna("local") == owner].drop(columns="owner")
        return df
    endpoint, headers = sb
    records, offset, page, order = [], 0, 1000, []
    while True:  # Supabase returns at most 1,000 rows per request, so page through them
        r = requests.get(endpoint, headers=headers, timeout=30,
                         params={"select": "data,cols", "dataset": f"eq.{name}", "owner": f"eq.{owner}",
                                 "order": "id.asc",
                                 "limit": page, "offset": offset})
        r.raise_for_status()
        batch = r.json()
        records.extend(row["data"] for row in batch)
        if batch and batch[-1].get("cols"):
            order = batch[-1]["cols"]
        if len(batch) < page:
            break
        offset += page
    df = pd.DataFrame(records)
    # Put columns back in the order they were saved in (jsonb doesn't keep key order).
    return df[[c for c in order if c in df] + [c for c in df if c not in order]]


def append_history(name: str, rows: list[dict], owner: str | None = None) -> str:
    """Save rows for `name`; returns where they were saved."""
    import pandas as pd
    owner = owner or current_owner()
    sb = _supabase()
    if not sb:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        path = DATA_DIR / name
        old = pd.read_csv(path) if path.exists() else pd.DataFrame()
        new = pd.DataFrame(rows).assign(owner=owner)
        pd.concat([old, new], ignore_index=True).to_csv(path, index=False)
        return str(path)
    endpoint, headers = sb
    # Round-trip through pandas JSON so NaN becomes null and numpy numbers become plain numbers.
    frame = pd.DataFrame(rows)
    clean = json.loads(frame.to_json(orient="records", date_format="iso"))
    cols = [str(c) for c in frame.columns]
    for i in range(0, len(clean), 500):
        r = requests.post(endpoint, headers={**headers, "Prefer": "return=minimal"}, timeout=30,
                          json=[{"dataset": name, "owner": owner, "data": rec, "cols": cols}
                                for rec in clean[i:i + 500]])
        r.raise_for_status()
    return history_location(name)


def load_history_all_owners(name: str) -> list[dict]:
    """Every user's rows for `name`, as {"owner", "data"} dicts, oldest first (for the weekly audit job)."""
    sb = _supabase()
    if not sb:
        import pandas as pd
        path = DATA_DIR / name
        if not path.exists():
            return []
        df = pd.read_csv(path)
        return [{"owner": r.pop("owner", "local") if isinstance(r.get("owner"), str) else "local", "data": r}
                for r in df.to_dict("records")]
    endpoint, headers = sb
    out, offset = [], 0
    while True:
        r = requests.get(endpoint, headers=headers, timeout=30,
                         params={"select": "owner,data", "dataset": f"eq.{name}", "order": "id.asc",
                                 "limit": 1000, "offset": offset})
        r.raise_for_status()
        batch = r.json()
        out.extend(batch)
        if len(batch) < 1000:
            return out
        offset += 1000


# ---------------------------------------------------------------- search intent
INTENT_RULES = [
    ("Transactional", r"\b(buy|price|pricing|cost|cheap|deal|discount|coupon|order|hire|quote|for sale|near me|shop|subscription)\b"),
    ("Commercial", r"\b(best|top|vs|versus|review|reviews|compare|comparison|alternative|alternatives|software|tool|tools|checker|generator|agency|service|services|package|packages|plans)\b"),
    ("Navigational", r"\b(login|log in|sign in|account|website|official|app|download|contact)\b"),
    ("Informational", r"\b(how|what|why|when|where|who|which|guide|tutorial|tips|ideas|examples|meaning|definition|learn|checklist|is|does|can)\b"),
]


def classify_intent(kw: str) -> str:
    for intent, pattern in INTENT_RULES:
        if re.search(pattern, kw.lower()):
            return intent
    return "Informational"
