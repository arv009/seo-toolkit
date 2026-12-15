"""Google Search Console connection shared by every page.

The app connects with a Google service account. Its JSON key comes from, in order:
  1. the Settings page (pasted or uploaded key; can also be saved to the secrets file)
  2. the `GSC_SERVICE_ACCOUNT` app secret (a JSON string or a TOML table)
"""
import json
from datetime import date, timedelta
from urllib.parse import quote

import pandas as pd
import streamlit as st

from seo_utils import _secret, set_setting

API = "https://searchconsole.googleapis.com/webmasters/v3"
SCOPES = ["https://www.googleapis.com/auth/webmasters.readonly"]
LAG_DAYS = 3  # GSC data is 2-3 days behind


def key_info() -> dict | None:
    """The service-account key in use (from Settings or the app secrets), or None when not connected."""
    raw = _secret("GSC_SERVICE_ACCOUNT")
    if not raw:
        return None
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except json.JSONDecodeError:
            return None
    info = dict(raw)
    return info if info.get("client_email") else None


def is_connected() -> bool:
    return key_info() is not None


def parse_key(text: str) -> dict:
    """Validate a pasted or uploaded service-account JSON key."""
    try:
        info = json.loads(text)
    except json.JSONDecodeError as e:
        raise ValueError(f"That isn't valid JSON ({e}).") from None
    if info.get("type") != "service_account" or "client_email" not in info or "private_key" not in info:
        raise ValueError("That isn't a service account key. Download the JSON key of a service account.")
    return info


def set_key(info: dict):
    set_setting("GSC_SERVICE_ACCOUNT", json.dumps(info))
    _sites.clear()


def client_email() -> str:
    info = key_info()
    return info.get("client_email", "") if info else ""


def _session(info_json: str):
    from google.auth.transport.requests import AuthorizedSession
    from google.oauth2 import service_account
    creds = service_account.Credentials.from_service_account_info(json.loads(info_json), scopes=SCOPES)
    return AuthorizedSession(creds)


def _info_json() -> str:
    info = key_info()
    if not info:
        raise RuntimeError("Search Console isn't connected. Open Settings to connect it.")
    return json.dumps(info, sort_keys=True)


@st.cache_data(ttl=600, show_spinner=False)
def _sites(info_json: str) -> list[str]:
    r = _session(info_json).get(f"{API}/sites", timeout=30)
    if r.status_code != 200:
        raise RuntimeError(f"Google returned {r.status_code}: {r.text[:300]}")
    return sorted(s["siteUrl"] for s in r.json().get("siteEntry", []))


def sites() -> list[str]:
    """Properties the service account can read."""
    return _sites(_info_json())


def default_site() -> str | None:
    """The default property from Settings (GSC_DEFAULT_SITE), else the first one available."""
    chosen = _secret("GSC_DEFAULT_SITE")
    try:
        available = sites()
    except Exception:
        return chosen or None
    if chosen in available:
        return chosen
    return available[0] if available else None


@st.cache_data(ttl=3600, show_spinner=False)
def _query(info_json: str, site: str, start: str, end: str, dims: tuple, filters: tuple, limit: int) -> pd.DataFrame:
    session = _session(info_json)
    rows, start_row = [], 0
    body = {"startDate": start, "endDate": end, "dimensions": list(dims)}
    if filters:
        body["dimensionFilterGroups"] = [{"filters": [
            {"dimension": d, "operator": op, "expression": expr} for d, op, expr in filters]}]
    while True:
        body.update(rowLimit=min(limit - start_row, 25000), startRow=start_row)
        r = session.post(f"{API}/sites/{quote(site, safe='')}/searchAnalytics/query", json=body, timeout=90)
        if r.status_code != 200:
            raise RuntimeError(f"Google returned {r.status_code}: {r.text[:300]}")
        batch = r.json().get("rows", [])
        rows.extend(batch)
        start_row += len(batch)
        if len(batch) < 25000 or start_row >= limit:
            break
    names = list(dims) if len(dims) > 1 else ["key"]
    return pd.DataFrame([{**dict(zip(names, x["keys"])), "clicks": x["clicks"], "impressions": x["impressions"],
                          "ctr": x["ctr"], "position": x["position"]} for x in rows],
                        columns=names + ["clicks", "impressions", "ctr", "position"])


def query(site: str, start, end, dims: list[str], filters: list[tuple[str, str, str]] | None = None,
          limit: int = 25000) -> pd.DataFrame:
    """Search Analytics rows. One dimension gives a `key` column; several give one column each.

    filters: (dimension, operator, expression), e.g. ("query", "contains", "seo audit").
    Results are cached for an hour.
    """
    return _query(_info_json(), site, str(start), str(end), tuple(dims), tuple(filters or ()), limit)


def last_days(days: int) -> tuple[date, date]:
    end = date.today() - timedelta(days=LAG_DAYS)
    return end - timedelta(days=days - 1), end


def totals(site: str, days: int = 28) -> dict:
    """Clicks, impressions, CTR and position for the last `days`, plus the same for the period before."""
    start, end = last_days(days)
    p_end, p_start = start - timedelta(days=1), start - timedelta(days=days)
    out = {}
    for name, (s, e) in {"cur": (start, end), "prev": (p_start, p_end)}.items():
        df = query(site, s, e, ["date"])
        clicks, imp = df["clicks"].sum(), df["impressions"].sum()
        pos = (df["position"] * df["impressions"]).sum() / imp if imp else 0
        out[name] = {"clicks": clicks, "impressions": imp, "ctr": clicks / imp if imp else 0, "position": pos,
                     "daily": df.rename(columns={"key": "date"})}
    out["range"] = (start, end)
    return out


def not_connected_notice(feature: str = "this"):
    st.info(f"Connect Google Search Console to use {feature}.", icon=":material/link:")
    st.page_link("pages/9_Settings.py", label="Open Settings", icon=":material/settings:")
