"""LogPulse dashboard. Entry point for local runs and Streamlit Community Cloud.

    streamlit run dashboard/streamlit_app.py      (from the repository root)
"""
from __future__ import annotations

import sys
from pathlib import Path

import streamlit as st

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import data  # noqa: E402
import ui  # noqa: E402

st.set_page_config(page_title="LogPulse", page_icon=":material/monitor_heart:", layout="wide")
ui.setup()
st.logo(str(HERE / "logo.svg"), size="large")

V = HERE / "views"
nav = st.navigation([
    st.Page(V / "overview.py", title="Overview", icon=":material/space_dashboard:", default=True),
    st.Page(V / "logs.py", title="Log explorer", icon=":material/manage_search:", url_path="logs"),
    st.Page(V / "anomalies.py", title="Anomalies", icon=":material/troubleshoot:", url_path="anomalies"),
    st.Page(V / "incidents.py", title="Incidents", icon=":material/emergency_home:", url_path="incidents"),
    st.Page(V / "investigate.py", title="Investigation", icon=":material/plagiarism:", url_path="investigate"),
    st.Page(V / "root_cause.py", title="Root causes", icon=":material/account_tree:", url_path="root_cause"),
    st.Page(V / "risk.py", title="Risk forecast", icon=":material/trending_up:", url_path="risk"),
    st.Page(V / "actions.py", title="Recommended actions", icon=":material/build:", url_path="actions"),
])

with st.sidebar:
    av = data.available()
    if not av:
        st.error("No published Agent outputs were found. Run `python -m integration.publish`.")
        st.stop()
    if st.session_state.get("ds") not in av:
        st.session_state["ds"] = av[0]
    st.segmented_control("Dataset", av, format_func=ui.ds_name, key="ds", width="stretch")
    ds = ui.dataset()
    m = data.manifest(ds)
    st.caption(f"{data.DATASETS[ds]['domain']}. Analysed by {m['agent'].split(' (')[0]} with "
               f"{data.window(ds)} windows, published {m['published_at'][:10]}.")

nav.run()
