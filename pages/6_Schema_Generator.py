import html
import json

import streamlit as st

import ui

ui.header("Schema & Meta Tags", "Fill in the form to get ready-to-paste JSON-LD structured data and meta tags, "
          "with a live preview of how the page looks in Google and on social media.", eyebrow="Keywords & content")


def prune(obj):
    """Remove empty values so the JSON-LD only contains what was filled in."""
    if isinstance(obj, dict):
        cleaned = {k: prune(v) for k, v in obj.items()}
        return {k: v for k, v in cleaned.items() if v not in ("", None, [], {}) and not
                (isinstance(v, dict) and set(v) <= {"@type"})}
    if isinstance(obj, list):
        return [x for x in (prune(v) for v in obj) if x not in ("", None, [], {})]
    return obj


def lines(text):
    return [l.strip() for l in (text or "").splitlines() if l.strip()]


def to_script(data: dict) -> str:
    return ('<script type="application/ld+json">\n'
            + json.dumps(prune(data), indent=2, ensure_ascii=False)
            + "\n</script>")


def counter(label, value, lo, hi):
    n = len(value)
    if not n:
        verdict = ui.badge("Empty", "neutral")
    elif lo <= n <= hi:
        verdict = ui.badge("Good length", "good")
    else:
        verdict = ui.badge("Too long" if n > hi else "Too short", "warn")
    st.html(f'<div class="tk-row-detail">{verdict} &nbsp;{ui.esc(label)}: {n} characters '
            f'(aim for {lo}–{hi})</div>')


tab_schema, tab_meta = st.tabs(["JSON-LD schema", "Meta tags & SERP preview"])

# ================================================================ SCHEMA
with tab_schema:
    kind = st.selectbox("Schema type", ["Article / BlogPosting", "LocalBusiness", "Product", "Organization",
                                        "FAQPage", "BreadcrumbList", "Event"])
    data = {}
    c1, c2 = st.columns(2)

    if kind == "Article / BlogPosting":
        with c1:
            sub = st.selectbox("Type", ["BlogPosting", "Article", "NewsArticle"])
            headline = st.text_input("Headline", max_chars=110)
            desc = st.text_area("Description")
            url = st.text_input("Page URL")
            image = st.text_input("Image URL")
        with c2:
            author = st.text_input("Author name")
            author_url = st.text_input("Author profile URL")
            publisher = st.text_input("Publisher (organization) name")
            logo = st.text_input("Publisher logo URL")
            published = st.date_input("Date published", value=None)
            modified = st.date_input("Date modified", value=None)
        data = {"@context": "https://schema.org", "@type": sub, "headline": headline, "description": desc,
                "image": image, "mainEntityOfPage": url,
                "author": {"@type": "Person", "name": author, "url": author_url},
                "publisher": {"@type": "Organization", "name": publisher,
                              "logo": {"@type": "ImageObject", "url": logo}},
                "datePublished": published.isoformat() if published else "",
                "dateModified": modified.isoformat() if modified else ""}

    elif kind == "LocalBusiness":
        with c1:
            sub = st.text_input("Business type (schema.org subtype)", "LocalBusiness",
                                help="e.g. Restaurant, Dentist, LegalService, HomeAndConstructionBusiness")
            name = st.text_input("Business name")
            url = st.text_input("Website URL")
            phone = st.text_input("Phone")
            image = st.text_input("Image / logo URL")
            price = st.selectbox("Price range", ["", "$", "$$", "$$$", "$$$$"])
        with c2:
            street = st.text_input("Street address")
            city = st.text_input("City")
            region = st.text_input("State / province")
            postal = st.text_input("Postal code")
            country = st.text_input("Country code", "US")
            lat, lng = st.columns(2)
            latitude = lat.text_input("Latitude")
            longitude = lng.text_input("Longitude")
        hours = st.text_area("Opening hours (one per line, e.g. `Mo-Fr 09:00-17:00`)")
        same_as = st.text_area("Social profiles (one URL per line)")
        data = {"@context": "https://schema.org", "@type": sub, "name": name, "url": url, "telephone": phone,
                "image": image, "priceRange": price,
                "address": {"@type": "PostalAddress", "streetAddress": street, "addressLocality": city,
                            "addressRegion": region, "postalCode": postal, "addressCountry": country},
                "geo": {"@type": "GeoCoordinates", "latitude": latitude, "longitude": longitude},
                "openingHours": lines(hours), "sameAs": lines(same_as)}

    elif kind == "Product":
        with c1:
            name = st.text_input("Product name")
            desc = st.text_area("Description")
            image = st.text_input("Image URL")
            brand = st.text_input("Brand")
            sku = st.text_input("SKU")
        with c2:
            price = st.text_input("Price", placeholder="49.99")
            currency = st.text_input("Currency", "USD")
            avail = st.selectbox("Availability", ["InStock", "OutOfStock", "PreOrder", "BackOrder"])
            url = st.text_input("Product URL")
            rating = st.text_input("Average rating (optional)", placeholder="4.6")
            reviews = st.text_input("Review count (optional)", placeholder="128")
        data = {"@context": "https://schema.org", "@type": "Product", "name": name, "description": desc,
                "image": image, "sku": sku, "brand": {"@type": "Brand", "name": brand},
                "offers": {"@type": "Offer", "url": url, "price": price, "priceCurrency": currency,
                           "availability": f"https://schema.org/{avail}"},
                "aggregateRating": {"@type": "AggregateRating", "ratingValue": rating, "reviewCount": reviews}
                if rating and reviews else {}}
        if not price:
            data["offers"] = {}
        st.caption("Only include ratings that come from real reviews shown on the page. Google can issue a "
                   "manual action for fake or self-serving review markup.")

    elif kind == "Organization":
        with c1:
            name = st.text_input("Organization name")
            url = st.text_input("Website URL")
            logo = st.text_input("Logo URL")
        with c2:
            email = st.text_input("Contact email")
            phone = st.text_input("Contact phone")
        same_as = st.text_area("Social profiles (one URL per line)")
        data = {"@context": "https://schema.org", "@type": "Organization", "name": name, "url": url,
                "logo": logo, "sameAs": lines(same_as),
                "contactPoint": {"@type": "ContactPoint", "email": email, "telephone": phone,
                                 "contactType": "customer service"} if (email or phone) else {}}

    elif kind == "FAQPage":
        st.info("Since 2023 Google shows FAQ rich results only for well-known government and health sites. "
                "FAQ markup still helps other search engines and AI assistants understand your Q&A content.")
        n = st.number_input("Number of questions", 1, 20, 3)
        qa = []
        for i in range(int(n)):
            q = st.text_input(f"Question {i + 1}", key=f"q{i}")
            a = st.text_area(f"Answer {i + 1}", key=f"a{i}", height=80)
            qa.append({"@type": "Question", "name": q,
                       "acceptedAnswer": {"@type": "Answer", "text": a}} if q and a else {})
        data = {"@context": "https://schema.org", "@type": "FAQPage", "mainEntity": qa}

    elif kind == "BreadcrumbList":
        st.write("One crumb per line as `Name | URL`, from the home page down to the current page.")
        crumbs = st.text_area("Breadcrumbs", "Home | https://example.com/\nBlog | https://example.com/blog/\n"
                                             "SEO Audit Checklist | https://example.com/blog/seo-audit-checklist")
        items = []
        for i, line in enumerate(lines(crumbs), 1):
            name, _, link = [p.strip() for p in line.partition("|")]
            items.append({"@type": "ListItem", "position": i, "name": name, "item": link})
        data = {"@context": "https://schema.org", "@type": "BreadcrumbList", "itemListElement": items}

    elif kind == "Event":
        with c1:
            name = st.text_input("Event name")
            desc = st.text_area("Description")
            start = st.text_input("Start (YYYY-MM-DDTHH:MM)", placeholder="2027-03-15T19:00")
            end = st.text_input("End (YYYY-MM-DDTHH:MM)")
            mode = st.selectbox("Attendance", ["OfflineEventAttendanceMode", "OnlineEventAttendanceMode",
                                               "MixedEventAttendanceMode"])
        with c2:
            venue = st.text_input("Venue name / online URL")
            address = st.text_input("Venue address")
            image = st.text_input("Image URL")
            price = st.text_input("Ticket price")
            ticket_url = st.text_input("Ticket URL")
            organizer = st.text_input("Organizer")
        online = mode == "OnlineEventAttendanceMode"
        data = {"@context": "https://schema.org", "@type": "Event", "name": name, "description": desc,
                "startDate": start, "endDate": end, "image": image,
                "eventAttendanceMode": f"https://schema.org/{mode}", "eventStatus": "https://schema.org/EventScheduled",
                "location": {"@type": "VirtualLocation", "url": venue} if online else
                {"@type": "Place", "name": venue, "address": address},
                "offers": {"@type": "Offer", "price": price, "priceCurrency": "USD", "url": ticket_url} if price else {},
                "organizer": {"@type": "Organization", "name": organizer}}

    st.divider()
    code = to_script(data)
    ui.section("Your JSON-LD")
    st.code(code, language="html")
    st.download_button("Download .html snippet", code, "schema.html")
    st.caption("Paste it into the page's `<head>` or body, then validate it with Google's Rich Results Test "
               "(search.google.com/test/rich-results) and validator.schema.org.")

# ================================================================ META TAGS
with tab_meta:
    c1, c2 = st.columns(2)
    with c1:
        title = st.text_input("SEO title", placeholder="SEO Audit Checklist: 25 Steps to Fix Your Rankings")
        counter("Title", title, 30, 60)
        desc = st.text_area("Meta description", placeholder="Use this free SEO audit checklist to find and fix…")
        counter("Description", desc, 70, 160)
        url = st.text_input("Canonical URL", placeholder="https://example.com/blog/seo-audit-checklist")
    with c2:
        site = st.text_input("Site name", placeholder="Example Co")
        image = st.text_input("Social share image URL (1200×630)")
        twitter = st.text_input("X/Twitter handle", placeholder="@example")
        og_type = st.selectbox("og:type", ["website", "article", "product"])
        index = st.checkbox("Allow search engines to index this page", value=True)

    e = html.escape
    tags = [f"<title>{e(title)}</title>" if title else "",
            f'<meta name="description" content="{e(desc)}">' if desc else "",
            f'<link rel="canonical" href="{e(url)}">' if url else "",
            '<meta name="robots" content="index, follow">' if index else '<meta name="robots" content="noindex, follow">',
            '<meta name="viewport" content="width=device-width, initial-scale=1">',
            "",
            "<!-- Open Graph (Facebook, LinkedIn) -->",
            f'<meta property="og:type" content="{og_type}">',
            f'<meta property="og:title" content="{e(title)}">' if title else "",
            f'<meta property="og:description" content="{e(desc)}">' if desc else "",
            f'<meta property="og:url" content="{e(url)}">' if url else "",
            f'<meta property="og:site_name" content="{e(site)}">' if site else "",
            f'<meta property="og:image" content="{e(image)}">' if image else "",
            "",
            "<!-- X / Twitter -->",
            f'<meta name="twitter:card" content="{"summary_large_image" if image else "summary"}">',
            f'<meta name="twitter:site" content="{e(twitter)}">' if twitter else "",
            f'<meta name="twitter:title" content="{e(title)}">' if title else "",
            f'<meta name="twitter:description" content="{e(desc)}">' if desc else "",
            f'<meta name="twitter:image" content="{e(image)}">' if image else ""]
    meta_code = "\n".join(t for i, t in enumerate(tags) if t or (i and tags[i - 1]))

    a, b = st.columns(2)
    with a:
        ui.section("Meta tags")
        st.code(meta_code.strip(), language="html")
    with b:
        ui.section("Google preview")
        t_show = title if len(title) <= 60 else title[:57] + "…"
        d_show = desc if len(desc) <= 160 else desc[:157] + "…"
        st.markdown(
            f"""<div style="font-family:Arial,sans-serif;padding:16px;border:1px solid #ddd;border-radius:8px;background:#fff">
            <div style="color:#202124;font-size:14px">{e(site or "example.com")}</div>
            <div style="color:#5f6368;font-size:12px">{e(url or "https://example.com/page")}</div>
            <div style="color:#1a0dab;font-size:20px;line-height:1.3;margin:4px 0">{e(t_show or "Your SEO title appears here")}</div>
            <div style="color:#4d5156;font-size:14px;line-height:1.58">{e(d_show or "Your meta description appears here.")}</div></div>""",
            unsafe_allow_html=True)
        if image:
            ui.section("Social card preview")
            st.markdown(
                f"""<div style="font-family:Arial,sans-serif;border:1px solid #ddd;border-radius:8px;overflow:hidden;max-width:500px;background:#fff">
                <img src="{e(image)}" style="width:100%;aspect-ratio:1.91/1;object-fit:cover;display:block">
                <div style="padding:10px"><div style="color:#65676b;font-size:12px;text-transform:uppercase">{e(site)}</div>
                <div style="color:#050505;font-weight:600">{e(title)}</div>
                <div style="color:#65676b;font-size:14px">{e(desc[:110])}</div></div></div>""",
                unsafe_allow_html=True)
