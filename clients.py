"""Client workspaces: each user's clients, each with a website, a Search Console property and a brand profile.

Stored as one JSON list in the user's encrypted settings (CLIENTS). The client picked in the sidebar
(ACTIVE_CLIENT) fills in the site on the audit tools, the Search Console property, the Page Copywriter's brand,
and tags saved audits, so history and reports can be filtered per client.
"""
import json
import uuid
from urllib.parse import urlparse

import streamlit as st

import accounts
from seo_utils import _secret, normalize_url

NONE_LABEL = "All work (no client)"


def domain(url: str) -> str:
    """example.com from any URL or bare domain (lowercase, no www.)."""
    url = normalize_url(url or "")
    return urlparse(url).netloc.lower().removeprefix("www.") if url else ""


def all_clients() -> list[dict]:
    try:
        items = json.loads(_secret("CLIENTS") or "[]")
    except ValueError:
        items = []
    return sorted([c for c in items if isinstance(c, dict) and c.get("id")], key=lambda c: c.get("name", "").lower())


def _save(items: list[dict]):
    accounts.save_setting("CLIENTS", json.dumps(items) if items else None)


def get(cid: str | None) -> dict | None:
    return next((c for c in all_clients() if c["id"] == cid), None) if cid else None


def upsert(client: dict) -> str:
    """Add or update a client; returns its id."""
    items = all_clients()
    client = {**client, "id": client.get("id") or uuid.uuid4().hex[:10]}
    client["site"] = normalize_url(client.get("site", ""))
    items = [c for c in items if c["id"] != client["id"]] + [client]
    _save(items)
    return client["id"]


def delete(cid: str):
    _save([c for c in all_clients() if c["id"] != cid])
    if active_id() == cid:
        set_active(None)


def active_id() -> str | None:
    if "client_id" not in st.session_state:
        st.session_state["client_id"] = _secret("ACTIVE_CLIENT") or None
    cid = st.session_state["client_id"]
    return cid if get(cid) else None


def active() -> dict | None:
    return get(active_id())


def set_active(cid: str | None):
    st.session_state["client_id"] = cid
    st.session_state.pop("brand", None)  # the Page Copywriter reloads the brand for the new client
    for k in [k for k in st.session_state if str(k).startswith("b_")]:
        st.session_state.pop(k)  # its brand fields too
    if (_secret("ACTIVE_CLIENT") or None) != cid:
        accounts.save_setting("ACTIVE_CLIENT", cid)


def active_site() -> str:
    c = active()
    return c.get("site", "") if c else ""


def name_of(cid: str | None) -> str:
    c = get(cid)
    return c["name"] if c else ""


def sidebar():
    """Client picker at the top of the sidebar."""
    items = all_clients()
    if not items:
        return
    ids = [None] + [c["id"] for c in items]
    names = {c["id"]: c["name"] for c in items}
    current = active_id()
    with st.sidebar:
        pick = st.selectbox("Client", ids, index=ids.index(current) if current in ids else 0,
                            format_func=lambda i: names.get(i, NONE_LABEL),
                            help="Fills in the client's website, Search Console property and brand on every tool, "
                                 "and files saved audits under this client.")
    if pick != current:
        set_active(pick)
        st.rerun()
