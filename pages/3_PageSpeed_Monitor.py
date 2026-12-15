import os
from datetime import datetime

import pandas as pd
import requests
import streamlit as st

from seo_utils import append_history, history_location, load_history, normalize_url

st.set_page_config(page_title="PageSpeed Monitor", page_icon="⚡", layout="wide")
st.title("⚡ PageSpeed & Core Web Vitals Monitor")
st.caption("Runs Google PageSpeed Insights on your URLs, saves every run, and charts the trend.")

API = "https://www.googleapis.com/pagespeedonline/v5/runPagespeed"
HISTORY_FILE = "pagespeed_history.csv"
CATEGORIES = ["performance", "seo", "accessibility", "best-practices"]


def default_key() -> str:
    try:
        key = st.secrets.get("PAGESPEED_API_KEY", "")
    except Exception:
        key = ""
    return key or os.environ.get("PAGESPEED_API_KEY", "")


with st.expander("🔑 API key", expanded=not default_key()):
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


def color(score):
    if score is None or pd.isna(score):
        return "—"
    return f"{'🟢' if score >= 90 else '🟠' if score >= 50 else '🔴'} {int(score)}"


tab_run, tab_hist = st.tabs(["Run a test", "History & trends"])

with tab_run:
    with st.form("psi_form"):
        urls_in = st.text_area("URLs (one per line)", placeholder="https://example.com\nhttps://example.com/pricing")
        strategies = st.multiselect("Device", ["mobile", "desktop"], default=["mobile"])
        go = st.form_submit_button("Run PageSpeed test", type="primary")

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
            with st.container(border=True):
                st.subheader(f"{row['url']} · {row['strategy']}")
                c = st.columns(4)
                for col, cat in zip(c, CATEGORIES):
                    col.metric(cat.replace("-", " ").title(), color(row[cat]))
                st.markdown("**Core Web Vitals: real users (field data, last 28 days)**: "
                            f"`{row['cwv_assessment']}`")
                f = st.columns(3)
                f[0].metric("LCP", f"{row['field_lcp_s']} s" if row["field_lcp_s"] else "—", help="Good ≤ 2.5 s")
                f[1].metric("INP", f"{row['field_inp_ms']} ms" if row["field_inp_ms"] else "—", help="Good ≤ 200 ms")
                f[2].metric("CLS", row["field_cls"] if row["field_cls"] is not None else "—", help="Good ≤ 0.1")
                st.markdown("**Lab test (this run)**")
                l = st.columns(5)
                l[0].metric("LCP", f"{row['lab_lcp_s']:.1f} s" if row["lab_lcp_s"] else "—")
                l[1].metric("FCP", f"{row['lab_fcp_s']:.1f} s" if row["lab_fcp_s"] else "—")
                l[2].metric("TBT", f"{row['lab_tbt_ms']:.0f} ms" if row["lab_tbt_ms"] is not None else "—")
                l[3].metric("CLS", f"{row['lab_cls']:.3f}" if row["lab_cls"] is not None else "—")
                l[4].metric("Speed Index", f"{row['lab_speed_index_s']:.1f} s" if row["lab_speed_index_s"] else "—")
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
        st.line_chart(view.set_index("timestamp")[[metric]])
        st.dataframe(hist.sort_values("timestamp", ascending=False), width="stretch", hide_index=True)
        st.download_button("Download history (CSV)", hist.to_csv(index=False), "pagespeed_history.csv")
        st.caption(f"Saved in: {history_location(HISTORY_FILE)}")
