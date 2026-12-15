import streamlit as st

import pandas as pd
import backlinks as bl
import clients
import ui

ui.header("Backlinks", "See how your backlink profile compares with competitors, which sites link to them, and "
          "which of those don't link to you yet (link gap).", eyebrow="Competitor analysis")

if not bl.connected():
    st.info("Backlink data comes from DataForSEO, billed pay-as-you-go to your own account (about US$0.02-0.05 per "
            "lookup, no monthly plan). Add your DataForSEO API login on the Settings page to use this.",
            icon=":material/link:")
    st.page_link("pages/9_Settings.py", label="Open Settings", icon=":material/settings:")
    st.stop()

client = clients.active() or {}
with ui.card():
    a, b = st.columns([1, 2])
    mine = a.text_input("Your website", value=client.get("site", ""), placeholder="yoursite.com")
    comps_text = b.text_area("Competitors (one per line, up to 5)", height=100,
                             value="\n".join(client.get("competitors", [])),
                             placeholder="competitor1.com\ncompetitor2.com")
    comps = [c.strip() for c in comps_text.splitlines() if c.strip()][:5]
    go = st.button("Compare backlinks", type="primary", icon=":material/compare_arrows:",
                   disabled=not (mine.strip() and comps))
    st.caption(f"This run makes about {1 + len(comps)} summary lookups plus one link-gap lookup. Results are kept for "
               "a day, so opening them again is free.")

if go:
    if client and comps != client.get("competitors", []):
        clients.upsert({**client, "competitors": comps})
    st.session_state["bl_run"] = {"mine": mine.strip(), "comps": comps}

run = st.session_state.get("bl_run")
if not run:
    st.stop()
mine, comps = run["mine"], run["comps"]

try:
    with st.spinner("Getting backlink profiles..."):
        profiles = [bl.summary(d) for d in [mine] + comps]
except bl.BacklinkError as e:
    st.error(str(e))
    st.stop()

ui.section("Profiles side by side", "Domain rank is DataForSEO's 0-100 link authority score (like Ahrefs DR).")


table = pd.DataFrame(profiles)
table.insert(0, "", ["You"] + ["Competitor"] * len(comps))
st.dataframe(table[["", "domain", "rank", "referring_main_domains", "referring_domains", "backlinks", "dofollow_share",
                    "spam_score", "broken_backlinks"]],
             hide_index=True, width="stretch", column_config={
                 "rank": st.column_config.ProgressColumn("Domain rank", min_value=0, max_value=100, format="%d"),
                 "referring_main_domains": st.column_config.NumberColumn("Linking sites"),
                 "referring_domains": st.column_config.NumberColumn("Referring domains"),
                 "backlinks": st.column_config.NumberColumn("Backlinks"),
                 "dofollow_share": st.column_config.NumberColumn("Follow links", format="percent",
                                                                 help="Share of linking domains with followed links."),
                 "spam_score": st.column_config.NumberColumn("Spam score", help="0-100; higher is riskier."),
                 "broken_backlinks": st.column_config.NumberColumn("Broken backlinks",
                                                                   help="Links pointing at pages that error. "
                                                                        "Redirect them to win the value back.")})
you = profiles[0]
best = max(profiles[1:], key=lambda p: p.get("referring_main_domains") or 0)
if (you.get("referring_main_domains") or 0) < (best.get("referring_main_domains") or 0):
    st.caption(f"{best['domain']} has {best['referring_main_domains']:,} linking sites vs your "
               f"{you.get('referring_main_domains') or 0:,}. The link gap below lists the easiest ones to target.")

tab_gap, tab_ref, tab_anchor = st.tabs(["Link gap", "Referring domains", "Anchor text"])
with tab_gap:
    mode = st.radio("Show sites that link to", ["at least one competitor", "every competitor"], horizontal=True,
                    disabled=len(comps) < 2)
    try:
        with st.spinner("Finding the gap..."):
            gap = bl.link_gap(comps, mine, "all" if mode == "every competitor" else "partial")
    except bl.BacklinkError as e:
        st.error(str(e))
        gap = pd.DataFrame()
    if gap.empty:
        st.info("No gap found: every site linking to these competitors links to you too (or they have few links).")
    else:
        min_rank = st.slider("Minimum domain rank", 0, 100, 10)
        view = gap[gap["rank"] >= min_rank].sort_values(["links to", "rank"], ascending=False)
        st.caption(f"{len(view)} sites link to your competitors but not to you. Sites linking to several "
                   "competitors are the warmest prospects: they already link out in your niche.")
        st.dataframe(view, hide_index=True, width="stretch", height=min(60 + 35 * len(view), 620),
                     column_config={"rank": st.column_config.ProgressColumn("Domain rank", min_value=0, max_value=100,
                                                                            format="%d"),
                                    "links to": st.column_config.NumberColumn("Competitors linked",
                                                                              help="How many of your competitors "
                                                                                   "this site links to.")})
        st.download_button("Download prospects (CSV)", view.to_csv(index=False), "link_gap.csv")

with tab_ref:
    who = st.selectbox("Site", [mine] + comps, key="ref_site")
    try:
        with st.spinner("Loading..."):
            ref = bl.referring_domains(who)
    except bl.BacklinkError as e:
        st.error(str(e))
        ref = pd.DataFrame()
    if not ref.empty:
        st.dataframe(ref, hide_index=True, width="stretch", height=480,
                     column_config={"rank": st.column_config.ProgressColumn("Domain rank", min_value=0, max_value=100,
                                                                            format="%d")})
        st.download_button("Download (CSV)", ref.to_csv(index=False), f"referring_domains_{who}.csv")
    st.caption("Top 200 linking domains by authority.")

with tab_anchor:
    who = st.selectbox("Site", [mine] + comps, key="anchor_site")
    try:
        with st.spinner("Loading..."):
            anc = bl.anchors(who)
    except bl.BacklinkError as e:
        st.error(str(e))
        anc = pd.DataFrame()
    if not anc.empty:
        st.dataframe(anc, hide_index=True, width="stretch", height=480)
    st.caption("The words other sites use when they link. A natural profile is mostly brand name and URLs; lots of "
               "exact-match keywords can look manipulative to Google.")
