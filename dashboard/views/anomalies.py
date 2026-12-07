"""Anomalies: what the Agent flagged, the statistics behind it, and the baseline it broke."""
import pandas as pd
import streamlit as st

import data
import ui

ds = ui.dataset()
st.title("Anomalies")
try:
    an, win, s = data.anomalies(ds), data.windows(ds), data.summary(ds)
except data.DataUnavailable as e:
    ui.unavailable(e)
    st.stop()

ui.md(f'<p class="lp-sub">{len(an):,} anomalies from {s["window"]} windows. A window is flagged by a past-only '
      'z-score (mean and std, or median and MAD), an Isolation Forest, or a never-seen message type, and kept when the false-alarm gate agrees. '
      'Slow VM lifecycles are flagged per entity.</p>')

f1, f2, f3, f4 = st.columns([1.4, 1.2, 1.2, 1])
sev = f1.segmented_control("Severity", ui.SEV_ORDER, selection_mode="multi", default=ui.SEV_ORDER, key=f"as_{ds}")
signals = sorted(an["signal"].unique())
sig = f2.multiselect("Signal", signals, key=f"ag_{ds}", placeholder="All signals")
dets = sorted({d for x in an["detector"] for d in x.split("+")})
det = f3.multiselect("Detector", dets, key=f"ad_{ds}", placeholder="All detectors")
truth = f4.selectbox("Against labels", ["All", "Matches an incident", "No labelled incident"], key=f"at_{ds}",
                     disabled=not data.summary(ds)["evaluation"]["available"])

v = an[an["severity"].isin(sev or ui.SEV_ORDER)]
if sig:
    v = v[v["signal"].isin(sig)]
if det:
    v = v[v["detector"].map(lambda x: any(d in x.split("+") for d in det))]
if truth == "Matches an incident":
    v = v[v["gt_incident"].notna()]
elif truth == "No labelled incident":
    v = v[v["gt_incident"].isna()]
v = v.reset_index(drop=True)

if v.empty:
    st.info("No anomalies match these filters.")
    st.stop()

table = pd.DataFrame({
    "Start": v["start"], "Severity": v["severity"], "Rank": v["score_pct"], "Signal": v["signal"],
    "Detector": v["detector"].str.replace("+", " + ", regex=False),
    "Scope": [("whole system" if sc == "all" else f"{sc} {val[:24]}") for sc, val in zip(v["scope"], v["scope_value"])],
    "Labelled incident": v["gt_incident"].fillna("—"), "ID": v["anomaly_id"],
})
st.caption(f"{len(v):,} shown, newest first.")
sel = st.dataframe(table, hide_index=True, width="stretch", height=min(400, 40 + 35 * len(table)),
                   on_select="rerun", selection_mode="single-row", key=f"atab_{ds}_{len(v)}_{hash(tuple(sev or []))}",
                   column_config={"Start": st.column_config.DatetimeColumn(format="YYYY-MM-DD HH:mm"),
                                  "Rank": st.column_config.ProgressColumn(
                                      min_value=0.0, max_value=1.0, format="%.2f",
                                      help="Where the Agent's score falls among all anomalies in this dataset (1 = strongest).")})

want = st.session_state.pop("anomaly_id", None)
if sel.selection.rows:
    a = v.iloc[sel.selection.rows[0]].to_dict()
elif want in set(an["anomaly_id"]):
    a = an[an["anomaly_id"] == want].iloc[0].to_dict()
else:
    st.caption("Select an anomaly to see why it was flagged.")
    st.stop()

st.divider()
ui.md(f'{ui.sev(a["severity"])} <span class="lp-id">{a["anomaly_id"]}</span>')
st.subheader(a["explanation"])
ui.md(f'<p class="lp-sub">{ui.ts(a["start"], True)} to {ui.ts(a["end"], True)} '
      f'({ui.dur((a["end"] - a["start"]).total_seconds())}), '
      f'{"across the whole system" if a["scope"] == "all" else a["scope"] + " " + ui.esc(a["scope_value"])}.</p>')

left, right = st.columns([3, 2], gap="large")
with left:
    st.markdown("##### Statistical evidence")
    ui.bullets(a["reasons"])
    hist = int(data.manifest(ds)["agent_settings"].get("history_windows", 20))
    ch = ui.baseline_chart(win, a, hist)
    if ch is not None:
        st.altair_chart(ch, width="stretch")
        own = f"mean_{ui.SIGNAL_METRIC[a['signal']][0]}" in win
        st.caption(f"Solid: the metric per window. Dashed: {'mean' if own else 'median'} of the previous {hist} "
                   f"windows, the baseline the z-score compares against.{' Dotted: mean + 3 std, the threshold.' if own else ''} "
                   "Shaded: the anomaly.")
    elif a["kind"] == "entity":
        f = a["features"]
        st.caption(f"Lifecycle anomaly for one entity (duration z = {f.get('duration_z', 0):.0f}). "
                   "There is no window baseline to plot.")
    span = win[(win["window_start"] >= a["start"]) & (win["window_start"] < a["end"])]
    if len(span) and "if_score" in span:
        ui.kv([("Highest z in span (standard or robust)", f"{span['stat_score'].max():.1f}"),
               ("Isolation Forest score, highest", f"{span['if_score'].max():.2f} (0 to 1, 1 = most isolated)"),
               ("Detectors that agreed", str(int(span["votes"].max())))])
with right:
    st.markdown("##### Why this severity")
    pts = f" ({a['points']} points: High from 7, Medium 4 to 6)" if a["points"] >= 0 else ""
    st.caption(f"{a['severity']}{pts}")
    ui.bullets(a["severity_breakdown"])
    st.markdown("##### Affected")
    ui.kv([(k, ui.esc(", ".join(list(a[c])[:5]) or "—")) for k, c in
           (("Services", "services"), ("Hosts or entities", "hosts"), ("Racks", "racks"))])
    st.markdown("##### Labelled incident")
    if a["gt_incident"]:
        if st.button(f"Overlaps {a['gt_incident']}", type="tertiary", icon=":material/emergency_home:"):
            ui.go("views/incidents.py", incident_id=a["gt_incident"])
    else:
        st.caption("None overlaps this anomaly or the window before it."
                   if data.summary(ds)["evaluation"]["available"] else "This dataset has no labels.")
    warned = data.early_warnings(ds)
    warned = warned[warned["warning_anomaly_id"] == a["anomaly_id"]]
    if len(warned):
        st.markdown("##### Came before")
        for w in warned.itertuples():
            ui.md(f"{ui.warning(w.type)} <span class='lp-id'>{w.incident_id}</span> "
                  f"<span class='lp-note'>{w.lead_min:.0f} min later ({ui.esc(w.label_type or 'labelled')})</span>")
    if st.button("Open investigation", type="primary", icon=":material/plagiarism:"):
        ui.go("views/investigate.py", investigate_id=a["anomaly_id"])

st.markdown("##### Evidence lines")
ev = data.events_by_ids(ds, a["evidence_event_ids"])
ui.log_block(ev, highlight=ev["event_id"])
