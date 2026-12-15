import re
import time

import markdown as md
import streamlit as st
from bs4 import BeautifulSoup

import gsc
import ui
from seo_utils import _secret, fetch, normalize_url

ui.header("AI SEO Writer", "Write a search-optimized article, landing page or guide around a target keyword, "
          "then check it against on-page SEO rules. Powered by Claude Haiku 5.5.", eyebrow="Keywords & content")

MODEL = "claude-haiku-5-5"
CONTENT_TYPES = ["Blog post", "How-to guide", "Listicle", "Comparison article", "Landing page",
                 "Service / product page"]
TONES = ["Professional", "Friendly", "Conversational", "Authoritative", "Persuasive"]

SYSTEM = """You are a senior SEO content writer. You write original, accurate, genuinely useful content that \
ranks because it answers the searcher's question better than anything else on page one.

Rules:
- Match the search intent of the target keyword. Put the direct answer early.
- Use the target keyword in the SEO title, the H1, the first 100 words and at least one H2, and naturally \
a few more times. Never stuff keywords.
- Work in the secondary keywords where they fit naturally, ideally in H2/H3 headings.
- Structure: exactly one H1, then H2 sections (and H3s where useful), short paragraphs, bullet or numbered \
lists and tables where they help scanning.
- Write for people first: concrete examples, specific steps, numbers where you are sure of them. Do not invent \
statistics, studies, quotes or prices; if a figure is needed and you are not sure of it, describe it \
qualitatively instead.
- No filler intros ("In today's digital world..."), no emojis, no closing fluff.
- If a brand is given, mention it naturally where relevant and end with a short call to action.
- Suggest internal links as [anchor text](INTERNAL: topic of the page to link to) where a link to another \
page on the site would help the reader. Use 2 to 4 of these.

Output format - exactly this, with nothing before it:
SEO_TITLE: <50-60 characters, keyword near the start>
META_DESCRIPTION: <140-155 characters, includes the keyword, ends with a reason to click>
URL_SLUG: <short-lowercase-hyphenated-slug>
===
<the article in Markdown, starting with the H1 line "# ...">"""


# ---------------------------------------------------------------- helpers
def page_text(url: str, limit_words: int = 2500) -> tuple[str, str]:
    """(title, main text) of an existing page, to rewrite it."""
    r = fetch(url)
    soup = BeautifulSoup(r.text, "lxml")
    title = soup.title.get_text(strip=True) if soup.title else ""
    for tag in soup(["script", "style", "noscript", "nav", "header", "footer", "aside", "form", "svg"]):
        tag.decompose()
    body = soup.find("main") or soup.find("article") or soup.body or soup
    lines = []
    for el in body.find_all(["h1", "h2", "h3", "h4", "p", "li"]):
        text = " ".join(el.get_text(" ", strip=True).split())
        if text:
            lines.append(("#" * int(el.name[1]) + " " if el.name.startswith("h") else "- " if el.name == "li"
                          else "") + text)
    words = " ".join(lines).split()
    text = "\n".join(lines)
    if len(words) > limit_words:
        text = " ".join(words[:limit_words]) + " ..."
    return title, text


def build_prompt(o: dict) -> str:
    parts = [f"Write a {o['type'].lower()} of about {o['length']} words.",
             f"Target keyword: {o['keyword']}"]
    if o["secondary"]:
        parts.append("Secondary keywords:\n" + "\n".join(f"- {k}" for k in o["secondary"]))
    if o["gsc_queries"]:
        parts.append("Real search queries this site already gets impressions for (from Google Search Console). "
                     "Cover the ones that fit:\n" + "\n".join(f"- {q}" for q in o["gsc_queries"]))
    parts.append(f"Tone: {o['tone']}.")
    if o["audience"]:
        parts.append(f"Audience: {o['audience']}")
    if o["brand"]:
        parts.append(f"Brand / website: {o['brand']}")
    if o["faq"]:
        parts.append("End the article with an H2 'Frequently asked questions' section of 4-6 questions people "
                     "actually search for, each as an H3 with a 2-3 sentence answer.")
    if o["notes"]:
        parts.append(f"Extra instructions from the editor:\n{o['notes']}")
    if o["existing"]:
        parts.append("This is a rewrite of an existing page. Keep what is accurate and useful, fix weak "
                     "structure, fill gaps, and optimize for the target keyword. Current page:\n"
                     f"<current_page url=\"{o['url']}\" title=\"{o['existing_title']}\">\n{o['existing']}\n"
                     "</current_page>")
    return "\n\n".join(parts)


def split_output(text: str) -> dict:
    head, sep, body = text.partition("\n===")
    if not sep:
        head, body = "", text
    meta = {}
    for key in ("SEO_TITLE", "META_DESCRIPTION", "URL_SLUG"):
        m = re.search(rf"^{key}:\s*(.+)$", head, re.M)
        meta[key] = m.group(1).strip() if m else ""
    return {"title": meta["SEO_TITLE"], "meta": meta["META_DESCRIPTION"], "slug": meta["URL_SLUG"],
            "body": body.strip()}


def seo_checks(a: dict, keyword: str, secondary: list[str], target_len: int) -> list[dict]:
    kw = keyword.lower()
    body = a["body"]
    plain = re.sub(r"[#*_>`|\[\]()-]", " ", body).lower()
    words = plain.split()
    h1s = re.findall(r"^# (.+)$", body, re.M)
    h2s = re.findall(r"^## (.+)$", body, re.M)
    first100 = " ".join(words[:100])
    count = plain.count(kw)
    density = count * len(kw.split()) / max(len(words), 1) * 100
    used = [s for s in secondary if s.lower() in plain]
    t, m = a["title"], a["meta"]

    def row(ok, warn, title, detail, tip=""):
        return {"status": "pass" if ok else "warn" if warn else "fail", "title": title, "detail": detail, "tip": tip}

    return [
        row(kw in t.lower(), False, "Keyword in SEO title", t or "No title", "Put the keyword near the start of the title."),
        row(30 <= len(t) <= 60, len(t) > 0, "SEO title length", f"{len(t)} characters (aim for 30-60)",
            "Shorten or lengthen the title so it isn't cut off in search results."),
        row(kw in m.lower(), False, "Keyword in meta description", m or "No meta description",
            "Include the keyword; Google bolds it in results."),
        row(120 <= len(m) <= 160, len(m) > 0, "Meta description length", f"{len(m)} characters (aim for 120-160)",
            "Rewrite the description to 120-160 characters."),
        row(len(h1s) == 1, len(h1s) > 1, "One H1 heading", f"{len(h1s)} H1 found", "Use exactly one H1."),
        row(bool(h1s) and kw in h1s[0].lower(), bool(h1s), "Keyword in H1", h1s[0] if h1s else "No H1",
            "Add the keyword to the H1."),
        row(kw in first100, False, "Keyword in the first 100 words", "Found" if kw in first100 else "Not found",
            "Mention the keyword in the opening paragraph."),
        row(any(kw in h.lower() for h in h2s), len(h2s) > 0, "Keyword in a subheading",
            f"{len(h2s)} H2 subheadings", "Use the keyword or a close variant in at least one H2."),
        row(len(h2s) >= 3, len(h2s) >= 1, "Enough sections", f"{len(h2s)} H2 sections (aim for 3+)",
            "Break the content into more H2 sections."),
        row(len(words) >= 0.85 * target_len, len(words) >= 0.6 * target_len, "Length",
            f"{len(words):,} words (target {target_len:,})", "Ask for a longer version below."),
        row(0.4 <= density <= 2.5, density > 0, "Keyword density",
            f"{count} uses, {density:.1f}% (aim for 0.4-2.5%)",
            "Use the keyword a little more often." if density < 0.4 else "Use the keyword less often; it reads as stuffing."),
        row(not secondary or len(used) >= 0.6 * len(secondary), bool(used) or not secondary, "Secondary keywords",
            f"{len(used)} of {len(secondary)} used" if secondary else "None given",
            "Missing: " + ", ".join(s for s in secondary if s not in used)),
    ]


def client():
    import anthropic
    key = _secret("ANTHROPIC_API_KEY")
    if not key:
        raise RuntimeError("No Anthropic API key. Add yours on the Settings page")
    return anthropic.Anthropic(api_key=key)


def stream_article(messages: list[dict], placeholder) -> tuple[str, str, list]:
    """Stream Claude's answer into `placeholder`; returns (text, stop_reason, content blocks to send back)."""
    import anthropic
    text, last = "", 0.0
    try:
        with client().messages.stream(model=MODEL, max_tokens=32000, system=SYSTEM, messages=messages,
                                      output_config={"effort": "medium"}) as stream:
            for chunk in stream.text_stream:
                text += chunk
                if time.time() - last > 0.15:
                    last = time.time()
                    shown = text.partition("\n===")[2] if "\n===" in text else ""
                    placeholder.markdown(shown or "*Writing the title and meta description...*")
            final = stream.get_final_message()
        placeholder.empty()
        return text, final.stop_reason, [b.to_dict() for b in final.content]
    except anthropic.AuthenticationError:
        st.error("The Anthropic API key was rejected. Check `ANTHROPIC_API_KEY` in the app secrets.")
    except anthropic.RateLimitError:
        st.error("Rate limited by the Anthropic API. Wait a minute and try again.")
    except anthropic.APIStatusError as e:
        st.error(f"Anthropic API error ({e.status_code}): {e.message}")
    except anthropic.APIConnectionError:
        st.error("Couldn't reach the Anthropic API. Check your internet connection.")
    except Exception as e:  # e.g. no credentials configured at all
        st.error(f"Couldn't run the writer: {e}.")
    placeholder.empty()
    return "", "error", []


# ---------------------------------------------------------------- form
if not _secret("ANTHROPIC_API_KEY"):
    st.info("Add your Anthropic API key on the Settings page to use the writer.", icon=":material/key:")
    st.page_link("pages/9_Settings.py", label="Open Settings", icon=":material/settings:")

with st.form("writer_form"):
    c1, c2 = st.columns([3, 2])
    keyword = c1.text_input("Target keyword", value=st.session_state.pop("writer_keyword", ""),
                            placeholder="e.g. seo audit checklist")
    ctype = c2.selectbox("Content type", CONTENT_TYPES)
    secondary_txt = st.text_area("Secondary keywords (one per line, optional)",
                                 value=st.session_state.pop("writer_secondary", ""), height=110)
    c3, c4, c5 = st.columns(3)
    length = c3.select_slider("Length (words)", [600, 900, 1200, 1500, 2000, 2500], value=1200)
    tone = c4.selectbox("Tone", TONES)
    faq = c5.checkbox("Add an FAQ section", value=True)
    c6, c7 = st.columns(2)
    audience = c6.text_input("Audience (optional)", placeholder="e.g. small business owners in Manila")
    brand = c7.text_input("Brand / website (optional)", placeholder="e.g. Acme Digital, acme.ph")
    url = st.text_input("Existing page to rewrite (optional)", placeholder="https://example.com/blog/old-post",
                        help="The writer reads the current page and rewrites it for the target keyword.")
    notes = st.text_area("Extra instructions (optional)", height=80,
                         placeholder="Points to cover, an outline, products to mention, things to avoid...")
    use_gsc = st.checkbox("Add related queries from Search Console", value=gsc.is_connected(),
                          disabled=not gsc.is_connected(),
                          help="Pulls real queries containing the keyword from your connected property."
                          if gsc.is_connected() else "Connect Search Console on Settings first.")
    go = st.form_submit_button("Write article", type="primary", icon=":material/edit_note:")

if go:
    if not keyword.strip():
        st.warning("Enter a target keyword first.")
        st.stop()
    opts = {"keyword": keyword.strip(), "type": ctype, "length": length, "tone": tone, "faq": faq,
            "audience": audience.strip(), "brand": brand.strip(), "notes": notes.strip(),
            "secondary": [s.strip() for s in secondary_txt.splitlines() if s.strip()],
            "gsc_queries": [], "existing": "", "existing_title": "", "url": ""}
    if use_gsc and gsc.is_connected():
        site = gsc.default_site()
        if site:
            try:
                start, end = gsc.last_days(90)
                probe = max(opts["keyword"].lower().split(), key=len)
                qs = gsc.query(site, start, end, ["query"], filters=[("query", "contains", probe)], limit=500)
                qs = qs.sort_values("impressions", ascending=False)
                opts["gsc_queries"] = [q for q in qs["key"].head(15) if q != opts["keyword"].lower()]
            except Exception as e:
                st.warning(f"Couldn't read Search Console queries: {e}")
    if url.strip():
        try:
            opts["url"] = normalize_url(url)
            opts["existing_title"], opts["existing"] = page_text(opts["url"])
        except Exception as e:
            st.warning(f"Couldn't read that page, writing from scratch instead: {e}")
    messages = [{"role": "user", "content": build_prompt(opts)}]
    with st.status("Writing with Claude Haiku 5.5...", expanded=True) as status:
        if opts["gsc_queries"]:
            st.write(f"Using {len(opts['gsc_queries'])} related queries from Search Console.")
        if opts["existing"]:
            st.write(f"Rewriting: {opts['url']}")
        text, stop, blocks = stream_article(messages, st.empty())
        status.update(label="Done" if text else "Failed", state="complete" if text else "error", expanded=False)
    if stop == "refusal":
        st.error("Claude declined to write this. Try rephrasing the keyword or instructions.")
    elif text:
        st.session_state["writer"] = {"opts": opts, "messages": messages + [{"role": "assistant", "content": blocks}],
                                      "article": split_output(text), "truncated": stop == "max_tokens"}

# ---------------------------------------------------------------- result
if "writer" not in st.session_state:
    st.stop()

w = st.session_state["writer"]
a, o = w["article"], w["opts"]
if w.get("truncated"):
    st.warning("The article hit the length limit and may be cut off at the end.")

checks = seo_checks(a, o["keyword"], o["secondary"], o["length"])
passed = sum(c["status"] == "pass" for c in checks)
score = round(100 * (passed + 0.5 * sum(c["status"] == "warn" for c in checks)) / len(checks))
words = len(re.sub(r"[#*_>`|\[\]()-]", " ", a["body"]).split())

ui.section("Result", f'Target keyword: "{o["keyword"]}" · {o["type"]}')
left, right = st.columns([1, 2.2])
with left, ui.card(height=250):
    ui.gauge(score, "SEO score")
    ui.kpi_row([{"label": "Words", "value": f"{words:,}", "tone": "info"},
                {"label": "Checks passed", "value": f"{passed}/{len(checks)}", "tone": ui.score_tone(score)}])
with right, ui.card(height=250):
    slug = a["slug"] or "your-page"
    site = (o["brand"].split(",")[-1].strip() if o["brand"] and "." in o["brand"] else "example.com")
    st.html('<div class="tk-eyebrow" style="color:#6B7280">Google preview</div>'
            f'<div style="font-size:.85rem;color:#202124;margin-top:8px">{ui.esc(site)} › {ui.esc(slug)}</div>'
            f'<div style="font-size:1.25rem;color:#1a0dab;margin:2px 0 4px;line-height:1.3">{ui.esc(a["title"])}</div>'
            f'<div style="font-size:.9rem;color:#4d5156;line-height:1.5">{ui.esc(a["meta"])}</div>')
    st.html(f'<div class="tk-row-detail" style="margin-top:14px">Title {len(a["title"])} chars · '
            f'Meta {len(a["meta"])} chars · Slug /{ui.esc(slug)}</div>')

tab_article, tab_checks, tab_md, tab_html = st.tabs(["Article", f"SEO checks ({passed}/{len(checks)})",
                                                      "Markdown", "HTML"])
html = md.markdown(a["body"], extensions=["tables"])
with tab_article, ui.card():
    st.markdown(a["body"])
with tab_checks:
    ui.check_rows(checks)
full_md = f"---\ntitle: {a['title']}\ndescription: {a['meta']}\nslug: {a['slug']}\n---\n\n{a['body']}\n"
with tab_md:
    st.code(full_md, language="markdown", wrap_lines=True)
with tab_html:
    st.code(html, language="html", wrap_lines=True)

d1, d2, _ = st.columns([1, 1, 2])
d1.download_button("Download Markdown", full_md, f"{a['slug'] or 'article'}.md", icon=":material/download:",
                   width="stretch")
d2.download_button("Download HTML", f"<!-- title: {a['title']} -->\n<!-- description: {a['meta']} -->\n{html}",
                   f"{a['slug'] or 'article'}.html", icon=":material/download:", width="stretch")
st.caption("Links shown as (INTERNAL: ...) are suggested internal links: replace them with real URLs on your site. "
           "Always fact-check AI-written content before publishing.")

# ---------------------------------------------------------------- refine
ui.section("Ask for changes", "Claude edits the article and returns the full new version.")
with st.form("refine_form", clear_on_submit=True):
    failed = [c["title"] for c in checks if c["status"] != "pass"]
    change = st.text_area("What should change?", height=80,
                          placeholder="e.g. Make the intro shorter, add a section on local SEO, use a friendlier tone"
                          + (f". Or: fix the failing SEO checks ({', '.join(failed[:3]).lower()})" if failed else ""))
    c1, c2 = st.columns([1, 3])
    fix = c1.form_submit_button("Fix failing checks", disabled=not failed, width="stretch")
    send = c2.form_submit_button("Apply changes", type="primary", icon=":material/auto_fix_high:")
if send or fix:
    ask = change.strip() if send else ""
    if fix:
        ask = "Fix these SEO issues: " + "; ".join(
            f"{c['title']} ({c['detail']})" for c in checks if c["status"] != "pass")
    if not ask:
        st.warning("Describe the change first.")
        st.stop()
    messages = w["messages"] + [{"role": "user", "content": ask + "\n\nReturn the complete revised piece in the "
                                 "same output format (SEO_TITLE, META_DESCRIPTION, URL_SLUG, ===, article)."}]
    with st.status("Revising...", expanded=True) as status:
        text, stop, blocks = stream_article(messages, st.empty())
        status.update(label="Done" if text else "Failed", state="complete" if text else "error", expanded=False)
    if stop == "refusal":
        st.error("Claude declined this change. Try rephrasing it.")
    elif text:
        w["messages"] = messages + [{"role": "assistant", "content": blocks}]
        w["article"] = split_output(text)
        w["truncated"] = stop == "max_tokens"
        st.rerun()
