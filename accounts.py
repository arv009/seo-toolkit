"""Sign-in, the approved-users list, and each user's own (encrypted) API keys.

Multi-user mode switches on when the [auth] section (Google sign-in) is in the Streamlit secrets:
  - people sign in with Google (st.login); only approved emails get in
  - ADMIN_EMAILS (secret, comma-separated) are always approved and can approve others
  - each user's keys live in Supabase table user_settings, encrypted with ENCRYPTION_KEY
Without [auth], the app runs in single-user local mode: no sign-in, keys from the Settings page
(this session) or from secrets.toml / environment variables.
"""
import logging
import base64
import hashlib
import hmac
import html
import json
import time
from datetime import datetime, timezone
from pathlib import Path

import requests
import streamlit as st

from seo_utils import LOCAL_PERSISTED, _secret, on_streamlit_cloud

HERE = Path(__file__).resolve().parent
LOCAL_EMAIL = "local"
SETTINGS_TTL = 60  # seconds before re-reading a user's settings (another tab may have changed them)


# ---------------------------------------------------------------- configuration
log = logging.getLogger(__name__)
LOCAL_FILE = HERE / "data" / "local_settings.json"
ACCESS_TTL = 60  # seconds before a user's approval is checked again (so blocks apply within a minute)

def auth_config() -> dict:
    try:
        return dict(st.secrets.get("auth", {}))
    except Exception:
        return {}


def auth_configured() -> bool:
    c = auth_config()
    return bool(c.get("client_id") and c.get("client_secret") and c.get("redirect_uri") and c.get("cookie_secret"))


def multi_user() -> bool:
    return st.session_state.get("multi_user", False)


def current_email() -> str:
    return st.session_state.get("user_email", LOCAL_EMAIL)


def is_admin() -> bool:
    return st.session_state.get("is_admin", False)


def admin_emails() -> set[str]:
    raw = _secret("ADMIN_EMAILS") or ""
    if isinstance(raw, (list, tuple)):
        raw = ",".join(raw)
    return {e.strip().lower() for e in str(raw).split(",") if e.strip()}


# ---------------------------------------------------------------- Supabase
def _db(table: str, method: str = "GET", params: dict | None = None, body=None, prefer: str = ""):
    url, key = (_secret("SUPABASE_URL") or "").rstrip("/"), _secret("SUPABASE_KEY")
    if not (url and key):
        raise RuntimeError("Supabase isn't configured (SUPABASE_URL and SUPABASE_KEY in the app secrets).")
    headers = {"apikey": key, "Content-Type": "application/json"}
    if key.startswith("eyJ"):
        headers["Authorization"] = f"Bearer {key}"
    if prefer:
        headers["Prefer"] = prefer
    r = requests.request(method, f"{url}/rest/v1/{table}", headers=headers, params=params, json=body, timeout=20)
    if r.status_code >= 300:
        log.warning("Supabase %s %s returned %s: %s", method, table, r.status_code, r.text[:500])
        raise RuntimeError(f"The account database returned an error ({r.status_code}). Try again in a minute.")
    return r.json() if r.text else None


def get_user(email: str) -> dict | None:
    rows = _db("app_users", params={"email": f"eq.{email}", "select": "*"})
    return rows[0] if rows else None


def list_users() -> list[dict]:
    return _db("app_users", params={"select": "*", "order": "requested_at.desc"})


def upsert_user(email: str, **fields):
    _db("app_users", "POST", params={"on_conflict": "email"}, body=[{"email": email.lower(), **fields}],
        prefer="resolution=merge-duplicates,return=minimal")


def set_status(email: str, status: str):
    fields = {"status": status}
    if status == "approved":
        fields["approved_at"] = datetime.now(timezone.utc).isoformat()
    _db("app_users", "PATCH", params={"email": f"eq.{email}"}, body=fields, prefer="return=minimal")


def delete_user(email: str):
    _db("app_users", "DELETE", params={"email": f"eq.{email}"}, prefer="return=minimal")


# ---------------------------------------------------------------- encryption
def _fernet():
    from cryptography.fernet import Fernet
    secret = _secret("ENCRYPTION_KEY") or auth_config().get("cookie_secret", "")
    if not secret:
        raise RuntimeError("Set ENCRYPTION_KEY in the app secrets.")
    return Fernet(base64.urlsafe_b64encode(hashlib.sha256(str(secret).encode()).digest()))


def sign(text: str) -> str:
    key = str(_secret("ENCRYPTION_KEY") or auth_config().get("cookie_secret", "")).encode()
    return hmac.new(key, text.encode(), hashlib.sha256).hexdigest()[:32]


# ---------------------------------------------------------------- per-user settings
def _load_settings(email: str) -> dict:
    if not multi_user():
        saved = {}
        if LOCAL_FILE.exists():
            try:
                saved = json.loads(LOCAL_FILE.read_text())
            except ValueError:
                saved = {}
        return {**saved, **st.session_state.get("user_settings", {})}
    rows = _db("user_settings", params={"email": f"eq.{email}", "select": "data"})
    if not rows:
        return {}
    f = _fernet()
    out = {}
    for k, v in (rows[0]["data"] or {}).items():
        try:
            out[k] = f.decrypt(v.encode()).decode()
        except Exception:
            pass  # encrypted with an old key: ignore
    return out


def refresh_settings(force: bool = False):
    """Make sure st.session_state["user_settings"] holds the signed-in user's keys."""
    email = current_email()
    loaded = st.session_state.get("_settings_loaded")
    if not force and loaded and loaded[0] == email and time.time() - loaded[1] < SETTINGS_TTL:
        return
    st.session_state["user_settings"] = _load_settings(email)
    st.session_state["_settings_loaded"] = (email, time.time())


def save_setting(name: str, value: str | None):
    """Save (or with value=None, delete) one of the current user's settings."""
    settings = dict(st.session_state.get("user_settings", {}))
    if value:
        settings[name] = value
    else:
        settings.pop(name, None)
    st.session_state["user_settings"] = settings
    if not multi_user():
        keep = {k: v for k, v in settings.items() if k in LOCAL_PERSISTED}
        LOCAL_FILE.parent.mkdir(parents=True, exist_ok=True)
        LOCAL_FILE.write_text(json.dumps(keep))
    if multi_user():
        f = _fernet()
        data = {k: f.encrypt(v.encode()).decode() for k, v in settings.items()}
        _db("user_settings", "POST", params={"on_conflict": "email"},
            body=[{"email": current_email(), "data": data, "updated_at": datetime.now(timezone.utc).isoformat()}],
            prefer="resolution=merge-duplicates,return=minimal")
        st.session_state["_settings_loaded"] = (current_email(), time.time())


# ---------------------------------------------------------------- the gate shown before any page
def _blank():
    pass


def _stop():
    """Stop with no tool pages registered, so nothing else is reachable before sign-in."""
    st.navigation([st.Page(_blank, title="Sign in", url_path="signin")], position="hidden")
    st.stop()


FEATURES = [
    ("Site Audit", "A prioritised fix list for any site"),
    ("Search Console insights", "Quick wins from your own data"),
    ("Keyword Ideas", "Questions and long-tail searches"),
    ("AI SEO Writer", "Optimized articles in minutes"),
    ("AI Visibility", "Your brand in AI answers"),
]


def _screen(title: str, text: str):
    """Centred card: message on the left, what the app does on the right (hidden on phones).
    Desktop/tablet: 50% wide, 60% tall. Phones: 80% wide (10% each side), 70% tall."""
    st.html("""<style>
    .st-key-signin { position: fixed; top: 50%; left: 50%; transform: translate(-50%, -50%);
                     width: 50vw; min-height: 60vh; max-height: 94vh; overflow-y: auto; z-index: 100; padding: 22px !important;
                     display: flex; flex-direction: column; justify-content: center; }
    .st-key-signin [data-testid="stHorizontalBlock"] { align-items: stretch; flex: 1; }
    .st-key-signin-main { justify-content: center; height: 100%; padding: 10px 8px 10px 18px; }
    .st-key-signin-side { height: 100%; justify-content: center; border-radius: 12px; padding: 20px 22px;
                          background: linear-gradient(160deg, #FFF1E8 0%, #FFE3D1 100%); }
    .st-key-signin h1 { font-size: clamp(1.6rem, 2.2vw, 2.3rem) !important; line-height: 1.15; margin-bottom: 8px; }
    .tk-feat { display: flex; gap: 12px; align-items: center; padding: 7px 0; }
    .tk-feat-dot { flex: none; width: 26px; height: 26px; border-radius: 8px; background: #F26B1D; color: #fff;
                   font-weight: 800; font-size: .8rem; display: flex; align-items: center; justify-content: center; }
    .tk-feat b { display: block; color: #1E2432; font-size: .92rem; }
    .tk-feat span { color: #6B7280; font-size: .8rem; line-height: 1.3; }
    @media (max-height: 700px) { .tk-feat span { display: none; } .tk-feat { padding: 5px 0; } }
    @media (max-width: 1024px) {   /* tablet: stack, feature list below in two columns */
      .st-key-signin [data-testid="stHorizontalBlock"] { flex-direction: column; }
      .st-key-signin [data-testid="stColumn"] { width: 100% !important; flex: 1 1 auto !important; min-width: 100%; }
      .st-key-signin-main { padding: 8px 8px 0; }
      .tk-feats { display: grid; grid-template-columns: 1fr 1fr; column-gap: 14px; }
      .tk-feat span { display: none; } .tk-feat { padding: 5px 0; }
    }
    @media (max-width: 640px) {
      .st-key-signin { width: 80vw; min-height: 70vh; padding: 14px !important; }
      .st-key-signin-side { display: none; }
      .st-key-signin-main { padding: 8px; }
    }
    </style>""")
    features = "".join(f'<div class="tk-feat"><div class="tk-feat-dot">{i}</div><div><b>{html.escape(t)}</b>'
                       f'<span>{html.escape(d)}</span></div></div>' for i, (t, d) in enumerate(FEATURES, 1))
    with st.container(key="signin"):
        main, side = st.columns([1, 1], gap="medium")
        with side, st.container(key="signin-side"):
            st.html('<div class="tk-eyebrow" style="margin-bottom:6px">What you get</div>'
                    f'<div class="tk-feats">{features}</div>')
        with main, st.container(key="signin-main"):
            st.image(str(HERE / "assets" / "logo.svg"), width=170)
            st.html(f"<h1>{title}</h1><p class='tk-hero-sub'>{text}</p>")
            return st.container()


def gate():
    """Show the sign-in / access screens and stop, or set up the signed-in user and return."""
    if not auth_configured():
        if on_streamlit_cloud():
            _screen("Sign-in isn't set up yet", "Add the [auth] section for Google sign-in to the app secrets. "
                    "See the README, section 'Accounts and sign-in'.")
            _stop()
        st.session_state.update(multi_user=False, user_email=LOCAL_EMAIL, is_admin=True)
        refresh_settings()
        return

    if not st.user.is_logged_in:
        box = _screen("Sign in to SEO Toolkit", "Site audits, Search Console insights, keyword research and an "
                      "AI writer for your SEO work. Sign in with your Google account to continue.")
        box.button("Sign in with Google", type="primary", icon=":material/login:", on_click=st.login,
                   width="stretch")
        _stop()

    email = (st.user.get("email") or "").lower()
    name = st.user.get("name") or ""
    st.session_state["multi_user"] = True
    cached = st.session_state.get("_access")
    if not (cached and cached[0] == email and time.time() - cached[2] < ACCESS_TTL):
        try:
            if email in admin_emails():
                upsert_user(email, status="approved", is_admin=True, name=name)
                user = {"status": "approved", "is_admin": True}
            else:
                user = get_user(email)
        except Exception as e:
            log.warning("Access check failed for %s: %s", email, e)
            _screen("Can't check your access", "The account database isn't reachable right now. Refresh in a "
                    "minute; if it keeps happening, tell the admin.")
            _stop()
        st.session_state["_access"] = (email, user, time.time())
    user = st.session_state["_access"][1]

    if not user or user["status"] != "approved":
        if user is None:
            box = _screen("Request access", f"You're signed in as <b>{html.escape(email)}</b>, but this account isn't on the "
                          "approved list yet. Ask for access and the admin will approve you.")
            if box.button("Request access", type="primary", width="stretch"):
                upsert_user(email, status="pending", name=name)
                st.session_state.pop("_access", None)
                st.rerun()
        elif user["status"] == "pending":
            box = _screen("Waiting for approval", f"Your access request for <b>{html.escape(email)}</b> has been sent. "
                          "You can use the app as soon as the admin approves it. Refresh this page to check.")
        else:
            box = _screen("No access", f"<b>{html.escape(email)}</b> doesn't have access to this app.")
        box.button("Sign out", on_click=st.logout, width="stretch")
        _stop()

    st.session_state.update(user_email=email, is_admin=bool(user.get("is_admin")), user_name=name)
    refresh_settings()
