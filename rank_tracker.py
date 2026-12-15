"""Rank tracking from Google Search Console: free, unlimited, and your own real data.

Positions are Google's average position for the query on days it showed your site (impressions > 0).
"""
import re
from datetime import datetime, timezone

import pandas as pd

import gsc
from seo_utils import append_history, load_history

HISTORY = "tracked_keywords.csv"


def load_tracked(site: str) -> list[dict]:
    """Tracked keywords for a property (latest row per keyword wins; removed ones dropped)."""
    try:
        df = load_history(HISTORY)
    except Exception:
        return []
    if df.empty:
        return []
    df = df[df["site"] == site]
    if df.empty:
        return []
    latest = df.groupby(df["keyword"].str.lower()).tail(1)
    removed = latest.get("removed", pd.Series(False, index=latest.index)).astype(str).str.lower().isin(["true", "1"])
    return latest[~removed][["keyword", "tag"]].fillna("").to_dict("records")


def save_keywords(site: str, keywords: list[str], tag: str = "", client: str | None = None, removed: bool = False):
    now = datetime.now(timezone.utc).isoformat()
    append_history(HISTORY, [{"site": site, "keyword": k.strip().lower(), "tag": tag, "client": client or "",
                              "removed": removed, "updated": now} for k in keywords if k.strip()])


def _regex(keywords: list[str]) -> list[str]:
    """Exact-match regexes for Search Console, split so each stays under its 4,096-character limit."""
    chunks, cur = [], []
    for k in keywords:
        part = re.escape(k.lower())
        if cur and len("^(" + "|".join(cur + [part]) + ")$") > 3800:
            chunks.append("^(" + "|".join(cur) + ")$")
            cur = []
        cur.append(part)
    if cur:
        chunks.append("^(" + "|".join(cur) + ")$")
    return chunks


def daily(site: str, keywords: list[str], days: int = 90, device: str | None = None,
          country: str | None = None) -> pd.DataFrame:
    """Daily clicks, impressions and position per tracked keyword."""
    start, end = gsc.last_days(days)
    frames = []
    for rx in _regex(keywords):
        filters = [("query", "includingRegex", rx)]
        if device:
            filters.append(("device", "equals", device))
        if country:
            filters.append(("country", "equals", country))
        frames.append(gsc.query(site, start, end, ["date", "query"], filters=filters))
    df = pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()
    if df.empty:
        return pd.DataFrame(columns=["date", "query", "clicks", "impressions", "ctr", "position"])
    df["date"] = pd.to_datetime(df["date"])
    return df


def landing_pages(site: str, keywords: list[str], days: int = 28) -> dict:
    """The page that gets the most impressions for each keyword (what Google ranks)."""
    start, end = gsc.last_days(days)
    frames = [gsc.query(site, start, end, ["query", "page"], filters=[("query", "includingRegex", rx)])
              for rx in _regex(keywords)]
    df = pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()
    if df.empty:
        return {}
    top = df.sort_values("impressions", ascending=False).drop_duplicates("query")
    return dict(zip(top["query"], top["page"]))


def _avg_pos(rows: pd.DataFrame):
    imp = rows["impressions"].sum()
    return float((rows["position"] * rows["impressions"]).sum() / imp) if imp else None


def summary(df: pd.DataFrame, keywords: list[str], window: int = 7) -> pd.DataFrame:
    """One row per keyword: current position (last `window` days), change vs the window before and vs 28 days
    earlier, best position, clicks and impressions, and the daily positions for a sparkline."""
    out = []
    end = df["date"].max() if not df.empty else pd.Timestamp.today().normalize()
    cur_from = end - pd.Timedelta(days=window - 1)
    prev_from, prev_to = cur_from - pd.Timedelta(days=window), cur_from - pd.Timedelta(days=1)
    old_from, old_to = cur_from - pd.Timedelta(days=28), end - pd.Timedelta(days=28)
    for k in keywords:
        rows = df[df["query"] == k.lower()]
        cur = _avg_pos(rows[rows["date"] >= cur_from])
        prev = _avg_pos(rows[(rows["date"] >= prev_from) & (rows["date"] <= prev_to)])
        old = _avg_pos(rows[(rows["date"] >= old_from) & (rows["date"] <= old_to)])
        by_day = rows.groupby("date")["position"].mean()
        recent = rows[rows["date"] >= end - pd.Timedelta(days=27)]
        out.append({
            "keyword": k, "position": cur,
            "change": (prev - cur) if cur is not None and prev is not None else None,   # positive = moved up
            "change_28d": (old - cur) if cur is not None and old is not None else None,
            "best": float(by_day.min()) if len(by_day) else None,
            "clicks_28d": int(recent["clicks"].sum()), "impressions_28d": int(recent["impressions"].sum()),
            "trend": [round(float(by_day[d]), 1) if d in by_day.index else None
                      for d in pd.date_range(end - pd.Timedelta(days=89), end)],
        })
    return pd.DataFrame(out)


def bucket(pos) -> str:
    if pos is None or pd.isna(pos):
        return "Not seen"
    return "Top 3" if pos <= 3.5 else "4-10" if pos <= 10.5 else "11-20" if pos <= 20.5 else "21-50" if pos <= 50.5 else "51+"


def suggest(site: str, tracked: list[str], limit: int = 30) -> pd.DataFrame:
    """Queries worth tracking: most impressions in the last 28 days that aren't tracked yet."""
    start, end = gsc.last_days(28)
    q = gsc.query(site, start, end, ["query"], limit=2000)
    if q.empty:
        return q
    q = q[~q["key"].str.lower().isin({t.lower() for t in tracked})]
    return q.sort_values("impressions", ascending=False).head(limit).rename(columns={"key": "query"})


def range_label(df: pd.DataFrame) -> str:
    if df.empty:
        return ""
    end = df["date"].max()
    return f"data to {end:%b %d}"

