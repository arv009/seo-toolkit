import hashlib
from datetime import date, datetime

import pandas as pd
import streamlit as st

import ai_check
import ai_platforms
import ui
from seo_utils import _secret, append_history, history_location, load_history

ui.header("AI Visibility", "Track how often AI assistants mention your brand compared with competitors. Claude "
          "can answer your prompts automatically (with web search); for ChatGPT, Gemini and Perplexity, run each "
          "prompt and tick which brands the answer cited. Save each audit to follow the trend.", eyebrow="AI search")

PLATFORMS = ["ChatGPT", "Claude", "Gemini", "Perplexity", "Google AI Overview"]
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

tab_audit, tab_trend = st.tabs(["New audit", "History & trends"])
if "ai_saved" in st.session_state:
    st.toast(st.session_state.pop("ai_saved"), icon=":material/check_circle:")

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
            ui.section(f"{who}: citation rate over time")
        else:
            t = hist.groupby(["audit_date", "entity"])["cited"].mean().unstack("entity")
            ui.section("Citation rate over time, all platforms")
        st.line_chart(t, y_label="citation rate")

        audits = (hist.groupby(["audit_id", "audit_date"])
                  .agg(prompts=("prompt", "nunique"), platforms=("platform", "nunique"))
                  .reset_index().sort_values("audit_date", ascending=False))
        brand_rate = hist[hist["role"] == "brand"].groupby("audit_id")["cited"].mean().rename("your_citation_rate")
        audits = audits.join(brand_rate, on="audit_id")
        ui.section("Saved audits")
        st.dataframe(audits, hide_index=True, width="stretch", column_config={"your_citation_rate": PCT})
        st.download_button("Download full history (CSV)", hist.to_csv(index=False), HISTORY_FILE)
        st.caption(f"Saved in: {history_location(HISTORY_FILE)}")

# ================================================================ NEW AUDIT
with tab_audit:
    ui.section("1. Brands and prompts")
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
        platforms = st.multiselect("Platforms checked", PLATFORMS, default=[p for p in PLATFORMS if p != "Google AI Overview"
                                                                             or ai_platforms.connected(p)])

    if not brand or not prompts or not platforms:
        st.info("Add your brand, at least one prompt and one platform to start.")
        st.stop()

    brands = [brand] + competitors
    sig = hashlib.md5("|".join(brands + prompts + platforms).encode()).hexdigest()[:8]
    auto_key = f"ai_auto_{sig}"

    auto_able = [p for p in platforms if p == "Claude" or ai_platforms.connected(p)]
    manual_only = [p for p in platforms if p not in auto_able]
    ui.section("2. Run automatically", "Optional. Each AI answers your prompts the way it would for a customer, "
               "searching the web, and the app ticks the brands each answer mentions.")
    with ui.card():
        if not auto_able:
            st.caption("Connect AI platforms in Settings → AI platforms & data to run prompts automatically.")
        else:
            pick = st.pills("Run on", auto_able, selection_mode="multi", default=auto_able, key=f"ai_pick_{sig}")
            a, b = st.columns([2.2, 1], vertical_alignment="bottom")
            model = ai_check.MODEL
            a.caption("Uses each platform's cheapest model with web search: Claude Haiku 5.5, ChatGPT "
                      f"{ai_platforms.model('ChatGPT')}, Perplexity {ai_platforms.model('Perplexity')}, "
                      f"Gemini {ai_platforms.model('Gemini')}.")
            n_jobs = len(prompts) * len(pick or [])
            run = b.button(f"Run {n_jobs} answer{'s' if n_jobs != 1 else ''}", type="primary",
                           icon=":material/play_arrow:", width="stretch", disabled=not pick)
            st.caption("Uses your own keys from Settings and is billed to those accounts: roughly 1-2 US cents per "
                       "prompt per platform (mostly the web search fee), and 1 SerpApi search per prompt for "
                       "Google AI Overview. Answers vary from run to run, so compare trends rather than single runs."
                       + (f" Not connected, tick by hand: {', '.join(manual_only)}." if manual_only else ""))
            if run:
                from concurrent.futures import ThreadPoolExecutor
                api = None
                if "Claude" in pick:
                    key = _secret("ANTHROPIC_API_KEY")
                    if key:
                        import anthropic
                        api = anthropic.Anthropic(api_key=key)

                def one(job):
                    platform, prompt = job
                    if platform != "Claude":
                        return platform, prompt, ai_platforms.ask(platform, prompt)
                    if api is None:
                        return platform, prompt, {"error": "Add your Anthropic API key on the Settings page."}
                    import anthropic
                    try:
                        res = ai_check.ask(api, model, prompt)
                        if res["stop_reason"] == "refusal":
                            return platform, prompt, {"error": "Claude declined to answer this prompt."}
                        return platform, prompt, {**res, "error": None}
                    except anthropic.AuthenticationError:
                        return platform, prompt, {"error": "Your Anthropic key was rejected. Update it in Settings."}
                    except anthropic.RateLimitError:
                        return platform, prompt, {"error": "Anthropic rate limit reached. Try again in a minute."}
                    except anthropic.APIStatusError as e:
                        return platform, prompt, {"error": f"Anthropic API error ({e.status_code})."}
                    except anthropic.APIConnectionError:
                        return platform, prompt, {"error": "Couldn't reach the Anthropic API."}

                jobs = [(pl, pr) for pl in pick for pr in prompts]
                bar = st.progress(0.0, text="Asking the AI platforms...")
                prev = st.session_state.get(auto_key) or {"results": {}, "errors": []}
                results = {k: v for k, v in prev["results"].items() if k not in pick}
                errors = []
                with ThreadPoolExecutor(max_workers=4) as pool:
                    for n, (platform, prompt, res) in enumerate(pool.map(one, jobs), 1):
                        bar.progress(n / len(jobs), text=f"Answered {n} of {len(jobs)}")
                        if res.get("error"):
                            errors.append(f"{platform} · {prompt}: {res['error']}")
                        else:
                            results.setdefault(platform, {})[prompt] = res
                bar.empty()
                st.session_state[auto_key] = {"model": model, "results": results, "errors": errors,
                                              "run": datetime.now().strftime("%H%M%S")}
    auto = st.session_state.get(auto_key)
    if auto:
        for err in auto["errors"][:12]:
            st.warning(err)
        for platform, answers in auto["results"].items():
            with st.expander(f"{platform} answers ({len(answers)})"):
                for prompt, res in answers.items():
                    if platform == "Google AI Overview" and not res.get("shown"):
                        st.markdown(f"**{prompt}**  \nGoogle showed no AI Overview for this search.")
                        st.divider()
                        continue
                    named = [b for b in brands if ai_check.mentions(b, res["text"], res["sources"])]
                    st.markdown(f"**{prompt}**  \nMentions: {', '.join(named) or 'none of your brands'}")
                    st.markdown(res["text"][:3000] + (" ..." if len(res["text"]) > 3000 else ""))
                    if res["sources"]:
                        st.caption("Cited: " + " · ".join(res["sources"][:8]))
                    st.divider()

    ui.section("3. Tick the brands each answer cited" if auto else "2. Tick the brands each answer cited")
    st.caption("One row per prompt and platform. Tick a brand if the AI's answer mentioned or recommended it.")

    def preset(p, pl, b):
        res = auto["results"].get(pl, {}).get(p) if auto else None
        return bool(res and ai_check.mentions(b, res["text"], res["sources"]))

    grid = pd.DataFrame([{"prompt": p, "platform": pl, **{b: preset(p, pl, b) for b in brands}}
                         for p in prompts for pl in platforms])
    if auto:
        st.caption("Rows from the automatic run are filled in; check them and fix any the app got wrong.")
    # A new key whenever brands/prompts/platforms change or Claude runs again, so the grid resets cleanly.
    edited = st.data_editor(
        grid, key=f"grid_{sig}_{auto['run'] if auto else 'manual'}", hide_index=True, width="stretch", disabled=["prompt", "platform"],
        height=min(38 + 35 * len(grid), 600),
        column_config={"prompt": st.column_config.TextColumn(width="medium"),
                       **{b: st.column_config.CheckboxColumn(b + (" (you)" if b == brand else "")) for b in brands}})

    # ---------- results
    ui.section("4. Results" if auto else "3. Results")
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
        ui.section("Citation rate by platform")
        chart = rate.reset_index().melt(id_vars="platform", var_name="brand", value_name="citation_rate")
        st.bar_chart(chart, x="platform", y="citation_rate", color="brand", stack=False)
    with b:
        ui.section("Share of voice", "all citations")
        sov = long[long["cited"]].groupby("entity").size().reindex(brands, fill_value=0)
        total = sov.sum()
        sov_df = pd.DataFrame({"brand": sov.index, "citations": sov.values,
                               "share": (sov / total).values if total else 0.0})
        st.dataframe(sov_df, hide_index=True, width="stretch", column_config={"share": PCT})

    ui.section("Citation rate table")
    st.dataframe(rate.reset_index(), hide_index=True, width="stretch",
                 column_config={b: PCT for b in brands})

    # ---------- lost prompts
    ui.section("Lost prompts")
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
    if st.button("Save this audit", type="primary", icon=":material/save:"):
        audit_id = datetime.now().strftime("%Y%m%d-%H%M%S")
        role = {b: ("brand" if b == brand else "competitor") for b in brands}
        rows = [{"audit_id": audit_id, "audit_date": audit_date.isoformat(), "prompt": r.prompt,
                 "platform": r.platform, "entity": r.entity, "role": role[r.entity], "cited": int(r.cited),
                 "method": ("auto" + (f" ({auto['model']})" if r.platform == "Claude" else ""))
                           if auto and r.prompt in auto["results"].get(r.platform, {}) else "manual"}
                for r in long.itertuples()]
        path = append_history(HISTORY_FILE, rows)
        st.session_state["ai_saved"] = f"Saved {len(prompts)} prompts × {len(platforms)} platforms to {path}."
        st.rerun()
