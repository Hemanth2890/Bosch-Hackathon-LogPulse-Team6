"""Overview: what this record looks like, what the Agent found, and how that compares with labels."""
import pandas as pd
import streamlit as st

import data
import ui

ds = ui.dataset()
try:
    s = data.summary(ds)
    win, an, gt = data.windows(ds), data.anomalies(ds), data.ground_truth(ds)
except data.DataUnavailable as e:
    ui.unavailable(e)
    st.stop()

d, ev = s["detection"], s["evaluation"]
st.title(ui.ds_name(ds))
t0, t1 = pd.Timestamp(s["start"]), pd.Timestamp(s["end"])
last = an[an["start"] >= t1 - pd.Timedelta(days=1)]
last_high = int((last["severity"] == "High").sum())
state = (f"In the final 24 hours of the record the Agent raised {len(last)} anomalies, {last_high} of them high severity."
         if len(last) else "The Agent raised no anomalies in the final 24 hours of the record.")
ui.md(f'<p class="lp-sub">{ui.esc(data.DATASETS[ds]["domain"])} from {ui.day(t0)} to {ui.day(t1)} '
      f'({ui.dur((t1 - t0).total_seconds())}). {state}</p>')

ui.stats([
    ("log lines", ui.num(s["events_total"])),
    ("error and fatal lines", ui.num(int(win["n_error"].sum()))),
    ("message types", ui.num(s["n_templates"])),
    (f"{s['window']} windows", ui.num(d["windows"])),
    ("anomalies", ui.num(d["anomalies"])),
    ("labelled incidents", ui.num(d["ground_truth_incidents"])),
])

st.subheader("Activity and detections")
st.altair_chart(ui.activity_strip(win, an, gt), width="stretch")
st.caption("Top: lines per time bin, error and fatal lines in dark. Below: when each Agent anomaly started, "
           "and when each labelled incident started. Hover any mark.")

left, right = st.columns([3, 2], gap="large")
with left:
    st.subheader("Detection against the labels")
    il = ev.get("incident_level")
    if not ev["available"] or not il:
        st.caption("No labels for this dataset, so accuracy is not claimed.")
    else:
        hi = ev.get("incident_level_high", {})
        rows = pd.DataFrame({
            "": ["All anomalies", "High severity only"],
            "Incidents caught": [f"{il['detected_pct']:.0f}%", f"{hi.get('detected_pct', 0):.0f}%"],
            "Caught early": [f"{il['early_pct']:.0f}%", f"{hi.get('early_pct', 0):.0f}%"],
            "Median lead": [f"{il['median_lead_min']} min" if il.get("median_lead_min") else "—",
                            f"{hi['median_lead_min']} min" if hi.get("median_lead_min") else "—"],
            "Precision": [f"{il['precision']:.2f}" if il.get("precision") is not None else "—",
                          f"{hi['precision']:.2f}" if hi.get("precision") is not None else "—"],
            "False alarms / day": [il["false_alarms_per_day"], hi.get("false_alarms_per_day", "—")],
        })
        st.dataframe(rows, hide_index=True, width="stretch")
        st.caption(f"Against {il['ground_truth']} labelled incidents. An incident counts as caught when an anomaly "
                   f"overlaps it or the {ui.dur(data.lookback(ds).total_seconds())} before it; early means the anomaly "
                   "started at least one window before the incident. Scored on the same period the detectors ran on.")
        if "entity_level" in ev:
            e = ev["entity_level"]
            st.caption(f"Per VM: {e['flagged']} flagged, {e['positives']} faulty; precision {e['precision']:.2f}, "
                       f"recall {e['recall']:.2f}.")

with right:
    st.subheader("Severity")
    counts = an["severity"].value_counts()
    for sv in ui.SEV_ORDER:
        n = int(counts.get(sv, 0))
        share = n / max(len(an), 1)
        ui.md(f'<div style="display:grid;grid-template-columns:72px 1fr 52px;align-items:center;gap:10px;margin:5px 0">'
              f'{ui.sev(sv)}<div style="height:8px;background:{ui.WELL};border-radius:2px">'
              f'<div style="height:8px;width:{share * 100:.1f}%;background:{ui.SEV[sv][0]};border-radius:2px"></div></div>'
              f'<b style="text-align:right;font-variant-numeric:tabular-nums">{n:,}</b></div>')
    rows = [(k.capitalize(), ", ".join(v[:4])) for k, v in s["most_affected"].items() if v]
    if rows:
        st.subheader("Most often involved")
        st.caption("In Medium and High anomalies.")
        ui.kv([(k, ui.esc(v)) for k, v in rows])

st.subheader("Latest anomalies")
for a in an.head(6).to_dict("records"):
    c1, c2 = st.columns([6, 1], vertical_alignment="center")
    with c1:
        gt_txt = f" Matches labelled incident {a['gt_incident']}." if a["gt_incident"] else ""
        ui.md(f'{ui.sev(a["severity"])} <span class="lp-id">{a["anomaly_id"]}</span> '
              f'<span class="lp-note">{ui.ts(a["start"])}, {a["detector"].replace("+", " + ")}</span><br>'
              f'{ui.esc(a["explanation"])}<span class="lp-note">{ui.esc(gt_txt)}</span>')
    if c2.button("Investigate", key=f"ov_{a['anomaly_id']}", type="tertiary"):
        ui.go("views/advisor.py", investigate_id=a["anomaly_id"])

new = win.set_index("window_start")["n_new_templates"] if "n_new_templates" in win else pd.Series(dtype=float)
if new.sum():
    st.subheader("New message types")
    st.caption("Message templates seen for the first time, per day. Bursts usually mean a change in software, "
               "configuration or failure mode.")
    daily = new.resample("1D" if (t1 - t0) > pd.Timedelta(days=4) else "1h").sum().rename("new").reset_index()
    st.bar_chart(daily, x="window_start", y="new", height=140, x_label="", y_label="", color=ui.INK2)
