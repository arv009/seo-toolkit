"""Google Analytics 4 connection and reports for the dashboard's website traffic section.

Each user connects their own Google Analytics with "Connect Google Analytics" (Google OAuth, read-only). This is
a separate connection from Search Console, using the same Google OAuth client, so connecting one never breaks the
other. The refresh token is saved to the user's settings (encrypted, per user), like the Search Console one.

Needs, in the Google Cloud project of the OAuth client: the "Google Analytics Data API" and "Google Analytics
Admin API" turned on, and the analytics.readonly scope added to the OAuth consent screen.
"""
import base64
import json
import logging
import re
import time
from datetime import date, datetime, timedelta
from urllib.parse import urlencode

import pandas as pd
import requests
import streamlit as st

import accounts
import gsc
from seo_utils import _secret

SCOPE = "https://www.googleapis.com/auth/analytics.readonly"
DATA_API = "https://analyticsdata.googleapis.com/v1beta"
ADMIN_API = "https://analyticsadmin.googleapis.com/v1beta"
STATE_PREFIX = "ga."  # marks the OAuth state as a Google Analytics connection (base64 never contains ".")
log = logging.getLogger(__name__)

# Visits from these sources are counted as "AI search" instead of Referral.
AI_SOURCES = re.compile(r"chatgpt|openai|perplexity|gemini\.google|bard\.google|copilot|claude\.ai|anthropic|"
                        r"you\.com|meta\.ai|deepseek|grok|x\.ai|mistral|phind|poe\.com", re.I)

TOTAL_METRICS = {"screenPageViews": "Total views", "totalUsers": "Unique visitors", "sessions": "Total visits",
                 "screenPageViewsPerSession": "Views per visit", "bounceRate": "Bounce rate",
                 "averageSessionDuration": "Visit duration"}

BREAKDOWNS = {  # label: (GA4 dimension, column title)
    "Channels": ("sessionDefaultChannelGroup", "Channel"),
    "Sources": ("sessionSource", "Source"),
    "Campaigns": ("sessionCampaignName", "Campaign"),
    "Top pages": ("pagePath", "Page"),
    "Entry pages": ("landingPage", "Page"),
    "Countries": ("country", "Country"),
    "Languages": ("language", "Language"),
    "Browser": ("browser", "Browser"),
    "OS": ("operatingSystem", "Operating system"),
    "Device": ("deviceCategory", "Device"),
}


# ---------------------------------------------------------------- connect with Google
def oauth_available() -> bool:
    return gsc.oauth_available()


def connect_url() -> str:
    email = accounts.current_email()
    payload = f"{email}|{int(time.time())}"
    state = STATE_PREFIX + base64.urlsafe_b64encode(f"{payload}|{accounts.sign(payload)}".encode()).decode()
    params = {"client_id": gsc.oauth_client()[0], "redirect_uri": gsc.redirect_uri(), "response_type": "code",
              "scope": " ".join([SCOPE, "openid", "email"]), "access_type": "offline", "prompt": "consent",
              "state": state, "login_hint": email}
    return f"{gsc.AUTH_URL}?{urlencode(params)}"


def is_callback(state: str) -> bool:
    return str(state).startswith(STATE_PREFIX)


def handle_callback(code: str, state: str) -> str:
    """Finish connecting after Google sends the user back. Returns "ok:..." or "error:..."."""
    try:
        email, ts, sig = base64.urlsafe_b64decode(state[len(STATE_PREFIX):].encode()).decode().rsplit("|", 2)
    except Exception:
        return "error:That sign-in link was invalid. Click Connect Google Analytics again."
    if (email != accounts.current_email() or accounts.sign(f"{email}|{ts}") != sig
            or time.time() - int(ts) > 900):
        return "error:That sign-in link expired or belongs to another account. Click Connect Google Analytics again."
    cid, secret = gsc.oauth_client()
    r = requests.post(gsc.TOKEN_URL, timeout=20, data={"code": code, "client_id": cid, "client_secret": secret,
                                                       "redirect_uri": gsc.redirect_uri(),
                                                       "grant_type": "authorization_code"})
    if r.status_code != 200:
        log.warning("Google token exchange returned %s: %s", r.status_code, r.text[:500])
        return f"error:Google didn't accept the connection ({r.status_code}). Try Connect again."
    tok = r.json()
    if "refresh_token" not in tok:
        return "error:Google didn't return a long-lived token. Click Connect Google Analytics again."
    if SCOPE not in tok.get("scope", ""):
        return "error:Google Analytics access wasn't allowed. Tick the Google Analytics box on Google's screen."
    accounts.save_setting("GA_REFRESH_TOKEN", tok["refresh_token"])
    accounts.save_setting("GA_ACCOUNT", gsc._decode_jwt_email(tok.get("id_token", "")) or "your Google account")
    _properties.clear()
    return "ok:Google Analytics connected."


def disconnect():
    token = _secret("GA_REFRESH_TOKEN")
    if token:
        try:
            requests.post(gsc.REVOKE_URL, data={"token": token}, timeout=10)
        except Exception:
            pass
    for k in ("GA_REFRESH_TOKEN", "GA_ACCOUNT", "GA_PROPERTY"):
        accounts.save_setting(k, None)
    _properties.clear()


def is_connected() -> bool:
    return bool(_secret("GA_REFRESH_TOKEN"))


def connected_as() -> str:
    return _secret("GA_ACCOUNT") or "your Google account"


def _creds_json() -> str:
    token = _secret("GA_REFRESH_TOKEN")
    if not token:
        raise RuntimeError("Google Analytics isn't connected. Open Settings to connect it.")
    cid, secret = gsc.oauth_client()
    return json.dumps({"refresh_token": token, "client_id": cid, "client_secret": secret})


def _session(creds_json: str):
    from google.auth.transport.requests import AuthorizedSession
    from google.oauth2.credentials import Credentials
    c = json.loads(creds_json)
    return AuthorizedSession(Credentials(None, refresh_token=c["refresh_token"], token_uri=gsc.TOKEN_URL,
                                         client_id=c["client_id"], client_secret=c["client_secret"],
                                         scopes=[SCOPE]))


def _error(r) -> str:
    log.warning("Google Analytics API %s returned %s: %s", r.url, r.status_code, r.text[:500])
    text = r.text.lower()
    if r.status_code == 403 and ("has not been used" in text or "is disabled" in text or "service_disabled" in text):
        api = "Admin" if "analyticsadmin" in str(r.url) else "Data"
        return (f"The Google Analytics {api} API isn't turned on in your Google Cloud project yet. Turn it on in "
                "Google Cloud → APIs & Services → Library, wait a minute, then reload.")
    if r.status_code in (401, 403):
        return ("Google Analytics refused access. Check the connected account can see this property, or connect "
                "again in Settings.")
    if r.status_code == 429:
        return "Google Analytics' limit was reached. Try again in a few minutes."
    return f"Google Analytics returned an error ({r.status_code}). Try again in a minute."


# ---------------------------------------------------------------- properties
@st.cache_data(ttl=600, show_spinner=False)
def _properties(creds_json: str) -> list[dict]:
    s, out, token = _session(creds_json), [], None
    while True:
        r = s.get(f"{ADMIN_API}/accountSummaries", params={"pageSize": 200, **({"pageToken": token} if token else {})},
                  timeout=30)
        if r.status_code != 200:
            raise RuntimeError(_error(r))
        body = r.json()
        for acc in body.get("accountSummaries", []):
            for p in acc.get("propertySummaries", []):
                out.append({"id": p["property"], "name": p.get("displayName", p["property"]),
                            "account": acc.get("displayName", "")})
        token = body.get("nextPageToken")
        if not token:
            return out


def properties() -> list[dict]:
    """GA4 properties the connected account can read: [{"id": "properties/123", "name", "account"}]."""
    return _properties(_creds_json())


def default_property() -> str | None:
    """The selected client's GA4 property, else the default from Settings, else the first one."""
    import clients
    chosen = (clients.active() or {}).get("ga_property") or _secret("GA_PROPERTY")
    try:
        ids = [p["id"] for p in properties()]
    except Exception:
        return chosen or None
    return chosen if chosen in ids else (ids[0] if ids else None)


# ---------------------------------------------------------------- reports
@st.cache_data(ttl=1800, show_spinner=False)
def _report(creds_json: str, prop: str, start: str, end: str, dims: tuple, metrics: tuple, limit: int,
            order_metric: str | None) -> pd.DataFrame:
    body = {"dateRanges": [{"startDate": start, "endDate": end}],
            "dimensions": [{"name": d} for d in dims], "metrics": [{"name": m} for m in metrics],
            "limit": limit, "keepEmptyRows": False}
    if order_metric:
        body["orderBys"] = [{"metric": {"metricName": order_metric}, "desc": True}]
    r = _session(creds_json).post(f"{DATA_API}/{prop}:runReport", json=body, timeout=60)
    if r.status_code != 200:
        raise RuntimeError(_error(r))
    rows = r.json().get("rows", [])
    return pd.DataFrame(
        [{**{d: x["dimensionValues"][i]["value"] for i, d in enumerate(dims)},
          **{m: float(x["metricValues"][i]["value"]) for i, m in enumerate(metrics)}} for x in rows],
        columns=list(dims) + list(metrics))


def report(prop: str, start, end, dims: list[str], metrics: list[str], limit: int = 10000,
           order_metric: str | None = None) -> pd.DataFrame:
    return _report(_creds_json(), prop, str(start), str(end), tuple(dims), tuple(metrics), limit, order_metric)


def live_visitors(prop: str) -> int | None:
    """Visitors active in the last 30 minutes (not cached)."""
    r = _session(_creds_json()).post(f"{DATA_API}/{prop}:runRealtimeReport",
                                     json={"metrics": [{"name": "activeUsers"}]}, timeout=20)
    if r.status_code != 200:
        return None
    rows = r.json().get("rows", [])
    return int(float(rows[0]["metricValues"][0]["value"])) if rows else 0


def period(days: int) -> tuple[date, date, date, date]:
    """The last `days` full days (to yesterday) and the same length before them."""
    end = date.today() - timedelta(days=1)
    start = end - timedelta(days=days - 1)
    return start, end, start - timedelta(days=days), start - timedelta(days=1)


def totals(prop: str, start, end) -> dict:
    df = report(prop, start, end, [], list(TOTAL_METRICS))
    return {m: (float(df[m].iloc[0]) if len(df) else 0.0) for m in TOTAL_METRICS}


def series(prop: str, start, end, grain: str = "Weekly") -> pd.DataFrame:
    """Views and unique visitors per day or per week (Monday start). Weekly visitors are counted per week."""
    metrics = ["screenPageViews", "totalUsers"]
    if grain == "Daily":
        df = report(prop, start, end, ["date"], metrics)
        df["period"] = pd.to_datetime(df["date"], format="%Y%m%d")
    else:
        df = report(prop, start, end, ["isoYearIsoWeek"], metrics)
        df["period"] = df["isoYearIsoWeek"].map(
            lambda v: pd.Timestamp(datetime.fromisocalendar(int(v[:4]), int(v[4:]), 1)))
    return df[["period"] + metrics].sort_values("period").reset_index(drop=True)


def breakdown(prop: str, start, end, kind: str, limit: int = 10) -> pd.DataFrame:
    """Top rows for one breakdown (see BREAKDOWNS) with visitors, share, visits and views.
    Channels also gets an "AI search" row: visits from ChatGPT, Perplexity, Gemini, Copilot, Claude and others."""
    dim, _ = BREAKDOWNS[kind]
    metrics = ["totalUsers", "sessions", "screenPageViews"]
    if kind == "Channels":
        raw = report(prop, start, end, [dim, "sessionSource"], metrics)
        raw.loc[raw["sessionSource"].str.contains(AI_SOURCES, na=False), dim] = "AI search"
        df = raw.groupby(dim, as_index=False)[metrics].sum()
    else:
        df = report(prop, start, end, [dim], metrics, limit=max(limit, 250), order_metric="totalUsers")
    df = df.rename(columns={dim: "name"})
    if kind == "Campaigns":
        df = df[~df["name"].str.startswith("(")]          # (organic), (direct), (referral), (not set)
    elif kind != "Channels":
        df = df[~df["name"].isin(["(not set)", ""])]
    total = df["totalUsers"].sum()
    df["share"] = df["totalUsers"] / total if total else 0.0
    return df.sort_values("totalUsers", ascending=False).head(limit).reset_index(drop=True)
