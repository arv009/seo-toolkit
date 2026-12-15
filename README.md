# SEO Toolkit

A Streamlit web app with nine SEO tools for day-to-day digital marketing work.

| Page | What it does |
|---|---|
| On-Page Checker | Scores one URL (0–100) on title, meta description, H1/H2s, word count, alt text, canonical, robots, viewport, Open Graph, schema and internal links. Optional target-keyword check and a Google preview. |
| Site Audit | Screaming Frog-style crawl of a whole site (multi-threaded, respects robots.txt). Gives a health score and a prioritised issue list (High / Medium / Low), each with affected URLs and how to fix it. See the checks below. Tabs for all pages, all links (with anchor text and status), charts, and a full **Excel report** with one sheet per issue. |
| Search Console | Live data from your connected Search Console property, an uploaded GSC export (ZIP/CSVs), or sample data. Tabs: striking distance (positions 8–20), low CTR, **zero clicks** (queries and pages with impressions but no clicks, with a likely cause and a per-page view), **cannibalization** (queries where 2+ of your pages rank in the top 20 and split the clicks, with a suggested owner page), winners & losers, top performers. Includes sample data. |
| Keyword Ideas | Enter a keyword and get hundreds of related searches from Google's search suggestions (by country and language): questions, comparisons, prepositions and long-tail variations, tagged by search intent. With Search Console connected it shows your own impressions, clicks and position for each, plus the related queries you already rank for. Send the list to the clusterer or the AI writer. |
| Keyword Clusterer | Paste or upload keywords (with volume) and get topic clusters, search intent, suggested page type, and optional mapping to your existing URLs. |
| AI SEO Writer | Writes an SEO-optimized blog post, guide, listicle, comparison, landing page or service page with **Claude Haiku 5.5** (`claude-haiku-5-5`): SEO title, meta description, URL slug and the article, streamed as it's written. Can pull related queries from Search Console and rewrite an existing page. Scores the result on 12 on-page checks, shows a Google preview, lets you ask for changes or fix failing checks, and downloads Markdown or HTML. |
| Page Copywriter | Writes a complete web page in your brand's voice with **Claude Haiku 5.5**: hero H1, H2 sections, H3 items, paragraphs, buttons, FAQ and calls to action, plus SEO title, meta description and slug. Reads your brand from your website (name, description, colours, logo, contact details, writing sample) and saves it to your account. Pick a page type (home, service, landing, about, location, product, contact) and the sections you want. Shows the page as a **designed preview** in your colours and font (Modern, Bold or Minimal style, desktop or mobile), a labelled copy document (H1/H2/H3), the HTML, and SEO checks. Downloads: a standalone HTML page, the copy as Markdown, or JSON. Ask for changes and it rewrites the page. It never invents testimonials or numbers: those come out as [placeholders] to fill in. |
| Schema Generator | Form-based JSON-LD generator (Article, LocalBusiness, Product, Organization, FAQ, Breadcrumb, Event) with ready-to-paste code and where to paste it on WordPress, Shopify, Wix, Squarespace and Webflow. |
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

### Where data is stored

The Supabase project **seo-toolkit** has three tables. Row-level security is on with no public access rules, so only the app (with the secret key) can read or write them.
- `app_users`: the approved list and access requests.
- `user_settings`: each user's keys, encrypted with `ENCRYPTION_KEY`.
- `history`: AI Visibility audits, with an `owner` column so each person sees only their own.

## Settings

- **Google Search Console:** **Connect Search Console** takes you to Google; pick your account and click Allow. Then choose your default property. An advanced option accepts a service account key instead.
- **Claude (AI writer):** paste your Anthropic API key (from platform.claude.com) and click **Test and save**. Testing is free; writing is billed to your own Anthropic account.
- **Account:** who you're signed in as, and Sign out.
- **Users** (admins only): approve or decline requests, add people by email, block or remove accounts.

Keyword Ideas uses Google's public search-suggestion endpoint, which needs no key but gives no search volumes. Connect Search Console to see your own impressions instead.

## Files

```
Home.py                 entry point: page setup, theme and the grouped sidebar navigation
ui.py                   design system: CSS theme, page headers, cards, KPI cards, gauges, donuts, badges,
                        and the list of tools shown in the sidebar and on the dashboard
pages/0_Dashboard.py    home page: search bar (site audit, page check, keyword ideas) and a Search Console snapshot
pages/1–8_*.py          one file per tool
pages/9_Settings.py     your connections and keys; Users tab for admins
accounts.py             Google sign-in, approved users, encrypted per-user keys
page_builder.py         Page Copywriter: reads a brand from its website and renders the designed page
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
