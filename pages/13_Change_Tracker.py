from datetime import date, datetime, timedelta, timezone

import altair as alt
import pandas as pd
import streamlit as st

import changes as changes_mod
import clients
import gsc
import ui
from seo_utils import append_history

ui.header("Change Tracker", "Log the date you changed a page's title, meta description or content, then see its "
          "clicks, CTR and position before and after, from your own Search Console data.",
          eyebrow="Search performance")

HISTORY = changes_mod.HISTORY
TYPES = ["Title", "Meta description", "Title and meta description", "Content", "Internal links", "Other"]

if not gsc.is_connected():
    gsc.not_connected_notice("the Change Tracker")
    st.stop()
try:
    props = gsc.sites()
except Exception as e:
    st.error(str(e))
    st.stop()
if not props:
    st.warning("This Google account has no Search Console properties.")
    st.stop()
default = gsc.default_site()
site = st.selectbox("Property", props, index=props.index(default) if default in props else 0)
_, data_end = gsc.last_days(1)  # the newest day Search Console has complete data for


def load_changes() -> pd.DataFrame:
    return changes_mod.load(site)


def measure(row) -> dict:
    return changes_mod.measure(site, row, data_end)


def pct(a, b):
    return (b - a) / a if a else None


# ---------------------------------------------------------------- log a change
ui.section("Log a change", "Do this the day you publish the change, or backdate it.")
with st.form("log_change", clear_on_submit=True):
    try:
        top_pages = gsc.query(site, data_end - timedelta(days=27), data_end, ["page"], limit=500)["key"].tolist()
    except Exception:
        top_pages = []
    c1, c2, c3 = st.columns([4, 1.4, 1.6])
    page_pick = c1.selectbox("Page", [""] + top_pages, format_func=lambda p: p or "Pick one of your pages...",
                             help="Your pages with impressions in the last 28 days.")
    page_other = c1.text_input("...or paste a page URL", placeholder="https://example.com/page")
    changed_on = c2.date_input("Changed on", value=date.today(), max_value=date.today())
    kind = c3.selectbox("What changed", TYPES)
    c1, c2 = st.columns(2)
    before_text = c1.text_input("Before (optional)", placeholder="Old title or description")
    after_text = c2.text_input("After (optional)", placeholder="New title or description")
    note = st.text_input("Note (optional)", placeholder="Why you made the change")
    if st.form_submit_button("Log change", type="primary", icon=":material/add:"):
        page = (page_other or page_pick).strip()
        if not page:
            st.warning("Pick or paste the page you changed.")
        else:
            append_history(HISTORY, [{
                "change_id": datetime.now().strftime("%Y%m%d-%H%M%S%f"), "site": site, "page": page,
                "changed_on": changed_on.isoformat(), "type": kind, "before": before_text, "after": after_text,
                "note": note, "client": clients.active_id() or "", "deleted": False,
                "logged_at": datetime.now(timezone.utc).isoformat()}])
            st.toast("Change logged.", icon=":material/check_circle:")
            st.rerun()

# ---------------------------------------------------------------- results
changes = load_changes()
if changes.empty:
    st.info("No changes logged for this property yet. Log a change above; results appear as Search Console data "
            "comes in (it runs about 3 days behind).")
    st.stop()

ui.section("Before and after", f"Equal periods either side of each change, up to 28 days. Data runs to "
           f"{data_end:%b %d}.")
rows = []
with st.spinner("Reading Search Console..."):
    for r in changes.sort_values("changed_on", ascending=False).to_dict("records"):
        try:
            m = measure(r)
        except Exception as e:
            m = {"days": 0, "error": str(e)}
        b, a = m.get("before"), m.get("after")
        verdict = changes_mod.verdict(m)
        rows.append({"change_id": r["change_id"], "page": r["page"], "changed_on": r["changed_on"], "type": r["type"],
                     "days": m["days"], "clicks_before": b["clicks"] if b else None,
                     "clicks_after": a["clicks"] if a else None,
                     "clicks_change": pct(b["clicks"], a["clicks"]) if b else None,
                     "ctr_before": b["ctr"] if b else None, "ctr_after": a["ctr"] if a else None,
                     "position_before": b["position"] if b else None, "position_after": a["position"] if a else None,
                     "verdict": verdict})
res = pd.DataFrame(rows)
PCT = st.column_config.NumberColumn(format="percent")
st.dataframe(res.drop(columns="change_id"), hide_index=True, width="stretch", column_config={
    "clicks_change": st.column_config.NumberColumn("clicks change", format="percent"),
    "ctr_before": PCT, "ctr_after": PCT,
    "position_before": st.column_config.NumberColumn(format="%.1f"),
    "position_after": st.column_config.NumberColumn(format="%.1f"),
    "days": st.column_config.NumberColumn("days each side")})
st.caption("Verdict: Better or Worse when clicks moved by more than 10% (and at least 5 clicks); "
           "Too early until 7 days of data. Seasonality and Google updates also move clicks, so compare with "
           "similar pages.")
st.download_button("Download (CSV)", res.drop(columns="change_id").to_csv(index=False), "page_changes.csv")

ui.section("Daily clicks around a change")
labels = {r["change_id"]: f"{r['changed_on']:%b %d} · {r['type']} · {r['page']}" for r in rows}
pick = st.selectbox("Change", list(labels), format_func=labels.get)
chg = changes[changes["change_id"] == pick].iloc[0]
start = max(chg["changed_on"] - timedelta(days=28), data_end - timedelta(days=480))
end = min(chg["changed_on"] + timedelta(days=28), data_end)
daily = gsc.query(site, start, end, ["date"], filters=[("page", "equals", chg["page"])]).rename(columns={"key": "date"})
if daily.empty:
    st.info("No Search Console data for this page in that period.")
else:
    daily["date"] = pd.to_datetime(daily["date"])
    base = alt.Chart(daily).encode(x=alt.X("date:T", title=None))
    line = base.mark_line(color=ui.ORANGE, point=True).encode(y=alt.Y("clicks:Q", title="clicks"),
                                                               tooltip=["date:T", "clicks", "impressions"])
    rule = alt.Chart(pd.DataFrame({"date": [pd.Timestamp(chg["changed_on"])]})).mark_rule(
        strokeDash=[4, 4], color="#1E2432").encode(x="date:T")
    st.altair_chart((line + rule).properties(height=260), width="stretch")
    st.caption("The dashed line is the change date.")
text = {k: (str(chg[k]) if k in chg and pd.notna(chg[k]) and str(chg[k]).strip() else "") for k in ("before", "after", "note")}
if text["before"] or text["after"]:
    st.markdown(f"**Before:** {text['before'] or '-'}  \n**After:** {text['after'] or '-'}")
if text["note"]:
    st.caption(f"Note: {text['note']}")
if st.button("Delete this change", icon=":material/delete:"):
    append_history(HISTORY, [{**{k: chg[k] for k in ("change_id", "site", "page", "type")},
                               "changed_on": str(chg["changed_on"]), "deleted": True,
                               "logged_at": datetime.now(timezone.utc).isoformat()}])
    st.rerun()
