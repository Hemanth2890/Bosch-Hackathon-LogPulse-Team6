"""Root causes: anomalies the Correlation agent grouped into incidents, and what most likely went wrong first."""
import pandas as pd
import streamlit as st

import data
import ui

ds = ui.dataset()
st.title("Root causes")
try:
    rc = data.rca(ds)
except data.DataUnavailable as e:
    ui.unavailable(e)
    st.stop()
rep = data.agent_reports(ds).get("correlation", {})
ev, counts = rep.get("evaluation", {}), rep.get("counts", {})

ui.md(f'<p class="lp-sub">The Correlation agent grouped {counts.get("anomalies", rc["n_anomalies"].sum()):,} anomalies into '
      f'{len(rc):,} incidents: anomalies close in time that share a service, rack, host, VM or topology dependency. '
      'For each incident it ranks the services that went abnormal by how early, how upstream, how severe and how '
      'widespread they were. Labels are used only to score the result.</p>')
conf = rc["confidence"].value_counts()
ec = rep.get("evidence_check", {})
ui.stats([("incidents", ui.num(len(rc))), ("anomalies per incident", f"{ev.get('anomalies_per_incident', '—')}"),
          ("High confidence", ui.num(int(conf.get("High", 0)))),
          ("cited log lines", ui.num(ec.get("cited_event_ids"))), ("missing from the logs", ui.num(ec.get("missing_from_events")))])

svc, loc = ev.get("root_cause_service") or {}, ev.get("root_cause_location") or {}
if svc.get("scored") or loc.get("scored"):
    parts = []
    if loc.get("scored"):
        parts.append(f"The named rack is the failing rack in <strong>{loc['rack_hit_rate']:.0%}</strong> of {loc['scored']} labelled "
                     f"incidents; picking a random affected rack gives {loc['rack_chance']:.0%}.")
    if svc.get("scored"):
        parts.append(f"The named service is right in <strong>{svc['hit_rate']:.0%}</strong> of {svc['scored']}, against "
                     f"{svc['chance']:.0%} by chance.")
    bc = ev.get("by_confidence") or {}
    if bc.get("High", {}).get("precision") is not None:
        parts.append(f"High-confidence incidents are real failures {bc['High']['precision']:.0%} of the time "
                     f"(Medium {bc.get('Medium', {}).get('precision', 0):.0%}, Low {bc.get('Low', {}).get('precision', 0):.0%}).")
    beats = svc.get("scored") and svc["chance"] < 1 and svc["hit_rate"] <= svc["chance"]
    ui.verdict("Against the labels", " ".join(parts) + (" The service does no better than chance: on this log almost "
               "every incident involves the same service, so guessing it does as well." if beats else ""),
               "bad" if beats else "good")
else:
    ui.verdict("Against the labels", "No labelled failure overlaps these incidents, so accuracy is not claimed.")
ui.definition_of_done(rep, "playbooks/correlation.md")

f1, f2, f3 = st.columns([1.3, 1.3, 1.4])
sev = f1.segmented_control("Severity", ui.SEV_ORDER, selection_mode="multi", default=ui.SEV_ORDER, key=f"rs_{ds}")
cf = f2.segmented_control("Confidence", ui.SEV_ORDER, selection_mode="multi", default=ui.SEV_ORDER, key=f"rc_{ds}")
causes = f3.multiselect("Top cause", sorted(c for c in rc["top_cause"].unique() if c), key=f"rt_{ds}", placeholder="All")
v = rc[rc["severity"].isin(sev or ui.SEV_ORDER) & rc["confidence"].isin(cf or ui.SEV_ORDER)]
if causes:
    v = v[v["top_cause"].isin(causes)]
st.caption(f"{len(v):,} of {len(rc):,} incidents, newest first.")
st.dataframe(pd.DataFrame({
    "Incident": v["rca_id"], "Start": v["start"], "Severity": v["severity"], "Confidence": v["confidence"],
    "Top cause": v["top_cause"], "Where": v["top_cause_location"].fillna("—"), "Anomalies": v["n_anomalies"],
    "Evidence": v["evidence_strength"], "Explanation": v["explanation"]}),
    hide_index=True, width="stretch", height=300,
    column_config={"Start": st.column_config.DatetimeColumn(format="YYYY-MM-DD HH:mm"),
                   "Explanation": st.column_config.TextColumn(width="large")})

if v.empty:
    st.stop()
pick = st.selectbox("Open an incident", v["rca_id"].tolist(), key=f"rp_{ds}")
i = v[v["rca_id"] == pick].iloc[0]
st.subheader(pick)
ui.md(f'{ui.sev(i["severity"])} confidence {ui.esc(i["confidence"])} · evidence: {ui.esc(i["evidence_strength"])} · '
      f'{ui.ts(i["start"])} to {ui.ts(i["end"])} · {i["n_anomalies"]} anomal{"y" if i["n_anomalies"] == 1 else "ies"}')
st.write(i["explanation"])
if len(i["suspected_dependencies"]):
    st.caption("Dependencies of the top cause with no abnormal lines of their own (check them; they may be failing "
               "silently): " + ", ".join(i["suspected_dependencies"]))

c1, c2 = st.columns([1.1, 1])
with c1:
    st.markdown("##### Ranked causes")
    st.dataframe(pd.DataFrame([{
        "Rank": c["rank"], "Service": c["component"], "Score": c["score"],
        "Earliest": c["factors"]["earliest"], "Upstream": c["factors"]["upstream"],
        "Severity": c["factors"]["severity"], "Impact": c["factors"]["impact"],
        "Where": f'{c["location"].get("kind")} {c["location"].get("value", "")}'.strip(),
        "Abnormal lines": c["abnormal_lines"]} for c in i["root_causes"]]),
        hide_index=True, width="stretch")
    st.caption("Score = 0.35 earliest + 0.25 upstream + 0.20 severity + 0.20 impact, each 0 to 1.")
with c2:
    st.markdown("##### Timeline")
    st.dataframe(pd.DataFrame([{"Time": pd.Timestamp(t["ts"]), "What": t.get("kind"), "Service": t.get("component"),
                                "Where": t.get("where"), "Level": t.get("level")} for t in i["timeline"]]),
                 hide_index=True, width="stretch",
                 column_config={"Time": st.column_config.DatetimeColumn(format="YYYY-MM-DD HH:mm:ss")})

st.markdown("##### Evidence")
lines = data.events_by_ids(ds, i["evidence_event_ids"])
if lines.empty:
    st.caption("No log lines cited: only a statistical signal, no warning or error lines.")
else:
    ui.log_block(lines)
try:
    acts = data.recommendations(ds)
    acts = acts[acts["incident_id"] == pick]
except data.DataUnavailable:
    acts = pd.DataFrame()
if len(acts):
    st.markdown("##### Recommended actions for this incident")
    for a in acts[acts["rank"] == 1].itertuples():
        ui.md(f'{ui.sev(a.priority)} <b>{ui.esc(a.action)}</b> <span class="lp-id">{ui.esc(a.target)}</span>')
    if st.button("Open in Recommended actions", key=f"ra_{ds}"):
        ui.go("views/actions.py", **{f"ai_{ds}": pick})
