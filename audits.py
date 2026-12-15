"""Saved audits: site audits, on-page checks and weekly audit schedules, kept in the history store
(Supabase, or CSV files locally), so results can be compared over time and used in client reports."""
import json
from datetime import datetime, timezone

import pandas as pd

from clients import domain
from seo_utils import append_history, load_history

SITE_AUDITS = "site_audits.csv"
ONPAGE = "onpage_checks.csv"
SCHEDULES = "audit_schedules.csv"
MAX_URLS_PER_ISSUE = 200  # URLs kept per issue in a saved audit (enough to compare, small enough to store)


def now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


# ---------------------------------------------------------------- site audits
def _issue_urls(issue: dict) -> list[str]:
    rows = issue["rows"]
    for col in ("broken_url", "url"):
        if col in rows:
            return list(dict.fromkeys(rows[col].dropna().astype(str)))
    return []


def audit_record(res, issues: list[dict], start: str, health: int, client: str | None = None,
                 source: str = "manual", ai_score: int | None = None) -> dict:
    """One saved row describing an audit: totals plus every issue with (up to 200 of) its URLs."""
    pages = res.pages
    internal = pages[~pages["external"]] if "external" in pages else pages
    html = pages[(pages["status"] == 200) & pages["is_html"].fillna(False).astype(bool)]
    by_pri = {p: sum(1 for i in issues if i["priority"] == p) for p in ("High", "Medium", "Low")}
    return {
        "audit_id": datetime.now().strftime("%Y%m%d-%H%M%S"),
        "audit_date": now_iso(),
        "site": start, "domain": domain(start), "client": client or "", "source": source,
        "urls_crawled": int(len(internal)), "html_pages": int(len(html)), "health": int(health),
        "errors": by_pri["High"], "warnings": by_pri["Medium"], "notices": by_pri["Low"],
        "ai_score": ai_score,
        "issues": json.dumps([{"issue": i["issue"], "priority": i["priority"], "category": i["category"],
                               "count": int(i["urls"]), "urls": _issue_urls(i)[:MAX_URLS_PER_ISSUE]}
                              for i in issues]),
    }


def save_audit(record: dict, owner: str | None = None) -> str:
    return append_history(SITE_AUDITS, [record], owner=owner)


def load_audits(site_or_domain: str | None = None, client: str | None = None, owner: str | None = None) -> pd.DataFrame:
    """Saved audits, oldest first, optionally for one site (any URL on it) or one client."""
    try:
        df = load_history(SITE_AUDITS, owner=owner)
    except Exception:
        return pd.DataFrame()
    if df.empty:
        return df
    df = df.assign(audit_date=pd.to_datetime(df["audit_date"], utc=True, errors="coerce"),
                   client=df.get("client", pd.Series("", index=df.index)).fillna("").astype(str))
    if site_or_domain:
        df = df[df["domain"] == domain(site_or_domain)]
    if client:
        df = df[df["client"] == client]
    return df.sort_values("audit_date").reset_index(drop=True)


def issues_of(row) -> list[dict]:
    raw = row["issues"] if isinstance(row, (dict, pd.Series)) else row
    try:
        return json.loads(raw) if isinstance(raw, str) else list(raw or [])
    except ValueError:
        return []


def compare(old, new) -> pd.DataFrame:
    """Issue-by-issue change between two saved audits: counts before/after, URLs fixed and new."""
    a = {i["issue"]: i for i in issues_of(old)}
    b = {i["issue"]: i for i in issues_of(new)}
    rows = []
    for name in list(b) + [n for n in a if n not in b]:
        i_old, i_new = a.get(name, {}), b.get(name, {})
        u_old, u_new = set(i_old.get("urls", [])), set(i_new.get("urls", []))
        rows.append({
            "issue": name, "priority": i_new.get("priority") or i_old.get("priority"),
            "before": int(i_old.get("count", 0)), "after": int(i_new.get("count", 0)),
            "change": int(i_new.get("count", 0)) - int(i_old.get("count", 0)),
            "fixed_urls": sorted(u_old - u_new), "new_urls": sorted(u_new - u_old),
            "status": "New issue" if name not in a else "Resolved" if name not in b else
                      "Better" if i_new.get("count", 0) < i_old.get("count", 0) else
                      "Worse" if i_new.get("count", 0) > i_old.get("count", 0) else "Same",
        })
    order = {"High": 0, "Medium": 1, "Low": 2}
    df = pd.DataFrame(rows, columns=["issue", "priority", "before", "after", "change", "status", "fixed_urls",
                                     "new_urls"])
    return df.sort_values(["priority", "change"], key=lambda s: s.map(order) if s.name == "priority" else -s.abs()
                          ).reset_index(drop=True)


def new_issue_summary(old, new) -> dict:
    """How much got worse between two audits: new issue types and new affected URLs (High/Medium only)."""
    diff = compare(old, new)
    serious = diff[diff["priority"].isin(["High", "Medium"])]
    return {"new_types": int((serious["status"] == "New issue").sum()),
            "new_urls": int(serious["new_urls"].map(len).sum()),
            "fixed_urls": int(diff["fixed_urls"].map(len).sum())}


# ---------------------------------------------------------------- on-page checks
def save_onpage(url: str, score: int, checks: list[dict], client: str | None = None) -> str:
    return append_history(ONPAGE, [{
        "check_id": datetime.now().strftime("%Y%m%d-%H%M%S"), "checked_at": now_iso(), "url": url,
        "domain": domain(url), "client": client or "", "score": int(score),
        "errors": sum(c["status"] == "fail" for c in checks), "warnings": sum(c["status"] == "warn" for c in checks),
        "checks": json.dumps([{"check": c["check"], "status": c["status"]} for c in checks]),
    }])


def load_onpage(url: str | None = None, client: str | None = None) -> pd.DataFrame:
    try:
        df = load_history(ONPAGE)
    except Exception:
        return pd.DataFrame()
    if df.empty:
        return df
    df = df.assign(checked_at=pd.to_datetime(df["checked_at"], utc=True, errors="coerce"),
                   client=df.get("client", pd.Series("", index=df.index)).fillna("").astype(str))
    if url:
        df = df[df["url"].str.rstrip("/") == url.rstrip("/")]
    if client:
        df = df[df["client"] == client]
    return df.sort_values("checked_at").reset_index(drop=True)


# ---------------------------------------------------------------- weekly schedules
def set_schedule(site: str, enabled: bool, max_pages: int = 200, client: str | None = None) -> str:
    """Turn the weekly audit for a site on or off (the latest row per site wins)."""
    return append_history(SCHEDULES, [{"site": site, "domain": domain(site), "client": client or "",
                                       "enabled": bool(enabled), "max_pages": int(min(max_pages, 500)),
                                       "updated": now_iso()}])


def latest_schedules(rows: list[dict]) -> list[dict]:
    """Latest schedule per (owner, domain) from history rows ({"owner", "data"}); enabled ones only."""
    latest = {}
    for r in rows:
        d = r["data"]
        latest[(r["owner"], d.get("domain"))] = {**d, "owner": r["owner"]}
    return [s for s in latest.values() if str(s.get("enabled")).lower() in ("true", "1")]


def my_schedules() -> dict:
    """{domain: schedule} for the current user, enabled ones only."""
    try:
        df = load_history(SCHEDULES)
    except Exception:
        return {}
    if df.empty:
        return {}
    latest = df.groupby("domain").tail(1)
    return {r["domain"]: r for r in latest.to_dict("records") if str(r.get("enabled")).lower() in ("true", "1")}
