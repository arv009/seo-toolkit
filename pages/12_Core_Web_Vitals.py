from concurrent.futures import ThreadPoolExecutor

import pandas as pd
import streamlit as st

import clients
import cwv
import ui
from seo_utils import normalize_url

ui.header("Core Web Vitals", "How fast your pages load and respond for real Chrome users (Google's page experience "
          "data), plus a lab test with the fixes that save the most time. Uses Google PageSpeed Insights.",
          eyebrow="Site analysis")

TONE = {"good": "good", "needs work": "warn", "poor": "bad", "none": "neutral"}


@st.cache_data(ttl=3600, show_spinner=False)
def test(url: str, strategy: str) -> dict:
    return cwv.run(url, strategy)


site = clients.active_site()
with st.form("cwv_form"):
    c1, c2 = st.columns([4, 1.4])
    urls_text = c1.text_area("Pages to test (one per line, up to 10)", value=site, height=110,
                             placeholder="https://example.com\nhttps://example.com/services")
    strategy = c2.radio("Device", ["mobile", "desktop"], format_func=str.title,
                        help="Google ranks with mobile data, so start there.")
    go = c2.form_submit_button("Test pages", type="primary", width="stretch", icon=":material/speed:")

if go:
    urls = list(dict.fromkeys(normalize_url(u) for u in urls_text.splitlines() if u.strip()))[:10]
    if not urls:
        st.warning("Enter at least one page URL.")
        st.stop()
    bar = st.progress(0.0, text=f"Testing {len(urls)} page{'s' if len(urls) > 1 else ''}... (about 20 seconds each)")
    results, errors = [], []

    def one(u):
        try:
            return test(u, strategy), None
        except RuntimeError as e:
            return None, (u, str(e))

    with ThreadPoolExecutor(max_workers=3) as pool:
        for n, (res, err) in enumerate(pool.map(one, urls), 1):
            bar.progress(n / len(urls), text=f"Tested {n} of {len(urls)}")
            if res:
                results.append(res)
            else:
                errors.append(err)
    bar.empty()
    st.session_state["cwv"] = (results, errors, strategy)
    if results:
        try:
            cwv.save(results, clients.active_id())
        except Exception:
            st.toast("Results couldn't be saved to your history.", icon=":material/warning:")

if "cwv" in st.session_state:
    results, errors, strategy = st.session_state["cwv"]
    for u, e in errors:
        st.error(f"{u}: {e}")
    if results:
        n_pass = sum(cwv.passes(r) is True for r in results)
        n_data = sum(cwv.passes(r) is not None for r in results)
        ui.section("Summary", f"{strategy.title()} · real-user data is the 75th percentile over the last 28 days")
        ui.kpi_row([
            {"label": "Pass Core Web Vitals", "value": f"{n_pass} of {n_data}" if n_data else "no data",
             "tone": "good" if n_data and n_pass == n_data else "warn" if n_pass else "bad" if n_data else "neutral",
             "note": "pages with real-user data"},
            {"label": "Average lab score", "value": f"{sum(r['lab_score'] or 0 for r in results) / len(results):.0f}",
             "tone": ui.score_tone(sum(r['lab_score'] or 0 for r in results) / len(results)), "note": "out of 100"},
            {"label": "Pages tested", "value": len(results), "tone": "info", "note": strategy},
        ])
        table = pd.DataFrame([{
            "url": r["url"], "passes": {True: "Yes", False: "No", None: "No data"}[cwv.passes(r)],
            "LCP": cwv.fmt("lcp_ms", r["lcp_ms"]), "INP": cwv.fmt("inp_ms", r["inp_ms"]),
            "CLS": cwv.fmt("cls", r["cls"]), "real-user data": r["field_source"], "lab score": r["lab_score"]}
            for r in results])
        st.dataframe(table, hide_index=True, width="stretch",
                     column_config={"lab score": st.column_config.ProgressColumn(min_value=0, max_value=100,
                                                                                 format="%d")})

        for r in results:
            with ui.card():
                verdict = cwv.passes(r)
                head = {True: ui.badge("Passes", "good"), False: ui.badge("Fails", "bad"),
                        None: ui.badge("No real-user data", "neutral")}[verdict]
                src = {"page": "real-user data for this page", "site": "real-user data for the whole site "
                       "(this page has too few visits)", "none": "not enough Chrome users for real-user data"}
                st.html(f'<div class="tk-row-title">{ui.esc(r["url"])}</div>'
                        f'<div class="tk-row-detail" style="margin:4px 0 10px">{head} &nbsp;'
                        f'{ui.esc(src[r["field_source"]])}</div>')
                g, m = st.columns([1, 3], vertical_alignment="center")
                with g:
                    ui.gauge(r["lab_score"], "Lab performance score", size=140)
                with m:
                    rows = []
                    for k in ("lcp_ms", "inp_ms", "cls", "fcp_ms", "ttfb_ms"):
                        rate = cwv.rating(k, r[k])
                        rows.append(f'<div class="tk-row" style="padding:6px 0"><div style="min-width:110px">'
                                    f'{ui.badge(rate.title() if rate != "none" else "No data", TONE[rate])}</div>'
                                    f'<div style="flex:1">{ui.esc(cwv.LABELS[k])}</div>'
                                    f'<b>{ui.esc(cwv.fmt(k, r[k]))}</b></div>')
                    st.html("".join(rows))
                if r["opportunities"]:
                    st.html('<div class="tk-kpi-label" style="margin-top:8px">Biggest time savings (lab test)</div>'
                            + "".join(f'<div class="tk-row" style="padding:5px 0"><div style="flex:1">'
                                      f'{ui.esc(o["title"])}</div><b>{o["savings_ms"] / 1000:.1f} s</b></div>'
                                      for o in r["opportunities"]))

# ---------------------------------------------------------------- history
hist = cwv.load(client=clients.active_id())
if not hist.empty:
    ui.section("History", "Every test you've run" + (f" for {clients.name_of(clients.active_id())}"
                                                     if clients.active_id() else ""))
    pick = st.selectbox("Page", sorted(hist["url"].unique()))
    h = hist[hist["url"] == pick].assign(date=lambda d: d["tested_at"].dt.tz_convert(None))
    if len(h) > 1:
        st.line_chart(h, x="date", y=["lcp_ms", "inp_ms"], height=220, y_label="milliseconds", x_label="")
    st.dataframe(h[["date", "strategy", "passes", "lcp_ms", "inp_ms", "cls", "lab_score"]].sort_values(
        "date", ascending=False), hide_index=True, width="stretch")
st.caption("Thresholds (good): LCP 2.5 s or less, INP 200 ms or less, CLS 0.1 or less. Real-user data comes "
           "from the Chrome UX Report and needs enough visits; the lab test runs once on Google's servers.")
