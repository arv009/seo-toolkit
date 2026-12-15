"""Shared look and feel: theme CSS plus small HTML components (header, KPI cards, gauges, badges).

Design: white cards on a light grey canvas, one orange accent, Inter font, no emojis.
"""

import html
import math

import streamlit as st

ORANGE = "#F26B1D"
ORANGE_SOFT = "#FFF1E8"
INK = "#1E2432"
MUTED = "#6B7280"
LINE = "#E6E8EF"
CANVAS = "#F6F7FB"
GREEN, AMBER, RED, BLUE, GREY = "#16A34A", "#F59E0B", "#DC2626", "#2563EB", "#9CA3AF"

TONES = {"good": GREEN, "warn": AMBER, "bad": RED, "info": BLUE, "neutral": GREY, "accent": ORANGE}

CSS = f"""
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800&display=swap');

html, body, [class*="css"], .stMarkdown, .stText, button, input, textarea, select,
h1, h2, h3, h4, h5, h6, p, li, label, td, th {{
  font-family: 'Inter', system-ui, -apple-system, 'Segoe UI', sans-serif !important;
}}
button p, .stPageLink p {{ white-space: nowrap; }}

/* Home hero: one card holding the headline and the search bar */
.st-key-hero, .st-key-signin {{ background: #fff; border: 1px solid {LINE}; border-radius: 16px; padding: 34px 36px 22px;
  box-shadow: 0 1px 3px rgba(16,24,40,.05); margin-bottom: 18px;
  background-image: radial-gradient(circle at 100% 0%, {ORANGE_SOFT} 0, rgba(255,255,255,0) 45%); }}
.st-key-hero h1, .st-key-signin h1 {{ font-size: 2.1rem; font-weight: 800; margin: 0 0 6px; color: {INK}; padding: 0; }}
.st-key-hero p.tk-hero-sub, .st-key-signin p.tk-hero-sub {{ color: {MUTED}; margin: 0 0 14px; font-size: 1.02rem; }}
.st-key-hero div[data-testid="stForm"] {{ border: none !important; box-shadow: none; padding: 0; background: transparent; }}
.st-key-hero .stTextInput input {{ min-height: 50px; font-size: 1.02rem; }}
.st-key-hero .stFormSubmitButton > button {{ min-height: 50px; }}
.stApp {{ background: {CANVAS}; }}
[data-testid="stHeader"] {{ background: transparent; }}
[data-testid="stDecoration"] {{ display: none; }}
.block-container {{ padding-top: 2.2rem; padding-bottom: 4rem; max-width: 1280px; }}
h1, h2, h3, h4 {{ color: {INK}; letter-spacing: -0.01em; }}

/* Sidebar */
[data-testid="stSidebar"] {{ background: #FFFFFF; border-right: 1px solid {LINE}; }}
[data-testid="stSidebarNav"] a, [data-testid="stSidebarNavLink"] {{ border-radius: 8px; }}
[data-testid="stSidebarNavLink"][aria-current="page"], [data-testid="stSidebarNav"] a[aria-current="page"] {{
  background: {ORANGE_SOFT} !important;
}}
[data-testid="stSidebarNavLink"][aria-current="page"] span {{ color: {ORANGE} !important; font-weight: 600; }}
[data-testid="stNavSectionHeader"] {{
  text-transform: uppercase; font-size: 0.68rem !important; letter-spacing: 0.08em; color: {MUTED} !important;
  font-weight: 600; margin-top: 0.8rem;
}}

/* Cards: ui.card() containers, metrics, expanders, forms */
[class*="st-key-tkcard-"] {{ background: #FFFFFF; border-color: {LINE} !important; border-radius: 12px !important;
  box-shadow: 0 1px 2px rgba(16, 24, 40, 0.04); padding: 18px 20px !important; }}
[data-testid="stVerticalBlockBorderWrapper"]:has(> div > [data-testid="stVerticalBlock"]) ,
div[data-testid="stForm"], [data-testid="stExpander"] details {{
  background: #FFFFFF; border: 1px solid {LINE} !important; border-radius: 12px !important;
  box-shadow: 0 1px 2px rgba(16, 24, 40, 0.04);
}}
div[data-testid="stForm"] {{ padding: 1.2rem 1.3rem; }}
[data-testid="stMetric"] {{
  background: #FFFFFF; border: 1px solid {LINE}; border-radius: 12px; padding: 14px 16px;
  box-shadow: 0 1px 2px rgba(16, 24, 40, 0.04);
}}
[data-testid="stMetricLabel"] p {{ color: {MUTED}; font-size: 0.8rem; font-weight: 500; }}
[data-testid="stMetricValue"] {{ color: {INK}; font-weight: 700; }}

/* Inputs and buttons */
.stTextInput input, .stTextArea textarea, .stNumberInput input, [data-baseweb="select"] > div {{
  border-radius: 8px !important; background: #FFFFFF !important; border-color: {LINE} !important;
}}
.stTextInput input {{ min-height: 44px; }}
.stTextInput [data-baseweb="input"], .stTextArea [data-baseweb="textarea"] {{
  border: 1px solid #D5D9E2 !important; border-radius: 8px !important; background: #fff !important; }}
.stTextInput [data-baseweb="input"]:focus-within, .stTextArea [data-baseweb="textarea"]:focus-within {{
  border-color: {ORANGE} !important; box-shadow: 0 0 0 3px {ORANGE_SOFT}; }}
.tk-tool-title {{ font-size: 1.05rem; font-weight: 700; color: {INK}; margin: 2px 0 4px; display: flex;
  align-items: center; gap: 8px; }}
.stButton > button, .stDownloadButton > button, .stFormSubmitButton > button, .stLinkButton > a {{
  border-radius: 8px; font-weight: 600; min-height: 42px; padding: 0 1.1rem;
}}
.stButton > button[kind="primary"], .stFormSubmitButton > button[kind="primaryFormSubmit"],
.stFormSubmitButton > button[kind="primary"] {{
  background: {ORANGE}; border-color: {ORANGE}; color: #fff;
}}
.stButton > button[kind="primary"]:hover, .stFormSubmitButton > button:hover {{ filter: brightness(0.95); }}

/* Tabs */
.stTabs [data-baseweb="tab-list"] {{ gap: 4px; border-bottom: 1px solid {LINE}; }}
.stTabs [data-baseweb="tab"] {{ font-weight: 600; color: {MUTED}; padding: 10px 14px; }}
.stTabs [aria-selected="true"] {{ color: {ORANGE} !important; }}
.stTabs [data-baseweb="tab-highlight"] {{ background-color: {ORANGE}; }}

/* Tables */
[data-testid="stDataFrame"] {{ border: 1px solid {LINE}; border-radius: 10px; overflow: hidden; background: #fff; }}

/* Components */
.tk-eyebrow {{ color: {ORANGE}; font-size: 0.75rem; font-weight: 700; text-transform: uppercase;
  letter-spacing: 0.08em; margin-bottom: 4px; }}
.tk-title {{ font-size: 1.85rem; font-weight: 800; color: {INK}; line-height: 1.2; margin: 0; }}
.tk-sub {{ color: {MUTED}; font-size: 0.98rem; margin: 6px 0 18px; max-width: 820px; }}
.tk-card {{ background: #fff; border: 1px solid {LINE}; border-radius: 12px; padding: 16px 18px;
  box-shadow: 0 1px 2px rgba(16,24,40,.04); height: 100%; }}
.tk-kpis {{ display: grid; gap: 12px; margin: 4px 0 16px; }}
.tk-kpi-label {{ color: {MUTED}; font-size: 0.78rem; font-weight: 600; text-transform: uppercase; letter-spacing: .04em; }}
.tk-kpi-value {{ color: {INK}; font-size: 1.75rem; font-weight: 800; margin-top: 4px; line-height: 1.15; }}
.tk-kpi-note {{ color: {MUTED}; font-size: 0.8rem; margin-top: 4px; }}
.tk-kpi-bar {{ height: 4px; border-radius: 4px; margin-bottom: 12px; width: 36px; }}
.tk-badge {{ display: inline-block; padding: 2px 10px; border-radius: 999px; font-size: 0.74rem;
  font-weight: 700; letter-spacing: .02em; }}
.tk-row {{ display: flex; gap: 14px; align-items: flex-start; padding: 12px 4px; border-bottom: 1px solid {LINE}; }}
.tk-row:last-child {{ border-bottom: none; }}
.tk-row-title {{ font-weight: 600; color: {INK}; }}
.tk-row-detail {{ color: {MUTED}; font-size: 0.88rem; margin-top: 2px; word-break: break-word; }}
.tk-row-tip {{ color: {INK}; font-size: 0.85rem; margin-top: 6px; background: {CANVAS}; border-radius: 6px;
  padding: 6px 10px; }}
.tk-gauge {{ text-align: center; }}
.tk-gauge-label {{ color: {MUTED}; font-size: 0.82rem; font-weight: 600; margin-top: -6px; }}
.tk-legend {{ display: grid; gap: 8px; font-size: 0.88rem; color: {INK}; }}
.tk-legend span.dot {{ display: inline-block; width: 10px; height: 10px; border-radius: 50%; margin-right: 8px; }}
.tk-hero {{ background: #fff; border: 1px solid {LINE}; border-radius: 16px; padding: 34px 36px 26px;
  box-shadow: 0 1px 3px rgba(16,24,40,.05); margin-bottom: 22px;
  background-image: radial-gradient(circle at 100% 0%, {ORANGE_SOFT} 0, rgba(255,255,255,0) 45%); }}
.tk-hero h1 {{ font-size: 2.1rem; font-weight: 800; margin: 0 0 6px; color: {INK}; }}
.tk-hero p {{ color: {MUTED}; margin: 0; font-size: 1.02rem; }}
.tk-tool-icon {{ width: 40px; height: 40px; border-radius: 10px; background: {ORANGE_SOFT}; color: {ORANGE};
  display: flex; align-items: center; justify-content: center; font-size: 22px; margin-bottom: 10px; }}
.tk-section {{ font-size: 1.1rem; font-weight: 700; color: {INK}; margin: 18px 0 2px; }}
.tk-section-sub {{ color: {MUTED}; font-size: 0.88rem; margin-bottom: 10px; }}
</style>
"""


def inject_css():
    st.session_state["_tk_cards"] = 0  # card keys restart each run so they stay stable
    st.html(CSS)


def card(height: int | None = None):
    """White bordered card (a keyed st.container, so the CSS can target it)."""
    n = st.session_state.get("_tk_cards", 0) + 1
    st.session_state["_tk_cards"] = n
    kwargs = {"border": True, "key": f"tkcard-{n}"}
    if height:
        kwargs["height"] = height
    return st.container(**kwargs)


# ---------------------------------------------------------------- text helpers
def esc(s) -> str:
    return html.escape(str(s))


def header(title: str, subtitle: str = "", eyebrow: str = ""):
    """Page title block."""
    st.html(
        (f'<div class="tk-eyebrow">{esc(eyebrow)}</div>' if eyebrow else "")
        + f'<h1 class="tk-title">{esc(title)}</h1>'
        + (f'<p class="tk-sub">{esc(subtitle)}</p>' if subtitle else "")
    )


def section(title: str, subtitle: str = ""):
    st.html(f'<div class="tk-section">{esc(title)}</div>'
            + (f'<div class="tk-section-sub">{esc(subtitle)}</div>' if subtitle else ""))


def badge(text: str, tone: str = "neutral") -> str:
    """Inline pill, returned as HTML (use inside st.html / st.markdown(unsafe_allow_html=True))."""
    color = TONES.get(tone, tone)
    return (f'<span class="tk-badge" style="color:{color};background:{color}1A;'
            f'border:1px solid {color}33">{esc(text)}</span>')


PRIORITY_TONE = {"High": "bad", "Medium": "warn", "Low": "info"}
STATUS_LABEL = {"pass": ("Passed", "good"), "warn": ("Warning", "warn"), "fail": ("Error", "bad")}


def score_tone(score: float) -> str:
    return "good" if score >= 80 else "warn" if score >= 50 else "bad"


# ---------------------------------------------------------------- KPI cards
def kpi_row(items: list[dict], columns: int | None = None):
    """items: [{"label", "value", "note"?, "tone"?}] rendered as a row of cards."""
    cols = columns or len(items)
    cards = []
    for it in items:
        color = TONES.get(it.get("tone", "accent"), ORANGE)
        cards.append(
            f'<div class="tk-card"><div class="tk-kpi-bar" style="background:{color}"></div>'
            f'<div class="tk-kpi-label">{esc(it["label"])}</div>'
            f'<div class="tk-kpi-value">{esc(it["value"])}</div>'
            + (f'<div class="tk-kpi-note">{esc(it["note"])}</div>' if it.get("note") else "")
            + "</div>")
    st.html(f'<div class="tk-kpis" style="grid-template-columns:repeat({cols},minmax(0,1fr))">'
            + "".join(cards) + "</div>")


# ---------------------------------------------------------------- gauges and donuts
def _svg_img(svg: str, width: int, height: int, alt: str = "") -> str:
    """st.html strips inline <svg>, so embed SVG graphics as data-URI images."""
    import base64
    data = base64.b64encode(svg.encode()).decode()
    return (f'<img src="data:image/svg+xml;base64,{data}" width="{width}" height="{height:.0f}" '
            f'alt="{esc(alt)}" style="display:block;margin:0 auto">')


def gauge_svg(score: float | None, label: str = "", size: int = 170, suffix: str = "") -> str:
    """Semicircle score gauge (0–100) as HTML."""
    r, cx, cy, w = 70, 90, 88, 14
    s = 0 if score is None else max(0.0, min(100.0, float(score)))
    color = TONES[score_tone(s)] if score is not None else GREY
    # Arc from 180° to 0°; the filled part ends at angle a.
    a = math.pi * (1 - s / 100)
    x, y = cx + r * math.cos(a), cy - r * math.sin(a)
    track = f"M {cx - r} {cy} A {r} {r} 0 0 1 {cx + r} {cy}"
    fill = f"M {cx - r} {cy} A {r} {r} 0 0 1 {x:.2f} {y:.2f}" if s > 0 else ""
    value = "–" if score is None else f"{int(round(s))}{suffix}"
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 180 104">'
           f'<path d="{track}" fill="none" stroke="{LINE}" stroke-width="{w}" stroke-linecap="round"/>'
           + (f'<path d="{fill}" fill="none" stroke="{color}" stroke-width="{w}" stroke-linecap="round"/>' if fill else "")
           + f'<text x="{cx}" y="{cy - 8}" text-anchor="middle" font-size="34" font-weight="800" fill="{INK}" '
             f'font-family="Inter, Helvetica, Arial, sans-serif">{esc(value)}</text></svg>')
    return ('<div class="tk-gauge">' + _svg_img(svg, size, size * 104 / 180, f"{label}: {value}")
            + (f'<div class="tk-gauge-label">{esc(label)}</div>' if label else "") + "</div>")


def gauge(score: float | None, label: str = "", size: int = 170, suffix: str = ""):
    st.html(gauge_svg(score, label, size, suffix))


def donut(segments: list[tuple[str, float, str]], center: str = "", center_label: str = "", size: int = 150):
    """segments: [(label, value, tone_or_color)]. Renders a donut with a legend to its right."""
    total = sum(v for _, v, _ in segments) or 1
    r, c = 52, 2 * math.pi * 52
    offset, arcs = 0.0, []
    for _, v, tone in segments:
        if v <= 0:
            continue
        frac = v / total
        color = TONES.get(tone, tone)
        arcs.append(f'<circle r="{r}" cx="70" cy="70" fill="none" stroke="{color}" stroke-width="18" '
                    f'stroke-dasharray="{frac * c:.2f} {c:.2f}" stroke-dashoffset="{-offset * c:.2f}" '
                    f'transform="rotate(-90 70 70)"/>')
        offset += frac
    legend = "".join(
        f'<div><span class="dot" style="background:{TONES.get(t, t)}"></span>{esc(l)} '
        f'<b style="float:right;margin-left:16px">{v:,.0f}</b></div>' for l, v, t in segments)
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 140 140">'
           f'<circle r="{r}" cx="70" cy="70" fill="none" stroke="{LINE}" stroke-width="18"/>{"".join(arcs)}'
           f'<text x="70" y="72" text-anchor="middle" font-size="24" font-weight="800" fill="{INK}" '
           f'font-family="Inter, Helvetica, Arial, sans-serif">{esc(center)}</text>'
           f'<text x="70" y="92" text-anchor="middle" font-size="11" fill="{MUTED}" '
           f'font-family="Inter, Helvetica, Arial, sans-serif">{esc(center_label)}</text></svg>')
    st.html(f'<div style="display:flex;align-items:center;gap:18px;flex-wrap:nowrap">'
            f'<div style="flex:none">{_svg_img(svg, size, size, center_label)}</div>'
            f'<div class="tk-legend" style="min-width:0;flex:1">{legend}</div></div>')


def bar_rows(rows: list[dict], value_width: int = 52):
    """Labelled horizontal bars: rows of {"label", "value" (text), "frac" (0-1), "tone"}."""
    out = []
    for r in rows:
        color = TONES.get(r.get("tone", "accent"), r.get("tone", ORANGE))
        w = max(0.0, min(1.0, float(r.get("frac") or 0))) * 100
        out.append(
            f'<div style="display:flex;align-items:center;gap:10px;padding:7px 0;border-bottom:1px solid {LINE}">'
            f'<div style="flex:1 1 auto;min-width:0;font-size:.9rem;color:{INK};white-space:nowrap;overflow:hidden;'
            f'text-overflow:ellipsis">{esc(r["label"])}</div>'
            f'<div style="flex:0 0 {value_width}px;text-align:right;font-weight:700;color:{INK}">{esc(r["value"])}</div>'
            f'<div style="flex:0 0 34%;background:{LINE};border-radius:4px;height:12px;overflow:hidden">'
            f'<div style="width:{w:.1f}%;height:12px;background:{color};border-radius:4px"></div></div></div>')
    st.html("".join(out))


# ---------------------------------------------------------------- check list rows
def check_rows(rows: list[dict]):
    """rows: [{"status": pass|warn|fail, "title", "detail", "tip"?}] as one card with a row per check."""
    out = []
    for r in rows:
        label, tone = STATUS_LABEL[r["status"]]
        tip = r.get("tip") if r["status"] != "pass" else ""
        out.append(
            f'<div class="tk-row"><div style="min-width:84px">{badge(label, tone)}</div><div>'
            f'<div class="tk-row-title">{esc(r["title"])}</div>'
            f'<div class="tk-row-detail">{esc(r["detail"])}</div>'
            + (f'<div class="tk-row-tip"><b>How to fix:</b> {esc(tip)}</div>' if tip else "")
            + "</div></div>")
    st.html(f'<div class="tk-card" style="padding:4px 18px">{"".join(out)}</div>')


def chart_color() -> str:
    return ORANGE


# ---------------------------------------------------------------- tool registry (navigation + dashboard)
TOOLS = [
    # (file, title, material icon, sidebar section, url path, description)
    ("pages/16_Action_Plan.py", "What to Fix First", "checklist", "Site analysis", "action-plan",
     "Claude turns your audit, Search Console and speed data into a short, prioritised to-do list."),
    ("pages/2_Site_Audit.py", "Site Audit", "travel_explore", "Site analysis", "site-audit",
     "Crawl a whole website: health and AI Discoverability scores, what's new since last time, and every issue to fix."),
    ("pages/1_On-Page_Checker.py", "On-Page Checker", "fact_check", "Site analysis", "on-page",
     "Score a single page on titles, meta tags, headings, content, images, canonicals and schema."),
    ("pages/12_Core_Web_Vitals.py", "Core Web Vitals", "speed", "Site analysis", "core-web-vitals",
     "Real-user loading and responsiveness data from Google, plus the fixes that save the most time."),
    ("pages/4_Search_Console.py", "Search Console", "query_stats", "Search performance", "search-console",
     "Striking-distance keywords, low CTR, zero clicks, cannibalization, winners and losers."),
    ("pages/15_Rank_Tracker.py", "Rank Tracker", "trending_up", "Search performance", "rank-tracker",
     "Daily Google positions for your keywords, and every keyword each page ranks for. Free and unlimited."),
    ("pages/13_Change_Tracker.py", "Change Tracker", "published_with_changes", "Search performance", "change-tracker",
     "Log title, meta and content changes, then see clicks, CTR and position before and after."),
    ("pages/3_Keyword_Ideas.py", "Keyword Ideas", "manage_search", "Keywords & content", "keyword-ideas",
     "Questions, comparisons and long-tail keywords from Google suggestions, with your own rankings."),
    ("pages/5_Keyword_Clusterer.py", "Keyword Clusterer", "hub", "Keywords & content", "keyword-clusters",
     "Group keywords into topics, tag search intent and map each cluster to a page."),
    ("pages/8_AI_Writer.py", "AI SEO Writer", "edit_note", "Keywords & content", "ai-writer",
     "Write SEO-optimized articles and pages with Claude, then check them against on-page rules."),
    ("pages/10_Page_Copywriter.py", "Page Copywriter", "web", "Keywords & content", "page-copywriter",
     "Write a full web page in your brand's voice (H1, H2, H3, copy) and preview it as a designed page."),
    ("pages/6_Schema_Generator.py", "Schema Generator", "data_object", "Keywords & content", "schema",
     "Generate ready-to-paste JSON-LD structured data for articles, products, businesses and more."),
    ("pages/7_AI_Visibility.py", "AI Visibility", "smart_toy", "AI search", "ai-visibility",
     "How often ChatGPT, Claude, Gemini, Perplexity and Google AI Overviews mention your brand vs competitors."),
    ("pages/14_Client_Report.py", "Client Report", "picture_as_pdf", "Clients & reports", "client-report",
     "A branded PDF with search performance, quick wins, audit progress, Core Web Vitals and AI visibility."),
    ("pages/11_Clients.py", "Clients", "groups", "Clients & reports", "clients",
     "Each client's website, Search Console property, brand and weekly audit in one place."),
]
