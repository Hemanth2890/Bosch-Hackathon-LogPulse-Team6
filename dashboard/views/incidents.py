"""Incidents: the labelled failures in the record and what the Agent saw around each one.

Incidents here come from ground-truth labels (schema `incidents`). Correlating anomalies into
incidents without labels (pipeline stage 8) is not built yet; when it is, its output belongs in
the contract as its own table and this page gains a second source.
"""
import altair as alt
import pandas as pd
import streamlit as st

import data
import ui

ds = ui.dataset()
st.title("Incidents")
try:
    inc, an, s, ew = data.incident_outcomes(ds), data.anomalies(ds), data.summary(ds), data.early_warnings(ds)
except data.DataUnavailable as e:
    ui.unavailable(e)
    st.stop()

if inc.empty:
    ui.empty("No labelled incidents", f"{ui.ds_name(ds)} has no ground-truth labels to build incidents from, and "
             "anomaly correlation is not built yet. Anomalies are on the Anomalies page.")
    st.stop()

counts = inc["outcome"].value_counts()
ui.md(f'<p class="lp-sub">{len(inc):,} incidents built from ground-truth labels. For each one: whether an Agent '
      f'anomaly overlapped it or the {ui.dur(s["lookback_s"])} before it, and how early.</p>')
il = s["evaluation"].get("incident_level", {})
ui.stats([("caught early", ui.num(int(counts.get("early", 0)))), ("detected", ui.num(int(counts.get("detected", 0)))),
          ("missed", ui.num(int(counts.get("missed", 0)))),
          ("median lead when early", ui.dur(inc["lead_s"].median())),
          *([("early by chance", f"{il['early_chance_pct']:.0f}%")] if il.get("early_chance_pct") is not None else [])])
if il.get("early_chance_pct") is not None:
    st.caption(f"Early by chance: how often a random moment already has an anomaly in the window before it. "
               f"Caught early ({il['early_pct']}%) means little unless it is clearly above this.")

inc = inc.merge(ew[["incident_id", "warning_anomaly_id", "lead_min", "type"]], on="incident_id", how="left")     if not ew.empty else inc.assign(warning_anomaly_id=None, lead_min=None, type=None)
esum = s.get("early_warnings", {})
if esum.get("incidents"):
    st.subheader("Early warnings")
    ui.early_warning_verdict(esum)
    sig = s["early_signals"]
    mp = [m for m in sig.get("metric_precursors", []) if m.get("ratio") is not None]
    tp = sig.get("template_precursors", [])
    if mp or tp:
        with st.expander("What tends to come before failures"):
            st.caption(f"Measured by the Agent over {sig.get('onsets')} failure onsets, looking back "
                       f"{ui.dur(pd.Timedelta(sig['lookback']).total_seconds()) if sig.get('lookback') else 'a few windows'}. "
                       "Historical association, not a forecast.")
            if mp:
                st.markdown("##### Metrics before failures, against normal windows")
                top = max(m["ratio"] for m in mp) or 1
                ui.hbars([(ui.esc(m["metric"]), f'{m["ratio"]}x', m["ratio"] / top,
                           ui.INK if m.get("elevated") else "#bcc5d3") for m in sorted(mp, key=lambda m: -m["ratio"])],
                         label_w=150)
                st.caption("Ratio of the mean in the look-back before a failure to the mean in quiet windows. Dark: the "
                           "Agent counts it as a warning sign (high and still rising). A high ratio that is not "
                           "rising was already high earlier, so it is background, not a warning.")
            if tp:
                t = pd.DataFrame(tp)
                st.markdown("##### Message types seen before failures")
                st.dataframe(pd.DataFrame({
                    "Message type": t["template"].str.slice(0, 120), "Service": t["service"],
                    "Before failures": t["precedes_pct"].astype(str) + "%", "Usually": t["baseline_pct"].astype(str) + "%",
                    "Lift": t["lift"], "Median lead": t["median_lead_s"].map(ui.dur),
                    "Is itself a failure line": t["is_failure_template"].map({True: "Yes", False: "No"}),
                }), hide_index=True, width="stretch",
                    column_config={"Message type": st.column_config.TextColumn(width="large")})

f1, f2 = st.columns([2, 3])
which = f1.segmented_control("Outcome", ["early", "detected", "missed"], selection_mode="multi",
                             default=["early", "detected", "missed"], format_func=lambda o: ui.OUTCOME[o][2],
                             key=f"io_{ds}")
types = sorted(inc["label_type"].dropna().unique())
lt = f2.multiselect("Alert type", types, key=f"it_{ds}", placeholder="All alert types") if types else []
v = inc[inc["outcome"].isin(which or ["early", "detected", "missed"])]
if lt:
    v = v[v["label_type"].isin(lt)]
v = v.sort_values("start", ascending=False).reset_index(drop=True)
if v.empty:
    st.info("No incidents match these filters.")
    st.stop()

table = pd.DataFrame({
    "Start": v["start"], "Outcome": v["outcome"].map(lambda o: ui.OUTCOME[o][2]),
    "Lead": v["lead_s"].map(ui.dur), "Lasted": [ui.dur((e - b).total_seconds()) for b, e in zip(v["start"], v["end"])],
    "Alert type": v["label_type"].fillna("—"), "Labelled lines": v["n_events"],
    "Anomalies": v["anomaly_ids"].map(len), "Strongest": v["top_severity"].fillna("—"),
    "Anomaly before it": [f"{ui.WARNING[t][2]}, {m:.0f} min" if isinstance(t, str) else "—"
                          for t, m in zip(v["type"], v["lead_min"])],
    "ID": v["incident_id"],
})
sel = st.dataframe(table, hide_index=True, width="stretch", height=min(380, 40 + 35 * len(table)),
                   on_select="rerun", selection_mode="single-row", key=f"itab_{ds}_{len(v)}",
                   column_config={"Start": st.column_config.DatetimeColumn(format="YYYY-MM-DD HH:mm")})

st.caption("Lead: how far ahead of the incident the first matching anomaly started (look-back "
           f"{ui.dur(s['lookback_s'])}). Anomaly before it: the Agent's early-warning check, which looks up to "
           f"{ui.dur(pd.Timedelta(esum['horizon']).total_seconds()) if esum.get('horizon') else 'an hour'} ahead and "
           "says whether that anomaly was a precursor or an earlier failure.")

want = st.session_state.pop("incident_id", None)
if sel.selection.rows:
    g = v.iloc[sel.selection.rows[0]].to_dict()
elif want in set(inc["incident_id"]):
    g = inc[inc["incident_id"] == want].iloc[0].to_dict()
else:
    st.caption("Select an incident to see its timeline and evidence.")
    st.stop()

st.divider()
ui.md(f'{ui.outcome(g["outcome"])} <span class="lp-id">{g["incident_id"]}</span>')
st.subheader(f"{g['label_type'] or 'Labelled'} incident, {ui.ts(g['start'])}")
lead = f", first anomaly {ui.dur(g['lead_s'])} before it" if g["lead_s"] and not pd.isna(g["lead_s"]) else ""
ui.md(f'<p class="lp-sub">{g["n_events"]:,} labelled lines over {ui.dur((g["end"] - g["start"]).total_seconds())}'
      f'{lead}.</p>')

if isinstance(g.get("type"), str):
    note = ("came while the system still looked healthy" if g["type"] == "precursor"
            else "is itself an earlier labelled failure on the same system")
    c1, c2 = st.columns([6, 1.3], vertical_alignment="center")
    c1.markdown(f"{ui.warning(g['type'])} Anomaly <span class='lp-id'>{g['warning_anomaly_id']}</span> started "
                f"{g['lead_min']:.0f} min before this incident and {note}.", unsafe_allow_html=True)
    if c2.button("Investigate", key=f"warn_{g['warning_anomaly_id']}", type="tertiary"):
        ui.go("views/investigate.py", investigate_id=g["warning_anomaly_id"])

m = an[an["anomaly_id"].isin(g["anomaly_ids"])].sort_values("start")
lb = pd.Timedelta(seconds=s["lookback_s"])
lo = min([g["start"] - lb] + m["start"].tolist())
hi = max([g["end"]] + m["end"].tolist())
pad = max((hi - lo) * 0.08, pd.Timedelta(minutes=5))
rows = [{"lane": "Labelled incident", "t": g["start"], "t2": max(g["end"], g["start"] + pd.Timedelta(seconds=30)),
         "what": g["incident_id"], "sev": "truth"}]
rows += [{"lane": r.anomaly_id, "t": r.start, "t2": r.end, "what": r.explanation, "sev": r.severity} for r in m.itertuples()]
tl = pd.DataFrame(rows)
colors = alt.Scale(domain=["truth"] + ui.SEV_ORDER, range=["#0e7a5f"] + [ui.SEV[x][0] for x in ui.SEV_ORDER])
look = alt.Chart(pd.DataFrame({"t": [g["start"] - lb], "t2": [g["start"]]})).mark_rect(color="#e1f3ed", opacity=0.6
                                                                                         ).encode(x="t:T", x2="t2:T")
bars = alt.Chart(tl).mark_bar(height=12, cornerRadius=2).encode(
    x=alt.X("t:T", title=None, scale=alt.Scale(domain=[lo - pad, hi + pad]),
            axis=alt.Axis(grid=False, labelColor=ui.MUTED, format="%b %d %H:%M", labelOverlap=True)),
    x2="t2:T", y=alt.Y("lane:N", title=None, sort=None, axis=alt.Axis(labelColor=ui.INK2, ticks=False, domain=False)),
    color=alt.Color("sev:N", scale=colors, legend=None),
    tooltip=[alt.Tooltip("lane:N", title="Item"), alt.Tooltip("t:T", title="Start", format="%Y-%m-%d %H:%M:%S"),
             alt.Tooltip("t2:T", title="End", format="%Y-%m-%d %H:%M:%S"), alt.Tooltip("what:N", title="Detail")])
st.altair_chart((look + bars).properties(height=36 + 24 * len(tl)).configure_view(stroke=None).configure(font="Archivo"),
                width="stretch")
st.caption("Green bar: the labelled incident; pale green: the look-back window in which a detection still counts. "
           "Other bars: Agent anomalies, by severity.")

left, right = st.columns([3, 2], gap="large")
with left:
    st.markdown("##### What the Agent reported")
    if m.empty:
        st.caption("No anomaly overlapped this incident or its look-back window. This is a missed incident.")
    for r in m.itertuples():
        c1, c2 = st.columns([6, 1.3], vertical_alignment="center")
        c1.markdown(f"{ui.sev(r.severity)} <span class='lp-id'>{r.anomaly_id}</span> "
                    f"<span class='lp-note'>{ui.ts(r.start)}</span><br>{ui.esc(r.explanation)}", unsafe_allow_html=True)
        if c2.button("Investigate", key=f"inv_{r.anomaly_id}", type="tertiary"):
            ui.go("views/investigate.py", investigate_id=r.anomaly_id)
with right:
    st.markdown("##### Affected, from the labelled lines")
    ui.kv([("Services", ui.esc(", ".join(g["services"][:6]) or "—")),
           ("Hosts", ui.esc(", ".join(g["hosts"][:6]) + (" and more" if len(g["hosts"]) > 6 else "") or "—")),
           ("Entities", ui.esc(", ".join(g["entity_ids"][:4]) or "—"))])
    st.caption("Root-cause hypotheses and recommended actions need the correlation stage or a conversational "
               "Agent; neither produces output yet, so none are shown.")

if len(m):
    st.markdown("##### Evidence lines from these anomalies")
    ids = list(dict.fromkeys(i for x in m["evidence_event_ids"] for i in x))
    ev = data.events_by_ids(ds, ids)
    ui.log_block(ev.sort_values("ts"), highlight=ev["event_id"])
