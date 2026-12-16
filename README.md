# SEO Toolkit

A Streamlit web app with SEO tools, client workspaces and branded PDF reports for day-to-day digital marketing work.

| Page | What it does |
|---|---|
| What to Fix First | **Claude** reads the latest saved site audit, Search Console (last 28 days: striking-distance and low-CTR queries, top pages) and Core Web Vitals, and writes 5-10 prioritised tasks in plain language: why each matters, concrete steps, impact, effort and example pages. Tick tasks off as you finish them; download the plan as a Markdown checklist. Opus 5.5, Sonnet 5.5 or Haiku 5.5 on your own Anthropic key (about 2-6 US cents per plan on Opus). Never invents data: it only uses what the app gives it. |
| On-Page Checker | Scores one URL (0–100) on title, meta description, H1/H2s, word count, alt text, canonical, robots, viewport, Open Graph, schema and internal links. Optional target-keyword check and a Google preview. Every check is saved, and checking the same page again shows the score change and which checks now pass or newly fail. |
| Site Audit | Screaming Frog-style crawl of a whole site (multi-threaded, respects robots.txt). Opens with an overview: **health score** (with a bar chart of past audits), an **AI Discoverability score** (can ChatGPT, Claude, Perplexity, Gemini and Copilot reach, read and trust your pages: which AI crawlers robots.txt blocks, server speed, structured data and readable text, Article schema, last-updated dates, llms.txt), the spread of errors, warnings and notices, and pages with and without errors. **What's new** lists each issue's change since the last audit (new and fixed URLs) with a trend across recent audits. Then a prioritised issue list (errors / warnings / notices), grouped by section or by priority, each with affected URLs and how to fix it. See the checks below. Tabs for all pages, all links (with anchor text and status), charts, and a full **Excel report** with one sheet per issue. Every audit is saved; **History & compare** shows site health over time and, between any two audits, which URLs were fixed and which problems are new. Turn on a **weekly audit** for the site there (see Weekly audits below). Warns when a site builds its content with JavaScript, which the crawler doesn't run. |
| Core Web Vitals | Tests up to 10 pages with Google PageSpeed Insights (mobile or desktop): real Chrome-user LCP, INP and CLS with a pass/fail assessment (falling back to whole-site data for pages with few visits), FCP and TTFB, a lab performance score, and the fixes that save the most time. Results are saved with a trend per page. Needs `PAGESPEED_API_KEY` in the app secrets. |
| Search Console | Live data from your connected Search Console property, an uploaded GSC export (ZIP/CSVs), or sample data. Tabs: striking distance (positions 8–20), low CTR, **zero clicks** (queries and pages with impressions but no clicks, with a likely cause and a per-page view), **cannibalization** (queries where 2+ of your pages rank in the top 20 and split the clicks, with a suggested owner page), winners & losers, top performers. Includes sample data. |
| Rank Tracker | Track keywords' daily Google positions from your own Search Console data: free and unlimited, with 90 days of history straight away. Position, change over 7/14/28 days, best position, clicks and impressions, the page Google ranks, and a 90-day trend per keyword. Filter by device, country and tag; groups (Top 3, Top 10, moved up/down, not seen); suggestions from your queries with the most impressions; CSV download. **By page** lists every page that shows in Google with how many keywords it ranks for, how many are in the top 3 and top 10, its average position and change; pick a page to see every keyword it ranks for, and track any of them in one click. Positions are Google's average on days your site appeared, so they're blank for searches you don't show up for yet. |
| Change Tracker | Log the date you changed a page's title, meta description, content or links. For each change it compares equal periods before and after (up to 28 days) from Search Console: clicks, CTR and position, with a verdict (Better, Worse, No clear change, Too early) and a daily clicks chart with the change date marked. |
| Keyword Ideas | Enter a keyword and get hundreds of related searches from Google's search suggestions (by country and language): questions, comparisons, prepositions and long-tail variations, tagged by search intent. With Search Console connected it shows your own impressions, clicks and position for each, plus the related queries you already rank for. Send the list to the clusterer or the AI writer. |
| Keyword Clusterer | Paste or upload keywords (with volume) and get topic clusters, search intent, suggested page type, and optional mapping to your existing URLs. |
| AI SEO Writer | Writes an SEO-optimized blog post, guide, listicle, comparison, landing page or service page with **Claude Haiku 5.5** (`claude-haiku-5-5`): SEO title, meta description, URL slug and the article, streamed as it's written. Can pull related queries from Search Console and rewrite an existing page. Scores the result on 12 on-page checks, shows a Google preview, lets you ask for changes or fix failing checks, and downloads Markdown or HTML. |
| Page Copywriter | Writes a complete web page in your brand's voice with **Claude Haiku 5.5**: hero H1, H2 sections, H3 items, paragraphs, buttons, FAQ and calls to action, plus SEO title, meta description and slug. Reads your brand from your website (name, description, colours, logo, contact details, writing sample) and saves it to your account. Pick a page type (home, service, landing, about, location, product, contact) and the sections you want. Shows the page as a **designed preview** in your colours and font (Modern, Bold or Minimal style, desktop or mobile), a labelled copy document (H1/H2/H3), the HTML, and SEO checks. Downloads: a standalone HTML page, the copy as Markdown, or JSON. Ask for changes and it rewrites the page. It never invents testimonials or numbers: those come out as [placeholders] to fill in. |
| Schema Generator | Form-based JSON-LD generator (Article, LocalBusiness, Product, Organization, FAQ, Breadcrumb, Event) with ready-to-paste code and where to paste it on WordPress, Shopify, Wix, Squarespace and Webflow. |
| AI Visibility | Enter your brand, up to 4 competitors and a list of prompts. **Run automatically** on Claude (with web search), ChatGPT (OpenAI web search), Perplexity (Sonar), Gemini (Google Search grounding), each on its cheapest web-search model (Claude Haiku 5.5, gpt-6-luna, sonar, gemini-3.1-flash-lite) and **Google AI Overviews** (through SerpApi: shows whether Google showed an AI Overview and which brands and sites it cited). Each platform uses your own key from Settings. The app ticks the brands each answer mentions; read the answers and their sources and correct the ticks. Platforms without a key can still be ticked by hand. Shows citation rate per platform, share of voice, lost prompts (a competitor was cited, you weren't) and a trend chart. Audits are saved (to Supabase, or `data/` locally), noting which rows were automatic. |
| Clients | Keep each client's website, Search Console property, contact and brand profile together. Pick a client in the sidebar and the audit tools, Search Console, Page Copywriter brand and reports use their details, and saved audits are filed under them. The dashboard's **Your sites** cards show each site's latest health and flag new problems found by weekly audits. |
| Client Report | A branded PDF (your agency name, colour and logo): headline numbers, your summary and next steps, search performance with a daily clicks chart, top queries and pages, quick wins (positions 4-20 with real demand), keyword rankings, the action plan, the latest site audit and what changed since the one before, Core Web Vitals, page changes and their results, and AI visibility. Sections without data are left out. |

### Site Audit checks

- **Response codes:** internal 4xx (with the pages linking to them), 5xx, timeouts and redirect loops, internal redirects, redirect chains, broken external links and images (optional), URLs blocked by robots.txt
- **Page titles:** missing, duplicate, over 60 or under 30 characters, same as H1, multiple title tags
- **Meta descriptions:** missing, duplicate, over 160 or under 70 characters, multiple tags
- **Headings:** missing, duplicate, multiple or long H1s; missing H2s
- **Content:** thin pages (under 300 words), exact duplicate content
- **Images:** missing alt text, alt text over 100 characters
- **Canonicals:** missing, pointing to another URL, pointing to a non-200 URL
- **Directives:** noindex, nofollow, meta refresh
- **Links:** pages with only 1 inlink, dead-end pages, deep pages (4+ clicks), non-descriptive anchor text, internal nofollow links
- **Sitemaps:** missing sitemap or robots.txt, orphan pages, non-200 and noindex URLs in the sitemap
- **URLs:** uppercase letters, underscores, parameters, over 115 characters
- **Security, mobile and performance:** HTTP pages, mixed content, missing viewport or lang attribute, slow responses (over 1 s), large HTML (over 1 MB)
- **Structured data and social:** no schema, invalid JSON-LD, missing Open Graph tags

Limits compared with Screaming Frog: the crawler doesn't render JavaScript, so content added by JavaScript after the page loads isn't seen.

## Run it

```bash
cd "Marketing App/SEO Toolkit"
source .venv/bin/activate          # first time: python3 -m venv .venv && pip install -r requirements.txt
streamlit run Home.py
```

## Deploy on Streamlit Community Cloud

The code lives in a private GitHub repo. To deploy:

1. Go to [share.streamlit.io](https://share.streamlit.io), sign in with GitHub and allow access to private repos.
2. Click **Create app**, choose to deploy from GitHub, and enter: repository `arv009/seo-toolkit`, branch `main`, main file `Home.py`.
3. Open **Advanced settings → Secrets** and paste the contents of `.streamlit/secrets.toml.example`, filled in as described in **Accounts and sign-in** below.
4. Click **Deploy**. Every `git push` to `main` updates the app automatically.

## Accounts and sign-in

People sign in with Google, and only emails you approve get in. Each person adds their **own** Anthropic API key and connects their **own** Search Console in **Settings**. Their keys are encrypted before they're stored, and their AI Visibility history is visible only to them. You don't put any user API keys in the Streamlit secrets.

### What goes in the Streamlit secrets (app settings only)

| Secret | What it is |
|---|---|
| `ADMIN_EMAILS` | Your Google email (comma-separate several). Admins are always let in and see a **Users** tab in Settings to approve requests, add, block or remove people. |
| `ENCRYPTION_KEY` | A long random string that encrypts everyone's saved keys. Make one with `python3 -c "import secrets; print(secrets.token_urlsafe(32))"`. If you change it, everyone has to enter their keys again. |
| `SUPABASE_URL`, `SUPABASE_KEY` | The app's database (accounts, encrypted keys, history). Use the **secret** key. |
| `PAGESPEED_API_KEY` | Free Google key for the Core Web Vitals page (see below). Shared by everyone. |
| `[auth]` section | Google sign-in: `redirect_uri`, `cookie_secret` (another random string), `client_id`, `client_secret`, `server_metadata_url`. |

### Set up Google sign-in and "Connect Search Console" (one time)

One Google OAuth client does both.

1. Go to **console.cloud.google.com** and create a project (or pick one). Open **APIs & Services → Library** and enable the **Google Search Console API**.
2. Open **Google Auth Platform** (OAuth consent screen). Choose **External**, enter an app name ("SEO Toolkit") and your email.
3. Under **Data access**, add the scope `.../auth/webmasters.readonly` (Search Console, read only).
4. Under **Audience**, click **Publish app** so it's *In production*. Otherwise Google signs people out of Search Console after 7 days and only allows listed test users. Until Google verifies the app, users see an "unverified app" warning (they click **Advanced → Go to SEO Toolkit**) and the limit is 100 users. To remove the warning, submit the app for verification there (needs a privacy policy page).
5. Under **Clients**, click **Create client**, choose **Web application**, and add these **Authorized redirect URIs** (use your real app address):
   - `https://YOUR-APP.streamlit.app/oauth2callback` (sign-in)
   - `https://YOUR-APP.streamlit.app/settings` (Connect Search Console)
   - for testing on your computer, also `http://localhost:8501/oauth2callback` and `http://localhost:8501/settings`
6. Copy the **Client ID** and **Client secret** into the `[auth]` section of the secrets, set `redirect_uri` to the `/oauth2callback` address, and save.
7. Open the app, sign in with the email in `ADMIN_EMAILS`, and approve people in **Settings → Users**. Others click **Request access** after signing in.

**Running on your own computer without sign-in:** leave the `[auth]` section out of `.streamlit/secrets.toml`. The app then runs as a single local user, and you can put `ANTHROPIC_API_KEY` and `GSC_SERVICE_ACCOUNT` in that file. On Streamlit Cloud the app refuses to run without sign-in, so it's never open to everyone by accident.

### Weekly audits (one time)

Weekly audits run on GitHub Actions, not on Streamlit (Streamlit apps sleep when nobody uses them). The workflow is in `.github/workflows/scheduled-audits.yml` and runs every Monday at 06:00 UTC.

1. In GitHub, open the repository's **Settings → Secrets and variables → Actions** and add two repository secrets: `SUPABASE_URL` and `SUPABASE_KEY` (the same values as in the Streamlit secrets).
2. In the app, open a site's **Site Audit → History & compare** (or audit it once) and switch on **Every week**.
3. To test it straight away, open the repository's **Actions** tab, pick **Weekly site audits** and click **Run workflow**.

Weekly audits crawl gently (3 parallel requests, 0.3 s apart, 500 URLs at most) and skip anyone who no longer has access. Private repositories get 2,000 free Actions minutes a month; a 200-URL audit takes a few minutes.

### Core Web Vitals key (one time)

Google's shared free PageSpeed Insights quota is often used up, so add your own free key: in **console.cloud.google.com**, enable the **PageSpeed Insights API**, create an **API key** under **APIs & Services → Credentials** (restrict it to that API), and add it to the app secrets as `PAGESPEED_API_KEY`.

### Where data is stored

The Supabase project **seo-toolkit** has three tables. Row-level security is on with no public access rules, so only the app (with the secret key) can read or write them.
- `app_users`: the approved list and access requests.
- `user_settings`: each user's keys, encrypted with `ENCRYPTION_KEY`.
- `history`: saved site audits, on-page checks, Core Web Vitals tests, page changes, tracked keywords, action plans, weekly audit schedules and AI Visibility audits, with an `owner` column so each person sees only their own.

Clients and report branding are stored with each user's encrypted settings. Locally without sign-in they're kept in `data/local_settings.json` (API keys never are).


## Settings

- **Google Search Console:** **Connect Search Console** takes you to Google; pick your account and click Allow. Then choose your default property. An advanced option accepts a service account key instead.
- **Google Analytics:** **Connect Google Analytics** (separate from Search Console, read-only) then choose your default GA4 property; each client can have its own on the Clients page. First time only, the app owner turns on the **Google Analytics Data API** and **Google Analytics Admin API** in the Google Cloud project of the OAuth client and adds the `analytics.readonly` scope to its OAuth consent screen.
- **Claude (AI writer):** paste your Anthropic API key (from platform.claude.com) and click **Test and save**. Testing is free; writing is billed to your own Anthropic account.
- **AI platforms & data** (all optional, each billed to your own account): OpenAI (ChatGPT), Perplexity, Gemini (Google AI Studio) and SerpApi (Google AI Overviews; free plan 250 searches a month) keys for AI Visibility, with an editable model name for each AI. Keys are tested when you save them where the service allows, and stored encrypted.
- **Account:** who you're signed in as, and Sign out.
- **Users** (admins only): approve or decline requests, add people by email, block or remove accounts.

Keyword Ideas uses Google's public search-suggestion endpoint, which needs no key but gives no search volumes. Connect Search Console to see your own impressions instead.

## Files

```
Home.py                 entry point: page setup, theme and the grouped sidebar navigation
ui.py                   design system: CSS theme, page headers, cards, KPI cards, gauges, donuts, badges,
                        and the list of tools shown in the sidebar and on the dashboard
pages/0_Dashboard.py    home page: search bar, website traffic from Google Analytics (visitors, sources incl. AI search,
                        pages, countries, devices; weekly or daily), Search Console snapshot with a weekly chart, your
                        sites' latest audits, and
                        Download this dashboard (PDF snapshot or Excel workbook)
pages/1–8_*.py          one file per tool
pages/9_Settings.py     your connections and keys; Users tab for admins
pages/10–16_*.py        Page Copywriter, Clients, Core Web Vitals, Change Tracker, Client Report, Rank Tracker,
                        What to Fix First
accounts.py             Google sign-in, approved users, encrypted per-user keys
page_builder.py         Page Copywriter: reads a brand from its website and renders the designed page
clients.py              client workspaces and the sidebar client picker
audits.py               saved site audits and on-page checks, comparisons, weekly audit schedules
cwv.py                  PageSpeed Insights / Core Web Vitals
changes.py              logged page changes and their before/after Search Console results
report_pdf.py           the branded PDF report (fpdf2)
ai_check.py             runs AI Visibility prompts on Claude with web search
ai_platforms.py         runs them on ChatGPT, Perplexity, Gemini and Google AI Overviews (SerpApi)
rank_tracker.py         tracked keywords and their daily positions from Search Console
action_plan.py          What to Fix First: gathers the data and asks Claude for a structured plan
dashboard_export.py     the dashboard's PDF and Excel downloads
scheduled_audits.py     the weekly audit job (run by .github/workflows/scheduled-audits.yml)
gsc.py                  shared Google Search Console connection and queries
analytics.py            Google Analytics 4 connection and the dashboard's traffic reports
audit_overview.py       Site Audit overview: AI Discoverability score, what's new between audits, health history
seo_utils.py            shared fetching, HTML analysis, scoring and history storage (Supabase or CSV)
site_audit.py           site audit crawler and issue rules
assets/                 logo and icon (SVG)
.streamlit/             theme config, and secrets.toml.example (copy to secrets.toml; never committed)
data/                   local history when Supabase isn't configured (not committed)
```

## Design

Clean SaaS dashboard look: white cards on a light grey canvas, one orange accent (`#F26B1D`), Inter font,
line icons in the sidebar, and no emojis. To change the brand color or fonts, edit the constants at the top
of `ui.py` and `primaryColor` in `.streamlit/config.toml`. To add a tool, add a page file and one line to
`ui.TOOLS`; it then appears in the sidebar and on the dashboard.
