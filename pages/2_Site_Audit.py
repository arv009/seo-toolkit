import io
import time

import pandas as pd
import streamlit as st

import audit_overview as ao
import audits
import clients
import ui
from seo_utils import _supabase, normalize_url
from site_audit import PRIORITY_ORDER, crawl_site, find_issues, health_score

ui.header("Site Audit", "Crawl a whole website and find everything holding it back: broken links, redirects, "
          "missing or duplicate titles, meta descriptions and H1s, canonicals, indexing, content, images, "
          "speed, structured data and sitemap problems.", eyebrow="Site analysis")

auto_url = st.session_state.pop("autorun_url", "")


def history_view(site: str, current: dict | None = None):
    """Saved audits for a site: health over time, compare any two, and the weekly audit switch."""
    saved = audits.load_audits(site)
    dom = clients.domain(site)
    sched = audits.my_schedules().get(dom)
    with ui.card():
        a, b, c = st.columns([2.2, 1, 1], vertical_alignment="bottom")
        a.html(f'<div class="tk-row-title">Weekly audit for {ui.esc(dom)}</div><div class="tk-row-detail">'
               + ("Runs every Monday and flags new issues on the dashboard."
                  if _supabase() else "Needs Supabase (scheduled audits run on GitHub, not on this computer).")
               + "</div>")
        pages_n = b.selectbox("URLs", [100, 200, 500], index=[100, 200, 500].index(
            int(sched["max_pages"])) if sched and int(sched["max_pages"]) in (100, 200, 500) else 1,
            key=f"sched_n_{dom}", disabled=not _supabase())
        on = c.toggle("Every week", value=bool(sched), key=f"sched_on_{dom}", disabled=not _supabase())
        if _supabase() and (on != bool(sched) or (on and sched and int(sched["max_pages"]) != pages_n)):
            audits.set_schedule(site, on, pages_n, clients.active_id())
            st.toast("Weekly audit " + ("on." if on else "off."), icon=":material/event_repeat:")
    if saved.empty:
        st.info("No saved audits for this site yet. Every audit you run is saved here automatically, so you can "
                "compare before and after your fixes.")
        return
    trend = saved.assign(date=saved["audit_date"].dt.tz_convert(None))
    if len(saved) > 1:
        ui.section("Site health over time")
        st.line_chart(trend, x="date", y="health", color=ui.ORANGE, height=220, y_label="health", x_label="")
    labels = {i: f"{r.audit_date:%b %d, %Y %H:%M} · health {r.health} · {r.urls_crawled} URLs"
              + (" · weekly" if r.source == "scheduled" else "") for i, r in saved.iterrows()}
    ui.section("Compare two audits", "What you fixed, and what's new, between any two saved audits.")
    if len(saved) < 2:
        st.caption("Run the audit again after making fixes to compare.")
        return
    c1, c2 = st.columns(2)
    old_i = c1.selectbox("Before", list(labels)[:-1], index=len(labels) - 2, format_func=labels.get,
                         key=f"cmp_old_{dom}")
    new_i = c2.selectbox("After", [i for i in labels if i > old_i], index=len([i for i in labels if i > old_i]) - 1,
                         format_func=labels.get, key=f"cmp_new_{dom}")
    old, new = saved.loc[old_i], saved.loc[new_i]
    diff = audits.compare(old, new)
    fixed = int(diff["fixed_urls"].map(len).sum())
    added = int(diff["new_urls"].map(len).sum())
    ui.kpi_row([
        {"label": "Site health", "value": f"{new.health}", "note": f"{int(new.health) - int(old.health):+d} points",
         "tone": "good" if new.health > old.health else "bad" if new.health < old.health else "neutral"},
        {"label": "Issues resolved", "value": int((diff["status"] == "Resolved").sum()), "tone": "good",
         "note": "issue types gone"},
        {"label": "URLs fixed", "value": f"{fixed:,}", "tone": "good", "note": "no longer flagged"},
        {"label": "New problems", "value": f"{added:,}", "tone": "bad" if added else "neutral",
         "note": f"{int((diff['status'] == 'New issue').sum())} new issue types"},
    ])
    st.dataframe(diff.drop(columns=["fixed_urls", "new_urls"]).assign(
        fixed=diff["fixed_urls"].map(len), new=diff["new_urls"].map(len)),
        hide_index=True, width="stretch", column_config={
            "change": st.column_config.NumberColumn(format="%+d"),
            "fixed": st.column_config.NumberColumn("URLs fixed"), "new": st.column_config.NumberColumn("New URLs")})
    detail = diff[(diff["fixed_urls"].map(len) > 0) | (diff["new_urls"].map(len) > 0)]
    if not detail.empty:
        pick = st.selectbox("See the URLs for", detail["issue"].tolist(), key=f"cmp_issue_{dom}")
        row = detail[detail["issue"] == pick].iloc[0]
        a, b = st.columns(2)
        a.markdown(f"**Fixed ({len(row.fixed_urls)})**")
        a.dataframe(pd.DataFrame({"url": row.fixed_urls}), hide_index=True, width="stretch", height=220)
        b.markdown(f"**New ({len(row.new_urls)})**")
        b.dataframe(pd.DataFrame({"url": row.new_urls}), hide_index=True, width="stretch", height=220)
    st.caption("Comparisons use up to 200 URLs per issue from each saved audit. Crawl the same number of URLs "
               "each time for a fair comparison.")

def health_bars(saved: pd.DataFrame):
    import altair as alt
    h = ao.health_history(saved)
    if h.empty:
        return
    h["tone"] = h["health"].map(lambda v: ui.TONES[ui.score_tone(v)])
    h["n"] = range(len(h))
    chart = alt.Chart(h).mark_bar(cornerRadiusTopLeft=3, cornerRadiusTopRight=3).encode(
        x=alt.X("n:O", title=None, axis=alt.Axis(labels=False, ticks=False, domain=False)),
        y=alt.Y("health:Q", scale=alt.Scale(domain=[0, 100]), title=None, axis=alt.Axis(values=[0, 50, 100])),
        color=alt.Color("tone:N", scale=None),
        tooltip=[alt.Tooltip("date:T", title="Audit", format="%b %d, %Y"), alt.Tooltip("health:Q", title="Health")])
    st.altair_chart(chart.properties(height=100), width="stretch")
    st.caption(f"Last {len(h)} audits, {h['date'].iloc[0]:%b %d} to {h['date'].iloc[-1]:%b %d}")


def whats_new_view(saved: pd.DataFrame, key: str):
    """Issue-by-issue changes since the previous audit, with a trend of each issue's count."""
    wn = ao.whats_new(saved)
    if wn.empty:
        st.info("No saved audits yet.")
        return
    if len(saved) < 2:
        st.caption("This is the first saved audit for this site. After the next one you'll see what changed.")
    show = st.segmented_control("Show", ["All", "New issues", "Got worse", "Got better"], default="All",
                                key=f"wn_show_{key}") or "All"
    view = {"New issues": wn[wn["status"] == "New issue"],
            "Got worse": wn[wn["change"] > 0],
            "Got better": wn[(wn["change"] < 0) | (wn["status"] == "Resolved")]}.get(show, wn)
    st.dataframe(
        view[["priority", "issue", "category", "count", "change", "new_urls", "fixed_urls", "trend"]],
        hide_index=True, width="stretch", height=min(60 + 35 * len(view), 520),
        column_config={
            "priority": st.column_config.TextColumn("Priority"),
            "issue": st.column_config.TextColumn("Issue", width="large"),
            "count": st.column_config.NumberColumn("Now", help="Rows affected in the latest audit."),
            "change": st.column_config.NumberColumn("Change", format="%+d",
                                                    help="Versus the previous audit. Down is good."),
            "new_urls": st.column_config.NumberColumn("New URLs", help="URLs flagged now that weren't before."),
            "fixed_urls": st.column_config.NumberColumn("Fixed URLs", help="URLs flagged before that are now fine."),
            "category": st.column_config.TextColumn("Section"),
            "trend": st.column_config.BarChartColumn("Last audits", y_min=0, width="small",
                                                     help="Rows affected in each of the recent audits.")})


with st.form("crawl_form"):
    c0, cb = st.columns([5, 1.5], vertical_alignment="bottom")
    start_in = c0.text_input("Website to audit", value=auto_url or st.session_state.get("history_site")
                             or clients.active_site(),
                             placeholder="https://example.com")
    go = cb.form_submit_button("Start audit", type="primary", width="stretch")
    with st.expander("Crawl settings"):
        c1, c2, c3 = st.columns(3)
        max_pages = c1.slider("Max URLs to crawl", 10, 2000, 200, step=10)
        workers = c2.slider("Parallel requests", 1, 10, 5,
                            help="More is faster but puts more load on the site. Use 1–3 for small or fragile sites.")
        delay = c3.slider("Delay per request (sec)", 0.0, 2.0, 0.0, step=0.1)
        c4, c5, c6 = st.columns(3)
        respect_robots = c4.checkbox("Respect robots.txt", value=True)
        check_external = c5.checkbox("Check external links", value=False,
                                     help="Checks up to 500 outbound links for 4xx/5xx errors.")
        check_images = c6.checkbox("Check images", value=False, help="Checks up to 500 image files for errors.")
go = go or bool(auto_url)

if go:
    start = normalize_url(start_in)
    if not start:
        st.warning("Enter a website URL.")
        st.stop()
    bar = st.progress(0.0, text="Starting crawl…")
    res = crawl_site(start, max_pages=max_pages, workers=workers, delay=delay, respect_robots=respect_robots,
                     check_external=check_external, check_images=check_images,
                     progress=lambda f, t: bar.progress(f, text=t))
    bar.empty()
    st.session_state.pop("history_site", None)
    issues_found = find_issues(res)
    st.session_state["audit"] = (res, issues_found, start)
    try:
        ai_now = ao.ai_discoverability(res, start)["score"]
    except Exception:
        ai_now = None
    try:
        audits.save_audit(audits.audit_record(res, issues_found, start, health_score(res, issues_found),
                                              clients.active_id(), ai_score=ai_now))
        st.toast("Audit saved to your history.", icon=":material/history:")
    except Exception:
        st.toast("This audit couldn't be saved to your history.", icon=":material/warning:")

if "audit" not in st.session_state:
    site_hint = st.session_state.get("history_site") or clients.active_site()
    if site_hint:
        saved_hint = audits.load_audits(site_hint)
        if not saved_hint.empty:
            last = saved_hint.iloc[-1]
            ui.section(f"Last audit of {clients.domain(site_hint)}",
                       f"{last.audit_date:%b %d, %Y} · {int(last.urls_crawled):,} URLs. Run a new audit above to see "
                       "every page and link.")
            ai_last = pd.to_numeric(pd.Series([last.get("ai_score")]), errors="coerce").iloc[0]
            ui.kpi_row([
                {"label": "Health score", "value": int(last.health), "tone": ui.score_tone(int(last.health))},
                {"label": "AI Discoverability", "value": "–" if pd.isna(ai_last) else int(ai_last),
                 "tone": "neutral" if pd.isna(ai_last) else ui.score_tone(ai_last)},
                {"label": "Errors", "value": int(last.errors), "tone": "bad" if int(last.errors) else "good",
                 "note": "issue types"},
                {"label": "Warnings", "value": int(last.warnings), "tone": "warn", "note": "issue types"},
            ])
            whats_new_view(saved_hint, key="hint")
        ui.section(f"Saved audits for {clients.domain(site_hint)}")
        history_view(site_hint)
    st.stop()

res, issues, start = st.session_state["audit"]
pages = res.pages
html = pages[(pages["status"] == 200) & pages["is_html"].fillna(False).astype(bool)]
counts = {p: sum(1 for i in issues if i["priority"] == p) for p in PRIORITY_ORDER}

# ---------------------------------------------------------------- summary
internal_urls = pages[~pages["external"]]
status_s = internal_urls["status"].astype(str)
n_blocked = int((status_s == "Blocked by robots.txt").sum())
n_broken = int(status_s.str.match(r"^[45]\d\d$").sum() + status_s.str.startswith("Error").sum())
n_redirect = int((internal_urls.get("redirect_hops", pd.Series(dtype=float)).fillna(0) > 0).sum())
n_healthy = max(len(internal_urls) - n_blocked - n_broken - n_redirect, 0)
urls_by = {p: sum(i["urls"] for i in issues if i["priority"] == p) for p in PRIORITY_ORDER}

ui.section(f"Audit results for {start}",
           f"Crawled {len(internal_urls):,} URLs in {res.seconds:.0f}s. "
           + (f"{res.remaining:,} more URLs were found but not crawled; raise the limit in Crawl settings to "
              "audit the whole site." if res.remaining else "Every URL found was crawled."))
ai = ao.ai_discoverability(res, start)
saved_now = audits.load_audits(start)
html_urls = set(html["url"])
err_urls = set()
for i in issues:
    if i["priority"] == "High":
        for col in ("url", "found_on"):
            if col in i["rows"]:
                err_urls.update(set(i["rows"][col]) & html_urls)

c_score, c_ai, c_issues = st.columns(3)
with c_score, ui.card(height=370):
    st.html('<div class="tk-kpi-label">Health score</div>')
    ui.gauge(health_score(res, issues), "Pages without errors", size=150)
    if len(saved_now) > 1:
        health_bars(saved_now)
    else:
        st.caption("Run more audits to see your health score over time here.")
with c_ai, ui.card(height=370):
    st.html('<div class="tk-kpi-label">AI Discoverability</div>')
    ui.gauge(ai["score"], "Can AI search tools reach, read and cite you?", size=150)
    ui.bar_rows([{"label": k, "value": v, "frac": v / 100, "tone": ui.score_tone(v)} for k, v in ai["parts"].items()],
                value_width=36)
with c_issues, ui.card(height=370):
    total_rows = max(sum(urls_by.values()), 1)
    st.html('<div class="tk-kpi-label" style="margin-bottom:4px">Issues distribution</div>')
    ui.bar_rows([{"label": label, "value": f"{urls_by[p]:,}", "frac": urls_by[p] / total_rows, "tone": tone}
                 for p, label, tone in [("High", "Errors", "bad"), ("Medium", "Warnings", "warn"),
                                        ("Low", "Notices", "info")]], value_width=60)
    st.html('<div class="tk-kpi-label" style="margin:14px 0 6px">Pages with errors</div>')
    ui.donut([("Pages without errors", len(html_urls - err_urls), "good"),
              ("Pages with errors", len(err_urls), "bad")],
             center=f"{len(html_urls):,}", center_label="pages", size=104)
st.caption(f"{len(internal_urls):,} URLs: {n_healthy:,} fine, {n_broken:,} broken, {n_redirect:,} redirecting, "
           f"{n_blocked:,} blocked by robots.txt. Errors are high-priority issues, warnings medium, notices low.")

js_pages = next((i["urls"] for i in issues if i["issue"] == "Content may need JavaScript"), 0)
if len(html) and js_pages / len(html) > 0.3:
    st.warning(f"{js_pages} of {len(html)} pages have almost no text in their HTML. This site probably builds "
               "its content with JavaScript, which this crawler doesn't run, so content checks (word count, "
               "headings, links) may be incomplete.", icon=":material/javascript:")

tab_new, tab_issues, tab_ai, tab_pages, tab_links, tab_overview, tab_history, tab_export = st.tabs(
    ["What's new", "All issues", "AI Discoverability", "All pages", "Links", "Charts", "History & compare",
     "Export"])

with tab_new:
    whats_new_view(saved_now, key="current")

# ---------------------------------------------------------------- AI discoverability
with tab_ai:
    st.write("How easily AI search tools like ChatGPT, Claude, Perplexity, Gemini and Copilot can reach your pages, "
             "understand them and trust they're current. This checks your site, not whether AI tools mention you: "
             "for that, use the AI Visibility page.")
    ui.section("AI crawlers", "From your robots.txt. Search crawlers fetch pages to cite them in answers.")
    bots = ai["bots"].assign(status=ai["bots"]["allowed"].map({True: "Allowed", False: "Blocked"}))
    st.dataframe(bots[["crawler", "used for", "type", "status"]], hide_index=True, width="stretch")
    if not res.robots_found:
        st.caption("No robots.txt found, so every crawler is allowed.")
    ui.section("Issues", f"{len(ai['issues'])} found")
    if not ai["issues"]:
        st.success("No AI discoverability issues found.")
    for group in ["Bot access", "Machine readability", "Freshness signals", "Other"]:
        items = [i for i in ai["issues"] if i["group"] == group]
        if not items:
            continue
        st.markdown(f"**{group}**")
        for it in items:
            with st.expander(f"{it['priority']} · {it['issue']} ({it['count']:,})"):
                st.markdown(f"**How to fix:** {it['fix']}")
                st.dataframe(it["rows"], hide_index=True, width="stretch")

with tab_history:
    history_view(start)

# ---------------------------------------------------------------- issues
with tab_issues:
    if not issues:
        st.success("No issues found. Nice work!")
    else:
        summary = pd.DataFrame([{"priority": i["priority"],
                                 "issue": i["issue"], "category": i["category"], "urls": i["urls"],
                                 "% of pages": i["urls"] / max(len(html), 1)} for i in issues])
        f1, f2 = st.columns(2)
        cats = f1.multiselect("Category", sorted(summary["category"].unique()))
        pris = f2.multiselect("Priority", list(PRIORITY_ORDER))
        mask = pd.Series(True, index=summary.index)
        if cats:
            mask &= summary["category"].isin(cats)
        if pris:
            mask &= summary["priority"].isin(pris)
        view = summary[mask]
        pct_cfg = {"% of pages": st.column_config.ProgressColumn(format="percent", min_value=0, max_value=1),
                   "issue": st.column_config.TextColumn("Issue", width="large")}
        grouping = st.segmented_control("Group by", ["Section", "Priority"], default="Section",
                                        key="issues_group") or "Section"
        if grouping == "Priority":
            st.dataframe(view, hide_index=True, width="stretch", column_config=pct_cfg)
        else:
            for cat, part in view.groupby("category", sort=False):
                st.markdown(f"**{cat}** · {len(part)} issue{'s' if len(part) != 1 else ''}")
                st.dataframe(part.drop(columns=["category"]), hide_index=True, width="stretch",
                             height=38 + 35 * len(part), column_config=pct_cfg)

        ui.section("Issue details", "Pick an issue to see why it matters, how to fix it and every affected URL.")
        names = view["issue"].tolist() or [i["issue"] for i in issues]
        pick = st.selectbox("Choose an issue", names, label_visibility="collapsed",
                            format_func=lambda n: next(f"{i['priority']}  ·  {n}  ({i['urls']})"
                                                       for i in issues if i["issue"] == n))
        it = next(i for i in issues if i["issue"] == pick)
        st.html(
            f'<div class="tk-card" style="margin-bottom:12px">'
            f'<div style="display:flex;gap:8px;align-items:center;margin-bottom:6px">'
            f'{ui.badge(it["priority"], ui.PRIORITY_TONE[it["priority"]])}{ui.badge(it["category"], "neutral")}'
            f'<span class="tk-row-detail" style="margin-left:auto">{it["urls"]:,} rows</span></div>'
            f'<div class="tk-row-title" style="font-size:1.1rem">{ui.esc(it["issue"])}</div>'
            f'<div class="tk-row-detail" style="margin-top:6px">{ui.esc(it["description"])}</div>'
            f'<div class="tk-row-tip" style="margin-top:10px"><b>How to fix:</b> {ui.esc(it["fix"])}</div></div>')
        st.dataframe(it["rows"], hide_index=True, width="stretch")
        st.download_button("Download this issue (CSV)", it["rows"].to_csv(index=False),
                           f"{it['issue'].lower().replace(' ', '_').replace('/', '-')}.csv")

# ---------------------------------------------------------------- all pages
with tab_pages:
    internal = pages[~pages["external"]].drop(columns=["external", "text_hash"], errors="ignore")
    show = st.segmented_control("Show", ["HTML pages", "All internal URLs", "Non-200 URLs"], default="HTML pages") or "HTML pages"
    if show == "HTML pages":
        table = internal[internal["is_html"].fillna(False).astype(bool)]
    elif show == "Non-200 URLs":
        table = internal[internal["status"] != 200]
    else:
        table = internal
    search = st.text_input("Filter URLs containing", "")
    if search:
        table = table[table["url"].str.contains(search, case=False, regex=False)]
    preferred = ["url", "status", "title", "title_len", "meta_description_len", "h1", "h1_count", "h2_count",
                 "word_count", "canonical", "noindex", "inlinks", "internal_outlinks", "depth", "response_ms",
                 "size_kb", "images_missing_alt", "schema_types"]
    cols = [c for c in preferred if c in table] + [c for c in table if c not in preferred]
    st.dataframe(table[cols], hide_index=True, width="stretch", height=500)
    st.caption(f"{len(table):,} rows")
    st.download_button("Download (CSV)", table[cols].to_csv(index=False), "audit_pages.csv")

# ---------------------------------------------------------------- links
with tab_links:
    links = res.links
    if links.empty:
        st.info("No links were found.")
    else:
        status = pages.set_index("url")["status"].astype(str).to_dict()
        lk = links.assign(target_status=links["target"].map(status).fillna("not checked"),
                          type=links["internal"].map({True: "internal", False: "external"}))
        a, b = st.columns(2)
        ltype = a.radio("Links", ["All", "Internal", "External", "Broken (4xx/5xx/errors)"], horizontal=True)
        if ltype == "Internal":
            lk = lk[lk["internal"]]
        elif ltype == "External":
            lk = lk[~lk["internal"]]
        elif ltype.startswith("Broken"):
            lk = lk[lk["target_status"].str.match(r"^(4|5)\d\d$|^Error")]
        st.dataframe(lk[["source", "target", "anchor", "type", "nofollow", "target_status"]],
                     hide_index=True, width="stretch", height=450)
        st.caption(f"{len(lk):,} links. External links show “not checked” unless you tick "
                   "“Check external links” before crawling.")
        st.download_button("Download links (CSV)", lk.to_csv(index=False), "audit_links.csv")

# ---------------------------------------------------------------- overview
with tab_overview:
    a, b = st.columns(2)
    with a:
        ui.section("Response codes")
        sc = pages[~pages["external"]]["status"].astype(str)
        grp = sc.str.replace(r"^(\d)\d\d$", r"\1xx", regex=True)
        st.bar_chart(grp.value_counts().rename_axis("status").reset_index(name="urls"), x="status", y="urls", color=ui.ORANGE)
    with b:
        ui.section("Crawl depth", "Clicks from the start page")
        if "depth" in html:
            st.bar_chart(html["depth"].value_counts().sort_index().rename_axis("depth").reset_index(name="pages"),
                         x="depth", y="pages", color=ui.ORANGE)
    c, d = st.columns(2)
    with c:
        ui.section("Issues by category")
        if issues:
            bycat = pd.DataFrame([{"category": i["category"], "priority": i["priority"], "urls": i["urls"]}
                                  for i in issues])
            st.bar_chart(bycat, x="category", y="urls", color="priority", horizontal=True)
    with d:
        ui.section("Response time", "Milliseconds, HTML pages")
        if "response_ms" in html and len(html):
            bins = pd.cut(html["response_ms"], [0, 250, 500, 1000, 2000, float("inf")],
                          labels=["<250", "250–500", "500–1000", "1000–2000", "2000+"])
            st.bar_chart(bins.value_counts().sort_index().rename_axis("ms").reset_index(name="pages"),
                         x="ms", y="pages", color=ui.ORANGE)
    st.markdown(f"**Sitemap:** {'found, ' + format(len(res.sitemap_urls), ',') + ' URLs' if res.sitemap_found else 'not found'}"
                f" · **robots.txt:** {'found' if res.robots_found else 'not found'}")

# ---------------------------------------------------------------- export
with tab_export:
    st.write("Download the whole audit as one Excel workbook: a summary sheet, one sheet per issue, "
             "all pages and all links. Share it with clients or developers as a fix list.")
    if st.button("Build Excel report"):
        buf = io.BytesIO()
        with pd.ExcelWriter(buf, engine="openpyxl") as xw:
            pd.DataFrame([{k: i[k] for k in ("priority", "issue", "category", "urls", "description", "fix")}
                          for i in issues]).to_excel(xw, sheet_name="Issues summary", index=False)
            used = set()
            for i in issues:
                name = "".join(ch for ch in i["issue"] if ch not in "[]:*?/\\")[:31]
                while name in used:
                    name = name[:29] + str(len(used) % 10) + "_"
                used.add(name)
                i["rows"].to_excel(xw, sheet_name=name, index=False)
            pages.drop(columns=["text_hash"], errors="ignore").to_excel(xw, sheet_name="All URLs", index=False)
            res.links.to_excel(xw, sheet_name="All links", index=False)
        st.download_button("Download Excel report", buf.getvalue(),
                           f"seo_audit_{time.strftime('%Y%m%d')}.xlsx",
                           mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
