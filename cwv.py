"""Core Web Vitals from Google's PageSpeed Insights API: real-user (Chrome UX Report) data plus a Lighthouse test."""
from datetime import datetime, timezone

import requests

from clients import domain
from seo_utils import _secret, append_history, load_history

API = "https://www.googleapis.com/pagespeedonline/v5/runPagespeed"
HISTORY = "core_web_vitals.csv"

# Google's thresholds: (good up to, poor from)
THRESHOLDS = {"lcp_ms": (2500, 4000), "inp_ms": (200, 500), "cls": (0.1, 0.25), "fcp_ms": (1800, 3000),
              "ttfb_ms": (800, 1800)}
LABELS = {"lcp_ms": "Largest Contentful Paint", "inp_ms": "Interaction to Next Paint",
          "cls": "Cumulative Layout Shift", "fcp_ms": "First Contentful Paint", "ttfb_ms": "Time to First Byte"}
FIELD_KEYS = {"lcp_ms": "LARGEST_CONTENTFUL_PAINT_MS", "inp_ms": "INTERACTION_TO_NEXT_PAINT",
              "cls": "CUMULATIVE_LAYOUT_SHIFT_SCORE", "fcp_ms": "FIRST_CONTENTFUL_PAINT_MS",
              "ttfb_ms": "EXPERIMENTAL_TIME_TO_FIRST_BYTE"}


def rating(metric: str, value) -> str:
    if value is None:
        return "none"
    good, poor = THRESHOLDS[metric]
    return "good" if value <= good else "poor" if value >= poor else "needs work"


def fmt(metric: str, value) -> str:
    if value is None:
        return "no data"
    return f"{value:.2f}" if metric == "cls" else f"{value / 1000:.1f} s" if value >= 1000 else f"{value:.0f} ms"


def _field(block: dict | None) -> dict:
    metrics = (block or {}).get("metrics") or {}
    out = {}
    for k, api_key in FIELD_KEYS.items():
        p = (metrics.get(api_key) or {}).get("percentile")
        out[k] = (p / 100 if k == "cls" else float(p)) if p is not None else None
    return out


def run(url: str, strategy: str = "mobile") -> dict:
    """One PageSpeed Insights run. Raises RuntimeError with a plain message on failure."""
    params = {"url": url, "strategy": strategy, "category": "performance"}
    key = _secret("PAGESPEED_API_KEY")
    if key:
        params["key"] = key
    try:
        r = requests.get(API, params=params, timeout=90)
    except requests.RequestException:
        raise RuntimeError("PageSpeed Insights didn't respond. Try again.") from None
    if r.status_code == 429:
        raise RuntimeError("PageSpeed Insights limit reached. Add a PAGESPEED_API_KEY to the app secrets, or try "
                           "again later.")
    if r.status_code != 200:
        msg = (r.json().get("error", {}).get("message", "") if r.headers.get("content-type", "").startswith(
            "application/json") else "")
        friendly = {
            "FAILED_DOCUMENT_REQUEST": "Google couldn't load the page. The site may be down, blocking Google, or "
                                       "have an SSL (https) problem. Open the URL in a browser to check.",
            "ERRORED_DOCUMENT_REQUEST": "Google couldn't load the page. The site may be down, blocking Google, or "
                                        "have an SSL (https) problem. Open the URL in a browser to check.",
            "NO_FCP": "The page didn't show any content while Google was testing it. It may be blank, very slow, or "
                      "need a login.",
            "DNS_FAILURE": "That domain name doesn't resolve. Check the URL is spelled correctly.",
            "NOT_HTML": "That URL isn't a web page (it returned a file or data).",
            "PROTOCOL_TIMEOUT": "The page took too long to load for Google to test it. Try again.",
        }
        known = next((v for k, v in friendly.items() if k in msg), None)
        if known:
            raise RuntimeError(known)
        short = msg[:200].rsplit(" ", 1)[0] + "..." if len(msg) > 200 else msg
        raise RuntimeError(f"PageSpeed Insights couldn't test this URL ({r.status_code}). {short}".strip())
    data = r.json()
    page_field = data.get("loadingExperience") or {}
    origin_field = data.get("originLoadingExperience") or {}
    # Google falls back to the whole site's data when a page has too few visits.
    use_page = bool(page_field.get("metrics")) and not page_field.get("origin_fallback")
    field_block = page_field if use_page else origin_field
    field = _field(field_block)
    lh = data.get("lighthouseResult") or {}
    audits = lh.get("audits") or {}

    def lab(key):
        return (audits.get(key) or {}).get("numericValue")

    opportunities = []
    for a in audits.values():
        details = a.get("details") or {}
        savings = details.get("overallSavingsMs") or 0
        if details.get("type") == "opportunity" and savings >= 100 and (a.get("score") or 0) < 0.9:
            opportunities.append({"title": a.get("title", ""), "savings_ms": round(savings)})
    opportunities.sort(key=lambda o: -o["savings_ms"])
    score = ((lh.get("categories") or {}).get("performance") or {}).get("score")
    return {
        "url": url, "strategy": strategy,
        "field_source": "page" if use_page else "site" if field_block.get("metrics") else "none",
        "field_status": field_block.get("overall_category", ""),  # FAST / AVERAGE / SLOW
        **field,
        "lab_score": round(score * 100) if score is not None else None,
        "lab_lcp_ms": lab("largest-contentful-paint"), "lab_cls": lab("cumulative-layout-shift"),
        "lab_tbt_ms": lab("total-blocking-time"), "lab_fcp_ms": lab("first-contentful-paint"),
        "opportunities": opportunities[:6],
    }


def passes(result: dict) -> bool | None:
    """Google's Core Web Vitals assessment: LCP, INP and CLS all good at the 75th percentile."""
    vals = [result.get(k) for k in ("lcp_ms", "inp_ms", "cls")]
    if result.get("lcp_ms") is None or result.get("cls") is None:
        return None
    return all(rating(k, v) == "good" for k, v in zip(("lcp_ms", "inp_ms", "cls"), vals) if v is not None)


def save(results: list[dict], client: str | None = None) -> str:
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    rows = [{"tested_at": now, "client": client or "", "domain": domain(r["url"]),
             "passes": {True: "yes", False: "no", None: "no data"}[passes(r)],
             **{k: v for k, v in r.items() if k != "opportunities"}} for r in results]
    return append_history(HISTORY, rows)


def load(client: str | None = None, site: str | None = None):
    import pandas as pd
    try:
        df = load_history(HISTORY)
    except Exception:
        return pd.DataFrame()
    if df.empty:
        return df
    df = df.assign(tested_at=pd.to_datetime(df["tested_at"], utc=True, errors="coerce"),
                   client=df.get("client", pd.Series("", index=df.index)).fillna("").astype(str))
    if client:
        df = df[df["client"] == client]
    if site:
        df = df[df["domain"] == domain(site)]
    return df.sort_values("tested_at").reset_index(drop=True)
