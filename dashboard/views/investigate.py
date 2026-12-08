"""Investigation workspace: everything the Agent established about one anomaly, laid out the way
an engineer works through it, with every statement tied to log lines.

Facts come from the published Agent outputs. Nothing on this page is generated. If a
conversational Agent service is configured (LOGPULSE_ADVISOR_URL, contract in docs/API.md),
an "Ask the Agent" panel appears; its answers are shown as the Agent's, with their evidence.
"""
import pandas as pd
import streamlit as st

import data
import ui

ds = ui.dataset()
st.title("Investigation")
try:
    an, s, gt = data.anomalies(ds), data.summary(ds), data.ground_truth(ds)
except data.DataUnavailable as e:
    ui.unavailable(e)
    st.stop()

if an.empty:
    ui.empty("Nothing to investigate", "The Agent reported no anomalies for this dataset.")
    st.stop()

ids = an["anomaly_id"].tolist()
want = st.session_state.pop("investigate_id", None)
if want in ids:
    st.session_state[f"inv_pick_{ds}"] = want
order = an.assign(_r=an["severity"].map({"High": 0, "Medium": 1, "Low": 2})).sort_values(["_r", "start"],
                                                                                        ascending=[True, False])
label = {r.anomaly_id: f"{r.anomaly_id}  {r.severity}  {ui.ts(r.start)}  {r.explanation[:70]}" for r in order.itertuples()}
pick = st.selectbox("Anomaly", order["anomaly_id"].tolist(), format_func=label.get, key=f"inv_pick_{ds}")
a = an[an["anomaly_id"] == pick].iloc[0].to_dict()
ev = data.events_by_ids(ds, a["evidence_event_ids"])

# ---------------------------------------------------------------- 1 finding
ui.md(f'<div class="lp-section">{ui.sev(a["severity"])} <span class="lp-id">{a["anomaly_id"]}</span></div>')
st.subheader(a["explanation"])
ui.md(f'<p class="lp-sub">Between {ui.ts(a["start"], True)} and {ui.ts(a["end"], True)}, '
      f'{"across the whole system" if a["scope"] == "all" else a["scope"] + " " + ui.esc(a["scope_value"])}, found by {a["detector"].replace("+", " and ")}.</p>')

left, right = st.columns([3, 2], gap="large")
with left:
    # ------------------------------------------------------------ 2 evidence
    st.markdown("##### 1. What the logs show")
    if ev.empty:
        st.caption("The Agent attached no evidence lines.")
    else:
        st.caption(f"{len(ev)} lines the Agent chose as evidence: the most severe, rarest line of each message type "
                   "in the span. Expand one to read its neighbours.")
        ui.log_block(ev, highlight=ev["event_id"])
        with st.expander("Context around each evidence line"):
            for eid in ev["event_id"]:
                ui.log_block(data.context(ds, eid, 4), highlight=[eid])

    # ------------------------------------------------------------ 3 signals
    st.markdown("##### 2. Which signals moved")
    ui.bullets(a["reasons"])

    # ------------------------------------------------------------ 4 before
    st.markdown("##### 3. What came before")
    prior = an[(an["start"] < a["start"]) & (an["start"] >= a["start"] - pd.Timedelta(hours=6))].sort_values("start")
    if prior.empty:
        st.caption("No other anomaly in the 6 hours before.")
    else:
        st.caption(f"{len(prior)} anomalies in the 6 hours before:")
        for r in prior.tail(6).itertuples():
            ui.md(f'{ui.sev(r.severity)} <span class="lp-note">{ui.ts(r.start)}</span> {ui.esc(r.explanation)}')
    pre = [p for p in s["early_signals"]["template_precursors"] if not p["is_failure_template"]][:4]
    if pre:
        st.caption("Message types that tend to precede failures in this dataset (across all failures, "
                   "not specific to this anomaly):")
        ui.bullets(f"{p['template'][:110]} (before {p['precedes_pct']}% of failures, {p['lift']}x usual)" for p in pre)

with right:
    # ------------------------------------------------------------ 5 severity
    st.markdown("##### Severity reasoning")
    ui.bullets(a["severity_breakdown"])
    # ------------------------------------------------------------ 6 scope
    st.markdown("##### Blast radius")
    ui.kv([(k, ui.esc(", ".join(f"{x} ({n})" for x, n in list(a[c].items())[:5]) or "—"))
           for k, c in (("Services", "services"), ("Hosts or entities", "hosts"), ("Racks", "racks"))])
    # ------------------------------------------------------------ 7 truth
    st.markdown("##### Ground truth")
    if not s["evaluation"]["available"]:
        st.caption("No labels for this dataset.")
    elif isinstance(a["gt_incident"], str):            # None becomes NaN in a mixed column, and NaN is truthy
        g = gt[gt["incident_id"] == a["gt_incident"]].iloc[0]
        rel = "after" if a["start"] < g["start"] else "before"
        gap = abs((g["start"] - a["start"]).total_seconds())
        st.markdown(f"Confirmed by labels: overlaps **{g['incident_id']}** ({g['label_type'] or 'labelled'}), "
                    f"which began {ui.dur(gap)} {rel} this anomaly started.")
    else:
        st.markdown("No labelled incident overlaps it. Treat it as unconfirmed: it may be a false alarm, "
                    "or a problem the labels do not cover.")
    warned = data.early_warnings(ds)
    warned = warned[warned["warning_anomaly_id"] == a["anomaly_id"]]
    for w in warned.itertuples():
        kind = ("while the system still looked healthy" if w.type == "precursor"
                else "and is itself an earlier labelled failure")
        st.markdown(f"Started **{w.lead_min:.0f} min before** labelled incident **{w.incident_id}** {kind}.")
    if len(warned) and s.get("early_warnings", {}).get("verdict", "").startswith("precursor alerts are NOT"):
        st.caption("In this dataset such alerts do not beat chance, so do not read this as a reliable warning.")
    # ------------------------------------------------------------ 8 open questions
    st.markdown("##### Not established")
    st.caption("The Agent does not determine root cause or recommend actions. Those need the correlation stage or "
               "a conversational Agent.")

    notes = [f"# {a['anomaly_id']} ({a['severity']})", "", a["explanation"], "",
             f"- Window: {ui.ts(a['start'], True)} to {ui.ts(a['end'], True)}",
             f"- Detector: {a['detector']}", f"- Labelled incident: {a['gt_incident'] or 'none'}",
             *[f"- Came {w.lead_min:.0f} min before {w.incident_id} ({w.type.replace('_', ' ')})" for w in warned.itertuples()],
             "",
             "## Signals", *[f"- {r}" for r in a["reasons"]], "", "## Severity", *[f"- {r}" for r in a["severity_breakdown"]],
             "", "## Evidence", *[f"- `{r.event_id}` {r.raw}" for r in ev.itertuples()]]
    st.download_button("Download as Markdown", "\n".join(notes), file_name=f"{a['anomaly_id']}.md",
                       icon=":material/download:", width="stretch")

# ---------------------------------------------------------------- conversational Agent, when one exists
url = data.advisor_url()
if url:
    st.divider()
    st.markdown("##### Ask the Agent")
    hist = st.session_state.setdefault(f"chat_{ds}_{pick}", [])
    for h in hist:
        with st.chat_message("user"):
            st.markdown(h["q"])
        with st.chat_message("assistant", avatar=":material/plagiarism:"):
            r = h["r"]
            if r.get("placeholder"):
                st.caption("The Agent marked this answer as a placeholder.")
            st.markdown(r.get("answer", ""))
            for f in r.get("facts", []):
                st.markdown(f"- {f['text']}  `{', '.join(f.get('event_ids', [])[:3])}`")
            for hy in r.get("hypotheses", []):
                st.markdown(f"- Hypothesis ({hy.get('confidence', 'low')} confidence): {hy['text']}")
            for rec in r.get("recommendations", []):
                st.markdown(f"- {rec.get('priority', '')} action: {rec['action']}. {rec.get('rationale', '')}")
            if r.get("uncertainty"):
                st.caption(r["uncertainty"])
    q = st.chat_input(f"Ask about {pick}")
    if q:
        try:
            with st.spinner("Asking the Agent"):
                hist.append({"q": q, "r": data.ask_agent(ds, q, anomaly_id=pick)})
            st.rerun()
        except data.AdvisorError as e:
            st.error(str(e))
