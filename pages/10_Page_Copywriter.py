import json
import re

import streamlit as st
import streamlit.components.v1 as components

import accounts
import clients
import page_builder as pb
import ui
from seo_utils import _secret, normalize_url

ui.header("Page Copywriter", "Write a full web page in your brand's voice, with the H1, H2s, H3s, paragraphs and "
          "buttons, and see it as a designed page in your brand colours. Powered by Claude Haiku 5.5.",
          eyebrow="Keywords & content")

MODEL = "claude-haiku-5-5"
PAGE_TYPES = {
    "Home page": ["hero", "features", "services", "about", "steps", "testimonials", "faq", "cta"],
    "Service page": ["hero", "features", "steps", "services", "testimonials", "faq", "cta"],
    "Landing page": ["hero", "features", "steps", "stats", "testimonials", "faq", "cta"],
    "About page": ["hero", "about", "stats", "features", "testimonials", "cta"],
    "Location page": ["hero", "services", "about", "testimonials", "faq", "cta"],
    "Product page": ["hero", "features", "steps", "testimonials", "faq", "cta"],
    "Contact page": ["hero", "text", "faq", "cta"],
}
SECTION_LABELS = {"hero": "Hero (H1)", "features": "Benefits", "services": "Services / offer", "about": "About / story",
                  "steps": "How it works", "stats": "Results / numbers", "testimonials": "Testimonials",
                  "faq": "FAQ", "cta": "Call to action", "text": "Text block"}
LENGTHS = {"Short": 450, "Standard": 800, "Detailed": 1300}

SCHEMA = {
    "type": "object", "additionalProperties": False,
    "required": ["seo_title", "meta_description", "slug", "sections"],
    "properties": {
        "seo_title": {"type": "string"}, "meta_description": {"type": "string"}, "slug": {"type": "string"},
        "sections": {"type": "array", "items": {
            "type": "object", "additionalProperties": False,
            "required": ["kind", "eyebrow", "heading", "subheading", "paragraphs", "items", "button_text", "image_idea"],
            "properties": {
                "kind": {"type": "string", "enum": list(SECTION_LABELS)},
                "eyebrow": {"type": "string"}, "heading": {"type": "string"}, "subheading": {"type": "string"},
                "paragraphs": {"type": "array", "items": {"type": "string"}},
                "items": {"type": "array", "items": {
                    "type": "object", "additionalProperties": False, "required": ["title", "text"],
                    "properties": {"title": {"type": "string"}, "text": {"type": "string"}}}},
                "button_text": {"type": "string"}, "image_idea": {"type": "string"}}}}}}

SYSTEM = """You are a senior conversion copywriter and SEO specialist who writes website pages.

Write in the brand's own voice (match the tone of any sample text given), for the stated audience. \
Be specific to this business: concrete benefits, plain language, short paragraphs, active voice. \
No filler ("In today's fast-paced world"), no clichés ("unlock", "elevate", "seamless"), no emojis.

Structure, one object per requested section, in the requested order:
- hero: heading is the page's only H1 (include the target keyword naturally), subheading is one or two \
sentences, a clear button_text, image_idea describes a photo to use.
- features / services / steps: heading is an H2, one short intro paragraph, 3-6 items. Each item title is an H3 \
(2-6 words) and text is 1-3 sentences.
- about / text: heading H2, 2-4 paragraphs; items optional (use for values or contact details).
- stats: 3-4 items; title is the number, text the label. NEVER invent figures: use bracketed placeholders \
like "[X]+" or "[Y] years" unless the brand facts give the number.
- testimonials: 2-3 items. NEVER invent reviews: text is a placeholder like "[Paste a real customer review \
about ...]" and title is "[Customer name, company]".
- faq: 4-6 items; title is the question people actually search, text a 2-3 sentence answer.
- cta: heading H2, one short paragraph, button_text.
Use empty strings or empty lists for fields a section doesn't need. Use the secondary keywords in H2/H3s \
where natural. Never invent awards, certifications, prices, guarantees or locations that aren't in the brand facts.
seo_title: 50-60 characters with the keyword near the start. meta_description: 140-155 characters. \
slug: short-lowercase-hyphenated."""


# ---------------------------------------------------------------- brand profile
def load_brand() -> dict:
    if "brand" not in st.session_state:
        client = clients.active()
        if client:  # each client has its own brand; start a new one from the client's name and site
            st.session_state["brand"] = dict(client.get("brand") or {"name": client["name"],
                                                                     "website": client.get("site", "")})
        else:
            saved = _secret("BRAND_PROFILE")
            try:
                st.session_state["brand"] = json.loads(saved) if saved else {}
            except json.JSONDecodeError:
                st.session_state["brand"] = {}
    return st.session_state["brand"]


brand = load_brand()
ui.section("1. Your brand" if not clients.active() else f"1. Brand: {clients.active()['name']}",
           "Read it from the website, then check and complete the details. "
           + ("Saved to this client." if clients.active() else "Saved to your account."))
with ui.card():
    c1, c2 = st.columns([4, 1.3], vertical_alignment="bottom")
    site_url = c1.text_input("Website", value=brand.get("website", ""), placeholder="example.com")
    if c2.button("Read from website", width="stretch", icon=":material/travel_explore:"):
        try:
            with st.spinner("Reading your website..."):
                found = pb.read_brand(normalize_url(site_url))
            brand.update({k: v for k, v in found.items() if v})
            for k in ("b_name", "b_desc", "b_primary", "b_accent", "b_logo", "b_phone", "b_email", "b_sample"):
                st.session_state.pop(k, None)   # let the widgets pick up the new values
            st.success("Brand details filled in from your website. Check them below.")
        except Exception as e:
            st.error(f"Couldn't read that website: {e}")

    c1, c2 = st.columns(2)
    brand["name"] = c1.text_input("Brand name", value=brand.get("name", ""), key="b_name")
    brand["audience"] = c2.text_input("Target audience", value=brand.get("audience", ""),
                                      placeholder="e.g. small business owners in Metro Manila")
    brand["description"] = st.text_area("What the business does", value=brand.get("description", ""), key="b_desc",
                                        height=80, placeholder="Services, products, what makes you different")
    c1, c2, c3 = st.columns(3)
    brand["usp"] = c1.text_area("Selling points / facts (one per line)", value=brand.get("usp", ""), height=110,
                                placeholder="10 years in business\nFree consultation\nServes Cebu and Manila")
    brand["tone"] = c2.selectbox("Tone of voice", ["Professional", "Friendly", "Bold", "Premium", "Playful",
                                                   "Technical"],
                                 index=["Professional", "Friendly", "Bold", "Premium", "Playful", "Technical"]
                                 .index(brand.get("tone", "Professional")))
    brand["cta"] = c2.text_input("Main call to action", value=brand.get("cta", ""), placeholder="Book a free call")
    brand["location"] = c3.text_input("Location (optional)", value=brand.get("location", ""))
    brand["phone"] = c3.text_input("Phone (optional)", value=brand.get("phone", ""), key="b_phone")
    brand["email"] = c3.text_input("Email (optional)", value=brand.get("email", ""), key="b_email")

    st.markdown("**Design**")
    c1, c2, c3, c4 = st.columns([1, 1, 1.4, 2.6])
    brand["primary"] = c1.color_picker("Brand colour", value=brand.get("primary", "#F26B1D"), key="b_primary")
    brand["accent"] = c2.color_picker("Dark colour", value=brand.get("accent", "#1E2432"), key="b_accent")
    fonts = list(pb.FONTS)
    brand["font"] = c3.selectbox("Font", fonts, index=fonts.index(brand["font"]) if brand.get("font") in fonts else 0)
    brand["logo"] = c4.text_input("Logo URL (optional)", value=brand.get("logo", ""), key="b_logo")
    with st.expander("Writing sample (helps match your voice)"):
        brand["sample"] = st.text_area("Text from your site or brand guide", value=brand.get("sample", ""),
                                       key="b_sample", height=120, label_visibility="collapsed")
    brand["website"] = normalize_url(site_url) if site_url.strip() else ""
    if st.button("Save brand profile", icon=":material/save:"):
        client = clients.active()
        if client:
            clients.upsert({**client, "brand": dict(brand)})
        else:
            accounts.save_setting("BRAND_PROFILE", json.dumps(brand))
        st.toast("Brand profile saved.", icon=":material/check_circle:")

# ---------------------------------------------------------------- page brief
ui.section("2. The page", "Pick the page and the sections it should have.")
with ui.card():
    c1, c2, c3 = st.columns([1.3, 2, 1.5])
    ptype = c1.selectbox("Page type", list(PAGE_TYPES))
    topic = c2.text_input("Page topic", placeholder="e.g. SEO services for dentists")
    keyword = c3.text_input("Target keyword", placeholder="e.g. dental seo")
    c1, c2 = st.columns([3, 1.3])
    sections = c1.multiselect("Sections, in order", list(SECTION_LABELS), default=PAGE_TYPES[ptype],
                              format_func=SECTION_LABELS.get, key=f"sections_{ptype}")
    length = c2.select_slider("Length", list(LENGTHS), value="Standard")
    c1, c2 = st.columns(2)
    secondary = c1.text_area("Secondary keywords (optional, one per line)", height=90,
                             value=st.session_state.pop("pc_secondary", ""))
    site_pages = c2.text_area("Other pages on your site (optional, one per line)", height=90,
                              placeholder="Services\nPricing\nAbout\nContact",
                              help="Used for the menu and to suggest internal links.")
    notes = st.text_area("Anything else? (optional)", height=70,
                         placeholder="Offers, products to feature, words to avoid, competitors to stand out from...")
    go = st.button("Write page", type="primary", icon=":material/edit_note:", disabled=not sections)


def brief() -> str:
    facts = [f"Brand: {brand.get('name') or 'not given'}", f"Website: {brand.get('website') or 'not given'}",
             f"What they do: {brand.get('description') or 'not given'}",
             f"Audience: {brand.get('audience') or 'not given'}", f"Tone: {brand.get('tone')}",
             f"Main call to action: {brand.get('cta') or 'Get in touch'}"]
    for label, key in (("Location", "location"), ("Phone", "phone"), ("Email", "email")):
        if brand.get(key):
            facts.append(f"{label}: {brand[key]}")
    if brand.get("usp"):
        facts.append("Facts and selling points (the only facts you may state):\n" + brand["usp"])
    parts = ["<brand>\n" + "\n".join(facts) + "\n</brand>"]
    if brand.get("sample"):
        parts.append(f"<voice_sample>\n{brand['sample'][:3000]}\n</voice_sample>")
    parts.append(f"Write a {ptype.lower()} about: {topic or keyword}. Target keyword: {keyword or topic}. "
                 f"About {LENGTHS[length]} words in total.")
    parts.append("Sections, in this order: " + ", ".join(sections))
    if secondary.strip():
        parts.append("Secondary keywords:\n" + secondary.strip())
    if site_pages.strip():
        parts.append("Other pages on the site (mention them where a link would help the reader):\n" + site_pages.strip())
    if notes.strip():
        parts.append("Extra instructions:\n" + notes.strip())
    return "\n\n".join(parts)


def run(messages: list) -> tuple[dict | None, list]:
    """Ask Claude for the page as JSON (structured output). Returns (page, content blocks to send back)."""
    import anthropic
    key = _secret("ANTHROPIC_API_KEY")
    if not key:
        st.error("Add your Anthropic API key on the Settings page first.")
        return None, []
    bar, n = st.progress(0.0, text="Writing the page..."), 0
    try:
        with anthropic.Anthropic(api_key=key).messages.stream(
                model=MODEL, max_tokens=32000, system=SYSTEM, messages=messages,
                output_config={"effort": "medium", "format": {"type": "json_schema", "schema": SCHEMA}}) as stream:
            for chunk in stream.text_stream:
                n += len(chunk)
                bar.progress(min(n / (LENGTHS[length] * 9), 0.97), text=f"Writing the page... {n:,} characters")
            final = stream.get_final_message()
    except anthropic.AuthenticationError:
        st.error("Your Anthropic API key was rejected. Update it on the Settings page.")
        return None, []
    except anthropic.APIStatusError as e:
        st.error(f"Anthropic API error ({e.status_code}): {e.message}")
        return None, []
    except anthropic.APIConnectionError:
        st.error("Couldn't reach the Anthropic API. Try again.")
        return None, []
    finally:
        bar.empty()
    if final.stop_reason == "refusal":
        st.error("Claude declined to write this page. Try rephrasing the brief.")
        return None, []
    if final.stop_reason == "max_tokens":
        st.error("The page was too long to finish. Choose a shorter length or fewer sections.")
        return None, []
    text = next((b.text for b in final.content if b.type == "text"), "")
    return json.loads(text), [b.to_dict() for b in final.content]


if go:
    if not (topic.strip() or keyword.strip()):
        st.warning("Enter a page topic or a target keyword.")
        st.stop()
    messages = [{"role": "user", "content": brief()}]
    page, blocks = run(messages)
    if page:
        st.session_state["pc"] = {"page": page, "messages": messages + [{"role": "assistant", "content": blocks}],
                                  "keyword": (keyword or topic).strip(), "nav": [l.strip() for l in
                                                                                 site_pages.splitlines() if l.strip()]}

# ---------------------------------------------------------------- result
if "pc" not in st.session_state:
    st.stop()

pc = st.session_state["pc"]
page, kw = pc["page"], pc["keyword"].lower()
design_brand = {**brand, "nav": pc["nav"] or None}

ui.section("3. Your page", f'{len(page["sections"])} sections · /{page.get("slug", "")}')
c1, c2, c3 = st.columns([1.3, 1.3, 3])
style = c1.segmented_control("Design style", pb.STYLES, default="Modern", key="pc_style") or "Modern"
device = c2.segmented_control("Preview", ["Desktop", "Mobile"], default="Desktop", key="pc_device") or "Desktop"
page_html = pb.render_page(page, design_brand, style)
doc = pb.copy_doc(page)

# SEO checks
words = len(re.sub(r"[#*_>`|-]", " ", doc).split())
h1 = next((s["heading"] for s in page["sections"] if s["kind"] == "hero"), "")
h2s = [s["heading"] for s in page["sections"] if s["kind"] != "hero" and s["heading"]]
t, m = page.get("seo_title", ""), page.get("meta_description", "")


def chk(ok, warn, title, detail, tip=""):
    return {"status": "pass" if ok else "warn" if warn else "fail", "title": title, "detail": detail, "tip": tip}


checks = [chk(bool(h1) and kw in h1.lower(), bool(h1), "Keyword in the H1", h1 or "No hero section, so no H1",
              "Add the target keyword to the hero heading."),
          chk(kw in t.lower(), False, "Keyword in SEO title", t, "Put the keyword near the start of the title."),
          chk(30 <= len(t) <= 60, bool(t), "SEO title length", f"{len(t)} characters (aim for 30-60)"),
          chk(120 <= len(m) <= 160, bool(m), "Meta description length", f"{len(m)} characters (aim for 120-160)"),
          chk(len(h2s) >= 3, len(h2s) >= 1, "H2 sections", f"{len(h2s)} H2 headings"),
          chk(words >= 0.7 * LENGTHS.get(length, 800), words >= 250, "Amount of copy", f"About {words:,} words")]

tab_design, tab_copy, tab_html, tab_seo = st.tabs(["Design preview", "Copy (H1, H2, H3)", "HTML",
                                                   f"SEO checks ({sum(c['status'] == 'pass' for c in checks)}/"
                                                   f"{len(checks)})"])
with tab_design:
    if device == "Mobile":
        _, mid, _ = st.columns([1, 1.2, 1])
        with mid:
            components.html(page_html, height=900, scrolling=True)
    else:
        components.html(page_html, height=900, scrolling=True)
    st.caption("Grey boxes are image placeholders with a suggested photo. Testimonials and numbers in [brackets] "
               "are placeholders: replace them with real ones before publishing.")
with tab_copy, ui.card():
    st.markdown(doc)
with tab_html:
    st.code(page_html, language="html", wrap_lines=True)
with tab_seo:
    ui.check_rows(checks)

slug = page.get("slug") or "page"
d1, d2, d3 = st.columns(3)
d1.download_button("Download page (HTML)", page_html, f"{slug}.html", icon=":material/download:", width="stretch",
                   help="A complete page with styles. Open it in a browser, or hand it to your developer.")
d2.download_button("Download copy (Markdown)", doc, f"{slug}-copy.md", icon=":material/description:",
                   width="stretch", help="The text with H1/H2/H3 labels, for Google Docs, WordPress or Elementor.")
d3.download_button("Download copy (JSON)", json.dumps(page, indent=2, ensure_ascii=False), f"{slug}.json",
                   icon=":material/data_object:", width="stretch")

# ---------------------------------------------------------------- revise
ui.section("Ask for changes", "Claude rewrites the page and keeps the same structure unless you ask otherwise.")
with st.form("pc_refine", clear_on_submit=True):
    change = st.text_area("What should change?", height=80,
                          placeholder="e.g. Make the hero punchier, add a section about pricing, use 'clinic' "
                                      "instead of 'practice', shorter FAQ answers")
    send = st.form_submit_button("Apply changes", type="primary", icon=":material/auto_fix_high:")
if send and change.strip():
    messages = pc["messages"] + [{"role": "user", "content": change.strip() + "\n\nReturn the complete revised page."}]
    new_page, blocks = run(messages)
    if new_page:
        pc["page"], pc["messages"] = new_page, messages + [{"role": "assistant", "content": blocks}]
        st.rerun()
