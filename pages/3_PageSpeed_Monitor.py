import os
from datetime import datetime

import pandas as pd
import requests
import streamlit as st

import ui
from seo_utils import append_history, history_location, load_history, normalize_url

ui.header("PageSpeed", "Google PageSpeed Insights scores and Core Web Vitals for mobile and desktop. "
          "Every run is saved so you can track the trend.", eyebrow="Site analysis")

API = "https://www.googleapis.com/pagespeedonline/v5/runPagespeed"
HISTORY_FILE = "pagespeed_history.csv"
CATEGORIES = ["performance", "seo", "accessibility", "best-practices"]


def default_key() -> str:
    try:
        key = st.secrets.get("PAGESPEED_API_KEY", "")
    except Exception:
        key = ""
    return key or os.environ.get("PAGESPEED_API_KEY", "")


with st.expander("Google API key", expanded=not default_key()):
    st.write("PageSpeed works without a key, but Google throttles keyless requests heavily. "
             "Get a free key at **Google Cloud Console → APIs & Services → Credentials**, and enable the "
             "*PageSpeed Insights API*. Paste it here, or set `PAGESPEED_API_KEY` in your environment "
             "or in `.streamlit/secrets.toml`.")
    api_key = st.text_input("API key", value=default_key(), type="password")


def run_psi(url: str, strategy: str, key: str) -> dict:
    params = [("url", url), ("strategy", strategy)] + [("category", c) for c in CATEGORIES]
    if key:
        params.append(("key", key))
    r = requests.get(API, params=params, timeout=120)
    if r.status_code != 200:
        try:
            msg = r.json()["error"]["message"]
        except Exception:
            msg = r.text[:300]
        raise RuntimeError(f"{r.status_code}: {msg}")
    return r.json()


def summarize(url: str, strategy: str, j: dict) -> tuple[dict, list[dict]]:
    lh = j["lighthouseResult"]
    cats = lh["categories"]
    audits = lh["audits"]

    def num(audit_id, scale=1.0):
        v = audits.get(audit_id, {}).get("numericValue")
        return round(v * scale, 3) if v is not None else None

    field = j.get("loadingExperience", {}).get("metrics", {})

    def fp(metric):
        return field.get(metric, {}).get("percentile")

    row = {
        "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M"),
        "url": url,
        "strategy": strategy,
        **{c: round(cats[c]["score"] * 100) if cats.get(c, {}).get("score") is not None else None
           for c in CATEGORIES},
        "lab_lcp_s": num("largest-contentful-paint", 0.001),
        "lab_cls": num("cumulative-layout-shift"),
        "lab_tbt_ms": num("total-blocking-time"),
        "lab_fcp_s": num("first-contentful-paint", 0.001),
        "lab_speed_index_s": num("speed-index", 0.001),
        "field_lcp_s": round(fp("LARGEST_CONTENTFUL_PAINT_MS") / 1000, 2) if fp("LARGEST_CONTENTFUL_PAINT_MS") else None,
        "field_inp_ms": fp("INTERACTION_TO_NEXT_PAINT"),
        "field_cls": round(fp("CUMULATIVE_LAYOUT_SHIFT_SCORE") / 100, 3) if fp("CUMULATIVE_LAYOUT_SHIFT_SCORE") is not None else None,
        "cwv_assessment": j.get("loadingExperience", {}).get("overall_category", "No field data"),
    }

    opps = []
    for a in audits.values():
        d = a.get("details") or {}
        savings = d.get("overallSavingsMs") or 0
        if (a.get("score") is not None and a["score"] < 0.9 and savings > 0):
            opps.append({"opportunity": a.get("title"), "est_savings_s": round(savings / 1000, 2),
                         "detail": a.get("displayValue", "")})
    opps.sort(key=lambda o: -o["est_savings_s"])
    return row, opps


def vital_tone(value, good, poor) -> str:
    """Core Web Vitals rating: good / needs improvement / poor."""
    if value is None or pd.isna(value):
        return "neutral"
    return "good" if value <= good else "warn" if value <= poor else "bad"


def fmt(value, pattern, missing="–"):
    return missing if value is None or pd.isna(value) else pattern.format(value)


tab_run, tab_hist = st.tabs(["Run a test", "History & trends"])

with tab_run:
    auto_url = st.session_state.pop("autorun_url", "")
    with st.form("psi_form"):
        c1, c2 = st.columns([3, 1])
        urls_in = c1.text_area("URLs (one per line)", value=auto_url, height=110,
                               placeholder="https://example.com\nhttps://example.com/pricing")
        strategies = c2.multiselect("Device", ["mobile", "desktop"], default=["mobile"])
        go = c2.form_submit_button("Run test", type="primary", width="stretch")
    go = go or bool(auto_url)

    if go:
        urls = [normalize_url(u) for u in urls_in.splitlines() if u.strip()]
        if not urls or not strategies:
            st.warning("Add at least one URL and one device.")
            st.stop()
        rows, all_opps, errors = [], {}, []
        jobs = [(u, s) for u in urls for s in strategies]
        bar = st.progress(0.0)
        for i, (u, s) in enumerate(jobs, 1):
            bar.progress((i - 1) / len(jobs), text=f"Testing {u} ({s}). Each test takes 20–60 seconds…")
            try:
                row, opps = summarize(u, s, run_psi(u, s, api_key))
                rows.append(row)
                all_opps[(u, s)] = opps
            except Exception as e:
                errors.append(f"{u} ({s}): {e}")
        bar.empty()
        if rows:
            append_history(HISTORY_FILE, rows)
        st.session_state["psi"] = (rows, all_opps, errors)

    if "psi" in st.session_state:
        rows, all_opps, errors = st.session_state["psi"]
        for e in errors:
            st.error(e)
            if "429" in e or "Quota" in e:
                st.caption("Google is rate-limiting keyless requests. Add an API key above.")
        for row in rows:
            with ui.card():
                st.html(f'<div style="display:flex;gap:10px;align-items:center">'
                        f'<span class="tk-row-title" style="font-size:1.1rem">{ui.esc(row["url"])}</span>'
                        f'{ui.badge(row["strategy"].title(), "accent")}</div>')
                c = st.columns(4)
                for col, cat in zip(c, CATEGORIES):
                    with col:
                        ui.gauge(row[cat], cat.replace("-", " ").title(), size=150)
                ui.section("Core Web Vitals: real users",
                           "Field data from Chrome users over the last 28 days. Assessment: "
                           + str(row["cwv_assessment"]).replace("_", " ").title())
                ui.kpi_row([
                    {"label": "Largest Contentful Paint", "value": fmt(row["field_lcp_s"], "{} s"),
                     "tone": vital_tone(row["field_lcp_s"], 2.5, 4.0), "note": "Good: 2.5 s or less"},
                    {"label": "Interaction to Next Paint", "value": fmt(row["field_inp_ms"], "{:.0f} ms"),
                     "tone": vital_tone(row["field_inp_ms"], 200, 500), "note": "Good: 200 ms or less"},
                    {"label": "Cumulative Layout Shift", "value": fmt(row["field_cls"], "{}"),
                     "tone": vital_tone(row["field_cls"], 0.1, 0.25), "note": "Good: 0.1 or less"},
                ])
                ui.section("Lab test", "Simulated load from this run")
                ui.kpi_row([
                    {"label": "LCP", "value": fmt(row["lab_lcp_s"], "{:.1f} s"),
                     "tone": vital_tone(row["lab_lcp_s"], 2.5, 4.0)},
                    {"label": "FCP", "value": fmt(row["lab_fcp_s"], "{:.1f} s"),
                     "tone": vital_tone(row["lab_fcp_s"], 1.8, 3.0)},
                    {"label": "Total Blocking Time", "value": fmt(row["lab_tbt_ms"], "{:.0f} ms"),
                     "tone": vital_tone(row["lab_tbt_ms"], 200, 600)},
                    {"label": "CLS", "value": fmt(row["lab_cls"], "{:.3f}"),
                     "tone": vital_tone(row["lab_cls"], 0.1, 0.25)},
                    {"label": "Speed Index", "value": fmt(row["lab_speed_index_s"], "{:.1f} s"),
                     "tone": vital_tone(row["lab_speed_index_s"], 3.4, 5.8)},
                ])
                opps = all_opps.get((row["url"], row["strategy"]), [])
                if opps:
                    with st.expander(f"Top opportunities ({len(opps)})"):
                        st.dataframe(pd.DataFrame(opps), width="stretch", hide_index=True)

with tab_hist:
    hist = load_history(HISTORY_FILE)
    if hist.empty:
        st.info("No saved runs yet. Each test you run is saved here so you can track changes over time.")
    else:
        c1, c2, c3 = st.columns(3)
        url_pick = c1.selectbox("URL", sorted(hist["url"].unique()))
        strat_pick = c2.selectbox("Device", sorted(hist["strategy"].unique()))
        metric = c3.selectbox("Metric", CATEGORIES + ["lab_lcp_s", "lab_tbt_ms", "lab_cls",
                                                      "field_lcp_s", "field_inp_ms", "field_cls"])
        view = hist[(hist["url"] == url_pick) & (hist["strategy"] == strat_pick)].copy()
        view["timestamp"] = pd.to_datetime(view["timestamp"])
        st.line_chart(view.set_index("timestamp")[[metric]], color=ui.ORANGE)
        st.dataframe(hist.sort_values("timestamp", ascending=False), width="stretch", hide_index=True)
        st.download_button("Download history (CSV)", hist.to_csv(index=False), "pagespeed_history.csv")
        st.caption(f"Saved in: {history_location(HISTORY_FILE)}")
