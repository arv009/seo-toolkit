import streamlit as st

import ui
from seo_utils import normalize_url

with st.container(key="hero"):
    st.html('<div class="tk-eyebrow">SEO Toolkit</div>'
            "<h1>What would you like to analyze today?</h1>"
            '<p class="tk-hero-sub">Enter a website or page URL to run a full site audit, check one page, '
            "or test its speed.</p>")
    with st.form("hero_form", border=False):
        c1, c2, c3, c4 = st.columns([4, 1.5, 1.5, 1.5], vertical_alignment="bottom")
        url = c1.text_input("Website or page URL", placeholder="example.com", label_visibility="collapsed")
        audit = c2.form_submit_button("Audit site", type="primary", width="stretch")
        page = c3.form_submit_button("Check page", width="stretch")
        speed = c4.form_submit_button("Test speed", width="stretch")

if audit or page or speed:
    target = normalize_url(url)
    if not target:
        st.warning("Enter a URL first.")
    else:
        # The tool page picks this up, fills in the URL and starts straight away.
        st.session_state["autorun_url"] = target
        dest = "pages/2_Site_Audit.py" if audit else "pages/1_On-Page_Checker.py" if page else \
            "pages/3_PageSpeed_Monitor.py"
        st.switch_page(dest)

ui.section("All tools", "Everything you need for technical SEO, search performance, content and AI search.")
cols = st.columns(3)
for i, (file, title, icon, section, _, desc) in enumerate(ui.TOOLS):
    with cols[i % 3], ui.card():
        st.html(f'<div class="tk-eyebrow" style="color:#6B7280">{ui.esc(section)}</div>')
        st.markdown(f"##### :material/{icon}: {title}")
        st.html(f'<div class="tk-row-detail" style="min-height:66px">{ui.esc(desc)}</div>')
        st.page_link(file, label="Open tool", icon=":material/arrow_forward:")

ui.section("Tips")
st.markdown(
    "- **PageSpeed** needs a free Google API key: add `PAGESPEED_API_KEY` to your secrets.\n"
    "- **Search Console** accepts a CSV/ZIP export, or a service-account connection for live data "
    "(needed for the Cannibalization tab and the per-page zero-click view).\n"
    "- **Crawling** sites you don't own: keep the page limit and parallel requests modest."
)
