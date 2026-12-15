# SEO Toolkit

A Streamlit web app with eight SEO tools for day-to-day digital marketing work.

| Page | What it does |
|---|---|
| On-Page Checker | Scores one URL (0–100) on title, meta description, H1/H2s, word count, alt text, canonical, robots, viewport, Open Graph, schema and internal links. Optional target-keyword check and a Google preview. |
| Site Audit | Screaming Frog-style crawl of a whole site (multi-threaded, respects robots.txt). Gives a health score and a prioritised issue list (High / Medium / Low), each with affected URLs and how to fix it. See the checks below. Tabs for all pages, all links (with anchor text and status), charts, and a full **Excel report** with one sheet per issue. |
| Search Console | Live data from your connected Search Console property, an uploaded GSC export (ZIP/CSVs), or sample data. Tabs: striking distance (positions 8–20), low CTR, **zero clicks** (queries and pages with impressions but no clicks, with a likely cause and a per-page view), **cannibalization** (queries where 2+ of your pages rank in the top 20 and split the clicks, with a suggested owner page), winners & losers, top performers. Includes sample data. |
| Keyword Ideas | Enter a keyword and get hundreds of related searches from Google's search suggestions (by country and language): questions, comparisons, prepositions and long-tail variations, tagged by search intent. With Search Console connected it shows your own impressions, clicks and position for each, plus the related queries you already rank for. Send the list to the clusterer or the AI writer. |
| Keyword Clusterer | Paste or upload keywords (with volume) and get topic clusters, search intent, suggested page type, and optional mapping to your existing URLs. |
| AI SEO Writer | Writes an SEO-optimized blog post, guide, listicle, comparison, landing page or service page with **Claude Haiku 5.5** (`claude-haiku-5-5`): SEO title, meta description, URL slug and the article, streamed as it's written. Can pull related queries from Search Console and rewrite an existing page. Scores the result on 12 on-page checks, shows a Google preview, lets you ask for changes or fix failing checks, and downloads Markdown or HTML. |
| Schema & Meta | Form-based JSON-LD generator (Article, LocalBusiness, Product, Organization, FAQ, Breadcrumb, Event) plus meta, Open Graph and Twitter tags, with a SERP and social preview. |
| AI Visibility | Enter your brand, up to 4 competitors and a list of prompts. For each prompt and platform (ChatGPT, Claude, Gemini, Perplexity) tick which brands the answer cited. Shows citation rate per platform, share of voice, lost prompts (a competitor was cited, you weren't) and a trend chart. Audits are saved (to Supabase, or `data/` locally). |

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
3. Open **Advanced settings → Secrets** and paste the contents of `.streamlit/secrets.toml.example`, with your real keys filled in.
4. Click **Deploy**. Every `git push` to `main` updates the app automatically.

## Saved history (Supabase)

AI Visibility history is stored in the Supabase project **seo-toolkit**, in table `history`. Each saved record is one row, with `dataset` naming the tool and `data` holding the fields. Row-level security is on with no public access rules, so only the app (using the **secret** key in its secrets) can read or write it. Without `SUPABASE_URL` and `SUPABASE_KEY`, the app falls back to CSV files in `data/`. That's fine locally, but Streamlit Cloud deletes those files whenever the app restarts.

## Settings (API keys and connections)

Open **Settings** in the sidebar to connect everything in one place. Each tab lets you enter a key, test it, and use it straight away:

- **Google Search Console:** upload or paste a service account JSON key, then pick the default property. Used by the dashboard, Search Console, Keyword Ideas and the AI SEO Writer. The page includes step-by-step instructions for creating the key.
- **Claude (AI writer):** your Anthropic API key from platform.claude.com. Testing it costs nothing.
- **Supabase (history):** project URL and secret key, for saving AI Visibility history permanently.
- **Save & deploy:** keys entered on the page last only for that browser session. Locally, **Save to secrets.toml** writes them to `.streamlit/secrets.toml` (git ignores it). On Streamlit Cloud, apps can't change their own secrets, so the tab shows the exact lines to paste into your app's **Settings → Secrets**.

Settings are read in this order: entered on the Settings page, then app secrets, then environment variables. Keys stored in secrets are never shown on the page.

Keyword Ideas uses Google's public search-suggestion endpoint, which needs no key but gives no search volumes. Connect Search Console to see your own impressions instead.

## Files

```
Home.py                 entry point: page setup, theme and the grouped sidebar navigation
ui.py                   design system: CSS theme, page headers, cards, KPI cards, gauges, donuts, badges,
                        and the list of tools shown in the sidebar and on the dashboard
pages/0_Dashboard.py    home page: search bar (site audit, page check, keyword ideas) and a Search Console snapshot
pages/1–8_*.py          one file per tool
pages/9_Settings.py     API keys and connections
gsc.py                  shared Google Search Console connection and queries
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
