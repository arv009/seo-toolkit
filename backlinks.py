"""Competitor backlink analysis through the DataForSEO Backlinks API (each user's own pay-as-you-go account).

Results are cached for a day so re-opening the page doesn't pay twice for the same lookup.
"""
import pandas as pd
import requests
import streamlit as st

from clients import domain
from seo_utils import _secret

API = "https://api.dataforseo.com/v3/backlinks"


class BacklinkError(Exception):
    pass


def connected() -> bool:
    return bool(_secret("DATAFORSEO_LOGIN") and _secret("DATAFORSEO_PASSWORD"))


def _post(endpoint: str, task: dict, login: str, password: str) -> dict:
    try:
        r = requests.post(f"{API}/{endpoint}/live", json=[task], auth=(login, password), timeout=90)
    except requests.RequestException:
        raise BacklinkError("Couldn't reach DataForSEO. Try again.")
    if r.status_code == 401:
        raise BacklinkError("DataForSEO rejected your API login. Check it in Settings.")
    if r.status_code == 402:
        raise BacklinkError("Your DataForSEO balance is too low. Add funds in your DataForSEO account.")
    if r.status_code != 200:
        raise BacklinkError(f"DataForSEO returned an error ({r.status_code}).")
    data = r.json()
    t = (data.get("tasks") or [{}])[0]
    if t.get("status_code") != 20000:
        msg = t.get("status_message") or data.get("status_message") or "unknown error"
        if "subscription" in msg.lower() or "access" in msg.lower():
            msg += ". The Backlinks API may need activating in your DataForSEO account."
        raise BacklinkError(f"DataForSEO: {msg}")
    return (t.get("result") or [{}])[0] or {}


def _creds() -> tuple[str, str]:
    return _secret("DATAFORSEO_LOGIN"), _secret("DATAFORSEO_PASSWORD")


@st.cache_data(ttl=86400, show_spinner=False)
def _summary(target: str, login: str, password: str) -> dict:
    r = _post("summary", {"target": target, "include_subdomains": True, "rank_scale": "one_hundred"}, login, password)
    return {"domain": target, "rank": r.get("rank"), "backlinks": r.get("backlinks"),
            "referring_domains": r.get("referring_domains"), "referring_main_domains": r.get("referring_main_domains"),
            "dofollow_share": (1 - (r.get("referring_domains_nofollow") or 0) / r["referring_domains"])
            if r.get("referring_domains") else None, "broken_backlinks": r.get("broken_backlinks"),
            "spam_score": r.get("backlinks_spam_score"), "first_seen": r.get("first_seen")}


def summary(target: str) -> dict:
    return _summary(domain(target), *_creds())


@st.cache_data(ttl=86400, show_spinner=False)
def _referring(target: str, limit: int, login: str, password: str) -> pd.DataFrame:
    r = _post("referring_domains", {"target": target, "limit": limit, "order_by": ["rank,desc"],
                                    "rank_scale": "one_hundred", "exclude_internal_backlinks": True},
              login, password)
    rows = [{"referring domain": i.get("domain"), "rank": i.get("rank"), "backlinks": i.get("backlinks"),
             "spam score": i.get("backlinks_spam_score"), "first seen": (i.get("first_seen") or "")[:10]}
            for i in r.get("items") or []]
    return pd.DataFrame(rows)


def referring_domains(target: str, limit: int = 200) -> pd.DataFrame:
    return _referring(domain(target), limit, *_creds())


@st.cache_data(ttl=86400, show_spinner=False)
def _anchors(target: str, limit: int, login: str, password: str) -> pd.DataFrame:
    r = _post("anchors", {"target": target, "limit": limit, "order_by": ["referring_domains,desc"]}, login, password)
    rows = [{"anchor": i.get("anchor") or "(empty / image)", "referring domains": i.get("referring_domains"),
             "backlinks": i.get("backlinks")} for i in r.get("items") or []]
    return pd.DataFrame(rows)


def anchors(target: str, limit: int = 50) -> pd.DataFrame:
    return _anchors(domain(target), limit, *_creds())


@st.cache_data(ttl=86400, show_spinner=False)
def _gap(competitors: tuple, mine: str, mode: str, limit: int, login: str, password: str) -> pd.DataFrame:
    targets = {str(n): c for n, c in enumerate(competitors, 1)}
    r = _post("domain_intersection", {"targets": targets, "exclude_targets": [mine], "intersection_mode": mode,
                                      "limit": limit, "order_by": ["1.rank,desc"], "rank_scale": "one_hundred",
                                      "exclude_internal_backlinks": True}, login, password)
    rows = []
    for item in r.get("items") or []:
        per = item.get("domain_intersection") or {}
        first = next((v for v in per.values() if v), {})
        row = {"referring domain": first.get("target"), "rank": max((v or {}).get("rank") or 0 for v in per.values()),
               "links to": int((item.get("summary") or {}).get("intersections_count") or
                               sum(1 for v in per.values() if v))}
        for n, comp in targets.items():
            row[comp] = ((per.get(n) or {}).get("backlinks")) or 0
        rows.append(row)
    return pd.DataFrame(rows)


def link_gap(competitors: list[str], mine: str, mode: str = "partial", limit: int = 300) -> pd.DataFrame:
    """Sites linking to the competitors but not to you (partial: at least one competitor; all: every one)."""
    comps = tuple(dict.fromkeys(domain(c) for c in competitors if c.strip()))[:20]
    return _gap(comps, domain(mine), mode, limit, *_creds())
