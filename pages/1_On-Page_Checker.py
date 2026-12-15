import pandas as pd
import requests
import streamlit as st

import audits
import clients
import ui
from seo_utils import analyze_html, fetch, normalize_url, run_checks, score

ui.header("On-Page Checker", "Score a single page on the on-page factors that matter for rankings, "
          "and get a prioritised list of fixes.", eyebrow="Site analysis")

auto_url = st.session_state.pop("autorun_url", "")
with st.form("check_form"):
    c1, c2, c3 = st.columns([4, 3, 1.5], vertical_alignment="bottom")
    url_in = c1.text_input("Page URL", value=auto_url or clients.active_site(),
                           placeholder="https://example.com/blog/my-post")
    keyword = c2.text_input("Target keyword (optional)", placeholder="e.g. running shoes for flat feet")
    go = c3.form_submit_button("Check page", type="primary", width="stretch")
go = go or bool(auto_url)

if go:
    url = normalize_url(url_in)
    if not url:
        st.warning("Enter a URL first.")
        st.stop()
    with st.spinner(f"Fetching {url} …"):
        try:
            resp = fetch(url)
        except requests.RequestException as e:
            st.error(f"Couldn't fetch the page: {e}")
            st.stop()
    if "html" not in resp.headers.get("Content-Type", "html"):
        st.error(f"That URL returned {resp.headers.get('Content-Type')}, not an HTML page.")
        st.stop()
    data = analyze_html(resp.text, resp.url)
    checks = run_checks(data, resp.url, resp.status_code)

    # Keyword checks
    if keyword.strip():
        kw = keyword.strip().lower()
        places = {
            "Title": kw in data["title"].lower(),
            "Meta description": kw in data["meta_description"].lower(),
            "H1": any(kw in h.lower() for h in data["h1"]),
            "URL": kw.replace(" ", "-") in resp.url.lower() or kw.replace(" ", "") in resp.url.lower(),
        }
        hits = [k for k, v in places.items() if v]
        missing = [k for k, v in places.items() if not v]
        status = "pass" if len(hits) >= 3 else "warn" if hits else "fail"
        checks.append({
            "check": f"Keyword “{keyword.strip()}”",
            "status": status,
            "detail": f"Found in: {', '.join(hits) or 'nowhere'}",
            "tip": f"Consider adding it to: {', '.join(missing)}" if missing else "",
        })

    previous = audits.load_onpage(resp.url)
    st.session_state["onpage_prev"] = previous.iloc[-1].to_dict() if not previous.empty else None
    st.session_state["onpage"] = (resp.url, resp.status_code, resp.history, data, checks)
    try:
        audits.save_onpage(resp.url, score(checks), checks, clients.active_id())
    except Exception:
        st.toast("This check couldn't be saved to your history.", icon=":material/warning:")

if "onpage" in st.session_state:
    final_url, status_code, history, data, checks = st.session_state["onpage"]
    total = score(checks)
    fails = sum(c["status"] == "fail" for c in checks)
    warns = sum(c["status"] == "warn" for c in checks)

    passed = sum(c["status"] == "pass" for c in checks)
    with ui.card():
        g, k = st.columns([1, 3], vertical_alignment="center")
        with g:
            ui.gauge(total, "On-page SEO score")
        with k:
            st.html(f'<div class="tk-row-detail" style="margin-bottom:8px">{ui.esc(final_url)}</div>')
            ui.kpi_row([
                {"label": "Errors", "value": fails, "tone": "bad", "note": "Fix these first"},
                {"label": "Warnings", "value": warns, "tone": "warn", "note": "Worth improving"},
                {"label": "Passed", "value": passed, "tone": "good", "note": f"of {len(checks)} checks"},
                {"label": "Words", "value": f"{data['word_count']:,}", "tone": "info",
                 "note": f"HTTP {status_code}"},
            ])
    prev = st.session_state.get("onpage_prev")
    if prev:
        import json as _json
        before = {c["check"]: c["status"] for c in _json.loads(prev["checks"])}
        better = [c["check"] for c in checks if before.get(c["check"]) in ("fail", "warn") and c["status"] == "pass"]
        worse = [c["check"] for c in checks if before.get(c["check"]) == "pass" and c["status"] != "pass"]
        delta = total - int(prev["score"])
        msg = (f"Last checked {prev['checked_at']:%b %d, %Y}: score {int(prev['score'])} → {total} ({delta:+d})."
               + (f" Now passing: {', '.join(better)}." if better else "")
               + (f" Newly failing: {', '.join(worse)}." if worse else ""))
        (st.success if delta > 0 else st.warning if delta < 0 else st.info)(msg, icon=":material/history:")
    if history:
        chain = " → ".join([h.url for h in history] + [final_url])
        st.info(f"Redirected: {chain}")

    tab1, tab2, tab3, tab4 = st.tabs(["Checklist", "Headings", "Images & links", "Search preview"])

    with tab1:
        order = {"fail": 0, "warn": 1, "pass": 2}
        show = st.segmented_control("Show", ["All", "Errors", "Warnings", "Passed"], default="All",
                                    label_visibility="collapsed")
        keep = {"All": {"fail", "warn", "pass"}, "Errors": {"fail"}, "Warnings": {"warn"},
                "Passed": {"pass"}}[show or "All"]
        rows = [{"status": c["status"], "title": c["check"], "detail": c["detail"], "tip": c["tip"]}
                for c in sorted(checks, key=lambda c: order[c["status"]]) if c["status"] in keep]
        if rows:
            ui.check_rows(rows)
        else:
            st.info("Nothing in this group.")
        df = pd.DataFrame(checks)
        st.download_button("Download checklist (CSV)", df.to_csv(index=False), "onpage_checklist.csv")

    with tab2:
        if data["headings"]:
            for lvl, text in data["headings"]:
                indent = (int(lvl[1]) - 1) * 24
                st.markdown(
                    f"<div style='margin-left:{indent}px;padding:3px 0'>{ui.badge(lvl, 'accent')} "
                    f"{ui.esc(text)}</div>",
                    unsafe_allow_html=True,
                )
        else:
            st.write("No headings found.")

    with tab3:
        a, b = st.columns(2)
        with a:
            ui.section(f"Images missing alt text ({len(data['images_missing_alt'])})")
            st.dataframe(pd.DataFrame({"src": data["images_missing_alt"]}), width="stretch")
        with b:
            ui.section("Links", f"{len(data['internal_links'])} internal · {len(data['external_links'])} external")
            st.dataframe(
                pd.DataFrame(
                    [("internal", l) for l in data["internal_links"]]
                    + [("external", l) for l in data["external_links"]],
                    columns=["type", "url"],
                ),
                width="stretch",
            )

    with tab4:
        import html as _h
        title = data["title"] or "(no title)"
        desc = data["meta_description"] or "(no meta description, so Google will pick text from the page)"
        t_show = title if len(title) <= 60 else title[:57] + "…"
        d_show = desc if len(desc) <= 160 else desc[:157] + "…"
        st.markdown(
            f"""<div style="font-family:Arial,sans-serif;max-width:600px;padding:16px;border:1px solid #ddd;border-radius:8px;background:#fff">
            <div style="color:#202124;font-size:14px">{_h.escape(final_url)}</div>
            <div style="color:#1a0dab;font-size:20px;line-height:1.3;margin:4px 0">{_h.escape(t_show)}</div>
            <div style="color:#4d5156;font-size:14px;line-height:1.58">{_h.escape(d_show)}</div></div>""",
            unsafe_allow_html=True,
        )
        st.caption("Approximate Google desktop result. Google may rewrite titles and descriptions.")
