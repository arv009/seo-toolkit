"""Client-ready PDF report (fpdf2). build_pdf(data) takes plain numbers and lists, so it's easy to test."""
import io
from datetime import date

from fpdf import FPDF
from fpdf.enums import XPos, YPos

INK, MUTED, LINE = (30, 36, 50), (107, 114, 128), (229, 231, 235)
GOOD, BAD, WARN = (22, 163, 74), (220, 38, 38), (217, 119, 6)
_SUBS = {"‘": "'", "’": "'", "“": '"', "”": '"', "–": "-", "—": "-", "…": "...",
         "→": "->", "·": "|", "•": "-", " ": " ", "−": "-"}


def t(text) -> str:
    """Text the built-in PDF fonts can draw (Latin-1); anything else becomes '?'."""
    s = "" if text is None else str(text)
    for a, b in _SUBS.items():
        s = s.replace(a, b)
    return s.encode("latin-1", "replace").decode("latin-1")


def hex_rgb(h: str) -> tuple:
    h = (h or "#F26B1D").lstrip("#")
    try:
        return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))
    except ValueError:
        return 242, 107, 29


def fmt_int(n) -> str:
    return "-" if n is None else f"{n:,.0f}"


def change(cur, prev, pct=True, lower_better=False):
    """('+12%', colour) for a change; ('', MUTED) when there's nothing to compare."""
    if cur is None or prev in (None, 0):
        return "", MUTED
    d = (cur - prev) / prev * 100 if pct else cur - prev
    good = d < 0 if lower_better else d > 0
    colour = GOOD if good else BAD if d else MUTED
    return (f"{d:+.0f}%" if pct else f"{d:+.1f}"), colour


class Report(FPDF):
    def __init__(self, brand: dict):
        super().__init__(format="A4")
        self.brand = brand
        self.accent = hex_rgb(brand.get("color"))
        self.set_auto_page_break(True, margin=18)
        self.set_margins(16, 16, 16)
        self.c_margin = 2

    def footer(self):
        self.set_y(-13)
        self.set_font("Helvetica", "", 8)
        self.set_text_color(*MUTED)
        left = " | ".join(x for x in (self.brand.get("agency"), self.brand.get("contact")) if x)
        self.cell(0, 6, t(left), align="L")
        self.set_x(-40)
        self.cell(24, 6, f"Page {self.page_no()}", align="R")

    # ---- building blocks
    def h2(self, text: str, sub: str = ""):
        if self.get_y() > 228:  # keep a heading with at least a few lines of its content
            self.add_page()
        self.ln(4)
        self.set_fill_color(*self.accent)
        self.rect(self.l_margin, self.get_y() + 1.2, 2.2, 6.2, "F")
        self.set_x(self.l_margin + 5)
        self.set_font("Helvetica", "B", 14)
        self.set_text_color(*INK)
        self.cell(0, 8.5, t(text), new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        if sub:
            self.set_font("Helvetica", "", 9)
            self.set_text_color(*MUTED)
            self.multi_cell(0, 4.6, t(sub), new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        self.ln(2)

    def para(self, text: str, size: float = 10):
        self.set_font("Helvetica", "", size)
        self.set_text_color(*INK)
        self.multi_cell(0, 5.2, t(text), new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        self.ln(1)

    def kpis(self, items: list[tuple]):
        """items: (label, value, change text, change colour)."""
        w = (self.w - self.l_margin - self.r_margin - 4 * (len(items) - 1)) / len(items)
        y = self.get_y()
        if y > 250:
            self.add_page()
            y = self.get_y()
        for i, (label, value, note, colour) in enumerate(items):
            x = self.l_margin + i * (w + 4)
            self.set_draw_color(*LINE)
            self.set_fill_color(249, 250, 251)
            self.rect(x, y, w, 24, "DF")
            self.set_xy(x + 4, y + 3)
            self.set_font("Helvetica", "", 8)
            self.set_text_color(*MUTED)
            self.cell(w - 8, 4, t(label.upper()))
            self.set_xy(x + 4, y + 8)
            self.set_font("Helvetica", "B", 17)
            self.set_text_color(*INK)
            self.cell(w - 8, 8, t(value))
            self.set_xy(x + 4, y + 17)
            self.set_font("Helvetica", "B", 8.5)
            self.set_text_color(*colour)
            self.cell(w - 8, 4, t(note))
        self.set_xy(self.l_margin, y + 28)

    def table(self, headers: list[str], rows: list[list], widths: list[float], align: list[str] | None = None):
        align = align or ["L"] + ["R"] * (len(headers) - 1)
        total = self.w - self.l_margin - self.r_margin
        widths = [total * w / sum(widths) for w in widths]

        def head():
            self.set_font("Helvetica", "B", 8.5)
            self.set_text_color(255, 255, 255)
            self.set_fill_color(*INK)
            for h, w, a in zip(headers, widths, align):
                self.cell(w, 7, t(h), fill=True, align=a)
            self.ln(7)

        head()
        self.set_font("Helvetica", "", 8.5)
        for n, row in enumerate(rows):
            if self.get_y() > 272:
                self.add_page()
                head()
                self.set_font("Helvetica", "", 8.5)
            self.set_fill_color(*((246, 247, 249) if n % 2 else (255, 255, 255)))
            for v, w, a in zip(row, widths, align):
                colour = INK
                if isinstance(v, tuple):  # (text, colour)
                    v, colour = v
                self.set_text_color(*colour)
                text = t(v)
                while text and self.get_string_width(text) > w - 2:
                    text = text[:-2] + "~" if len(text) > 2 else ""
                self.cell(w, 6.4, text, fill=True, align=a)
            self.ln(6.4)
        self.ln(2)

    def line_chart(self, points: list[tuple], height: float = 42, label: str = ""):
        """Daily series as a simple line, with min/max labels."""
        if len(points) < 2:
            return
        if self.get_y() + height > 270:
            self.add_page()
        x0, y0 = self.l_margin, self.get_y()
        w = self.w - self.l_margin - self.r_margin
        vals = [v for _, v in points]
        top = max(vals) or 1
        self.set_draw_color(*LINE)
        self.rect(x0, y0, w, height)
        for f in (0.25, 0.5, 0.75):
            self.line(x0, y0 + height * f, x0 + w, y0 + height * f)
        self.set_draw_color(*self.accent)
        self.set_line_width(0.6)
        step = (w - 4) / (len(points) - 1)
        coords = [(x0 + 2 + i * step, y0 + height - 3 - (v / top) * (height - 8)) for i, (_, v) in enumerate(points)]
        for a, b in zip(coords, coords[1:]):
            self.line(*a, *b)
        self.set_line_width(0.2)
        self.set_font("Helvetica", "", 7.5)
        self.set_text_color(*MUTED)
        self.set_xy(x0 + 1, y0 + 1)
        self.cell(40, 4, t(f"{label} max {top:,.0f}"))
        self.set_xy(x0, y0 + height + 0.5)
        self.cell(w / 2, 4, t(points[0][0]))
        self.cell(w / 2, 4, t(points[-1][0]), align="R")
        self.set_xy(self.l_margin, y0 + height + 7)


def build_pdf(d: dict) -> bytes:
    brand = d.get("brand") or {}
    pdf = Report(brand)
    pdf.add_page()

    # ---- cover band
    pdf.set_fill_color(*pdf.accent)
    pdf.rect(0, 0, pdf.w, 46, "F")
    if brand.get("logo"):
        try:
            pdf.image(io.BytesIO(brand["logo"]), x=pdf.w - 16 - 40, y=9, h=18, keep_aspect_ratio=True, w=40)
        except Exception:
            pass  # an unreadable logo shouldn't stop the report
    pdf.set_xy(16, 11)
    pdf.set_font("Helvetica", "B", 11)
    pdf.set_text_color(255, 255, 255)
    pdf.cell(0, 6, t(brand.get("agency") or "SEO report"), new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    pdf.set_x(16)
    pdf.set_font("Helvetica", "B", 22)
    pdf.cell(0, 11, t(f"SEO report: {d.get('client') or d.get('site', '')}"), new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    pdf.set_x(16)
    pdf.set_font("Helvetica", "", 10)
    pdf.cell(0, 6, t(" | ".join(x for x in (d.get("site"), d.get("period"),
                                             f"Prepared {date.today():%B %d, %Y}") if x)))
    pdf.set_xy(16, 54)
    if d.get("prepared_for"):
        pdf.set_font("Helvetica", "", 9)
        pdf.set_text_color(*MUTED)
        pdf.cell(0, 5, t(f"Prepared for {d['prepared_for']}"), new_x=XPos.LMARGIN, new_y=YPos.NEXT)

    # ---- headline numbers
    kp = []
    a, g = d.get("audit"), d.get("gsc")
    if a:
        prev_h = a.get("prev_health")
        diff = None if prev_h is None else int(a["health"]) - int(prev_h)
        kp.append(("Site health", f"{a['health']}/100", "" if diff is None else f"{diff:+d} pts since last audit",
                   MUTED if not diff else GOOD if diff > 0 else BAD))
    if g:
        cur, prev = g["cur"], g["prev"]
        for label, key, pct, lower in (("Clicks", "clicks", True, False), ("Impressions", "impressions", True, False),
                                       ("Avg position", "position", False, True)):
            val = f"{cur[key]:.1f}" if key == "position" else fmt_int(cur[key])
            note, col = change(cur[key], prev[key], pct=pct, lower_better=lower)
            kp.append((label, val, note and f"{note} vs previous", col))
    if kp:
        pdf.ln(2)
        pdf.kpis(kp[:4])

    if d.get("summary"):
        pdf.h2("Summary and next steps")
        for block in str(d["summary"]).split("\n"):
            if block.strip():
                pdf.para(("- " + block.strip().lstrip("-* ").strip()) if block.strip()[:1] in "-*" else block.strip())

    # ---- Search Console
    if g:
        pdf.h2("Search performance", f"Google Search Console, {g['property']}. {d.get('period', '')} compared with the "
                                      "period before.")
        cur, prev = g["cur"], g["prev"]
        rows = []
        for label, key, kind in (("Clicks", "clicks", "int"), ("Impressions", "impressions", "int"),
                                 ("Click-through rate", "ctr", "pct"), ("Average position", "position", "pos")):
            show = {"int": fmt_int, "pct": lambda v: f"{v:.2%}", "pos": lambda v: f"{v:.1f}"}[kind]
            note, col = change(cur[key], prev[key], pct=kind != "pos", lower_better=key == "position")
            rows.append([label, show(prev[key]), show(cur[key]), (note or "-", col)])
        pdf.table(["Metric", "Previous period", "This period", "Change"], rows, [3, 2, 2, 1.4])
        if g.get("daily"):
            pdf.line_chart(g["daily"], label=g.get("chart_label", "Daily clicks:"))
        if g.get("top_queries"):
            pdf.h2("Top search queries")
            pdf.table(["Query", "Clicks", "Impressions", "Position"],
                      [[q, fmt_int(c), fmt_int(i), f"{p:.1f}"] for q, c, i, p in g["top_queries"]], [5, 1.2, 1.5, 1.2])
        if g.get("top_pages"):
            pdf.h2("Top pages")
            pdf.table(["Page", "Clicks", "Impressions", "Position"],
                      [[p_, fmt_int(c), fmt_int(i), f"{p:.1f}"] for p_, c, i, p in g["top_pages"]], [5, 1.2, 1.5, 1.2])
        if g.get("quick_wins"):
            pdf.h2("Quick wins", "Searches where the site ranks on page 1-2 (positions 4-20) with real demand. Small "
                                 "improvements to these pages can move them into the top results.")
            pdf.table(["Query", "Impressions", "Position", "Page"],
                      [[q, fmt_int(i), f"{p:.1f}", pg] for q, i, p, pg in g["quick_wins"]], [3.4, 1.3, 1.1, 3.6],
                      ["L", "R", "R", "L"])

    # ---- rankings
    rk = d.get("rankings")
    if rk:
        pdf.h2("Keyword rankings", f"{rk['total']} tracked keywords, Google's average position from Search Console "
                                   f"(last 7 days compared with the 7 days before).")
        pdf.kpis([("Top 3", str(rk["top3"]), "keywords", GOOD), ("Top 10", str(rk["top10"]), "page one", MUTED),
                  ("Moved up", str(rk["up"]), "keywords", GOOD), ("Moved down", str(rk["down"]), "keywords",
                                                                  BAD if rk["down"] else MUTED)])
        pdf.table(["Keyword", "Position", "Change", "Clicks (28d)"],
                  [[k, "-" if p is None else f"{p:.1f}",
                    ("-" if c is None else f"{c:+.1f}", GOOD if (c or 0) > 0.5 else BAD if (c or 0) < -0.5 else MUTED),
                    fmt_int(cl)] for k, p, c, cl in rk["rows"]], [5, 1.2, 1.2, 1.3])

    # ---- action plan
    ap_ = d.get("plan")
    if ap_:
        pdf.h2("Action plan", f"Priorities from {ap_['date']}. {ap_.get('summary', '')}".strip())
        imp_col = {"High": BAD, "Medium": WARN, "Low": MUTED}
        pdf.table(["Task", "Impact", "Effort", "Status"],
                  [[f"{n}. {title}", (imp, imp_col.get(imp, INK)), eff, ("Done", GOOD) if done else ("To do", MUTED)]
                   for n, (title, imp, eff, done) in enumerate(ap_["tasks"], 1)], [5.6, 1.1, 1.1, 1])

    # ---- site audit
    if a:
        sub = f"Crawl of {a['urls']:,} URL{'s' if a['urls'] != 1 else ''} on {a['date']}."
        if a.get("prev_date"):
            sub += (f" Compared with the audit on {a['prev_date']}: {a.get('fixed_urls', 0):,} URLs fixed, "
                    f"{a.get('new_urls', 0):,} new problems.")
        pdf.h2("Technical SEO audit", sub)
        pdf.kpis([("Site health", f"{a['health']}/100", "", MUTED), ("Errors", str(a["errors"]), "issue types", BAD),
                  ("Warnings", str(a["warnings"]), "issue types", WARN), ("Notices", str(a["notices"]), "issue types",
                                                                          MUTED)])
        if a.get("top"):
            pri_col = {"High": BAD, "Medium": WARN, "Low": MUTED}
            pdf.table(["Issue", "Priority", "Pages", "Change"],
                      [[i["issue"], (i["priority"], pri_col.get(i["priority"], INK)), fmt_int(i["count"]),
                        (f"{i['change']:+d}" if i.get("change") is not None else "-",
                         GOOD if (i.get("change") or 0) < 0 else BAD if (i.get("change") or 0) > 0 else MUTED)]
                       for i in a["top"]], [5.5, 1.3, 1, 1])

    # ---- Core Web Vitals
    if d.get("cwv"):
        pdf.h2("Core Web Vitals", "Real Chrome users, 75th percentile (mobile unless noted). Good: LCP 2.5 s or less, "
                                  "INP 200 ms or less, CLS 0.1 or less.")
        pass_col = {"yes": GOOD, "no": BAD}
        pdf.table(["Page", "Passes", "LCP", "INP", "CLS", "Lab score"],
                  [[r["url"], (r["passes"], pass_col.get(r["passes"], MUTED)), r["lcp"], r["inp"], r["cls"],
                    fmt_int(r["score"])] for r in d["cwv"]], [4.6, 1, 1, 1, 0.9, 1])

    # ---- changes
    if d.get("changes"):
        pdf.h2("Changes and their results", "Pages we changed, with clicks over equal periods before and after.")
        v_col = {"Better": GOOD, "Worse": BAD}
        pdf.table(["Page", "Changed", "What", "Clicks before", "Clicks after", "Result"],
                  [[c["page"], c["date"], c["type"], fmt_int(c["before"]), fmt_int(c["after"]),
                    (c["verdict"], v_col.get(c["verdict"], MUTED))] for c in d["changes"]], [4, 1.2, 1.8, 1.3, 1.2, 1.2],
                  ["L", "L", "L", "R", "R", "R"])

    # ---- AI visibility
    ai = d.get("ai")
    if ai:
        pdf.h2("AI visibility", f"How often AI assistants mentioned {ai['brand']} for {ai['prompts']} customer questions "
                                f"(audit of {ai['date']}).")
        pdf.table(["Brand", "Mentioned in"], [[b, f"{r:.0%}"] for b, r in ai["brands"]], [5, 1.5])
        if ai.get("platforms"):
            pdf.table(["Platform", f"{ai['brand']} mentioned in"], [[p, f"{r:.0%}"] for p, r in ai["platforms"]],
                      [5, 1.5])

    out = pdf.output()
    return bytes(out)
