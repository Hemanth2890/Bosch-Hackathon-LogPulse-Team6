"""Log explorer: find lines, read them raw, and see what they relate to."""

import pandas as pd
import streamlit as st

import data
import ui

ds = ui.dataset()
st.title("Log explorer")
try:
    s, m = data.summary(ds), data.manifest(ds)
    pub = data.published_events(ds)
except data.DataUnavailable as e:
    ui.unavailable(e)
    st.stop()

if data.events_scope() == "full":
    ui.md(f'<p class="lp-sub">Searching all {s["events_total"]:,} lines.</p>')
else:
    ui.md(f'<p class="lp-sub">Searching {len(pub):,} of {s["events_total"]:,} lines: every evidence line the Agent '
          f'cited, with ten lines either side. Set LOGPULSE_FULL_EVENTS=true locally to search the whole log.</p>')

with st.container(border=True):
    q = st.text_input("Search the raw line", key=f"lq_{ds}", placeholder="Text, host, request id, error code")
    c1, c2, c3, c4 = st.columns([1, 1, 1, 1.5])
    services = sorted(pub["service"].dropna().astype(str).unique())
    service = c1.selectbox("Service", ["Any"] + services, key=f"ls_{ds}")
    level = c2.selectbox("Level", ["Any", "FATAL", "ERROR", "WARN", "INFO", "DEBUG"], key=f"ll_{ds}")
    label = c3.selectbox("Ground-truth label", ["any", "1", "0", "null"], key=f"lb_{ds}",
                         format_func={"any": "Any", "1": "Anomalous", "0": "Normal", "null": "Unknown"}.get,
                         help="Unknown means the dataset gives no label. It is not treated as normal.")
    d0, d1 = pd.Timestamp(s["start"]).date(), pd.Timestamp(s["end"]).date()
    rng = c4.date_input("Dates", (d0, d1), min_value=d0, max_value=d1, key=f"ld_{ds}")

start = rng[0].isoformat() if len(rng) > 0 else ""
end = f"{rng[1].isoformat()}T23:59:59.999" if len(rng) > 1 else ""
filters = (q.strip(), service, level, label, start, end)
if st.session_state.get(f"lf_{ds}") != filters:
    st.session_state[f"lf_{ds}"], st.session_state[f"lp_{ds}"] = filters, 0
page, PAGE = st.session_state.get(f"lp_{ds}", 0), 200

try:
    rows, total = data.search_events(ds, q.strip(), "" if service == "Any" else service,
                                     "" if level == "Any" else level, label, start, end, PAGE, page * PAGE)
except data.DataUnavailable as e:
    ui.unavailable(e)
    st.stop()

if not total:
    st.info("No lines match. Clear the search or widen the dates.")
    st.stop()

st.caption(f"{page * PAGE + 1:,}–{min(total, (page + 1) * PAGE):,} of {total:,} lines, oldest first.")
sel = st.dataframe(ui.event_table(rows), hide_index=True, width="stretch", height=380,
                   column_config=ui.EVENT_COLCFG, on_select="rerun", selection_mode="single-row",
                   key=f"lt_{ds}_{page}_{hash(filters)}")
b1, b2, _ = st.columns([1, 1, 6])
if b1.button("Earlier", disabled=page == 0, width="stretch"):
    st.session_state[f"lp_{ds}"] = page - 1
    st.rerun()
if b2.button("Later", disabled=(page + 1) * PAGE >= total, width="stretch"):
    st.session_state[f"lp_{ds}"] = page + 1
    st.rerun()

if not sel.selection.rows:
    st.caption("Select a line to read it in full.")
    st.stop()

e = rows.iloc[sel.selection.rows[0]].to_dict()
st.subheader("Line")
left, right = st.columns([3, 2], gap="large")
with left:
    ui.event_detail(e)
    st.markdown("##### Surrounding lines")
    ctx = data.context(ds, e["event_id"], 6)
    if len(ctx):
        ui.log_block(ctx, highlight=[e["event_id"]])
    else:
        st.caption("This line is outside the published set, so its neighbours are not available here.")
with right:
    cites = data.anomalies_citing(ds, e["event_id"])
    st.markdown("##### Cited by")
    if cites:
        for aid in cites[:5]:
            if st.button(f"Anomaly {aid}", key=f"cite_{aid}", type="tertiary", icon=":material/troubleshoot:"):
                ui.go("views/anomalies.py", anomaly_id=aid)
    else:
        st.caption("No anomaly cites this line as evidence.")
    for title, df in data.related(ds, e).items():
        st.markdown(f"##### {title.capitalize()}")
        st.caption(f"{len(df):,} published lines" + (", latest 5 shown" if len(df) > 5 else ""))
        if len(df):
            ui.log_block(df.tail(5))
