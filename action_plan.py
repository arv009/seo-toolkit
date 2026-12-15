"""'What to fix first': Claude turns the saved audit, Search Console, Core Web Vitals and rankings into a short,
prioritised action plan in plain language (structured JSON, so the app can show it as a checklist)."""
import json
from datetime import datetime, timedelta, timezone

import pandas as pd

import audits
import cwv
import gsc
from seo_utils import append_history, load_history

HISTORY = "action_plans.csv"
MODELS = {"claude-opus-5-5": "Claude Opus 5.5 (best plans)", "claude-sonnet-5-5": "Claude Sonnet 5.5 (faster)",
          "claude-haiku-5-5": "Claude Haiku 5.5 (cheapest)"}
FALLBACK_OK = {"claude-opus-5-5", "claude-sonnet-5-5"}

SCHEMA = {
    "type": "object", "additionalProperties": False, "required": ["summary", "tasks"],
    "properties": {
        "summary": {"type": "string"},
        "tasks": {"type": "array", "items": {
            "type": "object", "additionalProperties": False,
            "required": ["title", "why", "steps", "impact", "effort", "category", "pages"],
            "properties": {
                "title": {"type": "string"}, "why": {"type": "string"},
                "steps": {"type": "array", "items": {"type": "string"}},
                "impact": {"type": "string", "enum": ["High", "Medium", "Low"]},
                "effort": {"type": "string", "enum": ["Quick", "Medium", "Big"]},
                "category": {"type": "string", "enum": ["Technical", "Content", "On-page", "Speed", "Links",
                                                        "Local", "AI search"]},
                "pages": {"type": "array", "items": {"type": "string"}}}}}}}

SYSTEM = """You are a senior SEO consultant writing an action plan for a small business owner or junior marketer.

From the data provided, choose the 5-10 tasks that will do the most for this site's search traffic, ordered by \
priority (biggest impact for the least effort first). Rules:
- Use only the data given. Never invent numbers, pages or problems. Mention the real pages and figures from the data.
- Fix blocking problems first (pages that are broken, not indexable, redirect loops, very slow), then quick wins from \
Search Console (pages ranking 4-20 with many impressions, low click-through rate), then the rest.
- Group the same problem across many URLs into one task.
- Plain language, no jargon without a short explanation. Each step is one concrete action someone can do today \
(e.g. "Rewrite the title of /services to include 'SEO audit' near the start").
- "why" says what the problem costs them, in one or two sentences.
- pages: up to 5 example URLs from the data (empty list if none apply).
- summary: 2-3 sentences on where the site stands and what matters most right now."""


def gather(site: str, prop: str | None) -> tuple[str, list[str]]:
    """The data the plan is based on, as compact text, plus the list of sources used."""
    parts, used = [], []
    saved = audits.load_audits(site)
    if not saved.empty:
        last = saved.iloc[-1]
        issues = sorted(audits.issues_of(last), key=lambda i: ({"High": 0, "Medium": 1, "Low": 2}
                                                               .get(i["priority"], 3), -i["count"]))[:25]
        parts.append(f"SITE AUDIT ({last.audit_date:%Y-%m-%d}, {int(last.urls_crawled)} URLs, health "
                     f"{int(last.health)}/100):\n" + "\n".join(
                         f"- [{i['priority']}] {i['issue']}: {i['count']} URLs, e.g. {', '.join(i['urls'][:3])}"
                         for i in issues))
        used.append("site audit")
    if prop:
        try:
            start, end = gsc.last_days(28)
            qp = gsc.query(prop, start, end, ["query", "page"], limit=5000)
            if not qp.empty:
                wins = qp[(qp["position"].between(4, 20)) & (qp["impressions"] >= 30)].sort_values(
                    "impressions", ascending=False).head(15)
                low = qp[(qp["position"] <= 5) & (qp["impressions"] >= 100) & (qp["ctr"] < 0.02)].sort_values(
                    "impressions", ascending=False).head(10)
                pg = gsc.query(prop, start, end, ["page"], limit=1000).sort_values("clicks", ascending=False).head(10)
                t = gsc.totals(prop, 28)
                parts.append(
                    f"SEARCH CONSOLE (last 28 days): {t['cur']['clicks']:.0f} clicks (previous 28 days "
                    f"{t['prev']['clicks']:.0f}), {t['cur']['impressions']:.0f} impressions, average position "
                    f"{t['cur']['position']:.1f}.\n"
                    "Striking distance (position 4-20):\n" + "\n".join(
                        f"- '{r.query}' pos {r.position:.1f}, {r.impressions:.0f} impressions, page {r.page}"
                        for r in wins.itertuples()) +
                    "\nHigh position but low click-through rate:\n" + "\n".join(
                        f"- '{r.query}' pos {r.position:.1f}, CTR {r.ctr:.1%}, {r.impressions:.0f} impressions, "
                        f"page {r.page}" for r in low.itertuples()) +
                    "\nTop pages by clicks:\n" + "\n".join(
                        f"- {r.key}: {r.clicks:.0f} clicks, pos {r.position:.1f}" for r in pg.itertuples()))
                used.append("Search Console")
        except Exception:
            pass
    tests = cwv.load(site=site)
    if not tests.empty:
        latest = tests.groupby("url").tail(1).head(10)
        num = lambda v: None if pd.isna(v) else float(v)  # noqa: E731
        parts.append("CORE WEB VITALS (mobile, real users):\n" + "\n".join(
            f"- {r.url}: passes={r.passes}, LCP {cwv.fmt('lcp_ms', num(r.lcp_ms))}, INP "
            f"{cwv.fmt('inp_ms', num(r.inp_ms))}, CLS {cwv.fmt('cls', num(r.cls))}, lab score {r.lab_score}"
            for r in latest.itertuples()))
        used.append("Core Web Vitals")
    return "\n\n".join(parts), used


def generate(api_key: str, model: str, site: str, data: str, notes: str = "") -> dict:
    import anthropic
    client = anthropic.Anthropic(api_key=api_key)
    kwargs = dict(model=model, max_tokens=16000, system=SYSTEM,
                  messages=[{"role": "user", "content": f"Website: {site}\n\n{data}"
                             + (f"\n\nNotes from the owner: {notes}" if notes else "")}],
                  output_config={"effort": "medium", "format": {"type": "json_schema", "schema": SCHEMA}})
    if model in FALLBACK_OK:
        resp = client.beta.messages.create(**kwargs, betas=["server-side-fallback-2026-07-01"], fallbacks="default")
    else:
        resp = client.messages.create(**kwargs)
    if resp.stop_reason == "refusal":
        raise RuntimeError("Claude declined to write this plan.")
    if resp.stop_reason == "max_tokens":
        raise RuntimeError("The plan was too long to finish. Try again.")
    text = next((b.text for b in resp.content if b.type == "text"), "")
    return json.loads(text)


def save(site: str, plan: dict, client: str | None, sources: list[str]) -> str:
    return append_history(HISTORY, [{"created": datetime.now(timezone.utc).isoformat(), "site": site,
                                     "client": client or "", "sources": ", ".join(sources),
                                     "plan": json.dumps(plan)}])


def latest(site: str, max_age_days: int = 120) -> dict | None:
    from clients import domain
    try:
        df = load_history(HISTORY)
    except Exception:
        return None
    if df.empty:
        return None
    df = df[df["site"].map(domain) == domain(site)]
    if df.empty:
        return None
    row = df.iloc[-1]
    when = pd.to_datetime(row["created"], utc=True)
    if when < pd.Timestamp.now(tz="UTC") - timedelta(days=max_age_days):
        return None
    return {**json.loads(row["plan"]), "created": when}


def markdown(plan: dict, site: str) -> str:
    out = [f"# SEO action plan: {site}", "", plan.get("summary", ""), ""]
    for n, t in enumerate(plan.get("tasks", []), 1):
        out += [f"## {n}. {t['title']}", f"*Impact: {t['impact']} · Effort: {t['effort']} · {t['category']}*", "",
                t["why"], ""] + [f"- [ ] {s}" for s in t["steps"]]
        if t.get("pages"):
            out += ["", "Pages: " + ", ".join(t["pages"])]
        out.append("")
    return "\n".join(out)
