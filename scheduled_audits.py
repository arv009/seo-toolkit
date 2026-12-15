"""Weekly site audits for every schedule turned on in the app (Site Audit > History & compare, or Clients).

Run by GitHub Actions every Monday (.github/workflows/scheduled-audits.yml). Needs SUPABASE_URL and SUPABASE_KEY
as environment variables (GitHub repository secrets). Each audit is saved to the schedule owner's history with
source="scheduled", plus how many new problems appeared since their previous audit; the dashboard flags those.
Run it by hand with:  SUPABASE_URL=... SUPABASE_KEY=... python scheduled_audits.py
"""
import sys
import time

import requests

from audit_overview import ai_discoverability
from audits import SCHEDULES, audit_record, latest_schedules, load_audits, new_issue_summary, save_audit
from seo_utils import _secret, _supabase, load_history_all_owners
from site_audit import crawl_site, find_issues, health_score

WORKERS, DELAY, MAX_PAGES = 3, 0.3, 500  # gentle on client sites


def approved_owners() -> set[str]:
    """Emails still allowed to use the app (so removed or blocked users' schedules don't run)."""
    url, key = _secret("SUPABASE_URL").rstrip("/"), _secret("SUPABASE_KEY")
    headers = {"apikey": key}
    if key.startswith("eyJ"):
        headers["Authorization"] = f"Bearer {key}"
    r = requests.get(f"{url}/rest/v1/app_users", headers=headers, timeout=30,
                     params={"select": "email", "status": "eq.approved"})
    if r.status_code == 404:  # sign-in not set up: a single-user install
        return {"local"}
    r.raise_for_status()
    return {u["email"] for u in r.json()} | {"local"}


def main() -> int:
    if not _supabase():
        print("SUPABASE_URL and SUPABASE_KEY must be set.")
        return 1
    schedules = latest_schedules(load_history_all_owners(SCHEDULES))
    allowed = approved_owners()
    print(f"{len(schedules)} weekly audit(s) to run.")
    failures = 0
    for s in schedules:
        owner, site = s["owner"], s["site"]
        if owner not in allowed:
            print(f"Skipping {site}: {owner} no longer has access.")
            continue
        t0 = time.time()
        try:
            res = crawl_site(site, max_pages=min(int(s.get("max_pages") or 200), MAX_PAGES), workers=WORKERS,
                             delay=DELAY)
            issues = find_issues(res)
            try:
                ai = ai_discoverability(res, site)["score"]
            except Exception:
                ai = None
            rec = audit_record(res, issues, site, health_score(res, issues), s.get("client") or None, "scheduled",
                               ai_score=ai)
            before = load_audits(site, owner=owner)
            if not before.empty:
                diff = new_issue_summary(before.iloc[-1], rec)
                rec.update(new_issue_types=diff["new_types"], new_urls=diff["new_urls"], fixed_urls=diff["fixed_urls"])
            save_audit(rec, owner=owner)
            print(f"{site}: health {rec['health']}, {rec['urls_crawled']} URLs, "
                  f"{rec.get('new_urls', 0)} new problem URLs ({time.time() - t0:.0f}s)")
        except Exception as e:  # one broken site shouldn't stop the others
            failures += 1
            print(f"{site}: failed ({type(e).__name__}: {e})")
    return 1 if failures and failures == len(schedules) else 0


if __name__ == "__main__":
    sys.exit(main())
