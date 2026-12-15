"""Download the dashboard: a PDF snapshot (same design as the Client Report) and an Excel workbook with the data
behind it, one sheet per section, ready for Google Sheets or Looker Studio."""
import io
from datetime import date, timedelta

import pandas as pd

import action_plan
import audits
import gsc
import rank_tracker as rt


def search(prop: str, days: int = 28) -> dict:
    start, end = gsc.last_days(days)
    p_start, p_end = start - timedelta(days=days), start - timedelta(days=1)

    def totals(s, e):
        df = gsc.query(prop, s, e, ["date"])
        clicks, imp = float(df["clicks"].sum()), float(df["impressions"].sum())
        return {"clicks": clicks, "impressions": imp, "ctr": clicks / imp if imp else 0.0,
                "position": float((df["position"] * df["impressions"]).sum() / imp) if imp else 0.0}, df

    cur, _ = totals(start, end)
    prev, _ = totals(p_start, p_end)
    q = gsc.query(prop, start, end, ["query"], limit=1000).sort_values("clicks", ascending=False)
    pg = gsc.query(prop, start, end, ["page"], limit=1000).sort_values("clicks", ascending=False)
    qp = gsc.query(prop, start, end, ["query", "page"], limit=5000)
    wins = qp[(qp["position"].between(4, 20)) & (qp["impressions"] >= 50)].sort_values(
        "impressions", ascending=False).drop_duplicates("query")
    weeks = gsc.weekly(prop, 16)
    return {"property": prop, "cur": cur, "prev": prev, "range": (start, end),
            "weekly_df": weeks, "queries_df": q, "pages_df": pg, "wins_df": wins,
            "daily": [(pd.Timestamp(w).strftime("%b %d"), float(c)) for w, c in zip(weeks["week"], weeks["clicks"])],
            "chart_label": "Weekly clicks (last 16 full weeks):",
            "top_queries": [(r.key, r.clicks, r.impressions, r.position) for r in q.head(10).itertuples()],
            "top_pages": [(r.key, r.clicks, r.impressions, r.position) for r in pg.head(10).itertuples()],
            "quick_wins": [(r.query, r.impressions, r.position, r.page) for r in wins.head(10).itertuples()]}


def rankings(prop: str) -> tuple[dict | None, pd.DataFrame]:
    kws = [t["keyword"] for t in rt.load_tracked(prop)]
    if not kws:
        return None, pd.DataFrame()
    table = rt.summary(rt.daily(prop, kws, 90), kws, 7)
    groups = table["position"].map(rt.bucket)
    top = table.sort_values("impressions_28d", ascending=False).head(15)
    pdf = {"total": len(table), "top3": int((groups == "Top 3").sum()),
           "top10": int(groups.isin(["Top 3", "4-10"]).sum()), "up": int((table["change"] > 0.5).sum()),
           "down": int((table["change"] < -0.5).sum()),
           "rows": [(r.keyword, None if pd.isna(r.position) else r.position,
                     None if pd.isna(r.change) else r.change, r.clicks_28d) for r in top.itertuples()]}
    return pdf, table.drop(columns=["trend"])


def site_audit(site: str) -> tuple[dict | None, pd.DataFrame]:
    saved = audits.load_audits(site)
    if saved.empty:
        return None, pd.DataFrame()
    new = saved.iloc[-1]
    old = saved.iloc[-2] if len(saved) > 1 else None
    out = {"health": int(new.health), "date": f"{new.audit_date:%b %d, %Y}", "urls": int(new.urls_crawled),
           "errors": int(new.errors), "warnings": int(new.warnings), "notices": int(new.notices)}
    order = {"High": 0, "Medium": 1, "Low": 2}
    if old is not None:
        diff = audits.compare(old, new)
        out.update(prev_health=int(old.health), prev_date=f"{old.audit_date:%b %d, %Y}",
                   fixed_urls=int(diff["fixed_urls"].map(len).sum()), new_urls=int(diff["new_urls"].map(len).sum()))
        out["top"] = [{"issue": r.issue, "priority": r.priority, "count": r.after, "change": r.change}
                      for r in diff[diff["after"] > 0].head(10).itertuples()]
    else:
        top = sorted(audits.issues_of(new), key=lambda i: (order.get(i["priority"], 3), -i["count"]))[:10]
        out["top"] = [{"issue": i["issue"], "priority": i["priority"], "count": i["count"], "change": None}
                      for i in top]
    issues = pd.DataFrame([{"issue": i["issue"], "priority": i["priority"], "category": i.get("category", ""),
                            "pages": i["count"], "example urls": " ".join(i["urls"][:5])}
                           for i in sorted(audits.issues_of(new), key=lambda i: (order.get(i["priority"], 3),
                                                                                  -i["count"]))])
    return out, issues


def plan(site: str) -> tuple[dict | None, pd.DataFrame]:
    p = action_plan.latest(site)
    if not p:
        return None, pd.DataFrame()
    done = set(p.get("done", []))
    tasks = p.get("tasks", [])
    pdf = {"date": f"{p['created']:%b %d, %Y}", "summary": p.get("summary", ""),
           "tasks": [(t["title"], t["impact"], t["effort"], n in done) for n, t in enumerate(tasks)]}
    df = pd.DataFrame([{"#": n + 1, "task": t["title"], "impact": t["impact"], "effort": t["effort"],
                        "category": t["category"], "status": "Done" if n in done else "To do", "why": t["why"],
                        "steps": "\n".join(t["steps"]), "pages": " ".join(t.get("pages", []))}
                       for n, t in enumerate(tasks)])
    return pdf, df


def collect(prop: str | None, site: str | None) -> tuple[dict, dict, list[str]]:
    """PDF data, Excel sheets, and notes about anything that couldn't be loaded."""
    data, sheets, notes = {}, {}, []
    if prop:
        try:
            g = search(prop)
            data["gsc"] = g
            s, e = g["range"]
            sheets["Summary"] = pd.DataFrame([
                {"metric": m, "this period": g["cur"][k], "previous period": g["prev"][k]}
                for m, k in (("Clicks", "clicks"), ("Impressions", "impressions"), ("CTR", "ctr"),
                             ("Average position", "position"))]).assign(period=f"{s} to {e}", property=prop)
            sheets["Weekly"] = g["weekly_df"].assign(week=lambda w: pd.to_datetime(w["week"]).dt.date).rename(
                columns={"week": "week starting"})
            sheets["Queries"] = g["queries_df"].rename(columns={"key": "query"})
            sheets["Pages"] = g["pages_df"].rename(columns={"key": "page"})
            sheets["Quick wins"] = g["wins_df"][["query", "page", "clicks", "impressions", "ctr", "position"]]
        except Exception as e:
            notes.append(f"Search Console: {e}")
        try:
            data["rankings"], sheets["Rankings"] = rankings(prop)
        except Exception as e:
            notes.append(f"Rankings: {e}")
    if site:
        data["audit"], sheets["Site audit"] = site_audit(site)
        data["plan"], sheets["Action plan"] = plan(site)
    return data, {k: v for k, v in sheets.items() if v is not None and not v.empty}, notes


def excel(sheets: dict) -> bytes:
    from openpyxl.styles import Font, PatternFill
    from openpyxl.utils import get_column_letter

    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as xw:
        for name, df in sheets.items():
            df.to_excel(xw, sheet_name=name[:31], index=False)
            ws = xw.sheets[name[:31]]
            ws.freeze_panes = "A2"
            for cell in ws[1]:
                cell.font = Font(bold=True, color="FFFFFF")
                cell.fill = PatternFill("solid", fgColor="F26B1D")
            for i, col in enumerate(df.columns, 1):
                width = max([len(str(col))] + [len(str(v)) for v in df[col].head(200)])
                ws.column_dimensions[get_column_letter(i)].width = min(max(width + 2, 10), 60)
            for i, col in enumerate(df.columns, 1):
                fmt = "0.00%" if col == "ctr" else "0.0" if col in ("position", "best", "change", "change_28d") else None
                if fmt:
                    for row in ws.iter_rows(min_row=2, min_col=i, max_col=i):
                        row[0].number_format = fmt
    return buf.getvalue()


def filename(site: str | None, ext: str) -> str:
    from clients import domain
    return f"seo-dashboard-{domain(site) if site else 'all'}-{date.today():%Y-%m-%d}.{ext}"
