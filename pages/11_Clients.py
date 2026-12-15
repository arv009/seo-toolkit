import json

import streamlit as st

import accounts
import analytics
import audits
import clients
import gsc
import ui
from seo_utils import _supabase

ui.header("Clients", "Keep each client's website, Search Console property and brand together. Pick a client in the "
          "sidebar and every tool fills in their details, and saved audits and reports are filed under them.",
          eyebrow="Clients & reports")

items = clients.all_clients()
current = clients.active_id()
schedules = audits.my_schedules()
props = None
if gsc.is_connected():
    try:
        props = gsc.sites()
    except Exception:
        props = None
ga_props = None
if analytics.is_connected():
    try:
        ga_props = analytics.properties()
    except Exception:
        ga_props = None


def client_form(c: dict | None, key: str):
    c = c or {}
    with st.form(f"client_{key}", border=False):
        a, b = st.columns(2)
        name = a.text_input("Client name", value=c.get("name", ""), placeholder="e.g. Bright Dental Clinic")
        site = b.text_input("Website", value=c.get("site", ""), placeholder="brightdental.com")
        a, b = st.columns(2)
        if props:
            opts = [""] + props
            prop = a.selectbox("Search Console property", opts,
                               index=opts.index(c.get("gsc_property")) if c.get("gsc_property") in opts else 0,
                               format_func=lambda p: p or "Pick a property (optional)")
        else:
            prop = a.text_input("Search Console property (optional)", value=c.get("gsc_property", ""),
                                placeholder="sc-domain:brightdental.com",
                                help="Connect Search Console in Settings to pick from a list.")
        if ga_props:
            ga_ids = [""] + [p["id"] for p in ga_props]
            ga_names = {p["id"]: f'{p["name"]} ({p["account"]})' for p in ga_props}
            ga_prop = b.selectbox("Google Analytics property", ga_ids,
                                  index=ga_ids.index(c.get("ga_property")) if c.get("ga_property") in ga_ids else 0,
                                  format_func=lambda i: ga_names.get(i, "Pick a property (optional)"))
        else:
            ga_prop = c.get("ga_property", "")
        contact = st.text_input("Contact name (optional)", value=c.get("contact", ""),
                                help="Shown on the client report cover.")
        notes = st.text_area("Notes (optional)", value=c.get("notes", ""), height=70,
                             placeholder="Goals, target keywords, what's agreed this month...")
        brand_note = ("This client has a saved brand profile." if c.get("brand") else
                      "Their brand profile is set in the Page Copywriter while this client is selected.")
        st.caption(brand_note)
        saved = st.form_submit_button("Save client", type="primary", icon=":material/save:")
    if saved:
        if not name.strip() or not site.strip():
            st.warning("Enter the client's name and website.")
            return
        cid = clients.upsert({**c, "name": name.strip(), "site": site.strip(), "gsc_property": prop or "",
                              "ga_property": ga_prop or "",
                              "contact": contact.strip(), "notes": notes.strip()})
        if not c:
            clients.set_active(cid)
        st.rerun()


ui.section("Your clients", f"{len(items)} client{'s' if len(items) != 1 else ''}"
           + (f" · working on {clients.name_of(current)}" if current else ""))
if not items:
    st.info("No clients yet. Add your first client below.")

for c in items:
    dom = clients.domain(c.get("site", ""))
    saved = audits.load_audits(c.get("site"))
    last = saved.iloc[-1] if not saved.empty else None
    with ui.card():
        a, b, d = st.columns([3.2, 1.3, 1.3], vertical_alignment="center")
        tag = ui.badge("Selected", "accent") if c["id"] == current else ""
        weekly = ui.badge("Weekly audit", "info") if dom in schedules else ""
        status = (f"Last audit {last.audit_date:%b %d}: health {int(last.health)}" if last is not None
                  else "No saved audits yet")
        a.html(f'<div class="tk-row-title">{ui.esc(c["name"])} {tag} {weekly}</div>'
               f'<div class="tk-row-detail">{ui.esc(dom)}'
               + (f' &middot; {ui.esc(c["gsc_property"])}' if c.get("gsc_property") else "")
               + f' &middot; {ui.esc(status)}</div>')
        if c["id"] != current and b.button("Work on this client", key=f"use_{c['id']}", width="stretch",
                                           type="primary"):
            clients.set_active(c["id"])
            st.rerun()
        if c["id"] == current and b.button("Stop using", key=f"unuse_{c['id']}", width="stretch"):
            clients.set_active(None)
            st.rerun()
        with d.popover("Edit", width="stretch", icon=":material/edit:"):
            client_form(c, c["id"])
            st.divider()
            if st.button("Delete client", key=f"del_{c['id']}", icon=":material/delete:",
                         help="Removes the client from this list. Saved audits stay in your history."):
                if dom in schedules and _supabase():
                    audits.set_schedule(c["site"], False, client=c["id"])
                clients.delete(c["id"])
                st.rerun()

ui.section("Add a client")
with ui.card():
    client_form(None, "new")

if items:
    with st.expander("Export clients (JSON)"):
        st.download_button("Download", json.dumps(items, indent=2), "clients.json", mime="application/json")
        st.caption("Includes each client's brand profile. API keys are never included.")

if not accounts.multi_user():
    st.caption("Clients are saved in data/local_settings.json while the app runs locally without sign-in.")

