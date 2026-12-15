import base64
import json
from datetime import date, timedelta

import pandas as pd
import streamlit as st

import accounts
import audits
import changes
import clients
import cwv
import gsc
import ui
from report_pdf import build_pdf
from seo_utils import _secret, load_history, normalize_url

ui.header("Client Report", "A branded PDF for your client: search performance, quick wins, the latest site audit "
          "and what changed, Core Web Vitals, page changes and AI visibility, with your summary on top.",
          eyebrow="Clients & reports")

# ---------------------------------------------------------------- branding
try:
    brand = json.loads(_secret("REPORT_BRAND") or "{}")
except ValueError:
    brand = {}
with st.expander("Your branding" + (f": {brand['agency']}" if brand.get("agency") else " (set this once)"),
                 expanded=not brand.get("agency")):
    with st.form("report_brand", border=False):
        a, b, c = st.columns([2, 2, 1])
        agency = a.text_input("Agency or your name", value=brand.get("agency", ""), placeholder="Arvin Marketing Pro")
        contact = b.text_input("Contact line", value=brand.get("contact", ""),
                               placeholder="hello@yoursite.com | yoursite.com")
        color = c.color_picker("Brand colour", value=brand.get("color", "#F26B1D"))
        logo = st.file_uploader("Logo (PNG or JPG, under 300 KB)", type=["png", "jpg", "jpeg"])
        remove_logo = st.checkbox("Remove current logo") if brand.get("logo") else False
        if st.form_submit_button("Save branding", type="primary", icon=":material/save:"):
            new = {"agency": agency.strip(), "contact": contact.strip(), "color": color,
                   "logo": "" if remove_logo else brand.get("logo", "")}
            if logo:
                if logo.size > 300_000:
                    st.warning("That logo is over 300 KB. Export a smaller PNG.")
                    st.stop()
                new["logo"] = base64.b64encode(logo.getvalue()).decode()
            accounts.save_setting("REPORT_BRAND", json.dumps(new))
            st.rerun()
    if brand.get("logo"):
        st.image(base64.b64decode(brand["logo"]), width=140)

# ---------------------------------------------------------------- what to report on
client = clients.active()
ui.section("Report", f"For {client['name']}" if client else "Pick a client in the sidebar, or enter a site.")
with ui.card():
    a, b, c = st.columns([2.2, 1.6, 1.4])
    site = normalize_url(a.text_input("Website", value=(client or {}).get("site", ""), placeholder="example.com"))
    client_name = b.text_input("Client name", value=(client or {}).get("name", ""))
    period = c.selectbox("Period", ["Last 28 days", "Last 3 months", "Last month"])
    prop = None
    if gsc.is_connected():
        try:
            props = gsc.sites()
        except Exception:
            props = []
        pref = (client or {}).get("gsc_property") or gsc.default_site()
        if props:
            prop = st.selectbox("Search Console property", props, index=props.index(pref) if pref in props else 0)
    else:
        st.caption("Connect Search Console in Settings to include search performance.")
    all_sections = ["Search performance", "Quick wins", "Rankings", "Action plan", "Site audit", "Core Web Vitals",
                    "Page changes", "AI visibility"]
    sections = st.pills("Include", all_sections, selection_mode="multi", default=all_sections)
    summary = st.text_area("Summary and next steps (top of the report)", height=130,
                           placeholder="What happened this month, what you did, and what's next.\n"
                                       "- Fixed 12 broken links\n- Next: add FAQs to the service pages")
    go = st.button("Build PDF report", type="primary", icon=":material/picture_as_pdf:", disabled=not site)


def periods() -> tuple[date, date, date, date, str]:
    if period == "Last month":
        first_this = date.today().replace(day=1)
        end = first_this - timedelta(days=1)
        start = end.replace(day=1)
        p_end = start - timedelta(days=1)
        p_start = p_end.replace(day=1)
        return start, end, p_start, p_end, f"{start:%B %Y}"
    days = 28 if period == "Last 28 days" else 90
    start, end = gsc.last_days(days)
    return start, end, start - timedelta(days=days), start - timedelta(days=1), f"{start:%b %d} - {end:%b %d, %Y}"


def search_data(start, end, p_start, p_end) -> dict:
    def totals(s, e):
        df = gsc.query(prop, s, e, ["date"])
        clicks, imp = float(df["clicks"].sum()), float(df["impressions"].sum())
        return {"clicks": clicks, "impressions": imp, "ctr": clicks / imp if imp else 0.0,
                "position": float((df["position"] * df["impressions"]).sum() / imp) if imp else 0.0}, df

    cur, daily = totals(start, end)
    prev, _ = totals(p_start, p_end)
    daily = daily.rename(columns={"key": "date"}).sort_values("date")
    out = {"property": prop, "cur": cur, "prev": prev,
           "daily": [(pd.Timestamp(d).strftime("%b %d"), float(c)) for d, c in zip(daily["date"], daily["clicks"])]}
    q = gsc.query(prop, start, end, ["query"], limit=1000).sort_values("clicks", ascending=False).head(10)
    out["top_queries"] = [(r.key, r.clicks, r.impressions, r.position) for r in q.itertuples()]
    pg = gsc.query(prop, start, end, ["page"], limit=1000).sort_values("clicks", ascending=False).head(10)
    out["top_pages"] = [(r.key, r.clicks, r.impressions, r.position) for r in pg.itertuples()]
    if "Quick wins" in sections:
        qp = gsc.query(prop, start, end, ["query", "page"], limit=5000)
        qp = qp[(qp["position"] >= 4) & (qp["position"] <= 20) & (qp["impressions"] >= 50)]
        qp = qp.sort_values("impressions", ascending=False).drop_duplicates("query").head(10)
        out["quick_wins"] = [(r.query, r.impressions, r.position, r.page) for r in qp.itertuples()]
    if "Search performance" not in sections:
        out = {k: v for k, v in out.items() if k in ("property", "cur", "prev", "quick_wins")}
        out["daily"], out["top_queries"], out["top_pages"] = [], [], []
    return out


def audit_data() -> dict | None:
    saved = audits.load_audits(site)
    if saved.empty:
        return None
    new = saved.iloc[-1]
    old = saved.iloc[-2] if len(saved) > 1 else None
    out = {"health": int(new.health), "date": f"{new.audit_date:%b %d, %Y}", "urls": int(new.urls_crawled),
           "errors": int(new.errors), "warnings": int(new.warnings), "notices": int(new.notices)}
    if old is not None:
        diff = audits.compare(old, new)
        out.update(prev_health=int(old.health), prev_date=f"{old.audit_date:%b %d, %Y}",
                   fixed_urls=int(diff["fixed_urls"].map(len).sum()), new_urls=int(diff["new_urls"].map(len).sum()))
        top = diff[diff["after"] > 0].head(10)
        out["top"] = [{"issue": r.issue, "priority": r.priority, "count": r.after, "change": r.change}
                      for r in top.itertuples()]
    else:
        order = {"High": 0, "Medium": 1, "Low": 2}
        top = sorted(audits.issues_of(new), key=lambda i: (order.get(i["priority"], 3), -i["count"]))[:10]
        out["top"] = [{"issue": i["issue"], "priority": i["priority"], "count": i["count"], "change": None}
                      for i in top]
    return out


def cwv_data() -> list[dict] | None:
    h = cwv.load(site=site)
    if h.empty:
        return None
    h = h.sort_values("tested_at").groupby(["url", "strategy"]).tail(1)
    h = h[h["strategy"] == "mobile"] if (h["strategy"] == "mobile").any() else h
    num = lambda v: None if pd.isna(v) else float(v)  # noqa: E731
    return [{"url": r.url, "passes": r.passes, "lcp": cwv.fmt("lcp_ms", num(r.lcp_ms)),
             "inp": cwv.fmt("inp_ms", num(r.inp_ms)), "cls": cwv.fmt("cls", num(r.cls)),
             "score": None if pd.isna(r.lab_score) else int(r.lab_score)} for r in h.head(10).itertuples()]


def change_data(start) -> list[dict] | None:
    logged = changes.load(prop)
    if logged.empty:
        return None
    _, data_end = gsc.last_days(1)
    recent = logged[logged["changed_on"] >= start - timedelta(days=60)].sort_values("changed_on", ascending=False)
    out = []
    for r in recent.head(10).to_dict("records"):
        m = changes.measure(prop, r, data_end)
        out.append({"page": r["page"], "date": f"{r['changed_on']:%b %d}", "type": r["type"],
                    "before": m["before"]["clicks"] if m.get("before") else None,
                    "after": m["after"]["clicks"] if m.get("after") else None, "verdict": changes.verdict(m)})
    return out or None


def ai_data() -> dict | None:
    try:
        hist = load_history("ai_visibility_history.csv")
    except Exception:
        return None
    if hist.empty:
        return None
    if client and (hist["entity"].str.lower() == client["name"].lower()).any():
        ids = hist.loc[(hist["role"] == "brand") & (hist["entity"].str.lower() == client["name"].lower()), "audit_id"]
        if ids.empty:
            return None
        hist = hist[hist["audit_id"] == ids.iloc[-1]]
    else:
        hist = hist[hist["audit_id"] == hist["audit_id"].iloc[-1]]
    brand_name = hist.loc[hist["role"] == "brand", "entity"].iloc[0]
    rates = hist.groupby("entity")["cited"].mean().sort_values(ascending=False)
    plat = hist[hist["entity"] == brand_name].groupby("platform")["cited"].mean()
    return {"brand": brand_name, "prompts": int(hist["prompt"].nunique()),
            "date": pd.Timestamp(hist["audit_date"].iloc[0]).strftime("%b %d, %Y"),
            "brands": list(rates.items()), "platforms": list(plat.items())}


if go:
    start, end, p_start, p_end, label = periods()
    data = {"brand": {**brand, "logo": base64.b64decode(brand["logo"]) if brand.get("logo") else None},
            "client": client_name or clients.domain(site), "site": clients.domain(site), "period": label,
            "prepared_for": (client or {}).get("contact", ""), "summary": summary.strip()}
    problems = []
    with st.spinner("Collecting the data..."):
        if prop and ({"Search performance", "Quick wins"} & set(sections)):
            try:
                data["gsc"] = search_data(start, end, p_start, p_end)
            except Exception as e:
                problems.append(f"Search Console: {e}")
        if "Rankings" in sections and prop:
            import dashboard_export as dx
            try:
                data["rankings"], _ = dx.rankings(prop)
            except Exception as e:
                problems.append(f"Rankings: {e}")
        if "Action plan" in sections:
            import dashboard_export as dx
            data["plan"], _ = dx.plan(site)
        if "Site audit" in sections:
            data["audit"] = audit_data()
            if not data["audit"]:
                problems.append("Site audit: no saved audit for this site yet (run one on the Site Audit page).")
        if "Core Web Vitals" in sections:
            data["cwv"] = cwv_data()
            if not data["cwv"]:
                problems.append("Core Web Vitals: no saved tests for this site yet.")
        if "Page changes" in sections and prop:
            try:
                data["changes"] = change_data(start)
            except Exception as e:
                problems.append(f"Page changes: {e}")
        if "AI visibility" in sections:
            data["ai"] = ai_data()
    try:
        pdf = build_pdf(data)
    except Exception as e:
        st.error(f"Couldn't build the PDF: {e}")
        st.stop()
    st.session_state["report_pdf"] = (pdf, f"seo-report-{clients.domain(site)}-{date.today():%Y-%m}.pdf", problems)

if "report_pdf" in st.session_state:
    pdf, name, problems = st.session_state["report_pdf"]
    for p in problems:
        st.info(p, icon=":material/info:")
    st.success("Your report is ready.", icon=":material/check_circle:")
    st.download_button("Download PDF report", pdf, name, mime="application/pdf", type="primary",
                       icon=":material/download:")
    st.caption("Sections with no data are left out of the PDF.")
