import streamlit as st

import action_plan as ap
import audits
import clients
import gsc
import ui
from seo_utils import _secret

ui.header("What to Fix First", "Claude reads your latest site audit, Search Console and Core Web Vitals, then writes "
          "a short, prioritised to-do list in plain language.", eyebrow="Action plan")

client = clients.active()
default = (client or {}).get("site") or st.session_state.get("history_site", "")
c1, c2 = st.columns([2, 1])
site = c1.text_input("Website", value=default, placeholder="https://example.com")
props = []
if gsc.is_connected():
    try:
        props = gsc.sites()
    except Exception:
        props = []
pick = gsc.default_site() if gsc.is_connected() else None
prop = c2.selectbox("Search Console property", ["(none)"] + props,
                    index=(props.index(pick) + 1) if pick in props else 0) if props else None
prop = None if prop in (None, "(none)") else prop

if not site.strip():
    st.info("Enter a website, or pick a client in the sidebar.")
    st.stop()
site = site.strip() if site.startswith("http") else "https://" + site.strip()

plan = ap.latest(site)
saved = audits.load_audits(site)

with ui.card():
    has = []
    if not saved.empty:
        has.append(f"site audit from {saved.iloc[-1].audit_date:%b %d}")
    if prop:
        has.append("Search Console (last 28 days)")
    st.markdown("**Based on:** " + (", ".join(has) + ", and Core Web Vitals if you've tested any pages."
                                    if has else "nothing yet."))
    if saved.empty:
        st.caption("Run a Site Audit first for the best plan. Without one, Claude only has Search Console data.")
    a, b = st.columns([2.2, 1], vertical_alignment="bottom")
    model = a.selectbox("Model", list(ap.MODELS), format_func=ap.MODELS.get)
    notes = st.text_input("Anything Claude should know? (optional)",
                          placeholder="e.g. We can't change the theme; the blog matters most; launching /pricing next month")
    go = b.button("Write new plan" if plan else "Write my plan", type="primary", icon=":material/auto_awesome:",
                  width="stretch", disabled=saved.empty and not prop)
    st.caption("Uses your own Anthropic key from Settings: about 2-6 US cents per plan on Opus.")
    if go:
        key = _secret("ANTHROPIC_API_KEY")
        if not key:
            st.error("Add your Anthropic API key on the Settings page first.")
        else:
            with st.spinner("Reading your data..."):
                data, used = ap.gather(site, prop)
            if not data:
                st.warning("There's no data for this site yet. Run a Site Audit or connect Search Console.")
            else:
                import anthropic
                with st.spinner("Claude is writing your plan (about a minute)..."):
                    try:
                        new = ap.generate(key, model, site, data, notes.strip())
                    except anthropic.AuthenticationError:
                        st.error("Your Anthropic key was rejected. Update it in Settings.")
                        new = None
                    except anthropic.RateLimitError:
                        st.error("Anthropic rate limit reached. Try again in a minute.")
                        new = None
                    except (anthropic.APIStatusError, anthropic.APIConnectionError):
                        st.error("Couldn't reach Claude. Try again.")
                        new = None
                    except (RuntimeError, ValueError) as e:
                        st.error(str(e) if isinstance(e, RuntimeError) else "Claude's answer couldn't be read. Try again.")
                        new = None
                if new:
                    new["done"] = []
                    ap.save(site, new, clients.active_id(), used)
                    st.rerun()

if not plan:
    st.stop()

done = set(plan.get("done", []))
tasks = plan.get("tasks", [])
ui.section(f"Your plan · {plan['created']:%b %d, %Y}", plan.get("summary", ""))
ui.kpi_row([
    {"label": "Tasks", "value": len(tasks), "tone": "info"},
    {"label": "Done", "value": len(done & set(range(len(tasks)))), "tone": "good"},
    {"label": "High impact", "value": sum(t["impact"] == "High" for t in tasks), "tone": "bad"},
    {"label": "Quick wins", "value": sum(t["impact"] != "Low" and t["effort"] == "Quick" for t in tasks),
     "tone": "warn", "note": "high/medium impact, quick to do"},
])

changed = False
for n, t in enumerate(tasks):
    with ui.card():
        top, tick = st.columns([6, 1], vertical_alignment="center")
        top.html(f'<div class="tk-row-title">{n + 1}. {ui.esc(t["title"])}</div><div style="margin-top:4px">'
                 + ui.badge(f"Impact: {t['impact']}", {"High": "bad", "Medium": "warn"}.get(t["impact"], "info"))
                 + " " + ui.badge(f"Effort: {t['effort']}", "neutral") + " " + ui.badge(t["category"], "info")
                 + "</div>")
        ok = tick.checkbox("Done", value=n in done, key=f"done_{n}_{int(plan['created'].timestamp())}")
        if ok != (n in done):
            done = done | {n} if ok else done - {n}
            changed = True
        st.markdown(t["why"])
        st.markdown("\n".join(f"- {s}" for s in t["steps"]))
        if t.get("pages"):
            st.caption("Pages: " + " · ".join(t["pages"][:5]))
if changed:
    plan = {k: v for k, v in plan.items() if k != "created"}
    plan["done"] = sorted(done)
    ap.save(site, plan, clients.active_id(), [])
    st.rerun()

st.download_button("Download plan (Markdown checklist)", ap.markdown(plan, site), "seo_action_plan.md",
                   icon=":material/download:")
