import io
import time

import pandas as pd
import streamlit as st

from seo_utils import normalize_url
from site_audit import PRIORITY_ICON, PRIORITY_ORDER, crawl_site, find_issues, health_score

st.set_page_config(page_title="Site Audit", page_icon="🕷️", layout="wide")
st.title("🕷️ Site Audit (SEO Spider)")
st.caption("Crawls a whole website like Screaming Frog and lists everything to fix: broken links, redirects, "
           "missing or duplicate titles, meta descriptions and H1s, canonicals, noindex, thin or duplicate content, "
           "images, URLs, mobile, speed, structured data and sitemap problems.")

with st.form("crawl_form"):
    start_in = st.text_input("Website to audit", placeholder="https://example.com")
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
    go = st.form_submit_button("Start audit", type="primary")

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
    st.session_state["audit"] = (res, find_issues(res), start)

if "audit" not in st.session_state:
    st.stop()

res, issues, start = st.session_state["audit"]
pages = res.pages
html = pages[(pages["status"] == 200) & pages["is_html"].fillna(False).astype(bool)]
counts = {p: sum(1 for i in issues if i["priority"] == p) for p in PRIORITY_ORDER}

# ---------------------------------------------------------------- summary
st.divider()
st.subheader(f"Audit: {start}")
m = st.columns(6)
m[0].metric("Health score", f"{health_score(res, issues)}/100",
            help="Share of HTML pages with no high-priority issue.")
m[1].metric("URLs crawled", f"{len(pages[~pages['external']]):,}")
m[2].metric("Indexable pages", f"{int((~html.get('noindex', pd.Series(dtype=bool)).fillna(False)).sum()):,}")
m[3].metric("🔴 High", counts["High"], help="Number of different high-priority issue types found")
m[4].metric("🟠 Medium", counts["Medium"])
m[5].metric("🟡 Low", counts["Low"])
st.caption(f"Crawled in {res.seconds:.0f}s. "
           + (f"{res.remaining:,} more URLs were found but not crawled; raise the limit to audit the whole site."
              if res.remaining else "Every URL found was crawled."))

tab_issues, tab_pages, tab_links, tab_overview, tab_export = st.tabs(
    ["🚨 Issues", "📄 All pages", "🔗 Links", "📊 Overview", "⬇️ Export"])

# ---------------------------------------------------------------- issues
with tab_issues:
    if not issues:
        st.success("No issues found. Nice work!")
    else:
        summary = pd.DataFrame([{"priority": f"{PRIORITY_ICON[i['priority']]} {i['priority']}",
                                 "issue": i["issue"], "category": i["category"], "urls": i["urls"],
                                 "% of pages": i["urls"] / max(len(html), 1)} for i in issues])
        f1, f2 = st.columns(2)
        cats = f1.multiselect("Category", sorted(summary["category"].unique()))
        pris = f2.multiselect("Priority", list(PRIORITY_ORDER))
        mask = pd.Series(True, index=summary.index)
        if cats:
            mask &= summary["category"].isin(cats)
        if pris:
            mask &= summary["priority"].str.split(" ").str[1].isin(pris)
        view = summary[mask]
        st.dataframe(view, hide_index=True, width="stretch",
                     column_config={"% of pages": st.column_config.ProgressColumn(format="percent", min_value=0,
                                                                                    max_value=1)})

        st.markdown("#### Issue details")
        names = view["issue"].tolist() or [i["issue"] for i in issues]
        pick = st.selectbox("Choose an issue", names,
                            format_func=lambda n: next(f"{PRIORITY_ICON[i['priority']]} {n} ({i['urls']})"
                                                       for i in issues if i["issue"] == n))
        it = next(i for i in issues if i["issue"] == pick)
        with st.container(border=True):
            st.markdown(f"**{PRIORITY_ICON[it['priority']]} {it['issue']}** · {it['category']} · "
                        f"{it['priority']} priority · {it['urls']} rows")
            st.write(it["description"])
            st.markdown(f"**How to fix:** {it['fix']}")
        st.dataframe(it["rows"], hide_index=True, width="stretch")
        st.download_button("Download this issue (CSV)", it["rows"].to_csv(index=False),
                           f"{it['issue'].lower().replace(' ', '_').replace('/', '-')}.csv")

# ---------------------------------------------------------------- all pages
with tab_pages:
    internal = pages[~pages["external"]].drop(columns=["external", "text_hash"], errors="ignore")
    show = st.radio("Show", ["HTML pages", "All internal URLs", "Non-200 URLs"], horizontal=True)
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
        st.markdown("**Response codes**")
        sc = pages[~pages["external"]]["status"].astype(str)
        grp = sc.str.replace(r"^(\d)\d\d$", r"\1xx", regex=True)
        st.bar_chart(grp.value_counts().rename_axis("status").reset_index(name="urls"), x="status", y="urls")
    with b:
        st.markdown("**Crawl depth** (clicks from start page)")
        if "depth" in html:
            st.bar_chart(html["depth"].value_counts().sort_index().rename_axis("depth").reset_index(name="pages"),
                         x="depth", y="pages")
    c, d = st.columns(2)
    with c:
        st.markdown("**Issues by category**")
        if issues:
            bycat = pd.DataFrame([{"category": i["category"], "priority": i["priority"], "urls": i["urls"]}
                                  for i in issues])
            st.bar_chart(bycat, x="category", y="urls", color="priority", horizontal=True)
    with d:
        st.markdown("**Response time** (ms, HTML pages)")
        if "response_ms" in html and len(html):
            bins = pd.cut(html["response_ms"], [0, 250, 500, 1000, 2000, float("inf")],
                          labels=["<250", "250–500", "500–1000", "1000–2000", "2000+"])
            st.bar_chart(bins.value_counts().sort_index().rename_axis("ms").reset_index(name="pages"),
                         x="ms", y="pages")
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
        st.download_button("⬇️ Download Excel report", buf.getvalue(),
                           f"seo_audit_{time.strftime('%Y%m%d')}.xlsx",
                           mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
