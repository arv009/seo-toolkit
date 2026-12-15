"""Google Search Console connection shared by every page.

Each user connects their own Search Console, one of two ways:
  1. "Connect Search Console" (Google OAuth): the user picks their Google account and clicks Allow.
     The app keeps the refresh token (encrypted, per user). Uses the same Google OAuth client as sign-in.
  2. A service-account JSON key (advanced, or local single-user use).
"""
import logging
import base64
import json
import time
from datetime import date, timedelta
from urllib.parse import quote, urlencode

import pandas as pd
import requests
import streamlit as st

import accounts
from seo_utils import _secret

API = "https://searchconsole.googleapis.com/webmasters/v3"
SCOPES = ["https://www.googleapis.com/auth/webmasters.readonly"]
AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
REVOKE_URL = "https://oauth2.googleapis.com/revoke"
LAG_DAYS = 3  # GSC data is 2-3 days behind


# ---------------------------------------------------------------- Connect with Google (OAuth)
log = logging.getLogger(__name__)


def _google_error(r) -> str:
    """A plain message for a failed Google API call; the full response goes to the server log."""
    log.warning("Google API %s returned %s: %s", r.url, r.status_code, r.text[:500])
    if r.status_code in (401, 403):
        return ("Google refused access (%s). Check that the connected account can see this property in Search "
                "Console, or connect again in Settings." % r.status_code)
    if r.status_code == 429:
        return "Google's Search Console limit was reached. Try again in a few minutes."
    return f"Search Console returned an error ({r.status_code}). Try again in a minute."

def oauth_client() -> tuple[str, str]:
    c = accounts.auth_config()
    return (_secret("GOOGLE_CLIENT_ID") or c.get("client_id", ""),
            _secret("GOOGLE_CLIENT_SECRET") or c.get("client_secret", ""))


def oauth_available() -> bool:
    return accounts.auth_configured() and all(oauth_client())


def redirect_uri() -> str:
    """Google sends people back here after Allow. Must be listed in the OAuth client's redirect URIs."""
    base = accounts.auth_config().get("redirect_uri", "").rstrip("/")
    if base.endswith("/oauth2callback"):
        base = base[: -len("/oauth2callback")]
    return _secret("GSC_REDIRECT_URI") or f"{base}/settings"


def connect_url() -> str:
    email = accounts.current_email()
    payload = f"{email}|{int(time.time())}"
    state = base64.urlsafe_b64encode(f"{payload}|{accounts.sign(payload)}".encode()).decode()
    params = {"client_id": oauth_client()[0], "redirect_uri": redirect_uri(), "response_type": "code",
              "scope": " ".join(SCOPES + ["openid", "email"]), "access_type": "offline", "prompt": "consent",
              "include_granted_scopes": "true", "state": state, "login_hint": email}
    return f"{AUTH_URL}?{urlencode(params)}"


def _decode_jwt_email(id_token: str) -> str:
    try:
        part = id_token.split(".")[1]
        return json.loads(base64.urlsafe_b64decode(part + "=" * (-len(part) % 4))).get("email", "")
    except Exception:
        return ""


def handle_callback() -> str | None:
    """If Google just sent the user back with a code, finish connecting. Returns a message or None."""
    qp = st.query_params
    if str(qp.get("state", "")).startswith("ga."):  # a Google Analytics connection (analytics.py)
        import analytics
        if "error" in qp:
            st.query_params.clear()
            return "error:Google didn't connect Google Analytics (" + qp.get("error", "") + ")."
        if "code" not in qp:
            return None
        code, state = qp["code"], qp["state"]
        st.query_params.clear()
        return analytics.handle_callback(code, state)
    if "error" in qp and "state" in qp:
        st.query_params.clear()
        return "error:Google didn't connect Search Console (" + qp.get("error", "") + ")."
    if "code" not in qp or "state" not in qp:
        return None
    code, state = qp["code"], qp["state"]
    st.query_params.clear()
    try:
        email, ts, sig = base64.urlsafe_b64decode(state.encode()).decode().rsplit("|", 2)
    except Exception:
        return "error:That sign-in link was invalid. Click Connect Search Console again."
    if (email != accounts.current_email() or accounts.sign(f"{email}|{ts}") != sig
            or time.time() - int(ts) > 900):
        return "error:That sign-in link expired or belongs to another account. Click Connect Search Console again."
    cid, secret = oauth_client()
    r = requests.post(TOKEN_URL, timeout=20, data={"code": code, "client_id": cid, "client_secret": secret,
                                                   "redirect_uri": redirect_uri(), "grant_type": "authorization_code"})
    if r.status_code != 200:
        log.warning("Google token exchange returned %s: %s", r.status_code, r.text[:500])
        return f"error:Google didn't accept the connection ({r.status_code}). Try Connect again."
    tok = r.json()
    if "refresh_token" not in tok:
        return "error:Google didn't return a long-lived token. Click Connect Search Console again."
    if SCOPES[0] not in tok.get("scope", ""):
        return "error:Search Console access wasn't allowed. Tick the Search Console box on Google's screen."
    accounts.save_setting("GSC_REFRESH_TOKEN", tok["refresh_token"])
    accounts.save_setting("GSC_ACCOUNT", _decode_jwt_email(tok.get("id_token", "")) or "your Google account")
    _sites.clear()
    return "ok:Search Console connected."


def disconnect():
    token = _secret("GSC_REFRESH_TOKEN")
    if token:
        try:
            requests.post(REVOKE_URL, data={"token": token}, timeout=10)
        except Exception:
            pass
    for k in ("GSC_REFRESH_TOKEN", "GSC_ACCOUNT", "GSC_SERVICE_ACCOUNT", "GSC_DEFAULT_SITE"):
        accounts.save_setting(k, None)
    _sites.clear()


# ---------------------------------------------------------------- service-account key (advanced)
def key_info() -> dict | None:
    """The user's service-account key, or None."""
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
    accounts.save_setting("GSC_SERVICE_ACCOUNT", json.dumps(info))
    _sites.clear()


# ---------------------------------------------------------------- shared
def is_connected() -> bool:
    return bool(_secret("GSC_REFRESH_TOKEN")) or key_info() is not None


def connected_as() -> str:
    if _secret("GSC_REFRESH_TOKEN"):
        return _secret("GSC_ACCOUNT") or "your Google account"
    info = key_info()
    return info.get("client_email", "") if info else ""


def _creds_json() -> str:
    """The current user's credentials, serialized. Also the cache key, so users never share results."""
    token = _secret("GSC_REFRESH_TOKEN")
    if token:
        cid, secret = oauth_client()
        return json.dumps({"kind": "oauth", "refresh_token": token, "client_id": cid, "client_secret": secret})
    info = key_info()
    if not info:
        raise RuntimeError("Search Console isn't connected. Open Settings to connect it.")
    return json.dumps({"kind": "service_account", "info": info}, sort_keys=True)


def _session(creds_json: str):
    from google.auth.transport.requests import AuthorizedSession
    c = json.loads(creds_json)
    if c["kind"] == "oauth":
        from google.oauth2.credentials import Credentials
        creds = Credentials(None, refresh_token=c["refresh_token"], token_uri=TOKEN_URL, client_id=c["client_id"],
                            client_secret=c["client_secret"], scopes=SCOPES)
    else:
        from google.oauth2 import service_account
        creds = service_account.Credentials.from_service_account_info(c["info"], scopes=SCOPES)
    return AuthorizedSession(creds)


@st.cache_data(ttl=600, show_spinner=False)
def _sites(creds_json: str) -> list[str]:
    r = _session(creds_json).get(f"{API}/sites", timeout=30)
    if r.status_code != 200:
        raise RuntimeError(_google_error(r))
    return sorted(s["siteUrl"] for s in r.json().get("siteEntry", []))


def sites() -> list[str]:
    """Properties the connected account can read."""
    return _sites(_creds_json())


def default_site() -> str | None:
    """The selected client's property, else the default from Settings, else the first one available."""
    import clients  # imported here: clients imports accounts, which this module also uses
    client = clients.active()
    chosen = (client or {}).get("gsc_property") or _secret("GSC_DEFAULT_SITE")
    try:
        available = sites()
    except Exception:
        return chosen or None
    if chosen in available:
        return chosen
    return available[0] if available else None


@st.cache_data(ttl=3600, show_spinner=False)
def _query(creds_json: str, site: str, start: str, end: str, dims: tuple, filters: tuple, limit: int) -> pd.DataFrame:
    session = _session(creds_json)
    rows, start_row = [], 0
    body = {"startDate": start, "endDate": end, "dimensions": list(dims)}
    if filters:
        body["dimensionFilterGroups"] = [{"filters": [
            {"dimension": d, "operator": op, "expression": expr} for d, op, expr in filters]}]
    while True:
        body.update(rowLimit=min(limit - start_row, 25000), startRow=start_row)
        r = session.post(f"{API}/sites/{quote(site, safe='')}/searchAnalytics/query", json=body, timeout=90)
        if r.status_code != 200:
            raise RuntimeError(_google_error(r))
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
    return _query(_creds_json(), site, str(start), str(end), tuple(dims), tuple(filters or ()), limit)


def last_days(days: int) -> tuple[date, date]:
    end = date.today() - timedelta(days=LAG_DAYS)
    return end - timedelta(days=days - 1), end


def weekly(site: str, weeks: int = 16) -> pd.DataFrame:
    """Clicks, impressions, CTR and position per full week (Monday to Sunday), oldest first.

    Only complete weeks are included, so the latest bar isn't misleadingly low while Search Console catches up."""
    _, last = last_days(1)
    end = last - timedelta(days=(last.weekday() + 1) % 7)  # the most recent Sunday with data
    start = end - timedelta(days=weeks * 7 - 1)            # a Monday
    df = query(site, start, end, ["date"])
    cols = ["week", "clicks", "impressions", "ctr", "position"]
    if df.empty:
        return pd.DataFrame(columns=cols)
    df["week"] = pd.to_datetime(df["key"]).dt.to_period("W-SUN").dt.start_time
    df["pos_x_imp"] = df["position"] * df["impressions"]
    w = df.groupby("week", as_index=False)[["clicks", "impressions", "pos_x_imp"]].sum()
    w["ctr"] = (w["clicks"] / w["impressions"]).where(w["impressions"] > 0, 0.0)
    w["position"] = (w["pos_x_imp"] / w["impressions"]).where(w["impressions"] > 0)
    return w[cols]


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
