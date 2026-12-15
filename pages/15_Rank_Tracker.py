import pandas as pd
import streamlit as st

import clients
import gsc
import rank_tracker as rt
import ui

ui.header("Rank Tracker", "Track your keywords' Google positions every day, or see every keyword each of your pages "
          "ranks for. From your own Search Console data: free and unlimited.", eyebrow="Search performance")

if not gsc.is_connected():
    gsc.not_connected_notice("the Rank Tracker")
    st.stop()
try:
    props = gsc.sites()
except Exception as e:
    st.error(str(e))
    st.stop()
if not props:
    st.warning("This Google account has no Search Console properties.")
    st.stop()

default = gsc.default_site()
c1, c2, c3, c4 = st.columns([2.4, 1, 1, 1])
site = c1.selectbox("Property", props, index=props.index(default) if default in props else 0)
device = c2.selectbox("Device", ["All", "Mobile", "Desktop", "Tablet"])
country = c3.text_input("Country (optional)", placeholder="phl, usa...",
                        help="Three-letter country code, as Search Console uses (e.g. phl, usa, gbr).")
window = c4.selectbox("Compare", [7, 14, 28], format_func=lambda d: f"Last {d} days")
dev_f = None if device == "All" else device.upper()
country_f = country.strip().lower() or None

mode = st.segmented_control("View", ["Tracked keywords", "By page"], default="Tracked keywords",
                            key="rt_mode") or "Tracked keywords"

# ---------------------------------------------------------------- by page
if mode == "By page":
    with st.spinner("Reading Search Console..."):
        try:
            pages_df = rt.pages_overview(site, window, dev_f, country_f)
        except Exception as e:
            st.error(str(e))
            st.stop()
    if pages_df.empty:
        st.info("No pages had search impressions in this period.")
        st.stop()
    ui.section("Your pages", f"{site} · last {window} days vs the {window} days before · every page that showed "
               "in Google search")
    ui.kpi_row([
        {"label": "Ranking pages", "value": len(pages_df), "tone": "info", "note": "with impressions"},
        {"label": "Pages in the top 10", "value": int((pages_df["top10"] > 0).sum()), "tone": "good",
         "note": "for at least one keyword"},
        {"label": "Keywords in the top 3", "value": int(pages_df["top3"].sum()), "tone": "good",
         "note": "across all pages"},
        {"label": "Pages moved down", "value": int((pages_df["change"] < -0.5).sum()),
         "tone": "bad" if (pages_df["change"] < -0.5).any() else "neutral", "note": "average position"},
    ])
    q = st.text_input("Find a page", placeholder="Part of a URL, e.g. /blog/ or services", key="rt_page_q")
    pv = pages_df[pages_df["page"].str.contains(q.strip(), case=False, regex=False)] if q.strip() else pages_df
    sel = st.dataframe(
        pv[["page", "keywords", "keywords_change", "top3", "top10", "position", "change", "clicks", "impressions",
            "ctr"]],
        hide_index=True, width="stretch", height=min(60 + 35 * len(pv), 460), on_select="rerun",
        selection_mode="single-row", key="rt_pages_table",
        column_config={
            "page": st.column_config.LinkColumn("Page", width="large"),
            "keywords": st.column_config.NumberColumn("Keywords", help="Searches this page showed up for."),
            "keywords_change": st.column_config.NumberColumn("± Keywords", format="%+d"),
            "top3": st.column_config.NumberColumn("Top 3"),
            "top10": st.column_config.NumberColumn("Top 10"),
            "position": st.column_config.NumberColumn("Avg. position", format="%.1f",
                                                      help="Weighted by impressions. Lower is better."),
            "change": st.column_config.NumberColumn(f"Change ({window}d)", format="%+.1f",
                                                    help="Positive means the page moved up."),
            "clicks": st.column_config.NumberColumn("Clicks"),
            "impressions": st.column_config.NumberColumn("Impr."),
            "ctr": st.column_config.NumberColumn("CTR", format="percent")})
    st.download_button("Download pages (CSV)", pv.to_csv(index=False), "pages_rankings.csv")

    rows = sel.selection.rows if sel and getattr(sel, "selection", None) else []
    options = pv["page"].tolist()
    chosen = options[rows[0]] if rows else None
    chosen = st.selectbox("Keywords for page", options, index=options.index(chosen) if chosen in options else 0,
                          help="Or click a row in the table above.", key="rt_page_pick")
    with st.spinner("Loading this page's keywords..."):
        try:
            kw, kw_daily = rt.page_keywords(site, chosen, window, dev_f, country_f)
        except Exception as e:
            st.error(str(e))
            st.stop()
    if kw.empty:
        st.info("No keywords for this page in the last 90 days.")
        st.stop()
    tracked_now = {t["keyword"] for t in rt.load_tracked(site)}
    kw["tracked"] = kw["keyword"].isin(tracked_now)
    ui.section(f"Keywords for this page ({len(kw)})", chosen)
    st.dataframe(
        kw.sort_values("impressions_28d", ascending=False)[
            ["keyword", "position", "change", "change_28d", "best", "trend", "clicks_28d", "impressions_28d",
             "tracked"]],
        hide_index=True, width="stretch", height=min(60 + 35 * len(kw), 520),
        column_config={
            "position": st.column_config.NumberColumn("Position", format="%.1f"),
            "change": st.column_config.NumberColumn(f"Change ({window}d)", format="%+.1f"),
            "change_28d": st.column_config.NumberColumn("Change (28d)", format="%+.1f"),
            "best": st.column_config.NumberColumn("Best (90d)", format="%.1f"),
            "trend": st.column_config.LineChartColumn("Last 90 days", y_min=1, help="Lower is better."),
            "clicks_28d": st.column_config.NumberColumn("Clicks (28d)"),
            "impressions_28d": st.column_config.NumberColumn("Impr. (28d)"),
            "tracked": st.column_config.CheckboxColumn("Tracked")})
    untracked = kw[~kw["tracked"]].sort_values("impressions_28d", ascending=False)["keyword"].tolist()
    t1, t2 = st.columns([3, 1])
    add = t1.multiselect("Add to tracked keywords", untracked, key="rt_page_add")
    if t2.button("Track selected", disabled=not add, key="rt_page_track"):
        rt.save_keywords(site, add, "", clients.active_id())
        st.toast(f"Tracking {len(add)} more keyword(s).")
        st.rerun()
    st.download_button("Download keywords (CSV)", kw.drop(columns=["trend"]).to_csv(index=False),
                       "page_keywords.csv")
    st.caption("Positions are Google's average positions from Search Console, counted on days this page showed "
               "for the search.")
    st.stop()

tracked = rt.load_tracked(site)
keywords = [t["keyword"] for t in tracked]
tags = {t["keyword"]: t["tag"] for t in tracked}

# ---------------------------------------------------------------- manage keywords
with st.expander(f"Tracked keywords ({len(keywords)})" + ("" if keywords else ": add some to start"),
                 expanded=not keywords):
    a, b = st.columns([3, 1])
    with a.form("add_kw", clear_on_submit=True, border=False):
        new = st.text_area("Add keywords (one per line)", height=100, placeholder="seo services manila\nseo audit")
        tag = st.text_input("Tag (optional)", placeholder="e.g. services, blog, brand")
        if st.form_submit_button("Track these", type="primary", icon=":material/add:"):
            words = [w.strip() for w in new.splitlines() if w.strip()]
            if words:
                rt.save_keywords(site, words, tag.strip(), clients.active_id())
                st.rerun()
    with b:
        st.caption("Suggestions: your searches with the most impressions that you don't track yet.")
        try:
            sug = rt.suggest(site, keywords, 15)
        except Exception:
            sug = pd.DataFrame()
        if not sug.empty:
            pick = st.multiselect("Suggested", sug["query"].tolist(), label_visibility="collapsed")
            if st.button("Track selected", disabled=not pick):
                rt.save_keywords(site, pick, "", clients.active_id())
                st.rerun()
    if keywords:
        drop = st.multiselect("Stop tracking", keywords)
        if st.button("Remove selected", disabled=not drop):
            rt.save_keywords(site, drop, removed=True)
            st.rerun()

if not keywords:
    st.info("Add keywords above, or pick from the suggestions. Results appear straight away, with up to 90 days of "
            "history, because Search Console already has the data.")
    st.stop()

# ---------------------------------------------------------------- results
with st.spinner("Reading Search Console..."):
    try:
        df = rt.daily(site, keywords, 90, dev_f, country_f)
        pages = rt.landing_pages(site, keywords)
    except Exception as e:
        st.error(str(e))
        st.stop()
table = rt.summary(df, keywords, window)
table["tag"] = table["keyword"].map(tags).fillna("")
table["ranking page"] = table["keyword"].str.lower().map(pages).fillna("")
table["group"] = table["position"].map(rt.bucket)

up = int((table["change"] > 0.5).sum())
down = int((table["change"] < -0.5).sum())
ui.section("Overview", f"{site} · positions over the last {window} days vs the {window} before · "
           f"{rt.range_label(df)}")
counts = table["group"].value_counts()
ui.kpi_row([
    {"label": "Top 3", "value": int(counts.get("Top 3", 0)), "tone": "good", "note": f"of {len(table)} keywords"},
    {"label": "Top 10", "value": int(counts.get("Top 3", 0) + counts.get("4-10", 0)), "tone": "info",
     "note": "page one"},
    {"label": "Moved up", "value": up, "tone": "good", "note": f"vs previous {window} days"},
    {"label": "Moved down", "value": down, "tone": "bad" if down else "neutral", "note": f"vs previous {window} days"},
])

f1, f2 = st.columns([1, 2])
tag_pick = f1.multiselect("Tag", sorted({t for t in table["tag"] if t}))
show = f2.segmented_control("Show", ["All", "Moved up", "Moved down", "Top 10", "Not seen"], default="All") or "All"
view = table.copy()
if tag_pick:
    view = view[view["tag"].isin(tag_pick)]
view = {"Moved up": view[view["change"] > 0.5], "Moved down": view[view["change"] < -0.5],
        "Top 10": view[view["position"] <= 10.5], "Not seen": view[view["position"].isna()]}.get(show, view)
st.dataframe(
    view.sort_values("position", na_position="last")[
        ["keyword", "position", "change", "change_28d", "best", "trend", "clicks_28d", "impressions_28d", "tag",
         "ranking page"]],
    hide_index=True, width="stretch", height=min(60 + 35 * len(view), 640),
    column_config={
        "position": st.column_config.NumberColumn("Position", format="%.1f"),
        "change": st.column_config.NumberColumn(f"Change ({window}d)", format="%+.1f",
                                                help="Positive means the keyword moved up."),
        "change_28d": st.column_config.NumberColumn("Change (28d)", format="%+.1f"),
        "best": st.column_config.NumberColumn("Best (90d)", format="%.1f"),
        "trend": st.column_config.LineChartColumn("Last 90 days", y_min=1, help="Lower is better."),
        "clicks_28d": st.column_config.NumberColumn("Clicks (28d)"),
        "impressions_28d": st.column_config.NumberColumn("Impr. (28d)"),
        "ranking page": st.column_config.LinkColumn("Ranking page")})
st.caption("Position is Google's average position on days your site appeared for the search. Blank means it didn't "
           "appear in the period. The trend line is drawn upside down from a normal rank chart: lower is better.")
st.download_button("Download (CSV)", view.drop(columns=["trend"]).to_csv(index=False), "rank_tracker.csv")

ui.section("Position history")
pick = st.multiselect("Keywords", keywords, default=table.sort_values("impressions_28d", ascending=False)
                      ["keyword"].head(5).tolist())
if pick:
    hist = df[df["query"].isin([p.lower() for p in pick])]
    if hist.empty:
        st.info("No data for these keywords.")
    else:
        import altair as alt
        chart = alt.Chart(hist).mark_line(point=True).encode(
            x=alt.X("date:T", title=None), y=alt.Y("position:Q", scale=alt.Scale(reverse=True), title="position"),
            color=alt.Color("query:N", title=None), tooltip=["date:T", "query", alt.Tooltip("position:Q", format=".1f"),
                                                             "clicks", "impressions"])
        st.altair_chart(chart.properties(height=320), width="stretch")
