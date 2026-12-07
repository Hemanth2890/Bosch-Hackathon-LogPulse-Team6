"""Day 1 step 5: summarize and share insights -> summary.json + summary.md.
Top anomalies with evidence lines, affected services / hosts / racks, early signals,
evaluation, and the Day 2 hand-off paths. Facts only; accuracy only where labels exist."""
import json
from collections import Counter
from pathlib import Path

import pandas as pd
import pyarrow.parquet as pq


def fetch_raw(path: Path, ids: list[str]) -> dict[str, str]:
    want, out = set(ids), {}
    with pq.ParquetFile(path) as pf:
        for rg in range(pf.num_row_groups):
            eids = pf.read_row_group(rg, columns=["event_id"]).column(0).to_pylist()
            hit = [i for i, e in enumerate(eids) if e in want]
            if hit:
                for r in pf.read_row_group(rg, columns=["event_id", "raw"]).take(hit).to_pylist():
                    out[r["event_id"]] = r["raw"]
            if len(out) == len(want):
                break
    return out


def summarize(dataset, events_file, df, win, incs, signals, evaluation, gt, out_dir: Path, window: str) -> dict:
    top = incs[:10]
    raw = fetch_raw(events_file, [e for i in top for e in i["evidence_event_ids"]])
    affected = {k: Counter() for k in ("services", "hosts", "racks")}
    for i in incs:
        if i["severity"] in ("High", "Medium"):
            for k, f in (("services", "top_services"), ("hosts", "top_hosts"), ("racks", "top_racks")):
                affected[k].update({x: 1 for x in i[f]})
    lat = df["latency_ms"].dropna()
    s = {
        "dataset": dataset, "window": window,
        "overview": {"events": len(df), "start": str(df["ts"].iloc[0]), "end": str(df["ts"].iloc[-1]),
                     "services": df["service"].astype(str).value_counts().head(10).to_dict(),
                     "levels": df["level"].astype(str).value_counts().to_dict(), "templates": int(df["template_id"].nunique()),
                     "hosts": int(df["host"].nunique()), "labelled_events": int(df["_lab"].sum()),
                     "anomalous_events": int(df["_pos"].sum())},
        "baselines": {"events_per_window_median": float(win["n_events"].median()), "error_rate_median": float(win["error_rate"].median()),
                      "latency_p50_ms": round(float(lat.median()), 1) if len(lat) else None,
                      "latency_p95_ms": round(float(lat.quantile(0.95)), 1) if len(lat) else None,
                      "busiest_window": str(win.loc[win["n_events"].idxmax(), "window_start"])},
        "detection": {"windows": len(win), "flagged_windows": int(win["flag"].sum()), "incident_windows": int(win["incident"].sum()),
                      "anomalies": len(incs), "by_severity": dict(Counter(i["severity"] for i in incs)),
                      "ground_truth_incidents": int(len(gt))},
        "top_anomalies": [{"anomaly_id": i["anomaly_id"], "severity": i["severity"], "points": i["points"], "why_severity": i["breakdown"],
                           "start": str(i["start"]), "end": str(i["end"]), "signal": i["signal"], "detector": i["detector"],
                           "reasons": i["reasons"][:4], "services": i["top_services"], "hosts": i["top_hosts"], "racks": i["top_racks"],
                           "evidence": [{"event_id": e, "line": raw.get(e, "")[:300]} for e in i["evidence_event_ids"]]} for i in top],
        "most_affected": {k: dict(v.most_common(5)) for k, v in affected.items()},
        "early_signals": signals, "evaluation": evaluation,
        "day2_handoff": {t: str(out_dir / f"{t}.parquet") for t in ("windows", "entities", "incidents", "anomalies")
                         if (out_dir / f"{t}.parquet").exists()},
    }
    (out_dir / "summary.json").write_text(json.dumps(s, indent=2, default=str), encoding="utf-8")
    (out_dir / "summary.md").write_text(markdown(s), encoding="utf-8")
    return s


def markdown(s: dict) -> str:
    o, d, ev = s["overview"], s["detection"], s["evaluation"]
    L = [f"# {s['dataset']}: Log Analysis Agent summary", "",
         f"- {o['events']:,} events, {o['start']} to {o['end']}, {o['templates']} templates, {o['hosts']:,} hosts",
         f"- services: {o['services']}", f"- levels: {o['levels']}",
         f"- baselines: {s['baselines']}",
         f"- {d['windows']:,} windows ({s['window']}), {d['flagged_windows']} flagged, {d['incident_windows']} passed the gate, "
         f"{d['anomalies']} anomalies {d['by_severity']}", ""]
    if ev.get("ground_truth"):
        for k in ("incident_level", "incident_level_high", "precision_by_severity", "entity_level"):
            if k in ev:
                L.append(f"- **{k}**: {ev[k]}")
    else:
        L.append("- no ground truth: accuracy not claimed")
    L += ["", "## Top anomalies"]
    for a in s["top_anomalies"]:
        L += [f"### {a['anomaly_id']} · {a['severity']} ({a['points']} pts) · {a['start']} → {a['end']} · {a['signal']}",
              f"- why flagged: {'; '.join(a['reasons'])}", f"- why this severity: {'; '.join(a['why_severity'])}",
              f"- services {a['services']} · hosts {a['hosts']} · racks {a['racks']}"]
        L += [f"  - `{e['event_id']}` `{e['line'][:200]}`" for e in a["evidence"]]
    sig = s["early_signals"]
    L += ["", f"## Early signals ({sig['onset_source']}, {sig['onsets']} onsets, look-back {sig['lookback']})"]
    for m in [m for m in sig["metric_precursors"] if m["elevated"]]:
        L.append(f"- {m['metric']}: {m['ratio']}x normal in the last look-back before failures, "
                 f"and {m.get('ramp')}x the level a little earlier (still rising)")
        for e in m.get("evidence", [])[:2]:
            L.append(f"  - before {e['onset_window']}: {e['count_before']} events, first {e['lead_min']} min ahead: "
                     + " ".join(f"`{x}`" for x in e["event_ids"]))
    tp = [p for p in sig["template_precursors"] if not p["is_failure_template"]][:5]
    if not any(m["elevated"] for m in sig["metric_precursors"]):
        L.append(f"- no metric is >= {sig.get('min_ratio', 1.5)}x normal AND rising before failures")
    bg = [m["metric"] for m in sig["metric_precursors"] if not m["elevated"] and m["ratio"] and m["ratio"] >= sig.get("min_ratio", 1.5)]
    if bg:
        L.append(f"- high before failures but already high earlier (background, not a warning): {', '.join(bg)}")
    L.append(f"- template precursors (median lead >= {sig.get('min_lead_s', 60):.0f}s, lift >= {sig.get('min_lift', 2.0)}x): {len(tp) or 'none'}")
    L += [f"  - `{p['template'][:90]}` precedes {p['precedes_pct']}% of onsets (lift {p['lift']}x, lead {p['median_lead_s']}s, e.g. `{p['example_event_id']}`)"
          for p in tp]
    ew = sig.get("early_warnings", {})
    if ew.get("incidents"):
        L += ["", f"## Early warnings (an anomaly up to {ew['horizon']} before a labelled incident)",
              f"- {ew['warned']} of {ew['incidents']} incidents ({ew['warned_pct']}%) had a warning; median lead {ew['median_lead_min']} min",
              f"- true precursors (system still looked healthy): {ew['precursor']} ({ew['precursor_pct']}%), median lead {ew['median_lead_min_precursor']} min, {ew['high_severity_precursors']} of them High",
              f"- earlier failure on the same system: {ew['earlier_failure']}",
              f"- chance check: a random normal moment has such an alert {ew.get('chance_pct')}% of the time "
              f"(precursor rate / chance = {ew.get('precursor_vs_chance')}) -> **{ew.get('verdict')}**"]
        for x in ew["examples"][:5]:
            L.append(f"  - {x['incident_id']} ({x['incident_start']}): {x['warning_anomaly_id']} {x['lead_min']} min earlier, "
                     f"{x['type']}, {x['severity']}: {x['explanation'][:120]} · evidence " + " ".join(f"`{e}`" for e in x["evidence_event_ids"][:3]))
    return "\n".join(L)
