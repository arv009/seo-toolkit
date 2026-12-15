import re
import string
from concurrent.futures import ThreadPoolExecutor

import pandas as pd
import requests
import streamlit as st

import gsc
import ui
from seo_utils import HEADERS, classify_intent

ui.header("Keyword Ideas", "Find what people really type into Google around a topic: questions, comparisons and "
          "long-tail variations, collected from Google's search suggestions. Connect Search Console to see which "
          "of these you already rank for.", eyebrow="Keywords & content")

SUGGEST = "https://suggestqueries.google.com/complete/search"
COUNTRIES = {"United States": "us", "Philippines": "ph", "United Kingdom": "gb", "Australia": "au", "Canada": "ca",
             "India": "in", "Singapore": "sg", "New Zealand": "nz", "Ireland": "ie", "South Africa": "za"}
LANGUAGES = {"English": "en", "Filipino": "tl", "Spanish": "es", "French": "fr", "German": "de",
             "Portuguese": "pt", "Italian": "it", "Dutch": "nl"}
QUESTION_WORDS = ["how", "how to", "what", "what is", "why", "when", "where", "who", "which", "can", "does", "is",
                  "are", "will", "should"]
PREFIXES = ["best", "top", "free", "cheap"]
SUFFIXES = ["for", "with", "without", "to", "near me", "vs", "versus", "or", "alternative", "like", "cost",
            "price", "examples", "tips", "checklist", "template", "tools", "ideas"]

Q_RE = re.compile(r"^(how|what|why|when|where|who|which|can|does|do|is|are|will|should|could)\b|\?$")
CMP_RE = re.compile(r"\b(vs|versus|or|alternative|alternatives|compared|comparison|like|difference)\b")
PREP_RE = re.compile(r"\b(for|with|without|to|near|in|on|from|by)\b")


@st.cache_data(ttl=86400, show_spinner=False)
def suggest(q: str, gl: str, hl: str) -> list[str]:
    try:
        r = requests.get(SUGGEST, params={"client": "firefox", "q": q, "gl": gl, "hl": hl, "ie": "utf-8",
                                          "oe": "utf-8"}, headers=HEADERS, timeout=10)
        r.raise_for_status()
        return [s.strip().lower() for s in r.json()[1]]
    except Exception:
        return []


def expand(seed: str, gl: str, hl: str, deep: bool) -> pd.DataFrame:
    queries = [seed] + [f"{w} {seed}" for w in QUESTION_WORDS] + [f"{w} {seed}" for w in PREFIXES] \
        + [f"{seed} {w}" for w in SUFFIXES]
    if deep:
        queries += [f"{seed} {c}" for c in string.ascii_lowercase]
    with ThreadPoolExecutor(max_workers=6) as pool:
        results = list(pool.map(lambda q: suggest(q, gl, hl), queries))
    seen, rows = set(), []
    for q, sugg in zip(queries, results):
        for kw in sugg:
            if kw not in seen:
                seen.add(kw)
                rows.append({"keyword": kw, "found_with": q})
    return pd.DataFrame(rows, columns=["keyword", "found_with"])


def kind(kw: str) -> str:
    if Q_RE.search(kw):
        return "Question"
    if CMP_RE.search(kw):
        return "Comparison"
    if PREP_RE.search(kw):
        return "Preposition"
    return "Related"


# ---------------------------------------------------------------- form
auto = st.session_state.pop("autorun_keyword", None)
with st.form("ideas_form"):
    c1, c2, c3, c4 = st.columns([4, 1.6, 1.4, 1.4], vertical_alignment="bottom")
    seed = c1.text_input("Keyword or topic", value=auto or st.session_state.get("ideas_seed", ""),
                         placeholder="e.g. seo audit")
    country = c2.selectbox("Country", list(COUNTRIES))
    lang = c3.selectbox("Language", list(LANGUAGES))
    go = c4.form_submit_button("Find ideas", type="primary", width="stretch")
    deep = st.checkbox("Deep search (also tries the keyword followed by every letter a-z; slower, more ideas)",
                       value=True)

if (go or auto) and seed.strip():
    seed_clean = " ".join(seed.lower().split())
    with st.spinner("Collecting Google suggestions..."):
        ideas = expand(seed_clean, COUNTRIES[country], LANGUAGES[lang], deep)
    st.session_state["ideas"] = (seed_clean, ideas)
    st.session_state["ideas_seed"] = seed_clean
elif go:
    st.warning("Enter a keyword first.")

if "ideas" not in st.session_state:
    st.stop()

seed, ideas = st.session_state["ideas"]
if ideas.empty:
    st.warning("Google returned no suggestions for that keyword. Try a broader or shorter phrase.")
    st.stop()

df = ideas.copy()
df["type"] = df["keyword"].map(kind)
df["intent"] = df["keyword"].map(classify_intent)
df["words"] = df["keyword"].str.split().str.len()

# ---------------------------------------------------------------- Search Console overlay
ranking = None
site = gsc.default_site() if gsc.is_connected() else None
if site:
    start, end = gsc.last_days(90)
    words = seed.split()
    # GSC "contains" matches one substring; use the longest word of the seed so variants are caught.
    probe = max(words, key=len)
    try:
        with st.spinner("Checking your Search Console data..."):
            ranking = gsc.query(site, start, end, ["query"], filters=[("query", "contains", probe)], limit=5000)
        ranking = ranking[ranking["key"].apply(lambda q: all(w in q for w in words))]
        ranking = ranking.rename(columns={"key": "keyword"}).sort_values("impressions", ascending=False)
        lookup = ranking.set_index("keyword")
        df["your_impressions"] = df["keyword"].map(lookup["impressions"])
        df["your_clicks"] = df["keyword"].map(lookup["clicks"])
        df["your_position"] = df["keyword"].map(lookup["position"]).round(1)
    except Exception as e:
        st.warning(f"Couldn't read Search Console data: {e}")
        ranking = None

# ---------------------------------------------------------------- summary
ui.section(f'Keyword ideas for "{seed}"', f"{country} · {lang}"
           + (f" · Search Console: {site}, last 90 days" if ranking is not None else ""))
counts = df["type"].value_counts()
kpis = [{"label": "Ideas found", "value": f"{len(df):,}", "tone": "accent"},
        {"label": "Questions", "value": f"{counts.get('Question', 0):,}", "tone": "info"},
        {"label": "Comparisons", "value": f"{counts.get('Comparison', 0):,}", "tone": "warn"}]
if ranking is not None:
    kpis.append({"label": "You already rank for", "value": f"{len(ranking):,}",
                 "note": "related queries in Search Console", "tone": "good"})
else:
    kpis.append({"label": "Long-tail (4+ words)", "value": f"{(df['words'] >= 4).sum():,}", "tone": "good"})
ui.kpi_row(kpis)
if ranking is None:
    st.caption("Google suggestions show what people search for, but not how often. Connect Search Console on the "
               "Settings page to see your own impressions and positions for these keywords.")

# ---------------------------------------------------------------- filters + table
f1, f2, f3 = st.columns([2, 2, 3])
include = f1.text_input("Include words", placeholder="e.g. free")
exclude = f2.text_input("Exclude words", placeholder="e.g. jobs")
intents = f3.multiselect("Intent", ["Informational", "Commercial", "Transactional", "Navigational"])
view = df
if include.strip():
    view = view[view["keyword"].apply(lambda k: all(w in k for w in include.lower().split()))]
if exclude.strip():
    view = view[~view["keyword"].apply(lambda k: any(w in k for w in exclude.lower().split()))]
if intents:
    view = view[view["intent"].isin(intents)]

cols = {"keyword": st.column_config.TextColumn("Keyword", width="large"),
        "type": "Type", "intent": "Intent", "words": st.column_config.NumberColumn("Words", width="small"),
        "your_impressions": st.column_config.NumberColumn("Your impressions", format="%d"),
        "your_clicks": st.column_config.NumberColumn("Your clicks", format="%d"),
        "your_position": st.column_config.NumberColumn("Your position", format="%.1f")}
show = [c for c in cols if c in view]

tabs = st.tabs([f"All ({len(view)})", "Questions", "Comparisons", "Prepositions", "Related"]
               + (["Your rankings"] if ranking is not None else []))
for tab, t in zip(tabs[:5], [None, "Question", "Comparison", "Preposition", "Related"]):
    with tab:
        part = view if t is None else view[view["type"] == t]
        if part.empty:
            st.caption("No keywords of this type.")
        else:
            st.dataframe(part[show], hide_index=True, width="stretch", column_config=cols,
                         height=min(36 * len(part) + 40, 560))
if ranking is not None:
    with tabs[5]:
        st.caption(f"Queries containing \"{seed}\" that already bring you impressions. Positions 8-20 are the "
                   "quickest wins: a better page or more internal links can push them onto page 1.")
        r = ranking.copy()
        r["opportunity"] = r["position"].between(8, 20).map({True: "Striking distance", False: ""})
        st.dataframe(r, hide_index=True, width="stretch", column_config={
            "keyword": st.column_config.TextColumn("Query", width="large"),
            "ctr": st.column_config.NumberColumn("CTR", format="percent"),
            "position": st.column_config.NumberColumn("Position", format="%.1f")})

# ---------------------------------------------------------------- actions
ui.section("Use these keywords")
a1, a2, a3 = st.columns(3)
a1.download_button("Download CSV", view[show].to_csv(index=False), f"keyword-ideas-{seed.replace(' ', '-')}.csv",
                   icon=":material/download:", width="stretch")
if a2.button("Cluster these keywords", icon=":material/hub:", width="stretch"):
    st.session_state["kw_text"] = "\n".join(view["keyword"])
    st.switch_page("pages/5_Keyword_Clusterer.py")
if a3.button("Write an article", icon=":material/edit_note:", type="primary", width="stretch"):
    st.session_state["writer_keyword"] = seed
    secondary = view[view["keyword"] != seed]
    if "your_impressions" in secondary:
        secondary = secondary.sort_values("your_impressions", ascending=False, na_position="last")
    st.session_state["writer_secondary"] = "\n".join(secondary["keyword"].head(8))
    st.switch_page("pages/8_AI_Writer.py")
