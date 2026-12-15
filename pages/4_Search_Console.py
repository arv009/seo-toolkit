import io
import json
import zipfile
from datetime import date, timedelta
from urllib.parse import quote

import numpy as np
import pandas as pd
import streamlit as st

st.set_page_config(page_title="Search Console Insights", page_icon="📈", layout="wide")
st.title("📈 Search Console Insights")
st.caption("Find quick wins in your Google Search Console data: striking-distance keywords, low-CTR results, "
           "zero-click queries, keyword cannibalization, and queries or pages gaining or losing clicks.")

# Rough industry-average organic CTR by position, used to flag results that under-perform.
EXPECTED_CTR = {1: 0.28, 2: 0.15, 3: 0.10, 4: 0.07, 5: 0.05, 6: 0.04, 7: 0.03, 8: 0.025, 9: 0.02, 10: 0.018}
GSC_API = "https://searchconsole.googleapis.com/webmasters/v3"
PCT = st.column_config.NumberColumn(format="percent")


# ---------------------------------------------------------------- loading
def _clean(series: pd.Series, metric: str) -> pd.Series:
    s = series.astype(str).str.replace(",", "").str.strip()
    if metric == "ctr":
        return pd.to_numeric(s.str.rstrip("%"), errors="coerce") / 100
    return pd.to_numeric(s, errors="coerce")


def parse_export(raw: pd.DataFrame) -> pd.DataFrame:
    """Normalise a GSC export (normal or 'compare' mode) into key/clicks/impressions/ctr/position."""
    cols = list(raw.columns)
    out = pd.DataFrame({"key": raw[cols[0]].astype(str)})
    for metric in ["clicks", "impressions", "ctr", "position"]:
        matches = [c for c in cols[1:] if c.strip().lower().endswith(metric)]
        prev = [c for c in matches if "previous" in c.lower()]
        cur = [c for c in matches if c not in prev]
        if len(cur) >= 2 and not prev:          # two date ranges, newest first
            cur, prev = [cur[0]], [cur[1]]
        if cur:
            out[metric] = _clean(raw[cur[0]], metric)
        if prev:
            out[f"prev_{metric}"] = _clean(raw[prev[0]], metric)
    missing = {"clicks", "impressions", "position"} - set(out.columns)
    if missing:
        raise ValueError(f"Couldn't find columns for: {', '.join(missing)}. Is this a GSC Performance export?")
    if "ctr" not in out:
        out["ctr"] = out["clicks"] / out["impressions"].replace(0, np.nan)
    return out.fillna({"clicks": 0, "impressions": 0})


def read_upload(file) -> dict[str, pd.DataFrame]:
    """Return {table_name: dataframe} from a GSC CSV or ZIP export."""
    if file.name.lower().endswith(".zip"):
        tables = {}
        with zipfile.ZipFile(file) as z:
            for name in z.namelist():
                if name.lower().endswith(".csv") and any(k in name for k in ("Quer", "Page")):
                    tables[name.removesuffix(".csv")] = pd.read_csv(io.BytesIO(z.read(name)))
        return tables
    return {file.name.removesuffix(".csv"): pd.read_csv(file)}


def table_kind(name: str, raw: pd.DataFrame) -> str | None:
    """'query' or 'page', from the file name or the first column header."""
    text = f"{name} {raw.columns[0]}".lower()
    if "quer" in text:
        return "query"
    if "page" in text:
        return "page"
    return None


def aggregate(qp: pd.DataFrame, dim: str) -> pd.DataFrame:
    """Roll query+page rows up to one dimension (position weighted by impressions)."""
    g = qp.assign(_wpos=qp["position"] * qp["impressions"]).groupby(dim)
    out = g.agg(clicks=("clicks", "sum"), impressions=("impressions", "sum"), _wpos=("_wpos", "sum")).reset_index()
    out["position"] = (out["_wpos"] / out["impressions"].replace(0, np.nan)).round(1)
    out["ctr"] = out["clicks"] / out["impressions"].replace(0, np.nan)
    return out.drop(columns="_wpos").rename(columns={dim: "key"})


def sample_data() -> pd.DataFrame:
    rng = np.random.default_rng(7)
    words = SAMPLE_QUERIES
    n = len(words)
    pos = np.round(rng.uniform(1, 35, n), 1)
    imp = rng.integers(200, 20000, n)
    ctr = np.array([EXPECTED_CTR.get(int(p), 0.008) for p in pos]) * rng.uniform(0.3, 1.5, n)
    clicks = np.round(imp * ctr).astype(int)
    prev_clicks = np.maximum(0, np.round(clicks * rng.uniform(0.5, 1.6, n))).astype(int)
    return pd.DataFrame({"key": words, "clicks": clicks, "impressions": imp, "ctr": clicks / imp,
                         "position": pos, "prev_clicks": prev_clicks,
                         "prev_impressions": np.round(imp * rng.uniform(0.7, 1.3, n)).astype(int),
                         "prev_position": np.round(pos + rng.uniform(-4, 4, n), 1)})


SAMPLE_QUERIES = ["seo tools", "keyword research", "local seo", "seo audit checklist", "backlink checker",
                  "meta description length", "how to rank on google", "technical seo", "seo for small business",
                  "content marketing tips", "schema markup generator", "page speed test", "google search console",
                  "seo agency near me", "on page seo", "free seo checker", "link building strategies",
                  "core web vitals", "title tag length", "best seo software", "ecommerce seo", "seo vs sem",
                  "what is seo", "seo pricing", "internal linking", "keyword difficulty", "long tail keywords",
                  "image seo", "mobile seo", "seo reporting"]


def sample_query_page() -> pd.DataFrame:
    """Fake query+page rows: some queries spread across several pages, some with zero clicks."""
    rng = np.random.default_rng(11)
    pages = ["https://example.com/", "https://example.com/blog/seo-guide", "https://example.com/blog/seo-audit",
             "https://example.com/services/seo", "https://example.com/tools/seo-checker",
             "https://example.com/blog/local-seo", "https://example.com/pricing", "https://example.com/blog/on-page-seo"]
    rows = []
    for q in SAMPLE_QUERIES:
        for p in rng.choice(pages, size=rng.integers(1, 4), replace=False):
            pos = round(float(rng.uniform(1, 40)), 1)
            imp = int(rng.integers(20, 6000))
            ctr = EXPECTED_CTR.get(int(pos), 0.004) * float(rng.uniform(0, 1.4))
            clicks = int(imp * ctr) if rng.random() > 0.25 else 0
            rows.append({"query": q, "page": p, "clicks": clicks, "impressions": imp,
                         "ctr": clicks / imp, "position": pos})
    return pd.DataFrame(rows)


def api_query(session, site, start, end, dims: list[str], limit=25000) -> pd.DataFrame:
    """Search Analytics query for one or more dimensions, paging through results."""
    rows, start_row = [], 0
    while True:
        body = {"startDate": str(start), "endDate": str(end), "dimensions": dims,
                "rowLimit": min(limit, 25000), "startRow": start_row}
        r = session.post(f"{GSC_API}/sites/{quote(site, safe='')}/searchAnalytics/query", json=body, timeout=90)
        if r.status_code != 200:
            raise RuntimeError(f"{r.status_code}: {r.text[:300]}")
        batch = r.json().get("rows", [])
        rows.extend(batch)
        start_row += len(batch)
        if len(batch) < 25000 or start_row >= limit:
            break
    names = dims if len(dims) > 1 else ["key"]
    return pd.DataFrame([{**dict(zip(names, x["keys"])), "clicks": x["clicks"], "impressions": x["impressions"],
                          "ctr": x["ctr"], "position": x["position"]} for x in rows],
                        columns=names + ["clicks", "impressions", "ctr", "position"])


def likely_cause(pos: float) -> str:
    p = round(pos) if pd.notna(pos) else 99
    if p <= 5:
        return "Snippet problem: rewrite title/meta or check AI Overview"
    if p <= 10:
        return "Bottom of page 1: improve content and internal links"
    return "Ranking problem: needs content/SEO work"


# ---------------------------------------------------------------- source picker
source = st.radio("Data source", ["Upload GSC export", "Connect with service account", "Try sample data"],
                  horizontal=True)
if st.session_state.get("gsc_source") != source:   # switching source clears the old results
    for k in ("gsc", "gsc_extra"):
        st.session_state.pop(k, None)
    st.session_state["gsc_source"] = source

if source == "Upload GSC export":
    st.markdown("In Search Console go to **Performance → Search results**, pick a date range "
                "(use **Compare** to see gains and losses), then **Export → Download CSV**. "
                "Upload the ZIP, or `Queries.csv` and/or `Pages.csv`.")
    ups = st.file_uploader("GSC export", type=["zip", "csv"], accept_multiple_files=True)
    if ups:
        try:
            tables = {}
            for up in ups:
                tables.update(read_upload(up))
            if not tables:
                st.error("No Queries.csv or Pages.csv found in that upload.")
            else:
                pick = st.selectbox("Table", list(tables)) if len(tables) > 1 else list(tables)[0]
                extra = {"query": None, "page": None, "qp": None}
                for name, raw in tables.items():
                    kind = table_kind(name, raw)
                    if kind:
                        extra[kind] = parse_export(raw)
                st.session_state["gsc"] = (parse_export(tables[pick]), pick)
                st.session_state["gsc_extra"] = extra
        except Exception as e:
            st.error(f"Couldn't read that file: {e}")

elif source == "Connect with service account":
    with st.expander("How to set this up (one time)", expanded="gsc" not in st.session_state):
        st.markdown(
            "1. In **Google Cloud Console**, create a project and enable the **Google Search Console API**.\n"
            "2. Create a **service account** and download its JSON key.\n"
            "3. In **Search Console → Settings → Users and permissions**, add the service account's email "
            "(`…@…iam.gserviceaccount.com`) as a user with *Restricted* access.\n"
            "4. Upload the JSON key below. It stays in this browser session and isn't saved to disk.")
    key_file = st.file_uploader("Service account JSON key", type=["json"])
    if key_file:
        try:
            from google.auth.transport.requests import AuthorizedSession
            from google.oauth2 import service_account
        except ImportError:
            st.error("Install the Google auth library first: `pip install google-auth`")
            st.stop()
        creds = service_account.Credentials.from_service_account_info(
            json.load(key_file), scopes=["https://www.googleapis.com/auth/webmasters.readonly"])
        session = AuthorizedSession(creds)
        try:
            sites = [s["siteUrl"] for s in session.get(f"{GSC_API}/sites", timeout=30).json().get("siteEntry", [])]
        except Exception as e:
            st.error(f"Couldn't list sites: {e}")
            sites = []
        if not sites:
            st.warning("No properties found. Add the service account's email as a user in Search Console.")
        else:
            c1, c2, c3 = st.columns(3)
            site = c1.selectbox("Property", sites)
            dim = c2.selectbox("Group by", ["query", "page"])
            days = c3.selectbox("Period", [7, 28, 90], index=1, format_func=lambda d: f"Last {d} days vs previous")
            if st.button("Fetch data", type="primary"):
                end = date.today() - timedelta(days=3)  # GSC data lags 2–3 days
                start = end - timedelta(days=days - 1)
                p_end, p_start = start - timedelta(days=1), start - timedelta(days=days)
                with st.spinner("Querying Search Console (4 requests)…"):
                    try:
                        q_cur = api_query(session, site, start, end, ["query"])
                        pg_cur = api_query(session, site, start, end, ["page"])
                        prev = api_query(session, site, p_start, p_end, [dim])
                        qp = api_query(session, site, start, end, ["query", "page"])
                    except Exception as e:
                        st.error(str(e))
                        st.stop()
                cur = q_cur if dim == "query" else pg_cur
                prev = prev.rename(columns={c: f"prev_{c}" for c in prev.columns if c != "key"})
                merged = cur.merge(prev, on="key", how="outer").fillna(
                    {"clicks": 0, "impressions": 0, "prev_clicks": 0, "prev_impressions": 0})
                st.session_state["gsc"] = (merged, f"{site} · {dim} · {start} → {end}")
                st.session_state["gsc_extra"] = {"query": q_cur, "page": pg_cur, "qp": qp}
else:
    qp_sample = sample_query_page()
    st.session_state["gsc"] = (sample_data(), "Sample data")
    st.session_state["gsc_extra"] = {"query": aggregate(qp_sample, "query"), "page": aggregate(qp_sample, "page"),
                                     "qp": qp_sample}

# ---------------------------------------------------------------- analysis
if "gsc" not in st.session_state:
    st.stop()

df, label = st.session_state["gsc"]
extra = st.session_state.get("gsc_extra", {"query": None, "page": None, "qp": None})
st.divider()
st.subheader(f"Results: {label}")
has_prev = "prev_clicks" in df

tot_clicks, tot_imp = df["clicks"].sum(), df["impressions"].sum()
c = st.columns(4)
c[0].metric("Clicks", f"{tot_clicks:,.0f}",
            f"{tot_clicks - df['prev_clicks'].sum():+,.0f}" if has_prev else None)
c[1].metric("Impressions", f"{tot_imp:,.0f}",
            f"{tot_imp - df['prev_impressions'].sum():+,.0f}" if "prev_impressions" in df else None)
c[2].metric("Avg CTR", f"{(tot_clicks / tot_imp if tot_imp else 0):.2%}")
wpos = (df["position"] * df["impressions"]).sum() / tot_imp if tot_imp else 0
c[3].metric("Avg position (weighted)", f"{wpos:.1f}")

tabs = st.tabs(["🎯 Striking distance", "📉 Low CTR", "🚫 Zero clicks", "⚔️ Cannibalization",
                "↕️ Winners & losers", "🏆 Top performers", "📄 All data"])

with tabs[0]:
    st.write("Rows ranking just off the top spots. A content refresh, better internal links or a few "
             "backlinks can push these onto page 1 or into the top 3.")
    a, b = st.columns(2)
    lo, hi = a.slider("Position range", 1.0, 50.0, (8.0, 20.0), step=0.5)
    min_imp = b.number_input("Min impressions", 0, value=100, step=50)
    sd = df[df["position"].between(lo, hi) & (df["impressions"] >= min_imp)].copy()
    # Opportunity = extra clicks if it reached position 3
    sd["potential_clicks_at_#3"] = (sd["impressions"] * EXPECTED_CTR[3] - sd["clicks"]).clip(lower=0).round()
    sd = sd.sort_values("potential_clicks_at_#3", ascending=False)
    st.dataframe(sd[["key", "clicks", "impressions", "ctr", "position", "potential_clicks_at_#3"]],
                 width="stretch", hide_index=True, column_config={"ctr": PCT})
    st.download_button("Download CSV", sd.to_csv(index=False), "striking_distance.csv")

with tabs[1]:
    st.write("Results whose CTR is well below the typical CTR for their position. Rewrite the title and "
             "meta description to earn more clicks without needing a better ranking.")
    a, b = st.columns(2)
    ratio = a.slider("Flag if CTR is below this share of the expected CTR", 0.1, 1.0, 0.5, step=0.05)
    min_imp2 = b.number_input("Min impressions ", 0, value=200, step=50)
    low = df[(df["position"] <= 10) & (df["impressions"] >= min_imp2)].copy()
    low["expected_ctr"] = low["position"].round().clip(1, 10).astype(int).map(EXPECTED_CTR)
    low = low[low["ctr"] < low["expected_ctr"] * ratio]
    low["missed_clicks"] = ((low["expected_ctr"] - low["ctr"]) * low["impressions"]).round()
    low = low.sort_values("missed_clicks", ascending=False)
    st.dataframe(low[["key", "clicks", "impressions", "ctr", "expected_ctr", "position", "missed_clicks"]],
                 width="stretch", hide_index=True, column_config={"ctr": PCT, "expected_ctr": PCT})
    st.caption("Expected CTR uses rough industry averages. SERP features such as ads, AI Overviews "
               "and maps change these a lot by keyword.")

# ---------------------------------------------------------------- zero clicks
with tabs[2]:
    st.write("Queries and pages that Google showed but nobody clicked in this period. "
             "The likely cause is based on average position.")
    zc_min = st.slider("Min impressions", 0, 1000, 50, step=10, key="zc_min")

    def zero_clicks(t: pd.DataFrame | None, name: str) -> pd.DataFrame | None:
        if t is None or t.empty:
            return None
        z = t[(t["clicks"] == 0) & (t["impressions"] >= zc_min)].copy()
        z["likely_cause"] = z["position"].map(likely_cause)
        z = z.sort_values("impressions", ascending=False)[["key", "impressions", "position", "likely_cause"]]
        return z.rename(columns={"key": name})

    # Fall back to the main table when only one kind was loaded (e.g. a single CSV).
    q_tab, p_tab = extra.get("query"), extra.get("page")
    if q_tab is None and p_tab is None:
        kind = table_kind(label, df.rename(columns={"key": label}))
        q_tab, p_tab = (df, None) if kind != "page" else (None, df)

    for title, tbl, fname in [("Queries with 0 clicks", zero_clicks(q_tab, "query"), "zero_click_queries.csv"),
                              ("Pages with 0 clicks", zero_clicks(p_tab, "page"), "zero_click_pages.csv")]:
        st.markdown(f"#### {title}")
        if tbl is None:
            st.info(f"Upload {'Queries.csv' if 'Quer' in title else 'Pages.csv'} (or the full ZIP) to see this table.")
        elif tbl.empty:
            st.success(f"Nothing with 0 clicks and at least {zc_min} impressions.")
        else:
            st.caption(f"{len(tbl):,} rows · {tbl['impressions'].sum():,.0f} impressions with no clicks")
            st.dataframe(tbl, width="stretch", hide_index=True,
                         column_config={"likely_cause": st.column_config.TextColumn(width="large")})
            st.download_button("Download CSV", tbl.to_csv(index=False), fname, key=f"dl_{fname}")

    st.markdown("#### Zero-click queries for one page")
    qp = extra.get("qp")
    if qp is None:
        st.info("This view needs query + page data together, which CSV exports don't include. "
                "Use **Connect with service account** to see each page's zero-click queries.")
    else:
        zqp = qp[(qp["clicks"] == 0) & (qp["impressions"] >= zc_min)].copy()
        if zqp.empty:
            st.success("No page has zero-click queries above this impressions threshold.")
        else:
            counts = zqp.groupby("page")["impressions"].sum().sort_values(ascending=False)
            page = st.selectbox("Page", counts.index,
                                format_func=lambda p: f"{p}  ({counts[p]:,.0f} zero-click impressions)")
            one = zqp[zqp["page"] == page].copy()
            one["likely_cause"] = one["position"].map(likely_cause)
            one = one.sort_values("impressions", ascending=False)[["query", "impressions", "position", "likely_cause"]]
            st.dataframe(one, width="stretch", hide_index=True)
            st.download_button("Download CSV", one.to_csv(index=False), "zero_click_queries_for_page.csv")

# ---------------------------------------------------------------- cannibalization
with tabs[3]:
    st.write("Queries where two or more of your pages rank in the top 20 and share the clicks. "
             "Pages competing for the same query can hold each other back. Usually one page should own the "
             "query: merge or redirect the others, or re-target them to different keywords.")
    qp = extra.get("qp")
    if qp is None:
        st.warning("**Cannibalization needs the service-account connection.** CSV exports from Search Console list "
                   "queries and pages separately, so they can't show which pages rank for which query. "
                   "Choose **Connect with service account** above.")
    else:
        a, b, c3 = st.columns(3)
        max_pos = a.slider("Pages ranking within top", 5, 50, 20, key="cn_pos")
        min_q_imp = b.number_input("Min impressions per query", 0, value=50, step=10, key="cn_imp")
        split_only = c3.checkbox("Only where clicks are split (2+ pages with clicks)", value=True)

        top = qp[qp["position"] <= max_pos]
        stats = top.groupby("query").agg(pages=("page", "nunique"),
                                         pages_with_clicks=("clicks", lambda s: int((s > 0).sum())),
                                         total_clicks=("clicks", "sum"),
                                         total_impressions=("impressions", "sum"))
        flagged = stats[(stats["pages"] >= 2) & (stats["total_impressions"] >= min_q_imp)]
        if split_only:
            flagged = flagged[flagged["pages_with_clicks"] >= 2]

        if flagged.empty:
            st.success("No cannibalization found with these settings.")
        else:
            detail = top[top["query"].isin(flagged.index)].copy()
            # Suggested owner: most clicks, then best position.
            detail = detail.sort_values(["query", "clicks", "position"], ascending=[True, False, True])
            detail["role"] = np.where(detail.groupby("query").cumcount() == 0, "✅ Suggested owner", "Competing")
            detail["click_share"] = detail["clicks"] / detail.groupby("query")["clicks"].transform("sum").replace(0, np.nan)
            owners = detail[detail["role"] != "Competing"].set_index("query")
            summary = flagged.join(owners[["page", "click_share"]]).rename(
                columns={"page": "suggested_owner", "click_share": "owner_click_share"}).reset_index()
            summary = summary.sort_values("total_clicks", ascending=False)

            m = st.columns(3)
            m[0].metric("Cannibalized queries", len(summary))
            m[1].metric("Clicks on those queries", f"{summary['total_clicks'].sum():,.0f}")
            m[2].metric("Pages involved", detail["page"].nunique())

            st.dataframe(summary[["query", "pages", "total_clicks", "total_impressions",
                                  "suggested_owner", "owner_click_share"]],
                         width="stretch", hide_index=True, column_config={"owner_click_share": PCT})

            st.markdown("#### Compare pages for a query")
            q = st.selectbox("Query", summary["query"])
            rows = detail[detail["query"] == q]
            cols = st.columns(min(len(rows), 4))
            for col, (_, r) in zip(cols, rows.head(4).iterrows()):
                with col, st.container(border=True):
                    st.markdown(f"**{r['role']}**")
                    st.caption(r["page"])
                    st.metric("Clicks", f"{r['clicks']:,.0f}",
                              f"{r['click_share']:.0%} of clicks" if pd.notna(r["click_share"]) else None,
                              delta_color="off")
                    st.metric("Avg position", f"{r['position']:.1f}")
                    st.metric("Impressions", f"{r['impressions']:,.0f}")
            if len(rows) > 4:
                st.caption(f"+{len(rows) - 4} more pages in the table below.")

            st.markdown("#### All competing pages")
            out = detail[["query", "role", "page", "clicks", "click_share", "impressions", "position"]]
            st.dataframe(out, width="stretch", hide_index=True, column_config={"click_share": PCT})
            st.download_button("Download CSV", out.to_csv(index=False), "cannibalization.csv")

with tabs[4]:
    if not has_prev:
        st.info("Export with **Compare** turned on in Search Console, or use the API connection, to see changes.")
    else:
        ch = df.copy()
        ch["click_change"] = ch["clicks"] - ch["prev_clicks"]
        if "prev_position" in ch:
            ch["position_change"] = (ch["prev_position"] - ch["position"]).round(1)  # + means moved up
        cols = ["key", "prev_clicks", "clicks", "click_change"] + (["position_change"] if "position_change" in ch else [])
        a, b = st.columns(2)
        with a:
            st.markdown("**📉 Biggest losers**")
            st.dataframe(ch.nsmallest(25, "click_change")[cols], width="stretch", hide_index=True)
        with b:
            st.markdown("**📈 Biggest winners**")
            st.dataframe(ch.nlargest(25, "click_change")[cols], width="stretch", hide_index=True)
        st.caption("Position change: positive means it moved up the rankings.")

with tabs[5]:
    top20 = df.nlargest(20, "clicks")
    st.bar_chart(top20, x="key", y="clicks", horizontal=True, sort="-clicks")

with tabs[6]:
    st.dataframe(df, width="stretch", hide_index=True, column_config={"ctr": PCT})
    st.download_button("Download CSV", df.to_csv(index=False), "gsc_data.csv")
