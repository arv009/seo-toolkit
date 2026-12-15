"""Logged page changes (title, meta, content...) and their before/after Search Console results."""
from datetime import date, timedelta

import pandas as pd

import gsc
from seo_utils import load_history

HISTORY = "page_changes.csv"


def load(site: str) -> pd.DataFrame:
    """Logged changes for a Search Console property (deleted ones removed)."""
    try:
        df = load_history(HISTORY)
    except Exception:
        return pd.DataFrame()
    if df.empty:
        return df
    latest = df.groupby("change_id").tail(1)  # a later row with deleted=True removes a change
    deleted = latest.get("deleted", pd.Series(False, index=latest.index)).astype(str).str.lower().isin(["true", "1"])
    latest = latest[~deleted & (latest["site"] == site)]
    return latest.assign(changed_on=pd.to_datetime(latest["changed_on"]).dt.date)


def window(site: str, page: str, start: date, end: date) -> dict:
    df = gsc.query(site, start, end, ["date"], filters=[("page", "equals", page)])
    clicks, imp = float(df["clicks"].sum()), float(df["impressions"].sum())
    pos = float((df["position"] * df["impressions"]).sum() / imp) if imp else None
    return {"clicks": clicks, "impressions": imp, "ctr": clicks / imp if imp else 0.0, "position": pos}


def measure(site: str, row: dict, data_end: date) -> dict:
    """Equal windows before and after the change date (up to 28 days each); the change day itself is skipped."""
    changed = row["changed_on"]
    days_after = (data_end - changed).days
    if days_after < 1:
        return {"days": 0}
    n = min(28, days_after)
    return {"days": n,
            "before": window(site, row["page"], changed - timedelta(days=n), changed - timedelta(days=1)),
            "after": window(site, row["page"], changed + timedelta(days=1), changed + timedelta(days=n))}


def verdict(m: dict) -> str:
    if not m.get("days"):
        return "Waiting for data"
    if m["days"] < 7:
        return "Too early"
    b, a = m["before"]["clicks"], m["after"]["clicks"]
    if a > b * 1.1 and a - b >= 5:
        return "Better"
    if a < b * 0.9 and b - a >= 5:
        return "Worse"
    return "No clear change"
