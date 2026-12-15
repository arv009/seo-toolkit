import hashlib
from datetime import date, datetime

import pandas as pd
import streamlit as st

from seo_utils import append_history, history_location, load_history

st.set_page_config(page_title="AI Visibility Tracker", page_icon="🤖", layout="wide")
st.title("🤖 AI Visibility Tracker")
st.caption("Track how often AI assistants cite your brand compared with competitors. Run each prompt in "
           "ChatGPT, Claude, Gemini and Perplexity, tick which brands the answer mentioned, then save the audit "
           "to follow the trend over time.")

PLATFORMS = ["ChatGPT", "Claude", "Gemini", "Perplexity"]
HISTORY_FILE = "ai_visibility_history.csv"
PCT = st.column_config.NumberColumn(format="percent")

hist = load_history(HISTORY_FILE)

# Pre-fill the setup from the most recent saved audit, so monthly re-checks are quick.
last = {}
if not hist.empty:
    latest = hist[hist["audit_id"] == hist["audit_id"].iloc[-1]]
    last = {
        "brand": latest.loc[latest["role"] == "brand", "entity"].iloc[0] if (latest["role"] == "brand").any() else "",
        "competitors": list(dict.fromkeys(latest.loc[latest["role"] == "competitor", "entity"])),
        "prompts": list(dict.fromkeys(latest["prompt"])),
    }

tab_audit, tab_trend = st.tabs(["📝 New audit", "📈 History & trends"])
if "ai_saved" in st.session_state:
    st.toast(st.session_state.pop("ai_saved"), icon="✅")

# ================================================================ HISTORY
# Rendered before the audit tab because that tab stops early until the form is filled in.
with tab_trend:
    if hist.empty:
        st.info("No saved audits yet. Save an audit on the first tab, then repeat it regularly (e.g. monthly) "
                "to see the trend.")
    else:
        hist = hist.assign(audit_date=pd.to_datetime(hist["audit_date"]))
        entities = list(dict.fromkeys(hist.loc[hist["role"] == "brand", "entity"].tolist()
                                      + hist.loc[hist["role"] == "competitor", "entity"].tolist()))
        c1, c2 = st.columns(2)
        who = c1.selectbox("Brand", entities)
        view = c2.radio("Show", ["By platform", "Compare brands"], horizontal=True)

        if view == "By platform":
            t = (hist[hist["entity"] == who].groupby(["audit_date", "platform"])["cited"].mean()
                 .unstack("platform"))
            t["All platforms"] = hist[hist["entity"] == who].groupby("audit_date")["cited"].mean()
            st.markdown(f"**{who}: citation rate over time**")
        else:
            t = hist.groupby(["audit_date", "entity"])["cited"].mean().unstack("entity")
            st.markdown("**Citation rate over time, all platforms**")
        st.line_chart(t, y_label="citation rate")

        audits = (hist.groupby(["audit_id", "audit_date"])
                  .agg(prompts=("prompt", "nunique"), platforms=("platform", "nunique"))
                  .reset_index().sort_values("audit_date", ascending=False))
        brand_rate = hist[hist["role"] == "brand"].groupby("audit_id")["cited"].mean().rename("your_citation_rate")
        audits = audits.join(brand_rate, on="audit_id")
        st.markdown("**Saved audits**")
        st.dataframe(audits, hide_index=True, width="stretch", column_config={"your_citation_rate": PCT})
        st.download_button("Download full history (CSV)", hist.to_csv(index=False), HISTORY_FILE)
        st.caption(f"Saved in: {history_location(HISTORY_FILE)}")

# ================================================================ NEW AUDIT
with tab_audit:
    st.subheader("1. Brands and prompts")
    if last:
        st.caption("Pre-filled from your last saved audit.")
    c1, c2 = st.columns([1, 2])
    with c1:
        brand = st.text_input("Your brand", value=last.get("brand", ""), placeholder="e.g. Acme SEO").strip()
        comp_defaults = last.get("competitors", []) + [""] * 4
        competitors = [st.text_input(f"Competitor {i + 1}", value=comp_defaults[i], key=f"comp{i}").strip()
                       for i in range(4)]
        competitors = [c for c in dict.fromkeys(competitors) if c and c.lower() != brand.lower()]
        audit_date = st.date_input("Audit date", value=date.today())
    with c2:
        prompts_text = st.text_area(
            "Prompts (one per line): questions your customers would ask an AI assistant",
            value="\n".join(last.get("prompts", [])), height=230,
            placeholder="What is the best SEO agency for small businesses?\n"
                        "Which tools can audit my website's SEO?\nAcme SEO vs Rival Co: which is better?")
        prompts = list(dict.fromkeys(p.strip() for p in prompts_text.splitlines() if p.strip()))
        platforms = st.multiselect("Platforms checked", PLATFORMS, default=PLATFORMS)

    if not brand or not prompts or not platforms:
        st.info("Add your brand, at least one prompt and one platform to start.")
        st.stop()

    brands = [brand] + competitors
    st.subheader("2. Tick the brands each answer cited")
    st.caption("One row per prompt and platform. Tick a brand if the AI's answer mentioned or recommended it.")

    grid = pd.DataFrame([{"prompt": p, "platform": pl, **{b: False for b in brands}}
                         for p in prompts for pl in platforms])
    # A new key whenever brands/prompts/platforms change, so the grid resets cleanly.
    sig = hashlib.md5("|".join(brands + prompts + platforms).encode()).hexdigest()[:8]
    edited = st.data_editor(
        grid, key=f"grid_{sig}", hide_index=True, width="stretch", disabled=["prompt", "platform"],
        height=min(38 + 35 * len(grid), 600),
        column_config={"prompt": st.column_config.TextColumn(width="medium"),
                       **{b: st.column_config.CheckboxColumn(("⭐ " if b == brand else "") + b) for b in brands}})

    # ---------- results
    st.subheader("3. Results")
    long = edited.melt(id_vars=["prompt", "platform"], value_vars=brands, var_name="entity", value_name="cited")
    long["cited"] = long["cited"].astype(bool)

    rate = long.groupby(["platform", "entity"])["cited"].mean().unstack("entity")[brands]
    mine = rate[brand]
    cols = st.columns(len(platforms) + 1)
    cols[0].metric(f"{brand}: overall", f"{long[long['entity'] == brand]['cited'].mean():.0%}")
    for col, pl in zip(cols[1:], platforms):
        best_comp = rate.loc[pl, competitors].max() if competitors else None
        col.metric(pl, f"{mine[pl]:.0%}",
                   f"{mine[pl] - best_comp:+.0%} vs top competitor" if best_comp is not None else None)

    a, b = st.columns([3, 2])
    with a:
        st.markdown("**Citation rate by platform**")
        chart = rate.reset_index().melt(id_vars="platform", var_name="brand", value_name="citation_rate")
        st.bar_chart(chart, x="platform", y="citation_rate", color="brand", stack=False)
    with b:
        st.markdown("**Share of voice** (all citations)")
        sov = long[long["cited"]].groupby("entity").size().reindex(brands, fill_value=0)
        total = sov.sum()
        sov_df = pd.DataFrame({"brand": sov.index, "citations": sov.values,
                               "share": (sov / total).values if total else 0.0})
        st.dataframe(sov_df, hide_index=True, width="stretch", column_config={"share": PCT})

    st.markdown("**Citation rate table**")
    st.dataframe(rate.reset_index(), hide_index=True, width="stretch",
                 column_config={b: PCT for b in brands})

    # ---------- lost prompts
    st.markdown("#### 🔻 Lost prompts")
    st.caption("Answers where a competitor was cited and you weren't: the content gaps to work on first.")
    wide = edited.copy()
    lost = wide[~wide[brand] & wide[competitors].any(axis=1)] if competitors else wide.iloc[0:0]
    if lost.empty:
        st.success("No lost prompts: wherever a competitor was cited, you were too.")
    else:
        lost = lost.assign(cited_instead=lost[competitors].apply(lambda r: ", ".join(c for c in competitors if r[c]),
                                                                 axis=1))[["prompt", "platform", "cited_instead"]]
        st.dataframe(lost, hide_index=True, width="stretch")
        st.download_button("Download lost prompts (CSV)", lost.to_csv(index=False), "ai_lost_prompts.csv")
    nobody = wide[~wide[brands].any(axis=1)]
    if not nobody.empty:
        with st.expander(f"Answers that cited none of these brands ({len(nobody)})"):
            st.dataframe(nobody[["prompt", "platform"]], hide_index=True, width="stretch")

    # ---------- save
    st.divider()
    if st.button("💾 Save this audit", type="primary"):
        audit_id = datetime.now().strftime("%Y%m%d-%H%M%S")
        role = {b: ("brand" if b == brand else "competitor") for b in brands}
        rows = [{"audit_id": audit_id, "audit_date": audit_date.isoformat(), "prompt": r.prompt,
                 "platform": r.platform, "entity": r.entity, "role": role[r.entity], "cited": int(r.cited)}
                for r in long.itertuples()]
        path = append_history(HISTORY_FILE, rows)
        st.session_state["ai_saved"] = f"Saved {len(prompts)} prompts × {len(platforms)} platforms to {path}."
        st.rerun()
