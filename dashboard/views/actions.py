"""Recommended actions: what the Recommendation agent says to do first, where, how sure it is, and why."""
import pandas as pd
import streamlit as st

import data
import ui

ds = ui.dataset()
st.title("Recommended actions")
try:
    rec = data.recommendations(ds)
except data.DataUnavailable as e:
    ui.unavailable(e)
    st.stop()
rep = data.agent_reports(ds).get("recommendation", {})
c, ev = rep.get("counts", {}), rep.get("evaluation", {})

ui.md('<p class="lp-sub">For each anomaly the Recommendation agent reads the log lines behind it, matches them against '
      'its playbook of known faults, and gives up to 3 ranked actions with a target, a confidence and the usual '
      'recovery time. Actions that change the system need a human to approve them. Labels are used only to score '
      'the result, on the last 40% of the record.</p>')
first = rec[rec["rank"] == 1]
ui.stats([("actions", ui.num(len(rec))), ("High-priority first actions", ui.num(int((first["priority"] == "High").sum()))),
          ("need approval", ui.num(int(rec["approval_required"].sum()))),
          ("linked to a root-cause incident", ui.num(int(first["incident_id"].notna().sum()))),
          ("cited log lines", ui.num((rep.get("evidence_check") or {}).get("cited")))])

d = ev.get("diagnosis") or {}
if "top1_accuracy" in d:
    parts = [f"Fault type right for <strong>{d['top1_accuracy']:.0%}</strong> of {d['with_known_category']} anomalies on real "
             f"failures; always guessing the commonest fault ({ui.esc(d['baseline_majority_category'])}) gives "
             f"{d['baseline_accuracy']:.0%}."]
    r = ev.get("recovery") or {}
    if r:
        parts.append(f"Recovery estimate off by about {r['median_error_x']}x, against {r['baseline_median_error_x']}x "
                     "for the overall median.")
    cf = (ev.get("confidence") or {}).get("auc_real_vs_false_alarm")
    if cf is not None:
        parts.append(f"Confidence separates real failures from false alarms with AUC {cf} (0.5 = chance).")
    p = ev.get("priority") or {}
    if p.get("High", {}).get("share_real") is not None:
        parts.append(f"{p['High']['share_real']:.0%} of High-priority first actions were real failures "
                     f"(all: {p['all']['share_real']:.0%}).")
    ui.verdict("Against the labels", " ".join(parts), "good")
else:
    ui.verdict("Against the labels", ui.esc(d.get("note", "No labelled failures in the scored period: accuracy is not claimed.")))
notes = (rep.get("inputs") or {}).get("notes") or []
if notes:
    st.caption("Inputs: " + "; ".join(notes))
ui.definition_of_done(rep, "playbooks/recommendation.md")

f1, f2, f3, f4 = st.columns([1.3, 1.3, 1.5, 1])
pri = f1.segmented_control("Priority", ui.SEV_ORDER, selection_mode="multi", default=ui.SEV_ORDER, key=f"ap_{ds}")
typ = f2.multiselect("Action type", sorted(rec["action_type"].unique()), key=f"at_{ds}", placeholder="All")
cat = f3.multiselect("Fault", sorted(rec["category"].unique()), key=f"ac_{ds}", placeholder="All faults")
only_first = f4.toggle("First action only", value=True, key=f"af_{ds}")
incident = st.session_state.get(f"ai_{ds}")
v = rec[rec["priority"].isin(pri or ui.SEV_ORDER)]
if typ:
    v = v[v["action_type"].isin(typ)]
if cat:
    v = v[v["category"].isin(cat)]
if only_first:
    v = v[v["rank"] == 1]
if incident:
    v = v[v["incident_id"] == incident]
    if st.button(f"Showing incident {incident} only. Show all", key=f"ax_{ds}"):
        st.session_state.pop(f"ai_{ds}", None)
        st.rerun()
v = v.sort_values(["priority_score", "as_of"], ascending=[False, False])
st.caption(f"{len(v):,} actions, most urgent first.")
st.dataframe(pd.DataFrame({
    "Priority": v["priority"], "Action": v["action"], "Target": v["target"], "Type": v["action_type"],
    "Approval": v["approval_required"].map({True: "needed", False: ""}), "Confidence": v["confidence"].round(2),
    "Recovery": v["expected_recovery_s"].map(ui.dur), "Fault": v["category"], "Incident": v["incident_id"].fillna("—"),
    "As of": v["as_of"], "Id": v["rec_id"]}),
    hide_index=True, width="stretch", height=320,
    column_config={"As of": st.column_config.DatetimeColumn(format="YYYY-MM-DD HH:mm"),
                   "Action": st.column_config.TextColumn(width="large")})

if v.empty:
    st.stop()
pick = st.selectbox("Open an action", v["rec_id"].tolist(), key=f"aa_{ds}")
a = v[v["rec_id"] == pick].iloc[0]
st.subheader(a["action"])
ui.md(f'{ui.sev(a["priority"])} {ui.esc(a["action_type"])}'
      + (" · <b>needs approval</b>" if a["approval_required"] else "")
      + f' · confidence {a["confidence"]:.2f} · fault <span class="lp-id">{ui.esc(a["category"])}</span>')
ui.kv([("Target", f'<span class="lp-id">{ui.esc(a["target"])}</span>'),
       ("Why", ui.esc(a["reason"])), ("Expected impact", ui.esc(a["expected_impact"])),
       ("Recovery", f'{ui.dur(a["expected_recovery_s"])} ({ui.esc(a["recovery_basis"])})'),
       ("Wrong if", ui.esc(a["invalidated_if"])),
       ("From", f'{ui.esc(a["source_kind"])} <span class="lp-id">{ui.esc(a["source_id"])}</span>'
                + (f' · incident <span class="lp-id">{ui.esc(a["incident_id"])}</span>' if pd.notna(a["incident_id"]) else ""))])
st.markdown("##### Evidence")
ui.log_block(data.events_by_ids(ds, a["evidence_event_ids"]))
others = rec[(rec["source_id"] == a["source_id"]) & (rec["rec_id"] != pick)].sort_values("rank")
if len(others):
    st.markdown("##### Other actions for the same alert")
    for o in others.itertuples():
        ui.md(f'{o.rank}. {ui.sev(o.priority)} {ui.esc(o.action)} <span class="lp-id">{ui.esc(o.target)}</span>')
