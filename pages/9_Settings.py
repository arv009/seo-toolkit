
import requests
import streamlit as st

import gsc
import ui
from seo_utils import _secret, on_streamlit_cloud, save_secrets_file, secret_source, secrets_toml, set_setting

ui.header("Settings", "API keys and connections for every tool. Enter a key, test it, and it's used straight away. "
          "Then save it so it's there next time.", eyebrow="Settings")

SOURCE_LABEL = {"settings": "entered on this page (this session)", "secrets": "app secrets",
                "env": "environment variable"}
SETTINGS = {  # name -> what uses it
    "GSC_SERVICE_ACCOUNT": "Search Console, dashboard, Keyword Ideas, AI SEO Writer",
    "GSC_DEFAULT_SITE": "Default Search Console property",
    "ANTHROPIC_API_KEY": "AI SEO Writer",
    "SUPABASE_URL": "Saved history (AI Visibility)",
    "SUPABASE_KEY": "Saved history (AI Visibility)",
}


def status(name: str, ok_text: str = "Connected"):
    src = secret_source(name)
    if src:
        st.html(ui.badge(ok_text, "good") + f' &nbsp;<span class="tk-row-detail">from {SOURCE_LABEL[src]}</span>')
    else:
        st.html(ui.badge("Not set", "neutral"))


def mask(v: str) -> str:
    return v[:7] + "..." + v[-4:] if len(v) > 14 else "set"


tab_gsc, tab_ai, tab_db, tab_save = st.tabs(["Google Search Console", "Claude (AI writer)", "Supabase (history)",
                                             "Save & deploy"])

# ---------------------------------------------------------------- Search Console
with tab_gsc:
    with ui.card():
        status("GSC_SERVICE_ACCOUNT")
        if gsc.is_connected():
            st.html(f'<div class="tk-row-detail">Service account: <b>{ui.esc(gsc.client_email())}</b></div>')
            try:
                props = gsc.sites()
            except Exception as e:
                props = None
                st.error(f"Couldn't list properties: {e}")
            if props:
                current = gsc.default_site()
                site = st.selectbox("Default property", props,
                                    index=props.index(current) if current in props else 0,
                                    help="Used by the dashboard, Search Console, Keyword Ideas and the AI writer.")
                if site != _secret("GSC_DEFAULT_SITE"):
                    set_setting("GSC_DEFAULT_SITE", site)
                st.caption(f"{len(props)} propert{'y' if len(props) == 1 else 'ies'} available to this account.")
            elif props == []:
                st.warning("Connected, but no properties are shared with this service account yet. In Search "
                           "Console open **Settings → Users and permissions → Add user**, enter the email above "
                           "and choose *Restricted*.")

        st.markdown("**Service account key**" + (" (replace)" if gsc.is_connected() else ""))
        up = st.file_uploader("Upload the JSON key file", type=["json"], key="gsc_upload")
        pasted = st.text_area("...or paste its contents", height=100, key="gsc_paste",
                              placeholder='{"type": "service_account", "project_id": ..., "private_key": ...}')
        if st.button("Test and connect", type="primary", key="gsc_go", icon=":material/link:"):
            text = up.getvalue().decode("utf-8") if up else pasted.strip()
            if not text:
                st.warning("Upload or paste the key first.")
            else:
                try:
                    info = gsc.parse_key(text)
                    gsc.set_key(info)
                    found = gsc.sites()
                    st.success(f"Connected as {info['client_email']}. {len(found)} properties found.")
                    st.rerun()
                except Exception as e:
                    st.error(str(e))

    with st.expander("How to get a Search Console key (one time, about 5 minutes)"):
        st.markdown(
            "1. Go to **console.cloud.google.com**, create a project (or pick one), open "
            "**APIs & Services → Library** and enable the **Google Search Console API**.\n"
            "2. Open **IAM & Admin → Service Accounts → Create service account**. Any name; it needs no roles.\n"
            "3. Open the new service account → **Keys → Add key → Create new key → JSON**. A `.json` file downloads.\n"
            "4. In **Search Console → Settings → Users and permissions → Add user**, paste the service account's "
            "email (ends in `iam.gserviceaccount.com`) and choose *Restricted*. Repeat for each property.\n"
            "5. Upload the JSON file above and click **Test and connect**.")

# ---------------------------------------------------------------- Claude
with tab_ai:
    with ui.card():
        status("ANTHROPIC_API_KEY")
        key = st.text_input("Anthropic API key", type="password", placeholder="sk-ant-...", key="ai_key")
        if st.button("Test and save", type="primary", key="ai_go", icon=":material/key:"):
            if not key.strip():
                st.warning("Paste the key first.")
            else:
                import anthropic
                try:
                    anthropic.Anthropic(api_key=key.strip()).models.retrieve("claude-haiku-5-5")
                    set_setting("ANTHROPIC_API_KEY", key.strip())
                    st.success("Key works. The AI SEO Writer is ready.")
                except anthropic.AuthenticationError:
                    st.error("That key was rejected. Check you copied the whole key.")
                except Exception as e:
                    st.error(f"Couldn't check the key: {e}")
        st.caption("The test only looks up the model, so it costs nothing. Writing uses Claude Haiku 5.5: about "
                   "$0.10 per million input tokens and $0.50 per million output tokens, so a 1,500-word article "
                   "costs well under one US cent.")
    with st.expander("How to get an Anthropic API key"):
        st.markdown("1. Sign in at **platform.claude.com** (this is separate from a claude.ai chat account).\n"
                    "2. Add a payment method or credits under **Billing**.\n"
                    "3. Open **API keys → Create key**, copy it, and paste it above.")

# ---------------------------------------------------------------- Supabase
with tab_db:
    with ui.card():
        status("SUPABASE_KEY", "Connected" if _secret("SUPABASE_URL") else "Key set")
        st.caption("Keeps AI Visibility audits permanently. Without it, history is kept in local files, which "
                   "Streamlit Cloud deletes when the app restarts.")
        url = st.text_input("Supabase project URL", value=_secret("SUPABASE_URL") or "",
                            placeholder="https://xxxx.supabase.co", key="db_url")
        dbkey = st.text_input("Supabase secret key", type="password", placeholder="sb_secret_...", key="db_key")
        if st.button("Test and save", type="primary", key="db_go", icon=":material/database:"):
            k = dbkey.strip() or _secret("SUPABASE_KEY")
            if not (url.strip() and k):
                st.warning("Enter the URL and the secret key.")
            else:
                headers = {"apikey": k}
                if k.startswith("eyJ"):
                    headers["Authorization"] = f"Bearer {k}"
                try:
                    r = requests.get(f"{url.strip().rstrip('/')}/rest/v1/history?select=dataset&limit=1",
                                     headers=headers, timeout=15)
                    if r.status_code == 200:
                        set_setting("SUPABASE_URL", url.strip().rstrip("/"))
                        if dbkey.strip():
                            set_setting("SUPABASE_KEY", dbkey.strip())
                        st.success("Connected to Supabase.")
                    else:
                        st.error(f"Supabase returned {r.status_code}: {r.text[:200]}")
                except Exception as e:
                    st.error(f"Couldn't reach Supabase: {e}")
    with st.expander("Where to find these"):
        st.markdown("Supabase dashboard → your project → **Project Settings → API Keys**. Use the **secret** key "
                    "(not the publishable one): the history table only accepts the secret key.")

# ---------------------------------------------------------------- save
with tab_save:
    entered = st.session_state.get("settings", {})
    rows = []
    for name, used_by in SETTINGS.items():
        src = secret_source(name)
        rows.append({"Setting": name, "Used by": used_by,
                     "Status": SOURCE_LABEL.get(src, "not set") if src else "not set"})
    st.dataframe(rows, hide_index=True, width="stretch")
    st.caption("Keys you enter on this page work right away, but only until you close or refresh this tab. "
               "Save them to keep them.")

    if not entered:
        st.info("Nothing new to save. Enter and test a key in one of the other tabs first.")
    elif on_streamlit_cloud():
        ui.section("Save on Streamlit Cloud", "Streamlit Cloud doesn't let apps change their own secrets, so "
                   "copy this into your app's **Settings → Secrets** box (add it below what's there) and save.")
        st.code(secrets_toml(entered), language="toml")
        st.warning("This box shows your keys in plain text. Don't share a screenshot of it.")
    else:
        ui.section("Save on this computer", f"Writes {len(entered)} setting(s) to `.streamlit/secrets.toml`, "
                   "which git ignores, so the keys never reach GitHub.")
        if st.button("Save to secrets.toml", type="primary", icon=":material/save:"):
            path = save_secrets_file(entered)
            st.success(f"Saved to {path}.")
        with st.expander("For Streamlit Cloud: paste this into your app's Settings → Secrets"):
            st.code(secrets_toml(entered), language="toml")
