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
base = s.get("baselines", {})
typical = []
if base.get("events_per_window_median"):
    typical.append(f"A typical {s['window']} window holds {ui.num(int(base['events_per_window_median']))} lines")
if base.get("latency_p50_ms") is not None:
    typical.append(f"median request latency is {base['latency_p50_ms']:,.0f} ms (p95 {base['latency_p95_ms']:,.0f} ms)")
if base.get("busiest_window"):
    typical.append(f"the busiest window starts {ui.ts(base['busiest_window'])}")
typical = "; ".join(typical)
typical = (" " + typical[0].upper() + typical[1:] + ".") if typical else ""
ui.md(f'<p class="lp-sub">{ui.esc(data.DATASETS[ds]["domain"])} from {ui.day(t0)} to {ui.day(t1)} '
      f'({ui.dur((t1 - t0).total_seconds())}). {state}{ui.esc(typical)}</p>')

ov = s.get("overview", {})
lv = ov.get("levels", {})
ui.stats([
    ("log lines", ui.num(s["events_total"])),
    ("error and fatal lines", ui.num(lv.get("ERROR", 0) + lv.get("FATAL", 0) if lv else int(win["n_error"].sum()))),
    ("message types", ui.num(s["n_templates"])),
    *([("hosts", ui.num(ov["hosts"]))] if ov.get("hosts") else []),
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
        if il.get("early_chance_pct") is not None:
            rows.insert(3, "Early by chance", [f"{il['early_chance_pct']:.0f}%", f"{hi.get('early_chance_pct', 0):.0f}%"])
        st.dataframe(rows, hide_index=True, width="stretch")
        st.caption(f"Against {il['ground_truth']} labelled incidents. An incident counts as caught when an anomaly "
                   f"overlaps it or the {ui.dur(data.lookback(ds).total_seconds())} before it; early means the anomaly "
                   "started at least one window before the incident. Scored on the same period the detectors ran on.")
        if ev.get("precision_by_severity"):
            pbs = ev["precision_by_severity"]
            st.markdown("##### How often each severity matches a labelled incident")
            ui.hbars([(ui.sev(k), f"{pbs[k] * 100:.0f}%", pbs[k], ui.SEV[k][0]) for k in ui.SEV_ORDER if k in pbs],
                     label_w=80)
            st.caption("Precision per severity: the share of the Agent's anomalies at that level that overlap a "
                       "labelled incident. The severity points are meaningful when High is clearly above Low.")
        if "entity_level" in ev:
            e = ev["entity_level"]
            st.caption(f"Per VM: {e['flagged']} flagged, {e['positives']} faulty; precision {e['precision']:.2f}, "
                       f"recall {e['recall']:.2f}.")
        if ev.get("window_level"):
            with st.expander("Per window, before and after the false-alarm gate"):
                wl = ev["window_level"]
                names = {"any_flag": "Any detector flagged the window", "incident_gate": "Kept by the false-alarm gate"}
                st.dataframe(pd.DataFrame([{"": names.get(k, k), "Windows flagged": v["flagged"],
                                            "Labelled windows": v["positives"], "Precision": v["precision"],
                                            "Recall": v["recall"], "F1": v["f1"]} for k, v in wl.items()]),
                             hide_index=True, width="stretch")
                st.caption("A window is labelled when it contains a labelled anomalous line. The gate trades a "
                           "little recall for much higher precision.")
        ui.early_warning_verdict(s.get("early_warnings", {}))

with right:
    if d.get("flagged_windows") is not None:
        st.subheader("From windows to anomalies")
        steps = [("Windows", d["windows"]), ("Flagged by a detector", d["flagged_windows"]),
                 ("Kept by the false-alarm gate", d.get("incident_windows")), ("Anomalies (merged spans)", d["anomalies"])]
        steps = [(k, v) for k, v in steps if v is not None]
        ui.hbars([(ui.esc(k), ui.num(v), v / max(d["windows"], 1) if i else 1, ui.INK if i == len(steps) - 1 else ui.INK2)
                  for i, (k, v) in enumerate(steps)], label_w=190)
        st.caption("Consecutive kept windows, and slow VM lifecycles, become one anomaly each. Bars are to scale.")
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

if lv or ov.get("services"):
    st.subheader("What the log contains")
    c1, c2 = st.columns(2, gap="large")
    total = max(s["events_total"], 1)
    lvl_color = {"FATAL": ui.SEV["High"][0], "ERROR": ui.SEV["High"][0], "WARN": ui.SEV["Medium"][0]}
    if lv:
        with c1:
            st.markdown("##### Lines by level")
            ui.hbars([(ui.esc(k), ui.num(v), v / total, lvl_color.get(k, ui.INK2))
                      for k, v in sorted(lv.items(), key=lambda kv: -kv[1])], label_w=70)
    if ov.get("services"):
        with c2:
            st.markdown("##### Lines by service")
            sv = sorted(ov["services"].items(), key=lambda kv: -kv[1])[:8]
            ui.hbars([(ui.esc(k), ui.num(v), v / total, ui.INK2) for k, v in sv], label_w=120)
    if ov.get("labelled_events") is not None:
        st.caption(f"{ui.num(ov['labelled_events'])} lines carry a ground-truth label; "
                   f"{ui.num(ov.get('anomalous_events', 0))} of them are marked anomalous.")

st.subheader("Latest anomalies")
for a in an.head(6).to_dict("records"):
    c1, c2 = st.columns([6, 1], vertical_alignment="center")
    with c1:
        gt_txt = f" Matches labelled incident {a['gt_incident']}." if a["gt_incident"] else ""
        ui.md(f'{ui.sev(a["severity"])} <span class="lp-id">{a["anomaly_id"]}</span> '
              f'<span class="lp-note">{ui.ts(a["start"])}, {a["detector"].replace("+", " + ")}</span><br>'
              f'{ui.esc(a["explanation"])}<span class="lp-note">{ui.esc(gt_txt)}</span>')
    if c2.button("Investigate", key=f"ov_{a['anomaly_id']}", type="tertiary"):
        ui.go("views/investigate.py", investigate_id=a["anomaly_id"])

new = win.set_index("window_start")["n_new_templates"] if "n_new_templates" in win else pd.Series(dtype=float)
if new.sum():
    st.subheader("New message types")
    st.caption("Message templates seen for the first time, per day. Bursts usually mean a change in software, "
               "configuration or failure mode.")
    daily = new.resample("1D" if (t1 - t0) > pd.Timedelta(days=4) else "1h").sum().rename("new").reset_index()
    st.bar_chart(daily, x="window_start", y="new", height=140, x_label="", y_label="", color=ui.INK2)

ent = data.entities(ds)
if not ent.empty:
    st.subheader("VM lifecycles")
    phases = [c[2:-2] for c in ent.columns if c.startswith("f_") and c.endswith("_s") and c != "f_lifetime_s"]
    faulty = ent["label"].fillna(0).astype(int) == 1
    ui.md(f'<p class="lp-sub">{len(ent):,} VMs followed from create to delete; {int(faulty.sum())} are labelled faulty. '
          'The Agent times each lifecycle phase and flags a VM whose phase is far slower than the others '
          f'(duration z-score at least {data.manifest(ds)["agent_settings"].get("duration_z_threshold", "the threshold")}).</p>')
    if phases:
        med = {p: ent[f"f_{p}_s"].median() for p in phases}
        ui.kv([(p.replace("_", " ").capitalize(), f"median {ui.dur(med[p])}") for p in phases])
    zc = [f"f_{p}_z" for p in phases if f"f_{p}_z" in ent]
    if zc:
        t = ent.assign(_z=ent[zc].max(axis=1)).sort_values("_z", ascending=False).head(10)
        st.markdown("##### Slowest VMs")
        st.dataframe(pd.DataFrame({
            "VM": t["entity_id"], "Started": t["first_ts"],
            "Lifetime": t["f_lifetime_s"].map(ui.dur) if "f_lifetime_s" in t else "—",
            **{p.replace("_", " ").capitalize(): t[f"f_{p}_s"].map(ui.dur) for p in phases},
            "Highest z": t["_z"].round(1), "Labelled": t["label"].fillna(0).astype(int).map({1: "Faulty", 0: "—"}),
        }), hide_index=True, width="stretch",
            column_config={"Started": st.column_config.DatetimeColumn(format="YYYY-MM-DD HH:mm")})
        st.caption("Highest z: the largest duration z-score across the phases. Labelled: from the dataset's ground truth.")
