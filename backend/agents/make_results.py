"""Build the results/ folder for presenting: graphs + metrics + summaries.

    python -m backend.agents.make_results      (after: python -m backend.agents.log_analysis_agent openstack bgl)

Every chart uses the agent's own outputs and the SAME maths as its detectors:
robust z = (value - median of the previous 20 windows) / (1.4826 * MAD, floored), flagged at z >= 3.5.
Early-warning figures are always shown next to their chance rate.
"""
import json
import shutil

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from backend.config import OUT, ROOT, settings  # noqa: E402
from backend.detection.statistical_detector import METRICS  # noqa: E402

RES = ROOT / "results"
INK, INK2, GRID = "#191919", "#666666", "#e7e7e7"
BLUE, RED, ORANGE, YELLOW, GRAY = "#257de0", "#dc3c3d", "#f18a59", "#d28e05", "#a8a8a8"
SEV = {"High": RED, "Medium": ORANGE, "Low": GRAY}
NAMES = {"n_fatal": "fatal events", "n_error": "error events", "f_n_timeout": "timeouts", "f_n_restart": "restarts",
         "n_warn": "warnings", "n_new_templates": "new message\ntypes", "n_events": "log volume",
         "latency_p95_ms": "p95 latency", "n_status_4xx": "HTTP 4xx"}
plt.rcParams.update({"font.size": 10, "axes.edgecolor": "#c2c2c2", "axes.labelcolor": INK2, "xtick.color": INK2,
                     "ytick.color": INK2, "axes.grid": True, "grid.color": GRID, "axes.spines.top": False,
                     "axes.spines.right": False, "axes.titleweight": "bold", "axes.titlecolor": INK, "legend.frameon": False})


def save(fig, name):
    fig.savefig(RES / name, dpi=130, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    return name


def load(ds):
    s = json.loads((OUT / ds / "summary.json").read_text(encoding="utf-8"))
    w = pd.read_parquet(OUT / ds / "windows.parquet")
    w = w[w["scope"] == "all"].sort_values("window_start").reset_index(drop=True)
    return s, w


def robust_band(x: pd.Series, metric: str, history: int = 20, min_hist: int = 5):
    """median, scale and robust z exactly as statistical_detector.robust_z computes them."""
    floor = METRICS[metric][0]
    prev = x.astype(float).shift(1)
    med = prev.rolling(history, min_periods=min_hist).median()
    mad = (prev - med).abs().rolling(history, min_periods=min_hist).median() * 1.4826
    scale = np.maximum(np.maximum(mad.fillna(0), floor), 0.1 * med.abs().fillna(0))
    z = ((x - med) / scale).fillna(0.0)
    return med, scale, z


def band_chart(w, metric, hours, title, ylabel, name, thr, log=False):
    med, scale, z = robust_band(w[metric], metric)
    w = w.assign(_med=med, _scale=scale, _z=z)
    center = w.loc[w["_z"].idxmax(), "window_start"]
    v = w[(w["window_start"] >= center - pd.Timedelta(hours=hours)) & (w["window_start"] <= center + pd.Timedelta(hours=hours))]
    fig, ax = plt.subplots(figsize=(10, 3.6))
    ax.fill_between(v["window_start"], (v["_med"] - thr * v["_scale"]).clip(lower=0), v["_med"] + thr * v["_scale"],
                    color=BLUE, alpha=0.15, linewidth=0, label=f"normal band: median ± {thr}·spread (previous 20 windows)")
    ax.plot(v["window_start"], v["_med"], color=BLUE, linewidth=1.2, linestyle="--", label="rolling median")
    ax.plot(v["window_start"], v[metric], color=INK, linewidth=1.4, label=ylabel)
    hit = v[v["_z"] >= thr]
    ax.scatter(hit["window_start"], hit[metric], s=22, color=RED, zorder=3, label=f"robust z ≥ {thr} (flagged)")
    if len(hit):
        r = hit.loc[hit["_z"].idxmax()]
        ax.annotate(f"robust z = {r['_z']:.0f}\nvalue {r[metric]:.0f}, median {r['_med']:.1f}, spread {r['_scale']:.1f}",
                    (r["window_start"], r[metric]), xytext=(-30, -45), textcoords="offset points", fontsize=8.5, ha="right",
                    color=INK, bbox=dict(boxstyle="round,pad=0.3", fc="white", ec="#c2c2c2"), arrowprops=dict(arrowstyle="-", color=INK2))
    if log:
        ax.set_yscale("symlog")
    ax.set_title(title)
    ax.set_ylabel(ylabel)
    ax.legend(loc="upper center", bbox_to_anchor=(0.5, -0.3), fontsize=8, ncol=4)
    fig.autofmt_xdate()
    return save(fig, name)


def z_hist(w, metric, name, title, thr):
    _, _, z = robust_band(w[metric], metric)
    zc = z.clip(-5, 30)
    fig, ax = plt.subplots(figsize=(8, 3.4))
    ax.hist(zc[zc < thr], bins=60, color=GRAY, label=f"normal windows (z < {thr})")
    ax.hist(zc[zc >= thr], bins=60, color=RED, label=f"flagged windows (z ≥ {thr}): {int((z >= thr).sum()):,}")
    ax.axvline(thr, color=INK, linewidth=1.2, linestyle="--")
    ax.text(thr + 0.3, 0.9, f"threshold robust z = {thr}", fontsize=8.5, color=INK, transform=ax.get_xaxis_transform())
    ax.set_yscale("log")
    ax.set_xlabel("robust z = (value − median) / spread   (clipped at 30)")
    ax.set_ylabel("windows (log scale)")
    ax.set_title(title)
    ax.legend(fontsize=8, loc="upper right")
    return save(fig, name)


def spawn_chart(name, zthr):
    e = pd.read_parquet(OUT / "openstack" / "entities.parquet").dropna(subset=["f_spawn_s"])
    an = pd.read_parquet(OUT / "openstack" / "anomalies.parquet")
    flagged = set(an.loc[an["scope"] == "entity", "scope_value"])
    med = e["f_spawn_s"].median()
    mad = (e["f_spawn_s"] - med).abs().median() * 1.4826
    fig, ax = plt.subplots(figsize=(10, 3.6))
    ax.hist(e["f_spawn_s"], bins=80, color=GRAY, label=f"{len(e):,} VMs")
    tr = ax.get_xaxis_transform()
    ax.axvline(med, color=BLUE, linewidth=1.2)
    ax.axvline(med + zthr * mad, color=BLUE, linewidth=1.2, linestyle="--")
    ax.text(med - 0.4, 0.95, f"median {med:.1f}s", color=BLUE, fontsize=8.5, ha="right", va="top", transform=tr)
    ax.text(med + zthr * mad + 0.4, 0.95, f"threshold: robust z = {zthr:g}\n({med + zthr * mad:.1f}s)", color=BLUE,
            fontsize=8.5, va="top", transform=tr)
    for r in e[e["entity_id"].isin(flagged)].itertuples():
        c = RED if r.label == 1 else ORANGE
        ax.axvline(r.f_spawn_s, color=c, linewidth=2)
        ax.text(r.f_spawn_s + 0.3, 0.35, f"z = {r.f_spawn_z:.0f}", color=c, fontsize=8.5, rotation=90, transform=tr)
    ax.plot([], [], color=RED, linewidth=2, label="flagged, truly anomalous (label)")
    ax.plot([], [], color=ORANGE, linewidth=2, label="flagged, labelled normal")
    ax.set_yscale("log")
    ax.set_xlabel("seconds to spawn a VM")
    ax.set_ylabel("VMs (log scale)")
    ax.set_title("OpenStack: VM spawn time; the duration detector catches all 4 injected failures")
    ax.legend(fontsize=8, loc="upper center", bbox_to_anchor=(0.5, -0.22), ncol=3)
    return save(fig, name)


def bars(name, title, labels, series, ylabel, fmt="{:.0f}%", note=None):
    fig, ax = plt.subplots(figsize=(8.5, 3.6))
    n = len(series)
    width = 0.8 / n
    for k, (lab, vals, col) in enumerate(series):
        xs = [i + (k - (n - 1) / 2) * width for i in range(len(labels))]
        ax.bar(xs, vals, width=width * 0.95, color=col, label=lab)
        for x, v in zip(xs, vals):
            ax.text(x, v, fmt.format(v), ha="center", va="bottom", fontsize=8.5, color=INK)
    ax.set_xticks(range(len(labels)), labels)
    ax.set_ylabel(ylabel)
    ax.set_title(title)
    ax.grid(axis="x", visible=False)
    if n > 1:
        ax.legend(fontsize=8)
    if note:
        fig.text(0.5, -0.04, note, ha="center", fontsize=8.5, color=INK2)
    return save(fig, name)


def precursor_chart(sig, name):
    mp = [m for m in sig["metric_precursors"] if m["ratio"] and m["ratio"] >= 1.2][:8]
    fig, ax = plt.subplots(figsize=(11, 3.9))
    for i, m in enumerate(mp):
        col = ORANGE if m["elevated"] else GRAY
        ax.bar(i, m["ratio"], color=col)
        ramp = f"rising {m['ramp']}×" if m["elevated"] else f"flat ({m['ramp']}×)"
        ax.text(i, m["ratio"], f"{m['ratio']:.1f}×\n{ramp}", ha="center", va="bottom", fontsize=7.5, color=INK)
    ax.set_xticks(range(len(mp)), [NAMES.get(m["metric"], m["metric"]) for m in mp])
    ax.set_ylim(0, max(m["ratio"] for m in mp) * 1.3)
    ax.set_ylabel("× normal in the 25 min before failures")
    ax.set_title("BGL: what rises BEFORE failures (orange = real warning sign: high AND rising)")
    from matplotlib.patches import Patch
    ax.legend(handles=[Patch(color=ORANGE, label="warning sign: ≥ 1.5× normal AND ≥ 1.5× an hour earlier (rising)"),
                       Patch(color=GRAY, label="background: already this high an hour earlier, not a warning")],
              fontsize=8, loc="upper center", bbox_to_anchor=(0.5, -0.2), ncol=2)
    ax.grid(axis="x", visible=False)
    return save(fig, name)


def openstack_timeline(w, name):
    an = pd.read_parquet(OUT / "openstack" / "anomalies.parquet")
    w = w.set_index("window_start")
    w = w.reindex(pd.date_range(w.index.min(), w.index.max(), freq="5min")).rename_axis("window_start").reset_index()
    fig, (a1, a2) = plt.subplots(2, 1, figsize=(10, 4.8), sharex=True)
    a1.plot(w["window_start"], w["latency_p95_ms"], color=BLUE, linewidth=1.2)
    a1.set_ylabel("p95 latency (ms)")
    a1.set_title("OpenStack (2.7 days, 3 separate log files): where the agent found anomalies")
    a2.plot(w["window_start"], w["n_error"], color=RED, linewidth=1.2, label="error events / window")
    a2.plot(w["window_start"], w["n_warn"], color=YELLOW, linewidth=1, label="warnings / window")
    a2.set_ylabel("events / window")
    for r in an.itertuples():
        c = SEV[r.severity]
        if r.scope == "entity":
            a2.axvline(r.start, color=c, linewidth=1.5, linestyle=":")
        else:
            for ax in (a1, a2):
                ax.axvline(r.start, color=c, linewidth=1.8, alpha=0.9)
    a2.plot([], [], color=RED, linestyle=":", linewidth=1.5, label="slow VM (duration detector)")
    for s_, c in SEV.items():
        a2.plot([], [], color=c, linewidth=1.8, label=f"{s_} window anomaly")
    a2.legend(loc="upper center", bbox_to_anchor=(0.5, -0.32), fontsize=8, ncol=3)
    fig.autofmt_xdate()
    return save(fig, name)


def vm_ranking(name, zthr, top=12):
    e = pd.read_parquet(OUT / "openstack" / "entities.parquet").dropna(subset=["f_spawn_z"])
    n = len(e)
    e = e.sort_values("f_spawn_z", ascending=False).head(top)
    fig, ax = plt.subplots(figsize=(10, 3.6))
    ax.bar(range(len(e)), e["f_spawn_z"], color=[RED if l == 1 else GRAY for l in e["label"]])
    for i, r in enumerate(e.itertuples()):
        if r.f_spawn_z >= zthr:
            ax.text(i, r.f_spawn_z, f"z={r.f_spawn_z:.0f}\n{r.f_spawn_s:.0f}s", ha="center", va="bottom", fontsize=8, color=INK)
    ax.axhline(zthr, color=INK, linestyle="--", linewidth=1)
    ax.text(len(e) - 0.5, zthr + 1, f"threshold robust z = {zthr:g}", ha="right", fontsize=8.5, color=INK)
    ax.set_xticks(range(len(e)), [f"VM {str(v)[:8]}" for v in e["entity_id"]], rotation=35, ha="right", fontsize=8)
    ax.set_ylabel("robust z of spawn time")
    ax.set_ylim(0, e["f_spawn_z"].max() * 1.25)
    ax.set_title(f"OpenStack: top {top} of {n:,} VMs by spawn-time z-score (red = labelled anomalous)")
    ax.grid(axis="x", visible=False)
    return save(fig, name)


def main():
    RES.mkdir(exist_ok=True)
    s_b, s_o = settings("bgl"), settings("openstack")
    thr, zthr = s_b["z_threshold"], s_o["duration_z_threshold"]
    b, bw = load("bgl")
    o, ow = load("openstack")
    ev, oev = b["evaluation"], o["evaluation"]
    il, ih = ev["incident_level"], ev["incident_level_high"]
    ew = b["early_signals"]["early_warnings"]
    oel = oev["entity_level"]
    owl = oev.get("window_level", {}).get("incident_gate", {})
    pbs = ev["precision_by_severity"]

    charts = [
        ("BGL errors vs their normal band (robust z-score)", band_chart(
            bw, "n_error", 6, f"BGL: error events per 5-min window vs normal band (median ± {thr}·spread)",
            "error events / window", "01_bgl_error_zscore_band.png", thr, log=True)),
        ("OpenStack API latency vs its normal band", band_chart(
            ow, "latency_p95_ms", 3, f"OpenStack: p95 API latency vs normal band (median ± {thr}·spread)",
            "p95 latency (ms)", "02_openstack_latency_zscore_band.png", thr)),
        ("Distribution of z-scores (BGL errors)", z_hist(
            bw, "n_error", "03_bgl_zscore_distribution.png", f"BGL: robust z-scores of error counts across {len(bw):,} windows", thr)),
        ("BGL detection against ground truth", bars(
            "04_bgl_detection_results.png", "BGL: detection against 614 labelled incidents",
            ["incidents detected", "precision"],
            [("all anomalies", [il["detected_pct"], 100 * il["precision"]], BLUE),
             ("High severity only", [ih["detected_pct"], 100 * ih["precision"]], RED)], "%")),
        ("Severity grading is meaningful", bars(
            "05_bgl_precision_by_severity.png", "BGL: share of anomalies that are real, by severity",
            list(pbs), [("precision", [100 * v for v in pbs.values()], RED)], "% real (matches a labelled incident)")),
        ("Early warnings vs chance (the honest test)", bars(
            "06_bgl_early_warning_vs_chance.png", "BGL: alerts BEFORE a failure vs the same span at a random normal moment",
            ["all alerts\n(25 min before)", "High alerts\n(25 min before)", "precursor alerts\n(60 min before)"],
            [("before a real failure", [il["early_pct"], ih["early_pct"], ew["precursor_pct"]], ORANGE),
             ("at a random normal moment (chance)", [il["early_chance_pct"], ih["early_chance_pct"], ew["chance_pct"]], GRAY)],
            "% of moments with an alert",
            note="Only High alerts beat chance (about 4x): those are the early warnings worth presenting.")),
        ("What rises before failures (warning signs)", precursor_chart(b["early_signals"], "07_bgl_warning_signs.png")),
        ("Anomalies found, by severity", bars(
            "08_anomalies_by_severity.png", "Anomalies found by the agent, by severity", ["High", "Medium", "Low"],
            [(c, [d["detection"]["by_severity"].get(k, 0) for k in ("High", "Medium", "Low")], col)
             for c, d, col in (("BGL", b, BLUE), ("OpenStack", o, ORANGE))], "anomalies", fmt="{:.0f}")),
        ("OpenStack timeline: where the anomalies are", openstack_timeline(ow, "09_openstack_timeline.png")),
        ("OpenStack: VM spawn time and the detector threshold", spawn_chart("10_openstack_vm_spawn_zscore.png", zthr)),
        ("OpenStack: VMs ranked by spawn-time z-score", vm_ranking("11_openstack_vm_zscore_ranking.png", zthr)),
        ("OpenStack: which detector catches the injected failures", bars(
            "12_openstack_detectors_vs_failures.png", "OpenStack: catching the 4 injected VM failures",
            ["failures caught (recall)", "precision"],
            [("VM duration detector", [100 * oel["recall"], 100 * oel["precision"]], RED),
             ("time-window detectors", [100 * owl.get("recall", 0), 100 * owl.get("precision", 0)], GRAY)], "%")),
    ]

    rising = [m for m in b["early_signals"]["metric_precursors"] if m["elevated"]]
    background = [m for m in b["early_signals"]["metric_precursors"] if not m["elevated"] and m["ratio"] and m["ratio"] >= 1.5]
    caught = round(oel["recall"] * oel["positives"])
    rows = [("BGL", "events", f"{b['overview']['events']:,}"), ("BGL", "5-min windows", f"{b['detection']['windows']:,}"),
            ("BGL", "anomalies (High / Medium / Low)", " / ".join(str(b["detection"]["by_severity"].get(k, 0)) for k in ("High", "Medium", "Low"))),
            ("BGL", "labelled incidents detected", f"{il['detected_pct']}% of {il['ground_truth']}"),
            ("BGL", "precision, all / High", f"{il['precision']:.2f} / {ih['precision']:.2f}"),
            ("BGL", "false alarms per day, all / High", f"{il['false_alarms_per_day']} / {ih['false_alarms_per_day']}"),
            ("BGL", "High alert before a failure vs chance", f"{ih['early_pct']}% vs {ih['early_chance_pct']}% ({ih['early_pct'] / max(ih['early_chance_pct'], 0.1):.1f}x chance)"),
            ("BGL", "any alert before a failure vs chance", f"{il['early_pct']}% vs {il['early_chance_pct']}% (not better than chance)"),
            ("BGL", "warning signs (high AND rising)", ", ".join(f"{NAMES.get(m['metric'], m['metric']).replace(chr(10), ' ')} {m['ratio']}x" for m in rising)),
            ("BGL", "background, not warnings", ", ".join(f"{NAMES.get(m['metric'], m['metric']).replace(chr(10), ' ')} {m['ratio']}x" for m in background) or "none"),
            ("OpenStack", "events", f"{o['overview']['events']:,}"),
            ("OpenStack", "injected VM failures caught", f"{caught} of {oel['positives']} (precision {oel['precision']})"),
            ("OpenStack", "anomalies (High / Medium / Low)", " / ".join(str(o["detection"]["by_severity"].get(k, 0)) for k in ("High", "Medium", "Low"))),
            ("OpenStack", "High precision", f"{oev['incident_level_high']['precision']:.2f}"),
            ("OpenStack", "early warnings", o["early_signals"]["early_warnings"].get("verdict", "n/a"))]
    try:
        pd.DataFrame(rows, columns=["dataset", "metric", "value"]).to_csv(RES / "metrics.csv", index=False)
    except PermissionError:
        print("  ! metrics.csv is open in another program (Excel?): close it and rerun to refresh it")

    an_o = pd.read_parquet(OUT / "openstack" / "anomalies.parquet")
    md = ["# LogPulse: Log Analysis Agent results", "",
          "Full BGL (4.7M events, 215 days) and full OpenStack (208k events), checked against the datasets' real labels.", "",
          "## Key numbers", "", "| Dataset | Metric | Value |", "|---|---|---|"]
    md += [f"| {d} | {m} | {v} |" for d, m, v in rows]
    md += ["", "## How detection works", "",
           f"- **Robust z-score** per metric and 5-min window: `z = (value − median) / spread`, over the previous 20 windows; flagged at z ≥ {thr}. Half-empty windows at file edges are not flagged for volume, rate or latency.",
           "- **Isolation Forest** (100 trees) on the window's mix of message types + metrics; **novelty** (never-seen WARN+ message); **VM duration detector** (spawn-time robust z ≥ 5).",
           "- An anomaly needs 2+ detectors to agree or one extreme signal; it is graded High / Medium / Low with the reasons, and cites the log lines (event_ids) as evidence.",
           "- **Every early-warning figure is checked against chance**: how often a random, incident-free moment also has an alert in the same span.", "",
           "## Early warnings: what we can and cannot claim", "",
           f"- **High alerts come before {ih['early_pct']}% of BGL failures, vs {ih['early_chance_pct']}% at random moments: about {ih['early_pct'] / max(ih['early_chance_pct'], 0.1):.0f}x better than chance.** This is the early-warning result to present.",
           f"- Counting all alerts, {il['early_pct']}% of failures have one before them, but so do {il['early_chance_pct']}% of random moments: not a real early warning.",
           f"- Warning signs that are high AND rising before failures: {', '.join(NAMES.get(m['metric'], m['metric']).replace(chr(10), ' ') + ' ' + str(m['ratio']) + 'x' for m in rising)}. "
           + (f"Already high an hour earlier (background, not warnings): {', '.join(NAMES.get(m['metric'], m['metric']).replace(chr(10), ' ') for m in background)}." if background else ""),
           f"- OpenStack: {o['early_signals']['early_warnings'].get('verdict', 'n/a')}; slow VMs give no sign in the logs beforehand.", "",
           "## Charts", ""]
    md += [f"### {t}\n![{t}]({f})\n" for t, f in charts]
    md += ["## OpenStack anomalies", "", "| Anomaly | Severity | Type | What the agent saw |", "|---|---|---|---|"]
    md += [f"| {r.anomaly_id} | {r.severity} | {'slow VM' if r.scope == 'entity' else r.signal} | {r.explanation} |" for r in an_o.itertuples()]
    md += ["", "## Details", "", "- BGL: [bgl_summary.md](bgl_summary.md), early warnings: [bgl_early_warnings.json](bgl_early_warnings.json)",
           "- OpenStack: [openstack_summary.md](openstack_summary.md), early warnings: [openstack_early_warnings.json](openstack_early_warnings.json)", "",
           "## Honest limits", "",
           f"- Most failures are caught as they happen; only High alerts give a real (above-chance) early warning, for {ih['early_pct']}% of failures. Better early warning is Day 2's prediction job.",
           f"- Low-severity anomalies are mostly noise ({100 * pbs.get('Low', 0):.0f}% real): alert on High, review Medium.",
           "- OpenStack labels cover only the 4 injected VMs, so the real latency / error spikes it finds in the 'normal' files count as false alarms."]
    (RES / "RESULTS.md").write_text("\n".join(md), encoding="utf-8")
    for ds in ("bgl", "openstack"):
        for src, dst in (("summary.md", f"{ds}_summary.md"), ("summary.json", f"{ds}_summary.json"),
                         ("early_warnings.json", f"{ds}_early_warnings.json")):
            if (OUT / ds / src).exists():
                shutil.copy(OUT / ds / src, RES / dst)
    print("results written to", RES)
    for t, f in charts:
        print(" ", f, "-", t)


if __name__ == "__main__":
    main()
