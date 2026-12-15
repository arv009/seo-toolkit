import pandas as pd
import streamlit as st

import clients
import gsc
import rank_tracker as rt
import ui

ui.header("Rank Tracker", "Track your keywords' Google positions every day from your own Search Console data. Free "
          "and unlimited: no credits, no daily limits.", eyebrow="Search performance")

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
        df = rt.daily(site, keywords, 90, None if device == "All" else device.upper(),
                      country.strip().lower() or None)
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
