"""Entry point: page setup, theme and the grouped sidebar navigation. Run with: streamlit run Home.py"""

from pathlib import Path

import streamlit as st

import accounts
import clients
import ui

HERE = Path(__file__).resolve().parent

st.set_page_config(page_title="SEO Toolkit", page_icon=str(HERE / "assets" / "icon.svg"), layout="wide")
st.logo(str(HERE / "assets" / "logo.svg"), icon_image=str(HERE / "assets" / "icon.svg"), size="large")
ui.inject_css()
accounts.gate()  # sign-in and approval; stops here for anyone not allowed in
clients.sidebar()
if accounts.multi_user():
    with st.sidebar:
        st.caption(f"Signed in as {st.session_state['user_email']}")
        st.button("Sign out", on_click=st.logout, icon=":material/logout:", width="stretch")

sections: dict[str, list] = {"": [st.Page("pages/0_Dashboard.py", title="Dashboard", icon=":material/dashboard:",
                                          url_path="dashboard", default=True)]}
for file, title, icon, section, url, _ in ui.TOOLS:
    sections.setdefault(section, []).append(st.Page(file, title=title, icon=f":material/{icon}:", url_path=url))

sections["Settings"] = [st.Page("pages/9_Settings.py", title="Settings", icon=":material/settings:",
                                url_path="settings")]
st.navigation(sections, expanded=True).run()
