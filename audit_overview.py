"""Site Audit overview: the AI Discoverability score, the "what's new" table across saved audits, and the
health history. Works from a crawl (site_audit.CrawlResult) and the saved audits (audits.load_audits)."""
from datetime import datetime, timezone
from urllib.robotparser import RobotFileParser

import pandas as pd

import audits

# AI crawlers worth allowing. "search" ones fetch pages to cite them in answers; "training" ones collect data.
AI_BOTS = [
    ("OAI-SearchBot", "ChatGPT search", "search"),
    ("ChatGPT-User", "ChatGPT (when a user asks it to open a page)", "search"),
    ("GPTBot", "OpenAI model training", "training"),
    ("Claude-SearchBot", "Claude search", "search"),
    ("Claude-User", "Claude (when a user asks it to open a page)", "search"),
    ("ClaudeBot", "Anthropic model training", "training"),
    ("PerplexityBot", "Perplexity", "search"),
    ("Google-Extended", "Gemini and Google AI training", "training"),
    ("Bingbot", "Bing and Microsoft Copilot", "search"),
    ("Applebot-Extended", "Apple Intelligence", "training"),
]
ARTICLE_TYPES = ("Article", "BlogPosting", "NewsArticle", "TechArticle")
ARTICLE_PATHS = ("/blog/", "/news/", "/article", "/post", "/insights/", "/resources/")
STALE_DAYS = 365


def _html_pages(res) -> pd.DataFrame:
    p = res.pages
    html = p[(p["status"] == 200) & p["is_html"].fillna(False).astype(bool) & ~p["external"]].copy()
    for col, default in [("noindex", False), ("schema_types", ""), ("invalid_schema", False), ("title", ""),
                         ("meta_description", ""), ("h1_count", 0), ("lang", ""), ("word_count", 0),
                         ("response_ms", 0), ("modified", "")]:
        html[col] = html[col].fillna(default) if col in html else default
    return html[~html["noindex"].astype(bool)]


def bot_access(res, start: str) -> pd.DataFrame:
    """Each AI crawler and whether robots.txt lets it fetch the home page."""
    rp = None
    if res.robots_txt:
        rp = RobotFileParser()
        rp.parse(res.robots_txt.splitlines())
    rows = []
    for agent, who, kind in AI_BOTS:
        ok = True if rp is None else rp.can_fetch(agent, start)
        rows.append({"crawler": agent, "used for": who, "type": kind, "allowed": ok})
    return pd.DataFrame(rows)


def _parse_date(s: str):
    try:
        d = pd.to_datetime(s, utc=True, errors="coerce")
        return None if pd.isna(d) else d
    except (ValueError, TypeError):
        return None


def ai_discoverability(res, start: str) -> dict:
    """Score (0–100) for how well AI search tools can reach, read and trust the site, in three parts:
    bot access (40%), machine readability (40%) and freshness signals (20%). Also returns the issues behind it."""
    html = _html_pages(res)
    bots = bot_access(res, start)
    issues = []

    def add(name, group, priority, rows: pd.DataFrame, fix: str):
        if len(rows):
            issues.append({"issue": name, "group": group, "priority": priority, "count": len(rows),
                           "rows": rows.reset_index(drop=True), "fix": fix})

    # ---- bot access: search crawlers count double, plus server speed
    weights = bots["type"].map({"search": 2, "training": 1})
    allowed = float((weights * bots["allowed"]).sum() / weights.sum())
    slow = html[html["response_ms"] > 1000]
    fast = 1 - len(slow) / len(html) if len(html) else 1.0
    bot_score = round(100 * (0.75 * allowed + 0.25 * fast))
    add("AI search crawlers blocked by robots.txt", "Bot access", "High",
        bots[~bots["allowed"] & (bots["type"] == "search")][["crawler", "used for"]],
        "Remove the Disallow rules for these crawlers in robots.txt, or they can't read or cite your pages.")
    add("AI training crawlers blocked by robots.txt", "Bot access", "Low",
        bots[~bots["allowed"] & (bots["type"] == "training")][["crawler", "used for"]],
        "Fine if you chose this on purpose. Allowing them can help AI models learn about your brand.")
    add("Slow server response for AI crawlers", "Bot access", "Medium", slow[["url", "response_ms"]],
        "AI crawlers give up on slow pages. Aim for under 1 second: caching, a CDN, or a faster host.")

    # ---- machine readability
    if len(html):
        valid_schema = (html["schema_types"].astype(str) != "") & ~html["invalid_schema"].astype(bool)
        checks = pd.DataFrame({
            "schema": valid_schema,
            "title": html["title"].astype(str).str.len() > 0,
            "description": html["meta_description"].astype(str).str.len() > 0,
            "h1": html["h1_count"].fillna(0).astype(int) == 1,
            "lang": html["lang"].astype(str).str.len() > 0,
            "text": html["word_count"].fillna(0).astype(int) >= 150,
        })
        is_article = html["url"].str.lower().str.contains("|".join(ARTICLE_PATHS), regex=True)
        has_article = html["schema_types"].astype(str).str.contains("|".join(ARTICLE_TYPES), regex=True)
        checks["article"] = ~is_article | has_article
        read_score = round(100 * float(checks.mean().mean()))
        add("Page has no structured data", "Machine readability", "Medium", html[~valid_schema][["url"]],
            "Add JSON-LD schema (Organization, Service, Article, FAQ...) so AI tools understand what the page is.")
        add("Article page missing Article schema", "Machine readability", "Low",
            html[is_article & ~has_article][["url", "schema_types"]],
            "Add Article or BlogPosting schema with headline, author, datePublished and dateModified.")
        add("Little text an AI can read (under 150 words)", "Machine readability", "Medium",
            html[~checks["text"]][["url", "word_count"]],
            "Add real text to the page, and make sure it's in the HTML, not only drawn by JavaScript.")
        add("Missing lang attribute", "Machine readability", "Low", html[~checks["lang"]][["url"]],
            'Add lang to the <html> tag, e.g. <html lang="en">.')
    else:
        read_score = 0

    # ---- freshness signals
    if len(html):
        dates = html["modified"].astype(str).map(_parse_date)
        now = datetime.now(timezone.utc)
        has_date = dates.notna()
        age = dates[has_date].map(lambda d: (now - d).days)
        recent = (age <= STALE_DAYS).sum()
        fresh_score = round(100 * (0.5 * has_date.mean() + 0.5 * (recent / len(html))))
        add("Date modified missing", "Freshness signals", "Low", html[~has_date][["url"]],
            "Show when a page was last updated: dateModified in your schema, or article:modified_time.")
        stale = html[has_date].assign(last_updated=dates[has_date].dt.strftime("%Y-%m-%d"), days_old=age)
        add(f"Content not refreshed in {STALE_DAYS // 30}+ months", "Freshness signals", "Low",
            stale[stale["days_old"] > STALE_DAYS][["url", "last_updated", "days_old"]],
            "Review and update these pages. AI answers favour current information.")
    else:
        fresh_score = 0

    if not res.llms_txt:
        add("No llms.txt file", "Other", "Low", pd.DataFrame({"url": ["/llms.txt"]}),
            "Optional: a plain-text summary of your site for AI tools. Few AI tools read it yet, so this is low "
            "priority.")

    parts = {"Bot access": bot_score, "Machine readability": read_score, "Freshness signals": fresh_score}
    score = round(0.4 * bot_score + 0.4 * read_score + 0.2 * fresh_score)
    order = {"High": 0, "Medium": 1, "Low": 2}
    return {"score": score, "parts": parts, "bots": bots,
            "issues": sorted(issues, key=lambda i: (order[i["priority"]], -i["count"]))}


def whats_new(saved: pd.DataFrame, max_points: int = 12) -> pd.DataFrame:
    """Issue-by-issue change between the last two saved audits, with each issue's count over recent audits.
    Columns: issue, priority, category, count, change, new_urls, fixed_urls, status, trend."""
    cols = ["issue", "priority", "category", "count", "change", "new_urls", "fixed_urls", "status", "trend"]
    if saved is None or saved.empty:
        return pd.DataFrame(columns=cols)
    recent = saved.tail(max_points)
    history = [{i["issue"]: int(i.get("count", 0)) for i in audits.issues_of(r)} for _, r in recent.iterrows()]
    latest = {i["issue"]: i for i in audits.issues_of(saved.iloc[-1])}
    if len(saved) > 1:
        diff = audits.compare(saved.iloc[-2], saved.iloc[-1])
    else:
        diff = pd.DataFrame({"issue": list(latest), "change": 0, "status": "Same",
                             "new_urls": [[] for _ in latest], "fixed_urls": [[] for _ in latest]})
        diff["priority"] = diff["issue"].map(lambda n: latest[n]["priority"])
    out = pd.DataFrame({
        "issue": diff["issue"], "priority": diff["priority"],
        "category": diff["issue"].map(lambda n: latest.get(n, {}).get("category", "")),
        "count": diff["issue"].map(lambda n: int(latest.get(n, {}).get("count", 0))),
        "change": diff["change"], "new_urls": diff["new_urls"].map(len), "fixed_urls": diff["fixed_urls"].map(len),
        "status": diff["status"],
        "trend": diff["issue"].map(lambda n: [h.get(n, 0) for h in history]),
    })
    order = {"High": 0, "Medium": 1, "Low": 2}
    # Most newsworthy first: new issues, then the biggest movers, then by priority.
    out["_new"] = (out["status"] != "New issue").astype(int)
    out["_abs"] = -out["change"].abs()
    out["_pri"] = out["priority"].map(order)
    return out.sort_values(["_new", "_abs", "_pri"]).drop(columns=["_new", "_abs", "_pri"]).reset_index(drop=True)


def health_history(saved: pd.DataFrame, max_points: int = 12) -> pd.DataFrame:
    if saved is None or saved.empty:
        return pd.DataFrame(columns=["date", "health"])
    h = saved.tail(max_points)
    return pd.DataFrame({"date": h["audit_date"].dt.tz_convert(None), "health": h["health"].astype(int),
                         "label": h["audit_date"].dt.strftime("%b %d")})
