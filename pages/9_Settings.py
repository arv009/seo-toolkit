import re

import pandas as pd
import streamlit as st

import accounts
import analytics
import gsc
import ui
from seo_utils import _secret

multi = accounts.multi_user()
ui.header("Settings", "Your own connections and API keys. "
          + ("They're saved to your account, encrypted, and only you can use them."
             if multi else "Running in local single-user mode: keys entered here last for this session; "
             "add them to .streamlit/secrets.toml to keep them."), eyebrow="Settings")

accounts.refresh_settings(force=True)  # pick up changes made in another tab (e.g. after Connect)
msg = gsc.handle_callback()
if msg:
    kind, text = msg.split(":", 1)
    (st.success if kind == "ok" else st.error)(text)


def saved_badge(name: str) -> str:
    return ui.badge("Connected", "good") if _secret(name) else ui.badge("Not connected", "neutral")


tabs = ["Google Search Console", "Google Analytics", "Claude (AI writer)", "AI platforms & data", "Account"] + (
    ["Users"] if accounts.is_admin() and multi else [])
tab_gsc, tab_ga, tab_ai, tab_data, tab_me, *tab_admin = st.tabs(tabs)

# ---------------------------------------------------------------- Google Analytics
with tab_ga:
    with ui.card():
        if analytics.is_connected():
            st.html(ui.badge("Connected", "good") + f' &nbsp;<span class="tk-row-detail">as '
                    f'<b>{ui.esc(analytics.connected_as())}</b></span>')
            try:
                ga_props = analytics.properties()
            except Exception as e:
                ga_props = None
                st.error(str(e))
            if ga_props:
                ids = [p["id"] for p in ga_props]
                names = {p["id"]: f'{p["name"]} · {p["account"]}' for p in ga_props}
                current = analytics.default_property()
                pick = st.selectbox("Default property", ids, index=ids.index(current) if current in ids else 0,
                                    format_func=names.get, help="Used by the dashboard's website traffic section. "
                                    "Each client can have its own property (Clients page).")
                if pick != _secret("GA_PROPERTY"):
                    accounts.save_setting("GA_PROPERTY", pick)
                st.caption(f"{len(ids)} propert{'y' if len(ids) == 1 else 'ies'} available.")
            elif ga_props == []:
                st.warning("This Google account has no Google Analytics 4 properties. Connect with the account you "
                           "use in Google Analytics, or ask the owner to add you as a Viewer.")
            if st.button("Disconnect", icon=":material/link_off:", key="ga_disconnect"):
                analytics.disconnect()
                st.rerun()
        else:
            st.html(ui.badge("Not connected", "neutral"))
            if analytics.oauth_available():
                st.markdown("Connect Google Analytics 4 to see your website traffic on the dashboard: visitors, "
                            "bounce rate, traffic sources (including AI search), top pages, countries and devices. "
                            "The app can only read your data.")
                st.link_button("Connect Google Analytics", analytics.connect_url(), type="primary",
                               icon=":material/link:")
                st.caption("Google opens in a new tab. Pick your account and click Allow (tick the Google Analytics "
                           "box if asked). If Google warns that the app isn't verified, click Advanced, then Go to "
                           "the app.")
            else:
                st.markdown("The **Connect Google Analytics** button appears once Google sign-in is set up "
                            "(see the README).")
    with st.expander("Setting this up for the first time (app owner)"):
        st.markdown(
            "In the Google Cloud project that has this app's OAuth client:\n"
            "1. **APIs & Services → Library**: turn on **Google Analytics Data API** and **Google Analytics "
            "Admin API**.\n"
            "2. **OAuth consent screen → Data access → Add or remove scopes**: add "
            "`.../auth/analytics.readonly`, then save.\n"
            "3. If the app is in testing mode, each user must be listed under **Test users**.\n\n"
            "Search Console stays connected separately: connecting Google Analytics doesn't change it.")

# ---------------------------------------------------------------- Search Console
with tab_gsc:
    with ui.card():
        if gsc.is_connected():
            st.html(ui.badge("Connected", "good") + f' &nbsp;<span class="tk-row-detail">as '
                    f'<b>{ui.esc(gsc.connected_as())}</b></span>')
            try:
                props = gsc.sites()
            except Exception as e:
                props = None
                st.error(f"Couldn't list your properties: {e}")
            if props:
                current = gsc.default_site()
                site = st.selectbox("Default property", props,
                                    index=props.index(current) if current in props else 0,
                                    help="Used by the dashboard, Search Console, Keyword Ideas and the AI writer.")
                if site != _secret("GSC_DEFAULT_SITE"):
                    accounts.save_setting("GSC_DEFAULT_SITE", site)
                st.caption(f"{len(props)} propert{'y' if len(props) == 1 else 'ies'} available.")
            elif props == []:
                st.warning("This Google account has no Search Console properties. Connect with the account you "
                           "use in Search Console, or ask the site owner to add you as a user.")
            if st.button("Disconnect", icon=":material/link_off:"):
                gsc.disconnect()
                st.rerun()
        else:
            st.html(ui.badge("Not connected", "neutral"))
            if gsc.oauth_available():
                st.markdown("Connect your own Google account to use your Search Console data in the dashboard, "
                            "Search Console, Keyword Ideas and the AI writer. The app can only read your data.")
                st.link_button("Connect Search Console", gsc.connect_url(), type="primary",
                               icon=":material/link:")
                st.caption("Google opens in a new tab. Pick your account and click Allow (tick the Search Console "
                           "box if asked). If Google warns that the app isn't verified, click Advanced, then Go to "
                           "the app. When you're sent back, Search Console is connected.")
            else:
                st.markdown("The **Connect Search Console** button appears once Google sign-in is set up "
                            "(see the README). Until then, use a service account key below.")

    with st.expander("Advanced: connect with a service account key instead"):
        st.markdown("For agencies with a Google Cloud service account. Add the service account's email "
                    "(ends in `iam.gserviceaccount.com`) as a user on each property in Search Console, then upload "
                    "its JSON key.")
        up = st.file_uploader("Service account JSON key", type=["json"], key="gsc_upload")
        if up and st.button("Test and connect", key="gsc_key_go"):
            try:
                info = gsc.parse_key(up.getvalue().decode("utf-8"))
                gsc.set_key(info)
                st.success(f"Connected as {info['client_email']}: {len(gsc.sites())} properties found.")
                st.rerun()
            except Exception as e:
                st.error(str(e))

# ---------------------------------------------------------------- Claude
with tab_ai:
    with ui.card():
        key_now = _secret("ANTHROPIC_API_KEY")
        st.html(saved_badge("ANTHROPIC_API_KEY") + (
            f' &nbsp;<span class="tk-row-detail">key ending in <b>{ui.esc(key_now[-4:])}</b></span>'
            if key_now else ""))
        key = st.text_input("Your Anthropic API key", type="password", placeholder="sk-ant-...", key="ai_key")
        c1, c2 = st.columns([1, 4])
        if c1.button("Test and save", type="primary", key="ai_go", icon=":material/key:"):
            if not key.strip():
                st.warning("Paste the key first.")
            else:
                import anthropic
                try:
                    anthropic.Anthropic(api_key=key.strip()).models.retrieve("claude-haiku-5-5")
                    accounts.save_setting("ANTHROPIC_API_KEY", key.strip())
                    st.success("Key works and is saved. The AI SEO Writer is ready.")
                except anthropic.AuthenticationError:
                    st.error("That key was rejected. Check you copied the whole key.")
                except Exception as e:
                    st.error(f"Couldn't check the key: {e}")
        if key_now and c2.button("Remove key", key="ai_rm"):
            accounts.save_setting("ANTHROPIC_API_KEY", None)
            st.rerun()
        st.caption("The test only looks up the model, so it's free. The writer uses Claude Haiku 5.5, billed to "
                   "your own Anthropic account: a 1,500-word article costs well under one US cent.")
    with st.expander("How to get an Anthropic API key"):
        st.markdown("1. Sign in at **platform.claude.com** (separate from a claude.ai chat account).\n"
                    "2. Add credits under **Billing**.\n"
                    "3. Open **API keys → Create key**, copy it and paste it above.")

# ---------------------------------------------------------------- other AI platforms and data providers
SERVICES = [
    # (title, setting, help, test: (url, how) or None, model setting, where to get it)
    ("ChatGPT (OpenAI)", "OPENAI_API_KEY", "AI Visibility: run prompts on ChatGPT with web search.",
     ("https://api.openai.com/v1/models", "bearer"), "OPENAI_MODEL", "platform.openai.com → API keys"),
    ("Perplexity", "PERPLEXITY_API_KEY", "AI Visibility: run prompts on Perplexity Sonar.", None,
     "PERPLEXITY_MODEL", "perplexity.ai → Settings → API"),
    ("Gemini (Google AI Studio)", "GEMINI_API_KEY", "AI Visibility: run prompts on Gemini with Google Search.",
     ("https://generativelanguage.googleapis.com/v1beta/models", "goog"), "GEMINI_MODEL",
     "aistudio.google.com → Get API key"),
    ("SerpApi", "SERPAPI_API_KEY", "AI Visibility: check Google AI Overviews (1 search per prompt; free plan "
     "has 250 searches a month).", ("https://serpapi.com/account.json", "param"), None, "serpapi.com → Dashboard"),
]


def test_key(url: str, how: str, key: str) -> bool:
    import requests
    headers = {"Authorization": f"Bearer {key}"} if how == "bearer" else {"x-goog-api-key": key} if how == "goog" else {}
    params = {"api_key": key} if how == "param" else None
    try:
        return requests.get(url, headers=headers, params=params, timeout=20).status_code == 200
    except Exception:
        return False


with tab_data:
    import ai_platforms
    st.caption("Optional keys for the AI Visibility page. Each is billed to your own account with "
               "that service, and saved encrypted to your account.")
    for title, setting, help_text, test, model_setting, where in SERVICES:
        with ui.card():
            now = _secret(setting)
            st.html(f'<div class="tk-row-title">{ui.esc(title)} &nbsp;{saved_badge(setting)}</div>'
                    f'<div class="tk-row-detail">{ui.esc(help_text)} Get a key: {ui.esc(where)}.</div>')
            a, b, c = st.columns([3, 1, 1], vertical_alignment="bottom")
            new = a.text_input("API key", type="password", key=f"k_{setting}",
                               placeholder=f"key ending in {now[-4:]}" if now else "Paste the key")
            if b.button("Save", key=f"s_{setting}", type="primary", width="stretch"):
                if not new.strip():
                    st.warning("Paste the key first.")
                elif test and not test_key(test[0], test[1], new.strip()):
                    st.error("That key didn't work. Check you copied all of it.")
                else:
                    accounts.save_setting(setting, new.strip())
                    st.success("Saved" + (" and tested." if test else "."))
            if now and c.button("Remove", key=f"r_{setting}", width="stretch"):
                accounts.save_setting(setting, None)
                st.rerun()
            if model_setting:
                platform = {"OPENAI_MODEL": "ChatGPT", "PERPLEXITY_MODEL": "Perplexity", "GEMINI_MODEL": "Gemini"}[
                    model_setting]
                m = st.text_input("Model", value=_secret(model_setting) or ai_platforms.DEFAULT_MODELS[platform],
                                  key=f"m_{model_setting}", help="Change this if the provider renames its models.")
                if m.strip() and m.strip() != (_secret(model_setting) or ai_platforms.DEFAULT_MODELS[platform]):
                    accounts.save_setting(model_setting, m.strip())
                    st.toast("Model saved.")

# ---------------------------------------------------------------- account
with tab_me:
    with ui.card():
        if multi:
            st.html(f'<div class="tk-row-title">{ui.esc(st.session_state.get("user_name") or "")}</div>'
                    f'<div class="tk-row-detail">{ui.esc(accounts.current_email())}'
                    + (" &middot; admin" if accounts.is_admin() else "") + "</div>")
            st.caption("Your keys are encrypted before they're stored, and your AI Visibility history is visible "
                       "only to you.")
            st.button("Sign out", on_click=st.logout, icon=":material/logout:")
        else:
            st.markdown("Sign-in is off, so this copy of the app runs as a single local user. To let other "
                        "people use it with their own accounts, set up Google sign-in (see the README).")

# ---------------------------------------------------------------- users (admins)
if tab_admin:
    with tab_admin[0]:
        try:
            users = accounts.list_users()
        except Exception as e:
            users = []
            st.error(str(e))
        pending = [u for u in users if u["status"] == "pending"]
        ui.section("Access requests", "People who signed in and asked for access.")
        if not pending:
            st.caption("No requests waiting.")
        for u in pending:
            with ui.card():
                a, b, c = st.columns([4, 1, 1], vertical_alignment="center")
                a.html(f'<div class="tk-row-title">{ui.esc(u.get("name") or u["email"])}</div>'
                       f'<div class="tk-row-detail">{ui.esc(u["email"])} &middot; asked '
                       f'{ui.esc(str(u["requested_at"])[:10])}</div>')
                if b.button("Approve", key=f"ok_{u['email']}", type="primary", width="stretch"):
                    accounts.set_status(u["email"], "approved")
                    st.rerun()
                if c.button("Decline", key=f"no_{u['email']}", width="stretch"):
                    accounts.set_status(u["email"], "blocked")
                    st.rerun()

        ui.section("Add someone", "They can sign in with this Google email straight away.")
        with st.form("add_user", clear_on_submit=True, border=False):
            a, b = st.columns([4, 1], vertical_alignment="bottom")
            new = a.text_input("Email", placeholder="name@gmail.com")
            if b.form_submit_button("Add", type="primary", width="stretch"):
                if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[a-zA-Z]{2,}", new.strip()):
                    st.warning("Enter a valid email.")
                else:
                    accounts.upsert_user(new.strip().lower(), status="approved",
                                         approved_at=pd.Timestamp.now(tz="UTC").isoformat())
                    st.rerun()

        ui.section("Everyone", "Admins are set with ADMIN_EMAILS in the app secrets.")
        if users:
            df = pd.DataFrame(users)[["email", "name", "status", "is_admin", "requested_at", "approved_at"]]
            st.dataframe(df, hide_index=True, width="stretch", column_config={
                "is_admin": st.column_config.CheckboxColumn("Admin"),
                "requested_at": st.column_config.DatetimeColumn("Requested", format="YYYY-MM-DD"),
                "approved_at": st.column_config.DatetimeColumn("Approved", format="YYYY-MM-DD")})
            others = [u["email"] for u in users if not u.get("is_admin")]
            if others:
                a, d, b, c = st.columns([3, 1, 1, 1], vertical_alignment="bottom")
                who = a.selectbox("Change access for", others)
                if d.button("Approve", width="stretch"):
                    accounts.set_status(who, "approved")
                    st.rerun()
                if b.button("Block", width="stretch"):
                    accounts.set_status(who, "blocked")
                    st.rerun()
                if c.button("Remove", width="stretch", help="Deletes the account and its saved keys."):
                    accounts.delete_user(who)
                    st.rerun()
