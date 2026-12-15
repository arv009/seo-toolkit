import streamlit as st

st.set_page_config(page_title="SEO Toolkit", page_icon="🔎", layout="wide")

st.title("🔎 SEO Toolkit")
st.caption("Seven everyday SEO tools for digital marketers, in one place.")

tools = [
    ("1_On-Page_Checker", "📝 On-Page SEO Checker",
     "Score any URL on its title, meta description, headings, alt text, canonical, schema and more."),
    ("2_Site_Audit", "🕷️ Site Audit (SEO Spider)",
     "Crawl a whole site like Screaming Frog: 50+ on-page and technical checks with a prioritised fix list "
     "and Excel export."),
    ("3_PageSpeed_Monitor", "⚡ PageSpeed & Core Web Vitals",
     "Test URLs with Google PageSpeed Insights and track the scores over time."),
    ("4_Search_Console", "📈 Search Console Insights",
     "Find striking-distance keywords, low-CTR and zero-click results, keyword cannibalization and "
     "falling queries from your GSC data."),
    ("5_Keyword_Clusterer", "🧩 Keyword Clusterer",
     "Group a keyword list into topics, tag search intent and map clusters to pages."),
    ("6_Schema_Generator", "🏷️ Schema & Meta Tag Generator",
     "Fill in a form to get ready-to-paste JSON-LD and meta tags with a Google preview."),
    ("7_AI_Visibility", "🤖 AI Visibility Tracker",
     "Record which brands ChatGPT, Claude, Gemini and Perplexity cite for your prompts and track it over time."),
]

cols = st.columns(3)
for i, (page, name, desc) in enumerate(tools):
    with cols[i % 3]:
        with st.container(border=True):
            st.subheader(name)
            st.write(desc)
            st.page_link(f"pages/{page}.py", label="Open tool →")

st.divider()
st.markdown(
    "**Tips**\n"
    "- PageSpeed works best with a free Google API key (set `PAGESPEED_API_KEY` or paste it on the page).\n"
    "- Search Console accepts a CSV/ZIP export from GSC, or a service-account connection for live data "
    "(needed for the Cannibalization tab).\n"
    "- Be polite when crawling sites you don't own: keep the page limit and delay reasonable."
)
