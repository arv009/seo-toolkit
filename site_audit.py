"""Site audit engine: a multi-threaded crawler plus Screaming Frog-style issue rules.

crawl_site() returns pages, links and sitemap data; find_issues() turns them into a
prioritised list of issues, each with the affected URLs and how to fix it.
"""

import re
import threading
import time
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from urllib.parse import urldefrag, urljoin, urlparse
from urllib.robotparser import RobotFileParser

import pandas as pd
import requests
from bs4 import BeautifulSoup

from seo_utils import TIMEOUT, USER_AGENT, analyze_html, make_session, normalize_url, same_site

SKIP_EXT = (".jpg", ".jpeg", ".png", ".gif", ".webp", ".avif", ".svg", ".pdf", ".zip", ".mp4", ".mp3",
            ".css", ".js", ".ico", ".xml", ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx", ".woff", ".woff2")
GENERIC_ANCHORS = {"click here", "here", "read more", "learn more", "more", "this", "link", "go", "continue",
                   "click", "this page", "details", "more info"}

_local = threading.local()
# Last-updated date: schema.org dateModified, or the article:modified_time / og:updated_time meta tags.
MODIFIED_RE = re.compile(
    r'"dateModified"\s*:\s*"([^"]{8,40})"'
    r'|<meta[^>]+(?:property|name)=["\'](?:article:modified_time|og:updated_time)["\'][^>]*content=["\']([^"\']{8,40})'
    r'|<meta[^>]+content=["\']([^"\']{8,40})["\'][^>]*(?:property|name)=["\'](?:article:modified_time|og:updated_time)',
    re.I)


def _session() -> requests.Session:
    """One requests session per worker thread."""
    if not hasattr(_local, "s"):
        _local.s = make_session()
    return _local.s


# ---------------------------------------------------------------- crawling
@dataclass
class CrawlResult:
    pages: pd.DataFrame
    links: pd.DataFrame
    sitemap_urls: set = field(default_factory=set)
    sitemap_found: bool = False
    robots_found: bool = False
    remaining: int = 0
    seconds: float = 0.0
    robots_txt: str = ""      # raw robots.txt, used to check which AI crawlers are allowed
    llms_txt: bool = False    # /llms.txt exists


def _check_status(url: str) -> tuple:
    """Quick status check (HEAD, falling back to GET). Returns (status, final_url)."""
    s = _session()
    try:
        r = s.head(url, timeout=10, allow_redirects=True)
        if r.status_code in (403, 405, 501):
            r = s.get(url, timeout=10, allow_redirects=True, stream=True)
            r.close()
        return r.status_code, r.url
    except requests.RequestException as e:
        return f"Error: {type(e).__name__}", url


def _fetch_page(url: str, depth: int, delay: float) -> tuple[dict, list[dict], list[str]]:
    """Fetch and analyse one URL. Returns (page row, outgoing links, image URLs)."""
    if delay:
        time.sleep(delay)
    if urlparse(url).path.lower().endswith(SKIP_EXT):
        status, final = _check_status(url)
        return {"url": url, "status": status, "final_url": final, "depth": depth, "is_html": False,
                "content_type": "resource"}, [], []
    try:
        r = _session().get(url, timeout=TIMEOUT, allow_redirects=True)
    except requests.TooManyRedirects:
        return {"url": url, "status": "Error: Redirect loop", "depth": depth, "is_html": False}, [], []
    except requests.RequestException as e:
        return {"url": url, "status": f"Error: {type(e).__name__}", "depth": depth, "is_html": False}, [], []

    ctype = r.headers.get("Content-Type", "").split(";")[0].strip()
    row = {
        "url": url,
        "status": r.status_code,
        "final_url": r.url,
        "redirect_hops": len(r.history),
        "redirect_chain": " → ".join([h.url for h in r.history] + [r.url]) if r.history else "",
        "depth": depth,
        "content_type": ctype,
        "is_html": "html" in ctype,
        "size_kb": round(len(r.content) / 1024, 1),
        "response_ms": int(r.elapsed.total_seconds() * 1000),
        "x_robots_tag": r.headers.get("X-Robots-Tag", ""),
    }
    links, images = [], []
    if r.status_code == 200 and row["is_html"]:
        d = analyze_html(r.text, r.url)
        h2 = [t for lvl, t in d["headings"] if lvl == "H2"]
        robots = f"{d['meta_robots']} {row['x_robots_tag']}".lower()
        row.update({
            "title": d["title"], "title_len": len(d["title"]), "title_count": d["title_count"],
            "meta_description": d["meta_description"], "meta_description_len": len(d["meta_description"]),
            "meta_description_count": d["meta_description_count"],
            "h1": d["h1"][0] if d["h1"] else "", "h1_len": len(d["h1"][0]) if d["h1"] else 0,
            "h1_count": len(d["h1"]), "h1_all": " | ".join(d["h1"]),
            "h2": h2[0] if h2 else "", "h2_count": len(h2),
            "word_count": d["word_count"], "text_hash": d["text_hash"], "script_count": d.get("script_count", 0),
            "canonical": urldefrag(urljoin(r.url, d["canonical"]))[0] if d["canonical"] else "",
            "meta_robots": d["meta_robots"],
            "noindex": "noindex" in robots or "none" in robots.split(),
            "nofollow": "nofollow" in robots,
            "meta_refresh": d["meta_refresh"],
            "lang": d["lang"], "viewport": bool(d["viewport"]), "hreflang_count": len(d["hreflang"]),
            "og_tags": bool(d["og_title"] and d["og_image"]), "twitter_card": bool(d["twitter_card"]),
            "schema_types": ", ".join(d["schema_types"]),
            "invalid_schema": "(invalid JSON-LD)" in d["schema_types"],
            "images": d["images_total"], "images_missing_alt": len(d["images_missing_alt"]),
            "images_long_alt": d["images_long_alt"],
            "mixed_content": len(d["mixed_content"]), "mixed_content_urls": " | ".join(d["mixed_content"][:5]),
            "internal_outlinks": len(d["internal_links"]), "external_outlinks": len(d["external_links"]),
            "modified": next((g for m in MODIFIED_RE.finditer(r.text[:400_000]) for g in m.groups() if g), ""),
        })
        links = [{"source": r.url, **l} for l in d["link_details"]]
        images = d["image_srcs"]
    return row, links, images


def _read_sitemaps(root: str, robots: RobotFileParser | None) -> tuple[set, bool]:
    base = f"{urlparse(root).scheme}://{urlparse(root).netloc}"
    queue = list(dict.fromkeys((robots.site_maps() or [] if robots else []) + [base + "/sitemap.xml"]))
    urls, seen, found = set(), set(), False
    while queue and len(seen) < 30:
        sm = queue.pop(0)
        if sm in seen:
            continue
        seen.add(sm)
        try:
            r = _session().get(sm, timeout=15)
            if r.status_code != 200:
                continue
            soup = BeautifulSoup(r.content, "xml")
        except requests.RequestException:
            continue
        if soup.find("sitemapindex"):
            found = True
            queue.extend(loc.get_text(strip=True) for loc in soup.find_all("loc"))
        elif soup.find("urlset"):
            found = True
            urls.update(normalize_url(loc.get_text(strip=True)) for loc in soup.find_all("loc"))
    return urls, found


def crawl_site(start: str, max_pages: int = 100, workers: int = 5, delay: float = 0.0,
               respect_robots: bool = True, check_external: bool = False, check_images: bool = False,
               progress=None) -> CrawlResult:
    """Breadth-first crawl of one site. `progress(fraction, text)` is called as it goes."""
    t0 = time.time()
    progress = progress or (lambda f, t: None)
    start = normalize_url(start)

    robots, robots_found, robots_txt = None, False, ""
    base = f"{urlparse(start).scheme}://{urlparse(start).netloc}"
    try:
        r = _session().get(f"{base}/robots.txt", timeout=10)
        robots_found = r.status_code == 200
        robots_txt = r.text[:200_000] if robots_found else ""
        if robots_found and respect_robots:
            robots = RobotFileParser()
            robots.parse(r.text.splitlines())
    except requests.RequestException:
        pass

    pages, links, images = [], [], set()
    queue, seen = deque([(start, 0)]), {start}
    with ThreadPoolExecutor(max_workers=workers) as pool:
        while queue and len(pages) < max_pages:
            batch = []
            while queue and len(batch) < min(workers * 2, max_pages - len(pages)):
                url, depth = queue.popleft()
                if robots and not robots.can_fetch(USER_AGENT, url):
                    pages.append({"url": url, "status": "Blocked by robots.txt", "depth": depth, "is_html": False})
                    continue
                batch.append((url, depth))
            for row, out, imgs in pool.map(lambda job: _fetch_page(job[0], job[1], delay), batch):
                pages.append(row)
                links.extend(out)
                images.update(imgs)
                for l in out:
                    t = l["target"]
                    if l["internal"] and t not in seen and same_site(t, start):
                        seen.add(t)
                        queue.append((t, row["depth"] + 1))
            crawled = sum(1 for p in pages if p.get("status") != "Blocked by robots.txt")
            progress(min(crawled / max_pages, 1.0), f"Crawled {crawled} URLs · {len(queue)} in queue")

        # Status of things we link to but didn't crawl: external links and images.
        extra = []
        crawled_urls = {p["url"] for p in pages}
        if check_external:
            extra += sorted({l["target"] for l in links if not l["internal"]})[:500]
        if check_images:
            extra += sorted(i for i in images if i not in crawled_urls)[:500]
        if extra:
            progress(0.99, f"Checking {len(extra)} external links / images…")
            for url, (status, final) in zip(extra, pool.map(_check_status, extra)):
                pages.append({"url": url, "status": status, "final_url": final, "depth": None, "is_html": False,
                              "content_type": "image" if url in images else "external",
                              "external": not same_site(url, start)})

    progress(1.0, "Reading sitemap…")
    sitemap_urls, sitemap_found = _read_sitemaps(start, robots)
    try:
        lr = _session().get(f"{base}/llms.txt", timeout=10)
        llms_txt = lr.status_code == 200 and "html" not in lr.headers.get("Content-Type", "")
    except requests.RequestException:
        llms_txt = False

    df = pd.DataFrame(pages)
    if "external" not in df:
        df["external"] = False
    df["external"] = df["external"].fillna(False).astype(bool)
    links_df = pd.DataFrame(links, columns=["source", "target", "anchor", "nofollow", "internal"])
    # Inlinks: unique internal pages linking to each URL.
    inl = links_df[links_df["internal"].astype(bool)].groupby("target")["source"].nunique()
    df["inlinks"] = df["url"].map(inl).fillna(0).astype(int)
    return CrawlResult(df, links_df, sitemap_urls, sitemap_found, robots_found, len(queue), time.time() - t0,
                       robots_txt, llms_txt)


# ---------------------------------------------------------------- issue rules
HIGH, MEDIUM, LOW = "High", "Medium", "Low"
PRIORITY_ORDER = {HIGH: 0, MEDIUM: 1, LOW: 2}
PRIORITY_ICON = {HIGH: "High", MEDIUM: "Medium", LOW: "Low"}


def _num_status(s):
    return s if isinstance(s, (int, float)) and not isinstance(s, bool) else None


def find_issues(res: CrawlResult) -> list[dict]:
    """Apply audit rules. Each issue: name, category, priority, description, fix, rows (DataFrame)."""
    df, links = res.pages.copy(), res.links
    df["status_num"] = df["status"].map(_num_status)
    internal = df[~df["external"] & (df.get("content_type") != "image")]
    html = df[(df["status_num"] == 200) & df["is_html"].fillna(False).astype(bool)].copy()
    for col in ["title", "meta_description", "h1", "text_hash", "canonical", "schema_types"]:
        html[col] = html[col].fillna("").astype(str) if col in html else ""
    for col in ["noindex", "nofollow", "meta_refresh", "viewport", "og_tags", "invalid_schema"]:
        html[col] = html[col].fillna(False).astype(bool) if col in html else False
    indexable = html[~html["noindex"]] if len(html) else html
    issues = []

    def add(name, category, priority, rows, description, fix, cols=None):
        if rows is None or len(rows) == 0:
            return
        cols = [c for c in (cols or ["url"]) if c in rows.columns]
        issues.append({"issue": name, "category": category, "priority": priority, "urls": len(rows),
                       "description": description, "fix": fix, "rows": rows[cols].reset_index(drop=True)})

    def with_sources(bad: pd.DataFrame) -> pd.DataFrame:
        """Broken URL → every page that links to it, with anchor text."""
        m = links.merge(bad[["url", "status"]], left_on="target", right_on="url")
        return m.rename(columns={"target": "broken_url", "source": "found_on"})[
            ["broken_url", "status", "found_on", "anchor"]].drop_duplicates()

    # ---- Response codes
    is_err = df["status"].astype(str).str.startswith("Error")
    add("Internal 4xx (broken pages)", "Response Codes", HIGH,
        with_sources(internal[internal["status_num"].between(400, 499)]) if len(links) else
        internal[internal["status_num"].between(400, 499)],
        "Internal URLs that return a client error such as 404 Not Found. Users and Googlebot hit dead ends.",
        "Fix or remove the links pointing to these URLs, or 301-redirect them to the closest live page.",
        ["broken_url", "status", "found_on", "anchor", "url"])
    add("Internal 5xx (server errors)", "Response Codes", HIGH,
        internal[internal["status_num"] >= 500], "Internal URLs returning a server error.",
        "Check server logs and hosting; these pages can drop out of Google's index if errors persist.",
        ["url", "status", "inlinks"])
    add("Connection errors / timeouts", "Response Codes", HIGH, df[is_err & ~df["external"]],
        "URLs that timed out, refused the connection or loop in redirects.",
        "Check the server is reachable and fix any redirect loops.", ["url", "status"])
    add("Broken external links", "Response Codes", MEDIUM,
        with_sources(df[df["external"] & ((df["status_num"] >= 400) | is_err) & (df.get("content_type") == "external")]),
        "Outbound links to other websites that are broken.", "Update or remove these links.",
        ["broken_url", "status", "found_on", "anchor"])
    if "content_type" in df:
        bad_img = df[(df["content_type"] == "image") & ((df["status_num"] >= 400) | is_err)]
        add("Broken images", "Images", MEDIUM, bad_img, "Image files that fail to load.",
            "Re-upload the image or fix the src path.", ["url", "status"])
    if "redirect_hops" in df:
        redir = internal[internal["redirect_hops"].fillna(0) > 0]
        add("Internal redirects (3xx)", "Response Codes", LOW,
            redir.assign(linked_from=redir["url"].map(links.groupby("target")["source"].first())),
            "Internal links that point to a URL which redirects. Each redirect wastes crawl budget and adds load time.",
            "Update internal links to point directly at the final URL.",
            ["url", "final_url", "redirect_hops", "linked_from"])
        add("Redirect chains (2+ hops)", "Response Codes", MEDIUM, internal[internal["redirect_hops"].fillna(0) >= 2],
            "URLs that redirect more than once before reaching the final page.",
            "Redirect the first URL straight to the final destination.", ["url", "redirect_chain"])
    add("Blocked by robots.txt", "Directives", LOW, df[df["status"] == "Blocked by robots.txt"],
        "Internal URLs the crawler skipped because robots.txt disallows them.",
        "Make sure nothing important is blocked; blocked pages can't pass ranking signals.", ["url"])

    if html.empty:
        return sorted(issues, key=lambda i: (PRIORITY_ORDER[i["priority"]], -i["urls"]))

    # ---- Security
    add("HTTP (not HTTPS) pages", "Security", HIGH, html[html["url"].str.startswith("http://")],
        "Pages served over insecure HTTP.", "Move to HTTPS and 301-redirect every HTTP URL.", ["url"])
    if "mixed_content" in html:
        add("Mixed content", "Security", MEDIUM, html[html["mixed_content"] > 0],
            "HTTPS pages loading images, scripts or styles over HTTP. Browsers may block them and show warnings.",
            "Change those resource URLs to https://.", ["url", "mixed_content", "mixed_content_urls"])

    # ---- Page titles
    dup_title = html[html["title"].ne("") & html.duplicated("title", keep=False)].sort_values("title")
    add("Missing title", "Page Titles", HIGH, html[html["title"] == ""],
        "Pages with no <title> tag. The title is the most important on-page ranking element and the "
        "clickable headline in search results.", "Write a unique title of 30–60 characters with the main keyword.",
        ["url", "h1"])
    add("Duplicate titles", "Page Titles", MEDIUM, dup_title,
        "Several pages share the same title, so Google can't tell which one to rank.",
        "Give every page a unique, descriptive title.", ["title", "url"])
    add("Title over 60 characters", "Page Titles", LOW, html[html["title_len"] > 60],
        "Long titles get cut off in search results.", "Shorten to about 60 characters; put the keyword first.",
        ["url", "title", "title_len"])
    add("Title below 30 characters", "Page Titles", LOW, html[html["title"].ne("") & (html["title_len"] < 30)],
        "Very short titles miss the chance to include keywords and a reason to click.",
        "Expand to 30–60 characters.", ["url", "title", "title_len"])
    add("Title same as H1", "Page Titles", LOW,
        html[html["title"].ne("") & (html["title"].str.strip().str.lower() == html["h1"].str.strip().str.lower())],
        "The title and H1 are identical. Not an error, but you lose a chance to target a keyword variation.",
        "Use a variation in the title or H1.", ["url", "title"])
    if "title_count" in html:
        add("Multiple title tags", "Page Titles", MEDIUM, html[html["title_count"] > 1],
            "Pages with more than one <title> tag; Google may pick the wrong one.",
            "Keep exactly one <title> in the <head>.", ["url", "title_count"])

    # ---- Meta descriptions
    md = html["meta_description"]
    add("Missing meta description", "Meta Description", MEDIUM, html[md == ""],
        "Pages without a meta description; Google will pick random page text for the snippet.",
        "Write a unique 120–160 character description that sells the click.", ["url", "title"])
    add("Duplicate meta descriptions", "Meta Description", MEDIUM,
        html[md.ne("") & html.duplicated("meta_description", keep=False)].sort_values("meta_description"),
        "Several pages share the same meta description.", "Write a unique description for each page.",
        ["meta_description", "url"])
    add("Meta description over 160 characters", "Meta Description", LOW, html[html["meta_description_len"] > 160],
        "Long descriptions get truncated in search results.", "Trim to 160 characters or fewer.",
        ["url", "meta_description_len", "meta_description"])
    add("Meta description below 120 characters", "Meta Description", LOW,
        html[md.ne("") & (html["meta_description_len"] < 120)],
        "Very short descriptions don't give searchers a reason to click.", "Expand to 120–160 characters.",
        ["url", "meta_description_len", "meta_description"])
    if "meta_description_count" in html:
        add("Multiple meta descriptions", "Meta Description", MEDIUM, html[html["meta_description_count"] > 1],
            "Pages with more than one meta description tag.", "Keep exactly one.", ["url", "meta_description_count"])

    # ---- Headings
    add("Missing H1", "H1", MEDIUM, html[html["h1_count"] == 0],
        "Pages without an H1 heading that states the page topic.", "Add one H1 with the main keyword.",
        ["url", "title"])
    add("Duplicate H1s", "H1", LOW, html[html["h1"].ne("") & html.duplicated("h1", keep=False)].sort_values("h1"),
        "Several pages share the same H1, a sign of duplicate or overlapping pages.",
        "Make each page's H1 unique to its topic.", ["h1", "url"])
    add("Multiple H1s", "H1", LOW, html[html["h1_count"] > 1],
        "Pages with more than one H1. Allowed in HTML5, but a single H1 gives a clearer topic signal.",
        "Keep one H1 and turn the others into H2s.", ["url", "h1_count", "h1_all"])
    add("H1 over 70 characters", "H1", LOW, html[html["h1_len"] > 70],
        "Very long H1 headings.", "Keep H1s concise and focused.", ["url", "h1", "h1_len"])
    add("Missing H2", "H2", LOW, html[html["h2_count"] == 0],
        "Pages with no H2 subheadings. Subheadings help readers and search engines understand structure.",
        "Break the content into sections with H2s.", ["url", "word_count"])

    # ---- Content
    add("Little text (under 300 words)", "Content", LOW, indexable[indexable["word_count"] < 300],
        "Indexable pages with little text. Word count isn't a ranking factor, but short pages often don't fully "
        "answer the search they target.",
        "Check each page answers its search fully; add what's missing, merge it with a related page, or noindex it.", ["url", "word_count", "title"])
    if "script_count" in html:
        add("Content may need JavaScript", "Content", MEDIUM,
            indexable[(indexable["word_count"] < 60) & (indexable["script_count"].fillna(0) >= 3)],
            "Pages with almost no text in their HTML but several scripts: the content is probably added by "
            "JavaScript. This crawler doesn't run JavaScript, so results for these pages may be incomplete.",
            "Check the page in Google's URL Inspection tool (View crawled page). Serve the main content in the "
            "HTML (server-side rendering or pre-rendering).", ["url", "word_count", "script_count"])
    dup_content = html[html["text_hash"].ne("") & html.duplicated("text_hash", keep=False)]
    add("Exact duplicate content", "Content", MEDIUM,
        dup_content.assign(duplicate_group=dup_content.groupby("text_hash").ngroup() + 1).sort_values("duplicate_group"),
        "Pages whose visible text is identical (e.g. parameter or print versions, http/https or www duplicates).",
        "Keep one version: canonicalise or 301-redirect the duplicates.", ["duplicate_group", "url", "title"])

    # ---- Images
    add("Images missing alt text", "Images", LOW, html[html["images_missing_alt"] > 0],
        "Images without alt text: an accessibility problem and lost image-search traffic.",
        "Describe each meaningful image in its alt attribute (decorative images can use alt=\"\").",
        ["url", "images_missing_alt", "images"])
    add("Alt text over 100 characters", "Images", LOW, html[html["images_long_alt"] > 0],
        "Very long alt text.", "Keep alt text short and descriptive.", ["url", "images_long_alt"])

    # ---- Canonicals
    canon = html["canonical"]
    add("Missing canonical", "Canonicals", MEDIUM, html[canon == ""],
        "Pages without a canonical tag, so duplicates (parameters, tracking codes) can split ranking signals.",
        "Add a self-referencing <link rel=\"canonical\"> to every indexable page.", ["url"])
    non_self = html[canon.ne("") & (canon.str.rstrip("/") != html["final_url"].str.rstrip("/"))]
    add("Canonicalised to another URL", "Canonicals", LOW, non_self,
        "Pages whose canonical points to a different URL, so they won't be indexed themselves. Fine if intended.",
        "Check each one is a genuine duplicate; otherwise make the canonical self-referencing.",
        ["url", "canonical"])
    status_by_url = df.set_index("url")["status"].to_dict()
    bad_target = non_self.loc[non_self["canonical"].map(lambda c: status_by_url.get(c, 200) not in (200, "200")).astype(bool)]
    add("Canonical points to non-200 URL", "Canonicals", HIGH,
        bad_target.assign(canonical_status=bad_target["canonical"].map(status_by_url)),
        "The canonical target is broken or redirects, which sends Google conflicting signals.",
        "Point the canonical at a live 200 URL.", ["url", "canonical", "canonical_status"])

    # ---- Directives
    add("Noindex pages", "Directives", HIGH, html[html["noindex"]],
        "Pages telling search engines not to index them (meta robots or X-Robots-Tag). Fine for thank-you or "
        "admin pages; a disaster on pages you want to rank.", "Remove noindex from any page that should rank.",
        ["url", "meta_robots", "x_robots_tag"])
    add("Nofollow (meta robots)", "Directives", MEDIUM, html[html["nofollow"]],
        "Pages telling search engines not to follow any of their links.", "Remove nofollow unless intended.",
        ["url", "meta_robots"])
    add("Meta refresh redirect", "Directives", LOW, html[html["meta_refresh"]],
        "Pages using a meta refresh instead of a server-side redirect.", "Use a 301 redirect instead.", ["url"])

    # ---- Links & architecture
    if len(links):
        add("Pages with only 1 internal inlink", "Links", LOW,
            indexable[(indexable["inlinks"] == 1) & (indexable["depth"] > 0)],
            "Pages with very few internal links pointing at them get less authority and are crawled less often.",
            "Link to them from related pages and hubs.", ["url", "inlinks", "depth"])
        add("Pages with no internal outlinks", "Links", LOW, html[html["internal_outlinks"] == 0],
            "Dead-end pages that link nowhere else on the site.", "Add links to related pages.", ["url"])
        generic = links[links["internal"] & links["anchor"].str.strip().str.lower().isin(GENERIC_ANCHORS)]
        add("Non-descriptive anchor text", "Links", LOW,
            generic.rename(columns={"source": "found_on", "target": "links_to"}),
            "Internal links using vague text like “click here” or “read more”. Anchor text tells Google what the target is about.",
            "Use descriptive anchor text containing the target page's topic.", ["found_on", "anchor", "links_to"])
        nf = links[links["internal"] & links["nofollow"]]
        add("Internal nofollow links", "Links", LOW, nf.rename(columns={"source": "found_on", "target": "links_to"}),
            "Internal links with rel=nofollow stop authority flowing to your own pages.",
            "Remove nofollow from internal links.", ["found_on", "links_to", "anchor"])
    add("Deep pages (4+ clicks from start)", "Links", LOW, html[html["depth"] >= 4],
        "Pages that take 4 or more clicks to reach from the start page.",
        "Flatten the structure: link to them from category pages, menus or the home page.", ["url", "depth"])

    # ---- Sitemap
    if res.sitemap_found:
        linked = set(links["target"].str.rstrip("/")) | {normalize_url(df["url"].iloc[0]).rstrip("/")}
        orphans = sorted(u for u in res.sitemap_urls if u.rstrip("/") not in linked)
        add("Orphan pages (in sitemap, not linked)", "Sitemaps", MEDIUM, pd.DataFrame({"url": orphans}),
            "URLs listed in the XML sitemap that no crawled page links to. If the crawl stopped early, some may "
            "simply not have been reached.", "Link to them internally, or remove them from the sitemap if retired.")
        in_sm = df[df["url"].isin(res.sitemap_urls)]
        hops = in_sm["redirect_hops"].fillna(0) if "redirect_hops" in in_sm else 0
        bad_sm = in_sm[(in_sm["status_num"] != 200) | (hops > 0)]
        add("Non-200 or redirecting URLs in sitemap", "Sitemaps", MEDIUM, bad_sm,
            "Sitemaps should list only live, final URLs.", "Remove or update these sitemap entries.",
            ["url", "status", "final_url"])
        noidx_sm = html[html["noindex"] & html["url"].isin(res.sitemap_urls)]
        add("Noindex pages in sitemap", "Sitemaps", HIGH, noidx_sm,
            "Sitemap URLs that are set to noindex: a contradictory signal.",
            "Remove them from the sitemap, or remove the noindex.", ["url"])
    else:
        add("No XML sitemap found", "Sitemaps", MEDIUM, pd.DataFrame({"url": ["/sitemap.xml"]}),
            "No sitemap at /sitemap.xml or in robots.txt.", "Create an XML sitemap and reference it in robots.txt "
            "and Search Console.")
    if not res.robots_found:
        add("No robots.txt", "Sitemaps", LOW, pd.DataFrame({"url": ["/robots.txt"]}),
            "The site has no robots.txt file.", "Add a robots.txt (it can simply allow everything and list the sitemap).")

    # ---- URLs
    paths = html["url"].map(lambda u: urlparse(u).path + ("?" + urlparse(u).query if urlparse(u).query else ""))
    add("URL contains uppercase", "URL", LOW, html[paths.str.contains(r"[A-Z]")],
        "URLs are case-sensitive; uppercase letters can create duplicates.", "Use lowercase URLs.", ["url"])
    add("URL contains underscores", "URL", LOW, html[paths.str.contains("_")],
        "Google treats hyphens as word separators but not underscores.", "Use hyphens in new URLs.", ["url"])
    add("URL contains parameters", "URL", LOW, html[html["url"].str.contains(r"\?")],
        "Parameter URLs can create duplicate pages and waste crawl budget.",
        "Use clean URLs, or canonicalise parameter versions.", ["url"])
    add("URL over 115 characters", "URL", LOW, html[html["url"].str.len() > 115],
        "Very long URLs are harder to share and read.", "Keep URLs short and descriptive.", ["url"])

    # ---- Mobile, HTML & international
    add("Missing viewport tag", "Mobile", HIGH, html[~html["viewport"]],
        "Without a viewport meta tag pages don't scale on phones, and Google indexes the mobile version.",
        "Add <meta name=\"viewport\" content=\"width=device-width, initial-scale=1\">.", ["url"])
    add("Missing lang attribute", "Mobile", LOW, html[html["lang"] == ""],
        "The <html> tag has no lang attribute (helps accessibility and language targeting).",
        "Add lang=\"en\" (or your language) to <html>.", ["url"])

    # ---- Performance
    add("Slow response (over 1 second)", "Performance", MEDIUM, html[html["response_ms"] > 1000],
        "The server took more than a second to return the HTML (time to first byte plus download).",
        "Check hosting, caching and server-side code. Test the page in Google PageSpeed Insights.",
        ["url", "response_ms", "size_kb"])
    add("Large HTML (over 1 MB)", "Performance", LOW, html[html["size_kb"] > 1024],
        "Very large HTML documents are slow to download and parse.",
        "Remove inline data, scripts and styles; paginate long lists.", ["url", "size_kb"])

    # ---- Structured data & social
    add("No structured data", "Structured Data", LOW, indexable[indexable["schema_types"] == ""],
        "Pages without JSON-LD schema markup.", "Add relevant schema (see the Schema Generator page).", ["url"])
    add("Invalid JSON-LD", "Structured Data", MEDIUM, html[html["invalid_schema"]],
        "Structured data blocks that aren't valid JSON, so search engines ignore them.",
        "Fix the syntax and validate it with Google's Rich Results Test.", ["url", "schema_types"])
    add("Missing Open Graph tags", "Social", LOW, indexable[~indexable["og_tags"]],
        "Pages without og:title/og:image, so shares on social media look plain.",
        "Add Open Graph tags in your CMS or SEO plugin (most add them for you).", ["url"])

    return sorted(issues, key=lambda i: (PRIORITY_ORDER[i["priority"]], -i["urls"]))


def health_score(res: CrawlResult, issues: list[dict]) -> int:
    """Share of crawled HTML pages with no High-priority issue (0–100)."""
    html_urls = set(res.pages.loc[res.pages["is_html"].fillna(False).astype(bool), "url"])
    if not html_urls:
        return 0
    bad = set()
    for i in issues:
        if i["priority"] == HIGH:
            for col in ("url", "found_on"):
                if col in i["rows"]:
                    bad.update(i["rows"][col])
    return round(100 * len(html_urls - bad) / len(html_urls))
