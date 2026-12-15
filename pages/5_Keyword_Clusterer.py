import re
from urllib.parse import urlparse

import numpy as np
import pandas as pd
import streamlit as st
from sklearn.cluster import AgglomerativeClustering
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

st.set_page_config(page_title="Keyword Clusterer", page_icon="🧩", layout="wide")
st.title("🧩 Keyword Clusterer")
st.caption("Group keywords into topics so that one page targets one cluster. "
           "Tags search intent and maps each cluster to an existing URL, or flags it as a new page to create.")

INTENT_RULES = [
    ("Transactional", r"\b(buy|price|pricing|cost|cheap|deal|discount|coupon|order|hire|quote|for sale|near me|shop|subscription)\b"),
    ("Commercial", r"\b(best|top|vs|versus|review|reviews|compare|comparison|alternative|alternatives|software|tool|tools|checker|generator|agency|service|services|package|packages|plans)\b"),
    ("Navigational", r"\b(login|log in|sign in|account|website|official|app|download|contact)\b"),
    ("Informational", r"\b(how|what|why|when|where|who|which|guide|tutorial|tips|ideas|examples|meaning|definition|learn|checklist|is|does|can)\b"),
]
PAGE_TYPE = {"Transactional": "Product / service / pricing page", "Commercial": "Comparison or 'best of' page",
             "Navigational": "Brand / utility page", "Informational": "Blog post or guide"}

SAMPLE = """keyword,volume
seo audit,2900
seo audit checklist,880
website seo audit,720
free seo audit,1300
how to do an seo audit,390
seo audit tool,1000
keyword research,14800
how to do keyword research,1900
keyword research tools,5400
free keyword research tool,2400
best keyword research tool,1300
local seo,9900
local seo tips,320
local seo services,1600
local seo for small business,590
google business profile optimization,1000
what is local seo,880
backlink checker,8100
free backlink checker,2900
how to get backlinks,1600
link building strategies,880
what are backlinks,1300
seo pricing,1000
how much does seo cost,1600
seo packages,1300
seo agency near me,2400
best seo agency,720
page speed test,6600
how to improve page speed,480
core web vitals,4400
what are core web vitals,590"""


def classify_intent(kw: str) -> str:
    for intent, pattern in INTENT_RULES:
        if re.search(pattern, kw.lower()):
            return intent
    return "Informational"


def load_keywords(text: str, file) -> pd.DataFrame:
    if file is not None:
        df = pd.read_csv(file)
    else:
        lines = [l for l in text.strip().splitlines() if l.strip()]
        if lines and "," in lines[0] and lines[0].lower().startswith("keyword"):
            from io import StringIO
            df = pd.read_csv(StringIO("\n".join(lines)))
        else:
            df = pd.DataFrame({"keyword": [l.strip() for l in lines]})
    df.columns = [c.strip().lower() for c in df.columns]
    kw_col = next((c for c in df.columns if "keyword" in c or c in ("query", "term", "top queries")), df.columns[0])
    vol_col = next((c for c in df.columns if c in ("volume", "search volume", "avg. monthly searches",
                                                   "impressions", "sv")), None)
    out = pd.DataFrame({"keyword": df[kw_col].astype(str).str.strip().str.lower()})
    out["volume"] = (pd.to_numeric(df[vol_col].astype(str).str.replace(",", ""), errors="coerce").fillna(0)
                     if vol_col else 0)
    return out[out["keyword"] != ""].drop_duplicates("keyword").reset_index(drop=True)


def cluster(df: pd.DataFrame, strictness: float) -> pd.DataFrame:
    # Word n-grams capture topic; character n-grams catch plurals and spelling variants.
    word = TfidfVectorizer(ngram_range=(1, 2), sublinear_tf=True, stop_words="english")
    char = TfidfVectorizer(analyzer="char_wb", ngram_range=(3, 5), sublinear_tf=True)
    try:
        Xw = word.fit_transform(df["keyword"]).toarray()
    except ValueError:  # every keyword is stop words
        Xw = np.zeros((len(df), 1))
    Xc = char.fit_transform(df["keyword"]).toarray()
    X = np.hstack([Xw * 0.7, Xc * 0.3])
    X[np.linalg.norm(X, axis=1) == 0] = 1e-9
    if len(df) == 1:
        labels = np.array([0])
    else:
        model = AgglomerativeClustering(n_clusters=None, metric="cosine", linkage="average",
                                        distance_threshold=1 - strictness)
        labels = model.fit_predict(X)
    df = df.copy()
    df["cluster_id"] = labels
    df["intent"] = df["keyword"].map(classify_intent)
    # Name each cluster after its highest-volume (then shortest) keyword.
    name = (df.assign(_len=df["keyword"].str.len())
              .sort_values(["volume", "_len"], ascending=[False, True])
              .groupby("cluster_id")["keyword"].first())
    df["cluster"] = df["cluster_id"].map(name)
    return df


def map_to_urls(clusters: pd.DataFrame, kw: pd.DataFrame, urls: list[str], min_sim: float) -> pd.DataFrame:
    def slug_words(u):
        p = urlparse(u if "://" in u else "https://" + u).path
        return re.sub(r"[-_/.]+", " ", p).strip() or "home"
    texts = kw.groupby("cluster")["keyword"].apply(" ".join)
    vec = TfidfVectorizer(analyzer="char_wb", ngram_range=(3, 5))
    vec.fit(list(texts) + [slug_words(u) for u in urls])
    sim = cosine_similarity(vec.transform(texts.loc[clusters["cluster"]]),
                            vec.transform([slug_words(u) for u in urls]))
    best = sim.argmax(axis=1)
    clusters = clusters.copy()
    clusters["best_url"] = [urls[i] if sim[r, i] >= min_sim else "➕ New page needed" for r, i in enumerate(best)]
    clusters["match_score"] = [round(sim[r, i], 2) for r, i in enumerate(best)]
    return clusters


# ---------------------------------------------------------------- UI
left, right = st.columns([3, 2])
with left:
    text = st.text_area("Paste keywords (one per line, or CSV with `keyword,volume`)", height=220,
                        placeholder="seo audit\nseo audit checklist\nkeyword research tools")
    file = st.file_uploader("…or upload a CSV (from Ahrefs, Semrush, Google Keyword Planner, GSC)", type=["csv"])
    if st.button("Load sample keywords"):
        st.session_state["kw_sample"] = True
with right:
    strictness = st.slider("Cluster strictness", 0.1, 0.9, 0.35, step=0.05,
                           help="Higher means smaller, tighter clusters. Lower means bigger, broader clusters.")
    urls_text = st.text_area("Your site's URLs (optional, one per line)", height=140,
                             placeholder="https://example.com/blog/seo-audit-checklist\nhttps://example.com/services/local-seo")
    min_sim = st.slider("URL match threshold", 0.1, 0.8, 0.3, step=0.05)

if st.session_state.get("kw_sample") and not text.strip() and file is None:
    text = SAMPLE
    st.info("Using sample keywords.")

if text.strip() or file is not None:
    kw = load_keywords(text, file)
    if len(kw) > 5000:
        st.warning(f"{len(kw):,} keywords loaded. Clustering the first 5,000 (highest volume) to keep it fast.")
        kw = kw.nlargest(5000, "volume").reset_index(drop=True)
    with st.spinner("Clustering…"):
        kw = cluster(kw, strictness)

    clusters = (kw.groupby("cluster")
                  .agg(keywords=("keyword", "count"), total_volume=("volume", "sum"),
                       intent=("intent", lambda s: s.value_counts().index[0]),
                       members=("keyword", lambda s: ", ".join(s)))
                  .reset_index()
                  .sort_values(["total_volume", "keywords"], ascending=False))
    clusters["suggested_page_type"] = clusters["intent"].map(PAGE_TYPE)
    urls = [u.strip() for u in urls_text.splitlines() if u.strip()]
    if urls:
        clusters = map_to_urls(clusters, kw, urls, min_sim)

    c = st.columns(4)
    c[0].metric("Keywords", f"{len(kw):,}")
    c[1].metric("Clusters", f"{len(clusters):,}")
    c[2].metric("Single-keyword clusters", int((clusters["keywords"] == 1).sum()))
    c[3].metric("Total volume", f"{kw['volume'].sum():,.0f}")

    t1, t2, t3 = st.tabs(["Clusters", "Keyword → cluster", "Intent mix"])
    with t1:
        st.dataframe(clusters, width="stretch", hide_index=True,
                     column_config={"members": st.column_config.TextColumn(width="large")})
        st.download_button("Download clusters (CSV)", clusters.to_csv(index=False), "keyword_clusters.csv")
    with t2:
        view = kw.sort_values(["cluster", "volume"], ascending=[True, False])[["cluster", "keyword", "volume", "intent"]]
        st.dataframe(view, width="stretch", hide_index=True)
        st.download_button("Download mapping (CSV)", view.to_csv(index=False), "keyword_mapping.csv")
    with t3:
        mix = kw.groupby("intent").agg(keywords=("keyword", "count"), volume=("volume", "sum")).reset_index()
        st.bar_chart(mix, x="intent", y="keywords")
        st.caption("Intent comes from keyword patterns (e.g. *how/what* → informational, *best/vs* → commercial, "
                   "*buy/price* → transactional). Check the search results for important terms.")
