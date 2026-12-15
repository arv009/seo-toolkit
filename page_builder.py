"""Page Copywriter helpers: read a brand from its website, and turn page copy into a designed HTML page."""
import colorsys
import html
import re
from collections import Counter
from urllib.parse import urljoin, urlparse

from bs4 import BeautifulSoup

from seo_utils import fetch, make_session

FONTS = {  # name -> (Google Fonts family param, CSS stack)
    "Inter": ("Inter:wght@400;500;600;700;800", "'Inter', system-ui, sans-serif"),
    "Poppins": ("Poppins:wght@400;500;600;700;800", "'Poppins', system-ui, sans-serif"),
    "Montserrat": ("Montserrat:wght@400;500;600;700;800", "'Montserrat', system-ui, sans-serif"),
    "DM Sans": ("DM+Sans:wght@400;500;700", "'DM Sans', system-ui, sans-serif"),
    "Lato": ("Lato:wght@400;700;900", "'Lato', system-ui, sans-serif"),
    "Playfair Display": ("Playfair+Display:wght@500;700;800", "'Playfair Display', Georgia, serif"),
}
STYLES = ["Modern", "Bold", "Minimal"]

HEX_RE = re.compile(r"#([0-9a-fA-F]{6}|[0-9a-fA-F]{3})\b")


# ---------------------------------------------------------------- brand detection
def _norm_hex(h: str) -> str:
    h = h.lstrip("#")
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    return "#" + h.upper()


def _saturation_light(hex_color: str) -> tuple[float, float]:
    r, g, b = (int(hex_color[i:i + 2], 16) / 255 for i in (1, 3, 5))
    h, l, s = colorsys.rgb_to_hls(r, g, b)
    return s, l


def _distance(a: str, b: str) -> int:
    return sum(abs(int(a[i:i + 2], 16) - int(b[i:i + 2], 16)) for i in (1, 3, 5))


def _brand_colors(texts: list[str]) -> list[str]:
    """The most used saturated colours across the page's HTML and CSS."""
    counts = Counter()
    for t in texts:
        counts.update(_norm_hex(m) for m in HEX_RE.findall(t))
    picked = []
    for color, _ in counts.most_common(60):
        s, l = _saturation_light(color)
        if s > 0.35 and 0.18 < l < 0.75 and all(_distance(color, c) > 90 for c in picked):
            picked.append(color)
        if len(picked) == 3:
            break
    return picked


def _find_logo(soup, base: str, name: str) -> str:
    """The site's own logo: an image in the header, linked to the home page, or named after the brand.
    Logos elsewhere on the page are usually customers' or partners' logos, so they're ignored."""
    home = {"/", "", base, base.rstrip("/"), urlparse(base)._replace(path="/").geturl()}
    brand = re.sub(r"[^a-z0-9]", "", (name or "").lower())
    candidates = []
    for img in soup.find_all("img", src=True):
        src = img["src"]
        if src.startswith("data:"):
            continue
        text = " ".join([src, img.get("alt", ""), " ".join(img.get("class", [])), img.get("id", "")]).lower()
        in_header = img.find_parent(["header", "nav"]) is not None or any(
            "header" in " ".join(p.get("class", [])).lower() or "navbar" in " ".join(p.get("class", [])).lower()
            for p in img.find_parents(limit=6))
        link = img.find_parent("a")
        to_home = bool(link and link.get("href", "").strip() in home)
        named = bool(brand) and brand in re.sub(r"[^a-z0-9]", "", text)
        score = 3 * to_home + 2 * in_header + 2 * named + ("logo" in text)
        if score >= 3:
            candidates.append((score, urljoin(base, src)))
    return max(candidates)[1] if candidates else ""


def read_brand(url: str) -> dict:
    """Best-effort brand profile from a website's home page."""
    session = make_session()
    r = fetch(url, session)
    r.raise_for_status()
    soup = BeautifulSoup(r.text, "lxml")
    meta = lambda **a: (soup.find("meta", attrs=a) or {}).get("content", "")  # noqa: E731

    name = meta(property="og:site_name")
    if not name and soup.title:
        name = re.split(r"\s[|\-–—:]\s", soup.title.get_text(strip=True))[0]
    description = meta(name="description") or meta(property="og:description")

    css_texts = [r.text]
    for link in soup.find_all("link", rel=lambda v: v and "stylesheet" in v)[:4]:
        href = link.get("href")
        if href and urlparse(urljoin(r.url, href)).netloc == urlparse(r.url).netloc:
            try:
                css_texts.append(fetch(urljoin(r.url, href), session).text[:400_000])
            except Exception:
                pass
    colors = _brand_colors(css_texts)
    theme = meta(name="theme-color")
    if theme and HEX_RE.fullmatch(theme.strip()):
        colors = [_norm_hex(theme.strip())] + [c for c in colors if c != _norm_hex(theme.strip())]

    logo = _find_logo(soup, r.url, name)

    phone = next((a["href"][4:] for a in soup.find_all("a", href=True) if a["href"].startswith("tel:")), "")
    email = next((a["href"][7:].split("?")[0] for a in soup.find_all("a", href=True)
                  if a["href"].startswith("mailto:")), "")

    for tag in soup(["script", "style", "noscript", "svg", "nav", "footer", "form"]):
        tag.decompose()
    words = " ".join((soup.body or soup).get_text(" ", strip=True).split()).split()
    return {"name": name.strip(), "website": r.url, "description": description.strip(),
            "sample": " ".join(words[:450]), "primary": colors[0] if colors else "#F26B1D",
            "accent": colors[1] if len(colors) > 1 else "#1E2432", "logo": logo, "phone": phone, "email": email}


# ---------------------------------------------------------------- design
def _text_on(hex_color: str) -> str:
    r, g, b = (int(hex_color[i:i + 2], 16) for i in (1, 3, 5))
    return "#111827" if (0.299 * r + 0.587 * g + 0.114 * b) > 165 else "#FFFFFF"


def _mix(hex_color: str, white: float) -> str:
    """Tint a colour towards white (white=0.9 -> very light)."""
    r, g, b = (int(hex_color[i:i + 2], 16) for i in (1, 3, 5))
    return "#%02X%02X%02X" % tuple(round(c + (255 - c) * white) for c in (r, g, b))


def _css(brand: dict, style: str) -> str:
    p, a = brand.get("primary", "#F26B1D"), brand.get("accent", "#1E2432")
    font = FONTS.get(brand.get("font", "Inter"), FONTS["Inter"])[1]
    radius = {"Modern": "16px", "Bold": "10px", "Minimal": "4px"}[style]
    hero_bg = {"Modern": f"linear-gradient(135deg, {_mix(p, .88)} 0%, #ffffff 70%)",
               "Bold": f"linear-gradient(135deg, {a} 0%, {_mix(a, .15)} 100%)",
               "Minimal": "#ffffff"}[style]
    hero_ink = _text_on(a) if style == "Bold" else "#111827"
    card = {"Modern": "background:#fff;box-shadow:0 6px 24px rgba(17,24,39,.07);border:1px solid #EEF0F4",
            "Bold": f"background:#fff;border:2px solid {_mix(a, .85)}",
            "Minimal": "background:#fff;border:1px solid #E5E7EB"}[style]
    return f"""
*{{box-sizing:border-box}} body{{margin:0;font-family:{font};color:#1F2937;line-height:1.65;background:#fff}}
.wrap{{max-width:1120px;margin:0 auto;padding:0 24px}}
h1,h2,h3{{color:#111827;line-height:1.15;margin:0 0 14px}} h1{{font-size:clamp(2rem,4.6vw,3.4rem);font-weight:800}}
h2{{font-size:clamp(1.6rem,3vw,2.3rem);font-weight:800}} h3{{font-size:1.15rem;font-weight:700;margin-bottom:8px}}
p{{margin:0 0 14px}} .eyebrow{{color:{p};font-weight:700;text-transform:uppercase;letter-spacing:.08em;font-size:.8rem;margin-bottom:10px}}
.btn{{display:inline-block;background:{p};color:{_text_on(p)};padding:14px 26px;border-radius:{radius};font-weight:700;text-decoration:none}}
.btn.ghost{{background:transparent;color:inherit;border:2px solid currentColor}} .btn{{white-space:nowrap}}
.actions{{display:flex;gap:12px;flex-wrap:wrap;margin-top:8px}}
header.site{{border-bottom:1px solid #EEF0F4;background:#fff;position:sticky;top:0;z-index:5}}
header.site .wrap{{display:flex;align-items:center;justify-content:space-between;height:70px;gap:20px}}
.logo{{font-weight:800;font-size:1.2rem;color:#111827;display:flex;align-items:center;gap:10px}} .logo img{{max-height:40px}}
nav a{{color:#374151;text-decoration:none;margin:0 12px;font-weight:500;font-size:.95rem}} nav .btn{{padding:10px 18px;margin-left:14px}}
section{{padding:84px 0}} section.alt{{background:{_mix(p, .95)}}}
.hero{{background:{hero_bg};color:{hero_ink};padding:96px 0}} .hero h1{{color:{hero_ink}}}
.hero .grid{{display:grid;grid-template-columns:1.1fr .9fr;gap:48px;align-items:center}}
.hero .sub{{font-size:1.2rem;opacity:.9;margin-bottom:24px}}
.ph{{border-radius:{radius};min-height:320px;background:linear-gradient(135deg,{_mix(p, .55)},{_mix(a, .35)});
     display:flex;align-items:flex-end;padding:18px;color:#fff;font-size:.85rem;font-weight:600}}
.head{{max-width:720px;margin-bottom:40px}} .head.center{{text-align:center;margin-left:auto;margin-right:auto}}
.cards{{display:grid;grid-template-columns:repeat(auto-fit,minmax(240px,1fr));gap:22px}}
.card{{{card};border-radius:{radius};padding:26px}}
.icon{{width:44px;height:44px;border-radius:12px;background:{_mix(p, .85)};color:{p};display:flex;align-items:center;
       justify-content:center;font-weight:800;margin-bottom:16px}}
.split{{display:grid;grid-template-columns:1fr 1fr;gap:56px;align-items:center}}
.stats{{display:grid;grid-template-columns:repeat(auto-fit,minmax(180px,1fr));gap:22px;text-align:center}}
.stat b{{display:block;font-size:2.6rem;color:{p};font-weight:800;line-height:1.1}}
.quote{{font-size:1.05rem;font-style:italic}} .who{{font-weight:700;margin-top:10px;font-style:normal}}
details{{{card};border-radius:{radius};padding:18px 22px;margin-bottom:12px}} summary{{font-weight:700;cursor:pointer;color:#111827}}
details p{{margin:12px 0 0}}
.cta{{background:{a};color:{_text_on(a)};text-align:center}} .cta h2{{color:{_text_on(a)}}} .cta .btn{{margin-top:12px}}
footer.site{{background:#111827;color:#9CA3AF;padding:40px 0;font-size:.9rem}}
footer.site .wrap{{display:flex;justify-content:space-between;flex-wrap:wrap;gap:16px}} footer b{{color:#fff}}
@media(max-width:820px){{.hero .grid,.split{{grid-template-columns:1fr}} nav a:not(.btn){{display:none}} section{{padding:60px 0}}
  .hero{{padding:56px 0}} .logo{{font-size:1.05rem}} nav .btn{{padding:9px 14px;font-size:.85rem;margin-left:0}} .ph{{min-height:220px}}}}
"""


def _p(paragraphs) -> str:
    return "".join(f"<p>{html.escape(t)}</p>" for t in paragraphs if t)


def _section_html(s: dict, i: int, brand: dict) -> str:
    e = html.escape
    kind, heading, items = s.get("kind", "text"), s.get("heading", ""), s.get("items", [])
    eyebrow = f'<div class="eyebrow">{e(s["eyebrow"])}</div>' if s.get("eyebrow") else ""
    sub = f'<p class="sub">{e(s["subheading"])}</p>' if s.get("subheading") else ""
    btn = f'<a class="btn" href="#">{e(s["button_text"])}</a>' if s.get("button_text") else ""
    image = f'<div class="ph">Image: {e(s.get("image_idea") or "photo")}</div>'
    head = f'<div class="head">{eyebrow}<h2>{e(heading)}</h2>{sub}{_p(s.get("paragraphs", []))}</div>'
    center = head.replace('class="head"', 'class="head center"')
    alt = " alt" if i % 2 == 0 else ""

    if kind == "hero":
        return (f'<section class="hero"><div class="wrap grid"><div>{eyebrow}<h1>{e(heading)}</h1>{sub}'
                f'{_p(s.get("paragraphs", []))}<div class="actions">{btn}'
                + (f'<a class="btn ghost" href="#">{e(brand.get("secondary_cta") or "Learn more")}</a>' if btn else "")
                + f"</div></div>{image}</div></section>")
    if kind in ("features", "services", "steps"):
        cards = "".join(
            f'<div class="card"><div class="icon">{n if kind == "steps" else e((it.get("title") or "•")[:1])}</div>'
            f'<h3>{e(it.get("title", ""))}</h3><p>{e(it.get("text", ""))}</p></div>'
            for n, it in enumerate(items, 1))
        return f'<section class="{alt.strip()}"><div class="wrap">{center}<div class="cards">{cards}</div>' \
               f'{"<p style=text-align:center;margin-top:32px>" + btn + "</p>" if btn else ""}</div></section>'
    if kind in ("about", "text"):
        extra = "".join(f'<h3>{e(it.get("title", ""))}</h3><p>{e(it.get("text", ""))}</p>' for it in items)
        return (f'<section class="{alt.strip()}"><div class="wrap split"><div>{eyebrow}<h2>{e(heading)}</h2>{sub}'
                f'{_p(s.get("paragraphs", []))}{extra}{btn}</div>{image}</div></section>')
    if kind == "stats":
        stats = "".join(f'<div class="stat"><b>{e(it.get("title", ""))}</b>{e(it.get("text", ""))}</div>'
                        for it in items)
        return f'<section class="{alt.strip()}"><div class="wrap">{center}<div class="stats">{stats}</div></div></section>'
    if kind == "testimonials":
        quotes = "".join(f'<div class="card"><p class="quote">"{e(it.get("text", ""))}"</p>'
                         f'<div class="who">{e(it.get("title", ""))}</div></div>' for it in items)
        return f'<section class="{alt.strip()}"><div class="wrap">{center}<div class="cards">{quotes}</div></div></section>'
    if kind == "faq":
        faqs = "".join(f'<details><summary>{e(it.get("title", ""))}</summary><p>{e(it.get("text", ""))}</p></details>'
                       for it in items)
        return f'<section class="{alt.strip()}"><div class="wrap" style="max-width:820px">{center}{faqs}</div></section>'
    if kind == "cta":
        return (f'<section class="cta"><div class="wrap" style="max-width:760px">{eyebrow}<h2>{e(heading)}</h2>'
                f'{sub}{_p(s.get("paragraphs", []))}{btn}</div></section>')
    return f'<section><div class="wrap">{head}</div></section>'


def render_page(page: dict, brand: dict, style: str = "Modern") -> str:
    """A complete, self-contained HTML page (inline CSS, Google Font link)."""
    e = html.escape
    font_param = FONTS.get(brand.get("font", "Inter"), FONTS["Inter"])[0]
    name = brand.get("name") or "Your Brand"
    logo = f'<img src="{e(brand["logo"])}" alt="{e(name)}">' if brand.get("logo") else ""
    nav = "".join(f'<a href="#">{e(n)}</a>' for n in (brand.get("nav") or ["Home", "Services", "About", "Contact"])[:5])
    cta = brand.get("cta") or "Get in touch"
    body = "".join(_section_html(s, i, brand) for i, s in enumerate(page.get("sections", [])))
    contact = " &middot; ".join(e(x) for x in (brand.get("phone"), brand.get("email"), brand.get("location")) if x)
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{e(page.get("seo_title", name))}</title>
<meta name="description" content="{e(page.get("meta_description", ""))}">
<link rel="preconnect" href="https://fonts.googleapis.com"><link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family={font_param}&display=swap" rel="stylesheet">
<style>{_css(brand, style)}</style></head>
<body>
<header class="site"><div class="wrap"><div class="logo">{logo}{"" if logo else e(name)}</div>
<nav>{nav}<a class="btn" href="#">{e(cta)}</a></nav></div></header>
<main>{body}</main>
<footer class="site"><div class="wrap"><div><b>{e(name)}</b><br>{e(brand.get("description", "")[:140])}</div>
<div>{contact}</div></div></footer>
</body></html>"""


def copy_doc(page: dict) -> str:
    """The copy as a labelled Markdown document for a writer or web designer."""
    out = [f"# {page.get('seo_title', '')}", "",
           f"**SEO title:** {page.get('seo_title', '')}  ",
           f"**Meta description:** {page.get('meta_description', '')}  ",
           f"**URL slug:** /{page.get('slug', '')}", ""]
    for n, s in enumerate(page.get("sections", []), 1):
        tag = "H1" if s.get("kind") == "hero" else "H2"
        out += ["---", f"### Section {n}: {s.get('kind', '').title()}", ""]
        if s.get("eyebrow"):
            out.append(f"*Eyebrow:* {s['eyebrow']}  ")
        out.append(f"**{tag}:** {s.get('heading', '')}  ")
        if s.get("subheading"):
            out.append(f"*Subheading:* {s['subheading']}  ")
        out.append("")
        out += [p + "\n" for p in s.get("paragraphs", []) if p]
        for it in s.get("items", []):
            out.append(f"**H3:** {it.get('title', '')}  \n{it.get('text', '')}\n")
        if s.get("button_text"):
            out.append(f"*Button:* {s['button_text']}  ")
        if s.get("image_idea"):
            out.append(f"*Image idea:* {s['image_idea']}  ")
        out.append("")
    return "\n".join(out)
