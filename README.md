# SEO Toolkit

A Streamlit web app with seven SEO tools for day-to-day digital marketing work.

| Page | What it does |
|---|---|
| On-Page Checker | Scores one URL (0–100) on title, meta description, H1/H2s, word count, alt text, canonical, robots, viewport, Open Graph, schema and internal links. Optional target-keyword check and a Google preview. |
| Site Audit | Screaming Frog-style crawl of a whole site (multi-threaded, respects robots.txt). Gives a health score and a prioritised issue list (High / Medium / Low), each with affected URLs and how to fix it. See the checks below. Tabs for all pages, all links (with anchor text and status), charts, and a full **Excel report** with one sheet per issue. |
| PageSpeed Monitor | Runs Google PageSpeed Insights for mobile/desktop: category scores, lab metrics, real-user Core Web Vitals (LCP, INP, CLS) and top opportunities. Every run is saved (to Supabase, or `data/` locally) and charted. |
| Search Console | Upload a GSC export (ZIP/CSVs), or connect with a service account. Tabs: striking distance (positions 8–20), low CTR, **zero clicks** (queries and pages with impressions but no clicks, with a likely cause and a per-page view), **cannibalization** (queries where 2+ of your pages rank in the top 20 and split the clicks, with a suggested owner page), winners & losers, top performers. Includes sample data. |
| Keyword Clusterer | Paste or upload keywords (with volume) and get topic clusters, search intent, suggested page type, and optional mapping to your existing URLs. |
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

PageSpeed and AI Visibility history is stored in the Supabase project **seo-toolkit**, in table `history`. Each saved record is one row, with `dataset` naming the tool and `data` holding the fields. Row-level security is on with no public access rules, so only the app (using the **secret** key in its secrets) can read or write it. Without `SUPABASE_URL` and `SUPABASE_KEY`, the app falls back to CSV files in `data/`. That's fine locally, but Streamlit Cloud deletes those files whenever the app restarts.

## Keys and setup

- **PageSpeed Insights:** Google no longer serves keyless requests reliably, so create a free API key (Google Cloud Console → enable *PageSpeed Insights API* → Credentials → API key). Paste it on the page, export `PAGESPEED_API_KEY`, or add it to `.streamlit/secrets.toml`:
  ```toml
  PAGESPEED_API_KEY = "your-key"
  ```
- **Search Console API:** enable the *Google Search Console API*, create a service account, download its JSON key, and add the service account's email as a user on your GSC property. CSV upload needs no setup, but **cannibalization** and the **per-page zero-click view** need the API, because CSV exports don't link queries to pages.

## Files

```
Home.py                 entry point: page setup, theme and the grouped sidebar navigation
ui.py                   design system: CSS theme, page headers, cards, KPI cards, gauges, donuts, badges,
                        and the list of tools shown in the sidebar and on the dashboard
pages/0_Dashboard.py    home page: search bar that starts an audit, page check or speed test
pages/1–7_*.py          one file per tool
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
