import pandas as pd
import requests
import streamlit as st

from seo_utils import ICONS, analyze_html, fetch, normalize_url, run_checks, score

st.set_page_config(page_title="On-Page SEO Checker", page_icon="📝", layout="wide")
st.title("📝 On-Page SEO Checker")
st.caption("Paste a URL to score its on-page SEO and get a fix list.")

with st.form("check_form"):
    url_in = st.text_input("Page URL", placeholder="https://example.com/blog/my-post")
    keyword = st.text_input("Target keyword (optional)", placeholder="e.g. running shoes for flat feet")
    go = st.form_submit_button("Check page", type="primary")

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

    st.session_state["onpage"] = (resp.url, resp.status_code, resp.history, data, checks)

if "onpage" in st.session_state:
    final_url, status_code, history, data, checks = st.session_state["onpage"]
    total = score(checks)
    fails = sum(c["status"] == "fail" for c in checks)
    warns = sum(c["status"] == "warn" for c in checks)

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("SEO score", f"{total}/100")
    c2.metric("Critical issues", fails)
    c3.metric("Warnings", warns)
    c4.metric("Words", f"{data['word_count']:,}")
    st.progress(total / 100)
    if history:
        chain = " → ".join([h.url for h in history] + [final_url])
        st.info(f"Redirected: {chain}")

    tab1, tab2, tab3, tab4 = st.tabs(["Checklist", "Headings", "Images & links", "Search preview"])

    with tab1:
        order = {"fail": 0, "warn": 1, "pass": 2}
        for c in sorted(checks, key=lambda c: order[c["status"]]):
            with st.container(border=True):
                st.markdown(f"{ICONS[c['status']]} **{c['check']}** — {c['detail']}")
                if c["tip"] and c["status"] != "pass":
                    st.caption(f"💡 {c['tip']}")
        df = pd.DataFrame(checks)
        st.download_button("Download checklist (CSV)", df.to_csv(index=False), "onpage_checklist.csv")

    with tab2:
        if data["headings"]:
            for lvl, text in data["headings"]:
                indent = (int(lvl[1]) - 1) * 24
                st.markdown(
                    f"<div style='margin-left:{indent}px'><code>{lvl}</code> {text}</div>",
                    unsafe_allow_html=True,
                )
        else:
            st.write("No headings found.")

    with tab3:
        a, b = st.columns(2)
        with a:
            st.subheader(f"Images missing alt ({len(data['images_missing_alt'])})")
            st.dataframe(pd.DataFrame({"src": data["images_missing_alt"]}), width="stretch")
        with b:
            st.subheader("Links")
            st.write(f"Internal: **{len(data['internal_links'])}** · External: **{len(data['external_links'])}**")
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
