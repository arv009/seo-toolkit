"""Rank tracking from Google Search Console: free, unlimited, and your own real data.

Positions are Google's average position for the query on days it showed your site (impressions > 0).
"""
import re
from datetime import datetime, timedelta, timezone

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



# ---------------------------------------------------------------- by page

def _filters(device: str | None, country: str | None) -> list[tuple]:
    out = []
    if device:
        out.append(("device", "equals", device))
    if country:
        out.append(("country", "equals", country))
    return out


def _page_stats(rows: pd.DataFrame) -> pd.DataFrame:
    """Per page: keywords, top 3 / top 10 counts, impression-weighted position, clicks, impressions."""
    if rows.empty:
        return pd.DataFrame(columns=["page", "keywords", "top3", "top10", "position", "clicks", "impressions"])
    r = rows.assign(pos_x_imp=rows["position"] * rows["impressions"],
                    top3=rows["position"] <= 3.5, top10=rows["position"] <= 10.5)
    g = r.groupby("page").agg(keywords=("query", "nunique"), top3=("top3", "sum"), top10=("top10", "sum"),
                              pos_x_imp=("pos_x_imp", "sum"), clicks=("clicks", "sum"),
                              impressions=("impressions", "sum")).reset_index()
    g["position"] = (g["pos_x_imp"] / g["impressions"]).where(g["impressions"] > 0)
    return g.drop(columns=["pos_x_imp"])


def pages_overview(site: str, window: int = 28, device: str | None = None, country: str | None = None) -> pd.DataFrame:
    """Every page that ranks for something: how many keywords, how many in the top 3 / top 10, average
    position and its change vs the previous `window` days, clicks and impressions."""
    start, end = gsc.last_days(window)
    prev_end = start - timedelta(days=1)
    prev_start = prev_end - timedelta(days=window - 1)
    f = _filters(device, country)
    cur = _page_stats(gsc.query(site, start, end, ["page", "query"], filters=f))
    prev = _page_stats(gsc.query(site, prev_start, prev_end, ["page", "query"], filters=f))
    if cur.empty:
        return cur.assign(change=pd.Series(dtype=float), keywords_change=pd.Series(dtype=float))
    out = cur.merge(prev[["page", "position", "keywords"]].rename(
        columns={"position": "prev_position", "keywords": "prev_keywords"}), on="page", how="left")
    out["change"] = out["prev_position"] - out["position"]          # positive = moved up
    out["keywords_change"] = out["keywords"] - out["prev_keywords"].fillna(0)
    out["ctr"] = (out["clicks"] / out["impressions"]).where(out["impressions"] > 0, 0.0)
    return out.drop(columns=["prev_position", "prev_keywords"]).sort_values("clicks", ascending=False)


def page_keywords(site: str, page: str, window: int = 28, device: str | None = None,
                  country: str | None = None, limit: int = 300) -> tuple[pd.DataFrame, pd.DataFrame]:
    """All keywords one page ranks for, with the same columns as the tracked-keyword table, plus the daily
    rows behind them (for the history chart). Keeps the `limit` keywords with the most impressions."""
    start, end = gsc.last_days(90)
    f = _filters(device, country) + [("page", "equals", page)]
    df = gsc.query(site, start, end, ["date", "query"], filters=f)
    if df.empty:
        return pd.DataFrame(), pd.DataFrame(columns=["date", "query", "clicks", "impressions", "position"])
    df["date"] = pd.to_datetime(df["date"])
    top = df.groupby("query")["impressions"].sum().sort_values(ascending=False).head(limit).index.tolist()
    df = df[df["query"].isin(top)]
    table = summary(df, top, window)
    table["group"] = table["position"].map(bucket)
    return table, df
