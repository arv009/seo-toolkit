import streamlit as st

import audits
import clients
import gsc
import ui
from seo_utils import normalize_url

with st.container(key="hero"):
    st.html('<div class="tk-eyebrow">SEO Toolkit</div>'
            "<h1>What would you like to analyze today?</h1>"
            '<p class="tk-hero-sub">Enter a website to audit, a page URL to check, or a keyword to find '
            "content ideas.</p>")
    with st.form("hero_form", border=False):
        c1, c2, c3, c4 = st.columns([4, 1.5, 1.5, 1.6], vertical_alignment="bottom")
        text = c1.text_input("Website, page URL or keyword", placeholder="example.com  or  seo audit checklist",
                             label_visibility="collapsed")
        audit = c2.form_submit_button("Audit site", type="primary", width="stretch")
        page = c3.form_submit_button("Check page", width="stretch")
        ideas = c4.form_submit_button("Find keywords", width="stretch")

if audit or page or ideas:
    value = text.strip()
    if not value:
        st.warning("Enter a URL or keyword first.")
    elif ideas:
        st.session_state["autorun_keyword"] = value
        st.switch_page("pages/3_Keyword_Ideas.py")
    else:
        # The tool page picks this up, fills in the URL and starts straight away.
        st.session_state["autorun_url"] = normalize_url(value)
        st.switch_page("pages/2_Site_Audit.py" if audit else "pages/1_On-Page_Checker.py")

# ---------------------------------------------------------------- Search Console snapshot
site = None
if gsc.is_connected():
    try:
        site = gsc.default_site()
    except Exception:
        site = None

if site:
    try:
        with st.spinner("Loading Search Console..."):
            t = gsc.totals(site, 28)
    except Exception as e:
        t = None
        ui.section("Search Console")
        st.warning(f"Couldn't load Search Console data: {e}")
    if t:
        cur, prev = t["cur"], t["prev"]
        start, end = t["range"]
        ui.section("Search Console", f"{site} · last 28 days ({start:%b %d} to {end:%b %d}) vs the 28 days before")

        def change(key, pct=True, lower_better=False):
            a, b = cur[key], prev[key]
            if not b:
                return "", "neutral"
            diff = (a - b) / b * 100 if pct else a - b
            better = diff < 0 if lower_better else diff > 0
            tone = "good" if better else "bad" if diff else "neutral"
            return (f"{diff:+.1f}%" if pct else f"{diff:+.1f}") + " vs previous", tone

        n1, t1 = change("clicks")
        n2, t2 = change("impressions")
        n3, t3 = change("ctr")
        n4, t4 = change("position", pct=False, lower_better=True)
        ui.kpi_row([{"label": "Clicks", "value": f"{cur['clicks']:,.0f}", "note": n1, "tone": t1},
                    {"label": "Impressions", "value": f"{cur['impressions']:,.0f}", "note": n2, "tone": t2},
                    {"label": "Average CTR", "value": f"{cur['ctr']:.2%}", "note": n3, "tone": t3},
                    {"label": "Average position", "value": f"{cur['position']:.1f}", "note": n4, "tone": t4}])
        try:
            weeks = gsc.weekly(site, 16)
        except Exception:
            weeks = None
        if weeks is not None and not weeks.empty:
            with ui.card():
                a, b = st.columns([3, 1], vertical_alignment="center")
                a.html('<div class="tk-kpi-label">Weekly search performance &middot; last 16 full weeks</div>')
                metric = b.selectbox("Show", ["Clicks", "Impressions"], label_visibility="collapsed",
                                     key="dash_week_metric")
                col = metric.lower()
                if weeks[col].sum() == 0:
                    st.caption(f"No {col} in the last 16 weeks yet.")
                else:
                    import altair as alt
                    chart = alt.Chart(weeks).mark_bar(color=ui.ORANGE, cornerRadiusTopLeft=3,
                                                      cornerRadiusTopRight=3).encode(
                        x=alt.X("week:T", title=None, timeUnit="yearmonthdate",
                                axis=alt.Axis(format="%b %d", labelAngle=0, tickCount=8)),
                        y=alt.Y(f"{col}:Q", title=None, axis=alt.Axis(format="~s", tickMinStep=1)),
                        tooltip=[alt.Tooltip("week:T", title="Week of", format="%b %d, %Y"),
                                 alt.Tooltip("clicks:Q", format=","), alt.Tooltip("impressions:Q", format=","),
                                 alt.Tooltip("ctr:Q", title="CTR", format=".2%"),
                                 alt.Tooltip("position:Q", format=".1f")])
                    st.altair_chart(chart.properties(height=230), width="stretch")
        st.page_link("pages/4_Search_Console.py", label="Open Search Console for quick wins",
                     icon=":material/arrow_forward:")
else:
    ui.section("Search Console")
    with ui.card():
        a, b = st.columns([3, 1], vertical_alignment="center")
        a.html('<div class="tk-row-title">Connect Google Search Console</div>'
               '<div class="tk-row-detail">See clicks, impressions and positions here, and use your real search '
               "data in Keyword Ideas and the AI SEO Writer.</div>")
        b.page_link("pages/9_Settings.py", label="Connect", icon=":material/link:")

# ---------------------------------------------------------------- your sites (saved audits)
saved = audits.load_audits(client=clients.active_id())
if not saved.empty:
    weekly = audits.my_schedules()
    ui.section("Your sites", "Latest saved audit for each site"
               + (f" of {clients.name_of(clients.active_id())}" if clients.active_id() else "")
               + ". Weekly audits flag new problems here.")
    latest = saved.groupby("domain").tail(1).sort_values("audit_date", ascending=False).head(9)
    cols = st.columns(3)
    for i, r in enumerate(latest.itertuples()):
        prev = saved[(saved["domain"] == r.domain) & (saved["audit_date"] < r.audit_date)]
        delta = int(r.health) - int(prev.iloc[-1].health) if not prev.empty else None
        new_urls = getattr(r, "new_urls", None)
        new_urls = int(new_urls) if new_urls is not None and new_urls == new_urls else None
        flag = (ui.badge(f"{new_urls} new problems", "bad") if new_urls else
                ui.badge("No new problems", "good") if new_urls == 0 else "")
        with cols[i % 3], ui.card():
            st.html(f'<div class="tk-row-title">{ui.esc(r.domain)} '
                    + (ui.badge("Weekly", "info") if r.domain in weekly else "") + "</div>"
                    f'<div class="tk-row-detail">{r.audit_date:%b %d, %Y}'
                    + (" &middot; weekly audit" if r.source == "scheduled" else "") + "</div>"
                    f'<div style="display:flex;align-items:baseline;gap:8px;margin:8px 0">'
                    f'<b style="font-size:1.6rem">{int(r.health)}</b><span class="tk-row-detail">health'
                    + (f" ({delta:+d})" if delta is not None else "") + f"</span></div>{flag}")
            if st.button("Open audit history", key=f"hist_{r.domain}", icon=":material/history:", type="tertiary"):
                st.session_state["history_site"] = r.site
                st.switch_page("pages/2_Site_Audit.py")

# ---------------------------------------------------------------- download
ui.section("Download this dashboard", "A PDF snapshot to send, or an Excel file with all the data behind it "
           "(one sheet per section, ready for Google Sheets or Looker Studio).")
with ui.card():
    import dashboard_export as dx
    dl_site = (clients.active() or {}).get("site") or (saved.iloc[-1].site if not saved.empty else None)
    a, b, c = st.columns([2.4, 1, 1], vertical_alignment="bottom")
    a.caption("Includes: " + ", ".join(
        x for x, ok in (("Search Console (28 days)", site), ("rankings", site), ("site audit", dl_site),
                        ("action plan", dl_site)) if ok) if (site or dl_site) else "nothing yet")
    if b.button("Prepare PDF", icon=":material/picture_as_pdf:", width="stretch", disabled=not (site or dl_site)):
        with st.spinner("Building the PDF..."):
            import base64
            import json
            from datetime import date
            from report_pdf import build_pdf
            from seo_utils import _secret
            data, _, notes = dx.collect(site, dl_site)
            try:
                brand = json.loads(_secret("REPORT_BRAND") or "{}")
            except ValueError:
                brand = {}
            data.update(brand={**brand, "logo": base64.b64decode(brand["logo"]) if brand.get("logo") else None},
                        client=clients.name_of(clients.active_id()) if clients.active_id() else
                        clients.domain(dl_site or site),
                        site=clients.domain(dl_site or site), period=f"Last 28 days, to {date.today():%b %d, %Y}",
                        prepared_for="", summary="")
            st.session_state["dash_pdf"] = (build_pdf(data), notes)
    if c.button("Prepare Excel", icon=":material/table_view:", width="stretch", disabled=not (site or dl_site)):
        with st.spinner("Collecting the data..."):
            _, sheets, notes = dx.collect(site, dl_site)
            st.session_state["dash_xlsx"] = (dx.excel(sheets) if sheets else None, notes)
    for key, ext, mime in (("dash_pdf", "pdf", "application/pdf"),
                           ("dash_xlsx", "xlsx", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")):
        if key in st.session_state:
            blob, notes = st.session_state[key]
            for n in notes:
                st.caption(n)
            if blob:
                st.download_button(f"Download {ext.upper()}", blob, dx.filename(dl_site or site, ext), mime=mime,
                                   type="primary", icon=":material/download:", key=f"dl_{key}")
            else:
                st.caption("There's no data to export yet.")
    st.caption("For a branded client report with your own summary, use the Client Report page.")

# ---------------------------------------------------------------- tools
ui.section("All tools", "Technical SEO, search performance, keywords, content and AI search.")
cols = st.columns(3)
for i, (file, title, icon, section, _, desc) in enumerate(ui.TOOLS):
    with cols[i % 3], ui.card():
        st.html(f'<div class="tk-eyebrow" style="color:#6B7280">{ui.esc(section)}</div>')
        st.markdown(f"##### :material/{icon}: {title}")
        st.html(f'<div class="tk-row-detail" style="min-height:66px">{ui.esc(desc)}</div>')
        st.page_link(file, label="Open tool", icon=":material/arrow_forward:")
