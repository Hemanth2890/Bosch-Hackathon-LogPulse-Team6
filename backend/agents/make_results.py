"""Build the results/ folder for presenting: graphs + metrics + summaries.

    python -m backend.agents.make_results      (after running the agent on openstack and bgl)
"""
import json
import shutil

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import pandas as pd  # noqa: E402

from backend.config import OUT, ROOT  # noqa: E402

RES = ROOT / "results"
INK, INK2, GRID = "#191919", "#666666", "#e7e7e7"
BLUE, RED, ORANGE, YELLOW, GRAY, GREEN = "#257de0", "#dc3c3d", "#f18a59", "#d28e05", "#a8a8a8", "#0aac23"
SEV = {"High": RED, "Medium": ORANGE, "Low": GRAY}
plt.rcParams.update({"font.size": 10, "axes.edgecolor": "#c2c2c2", "axes.labelcolor": INK2, "xtick.color": INK2,
                     "ytick.color": INK2, "axes.grid": True, "grid.color": GRID, "axes.spines.top": False,
                     "axes.spines.right": False, "axes.titleweight": "bold", "axes.titlecolor": INK, "legend.frameon": False})


def save(fig, name):
    fig.savefig(RES / name, dpi=130, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    return name


def load(ds):
    s = json.loads((OUT / ds / "summary.json").read_text(encoding="utf-8"))
    ws = pd.read_parquet(OUT / ds / "window_scores.parquet")
    win = pd.read_parquet(OUT / ds / "windows.parquet")
    win = win[win["scope"] == "all"][["window_start", "latency_p95_ms", "n_warn", "f_n_timeout", "f_n_restart"]]
    return s, ws.merge(win, on="window_start", how="left")


def zscore_band(ws, metric, center, hours, title, ylabel, name, log=False):
    """metric over time with the past-20-window mean and the mean + 3*std band; flagged windows marked."""
    t0, t1 = center - pd.Timedelta(hours=hours), center + pd.Timedelta(hours=hours)
    w = ws[(ws["window_start"] >= t0) & (ws["window_start"] <= t1)]
    mean, std = w[f"mean_{metric}"], w[f"std_{metric}"].fillna(0)
    fig, ax = plt.subplots(figsize=(10, 3.6))
    ax.fill_between(w["window_start"], (mean - 3 * std).clip(lower=0), mean + 3 * std, color=BLUE, alpha=0.15, linewidth=0,
                    label="normal band: mean ± 3·std (previous 20 windows)")
    ax.plot(w["window_start"], mean, color=BLUE, linewidth=1.2, linestyle="--", label="rolling mean")
    ax.plot(w["window_start"], w[metric], color=INK, linewidth=1.4, label=ylabel)
    hit = w[w[f"z_{metric}"] >= 3]
    ax.scatter(hit["window_start"], hit[metric], s=22, color=RED, zorder=3, label="z ≥ 3 (flagged)")
    if len(hit):
        r = hit.loc[hit[f"z_{metric}"].idxmax()]
        ax.annotate(f"z = {r[f'z_{metric}']:.0f}\nvalue {r[metric]:.0f}, mean {r[f'mean_{metric}']:.1f}, std {r[f'std_{metric}']:.1f}",
                    (r["window_start"], r[metric]), xytext=(-30, -45), textcoords="offset points", fontsize=8.5, color=INK,
                    ha="right", bbox=dict(boxstyle="round,pad=0.3", fc="white", ec="#c2c2c2"),
                    arrowprops=dict(arrowstyle="-", color=INK2))
    if log:
        ax.set_yscale("symlog")
    ax.set_title(title)
    ax.set_ylabel(ylabel)
    ax.legend(loc="upper center", bbox_to_anchor=(0.5, -0.3), fontsize=8, ncol=4)
    fig.autofmt_xdate()
    return save(fig, name)


def zscore_hist(ws, metric, name, title):
    z = ws[f"z_{metric}"].clip(-5, 30)
    fig, ax = plt.subplots(figsize=(8, 3.4))
    ax.hist(z[z < 3], bins=60, color=GRAY, label="normal windows (z < 3)")
    ax.hist(z[z >= 3], bins=60, color=RED, label=f"flagged windows (z ≥ 3): {int((ws[f'z_{metric}'] >= 3).sum()):,}")
    ax.axvline(3, color=INK, linewidth=1.2, linestyle="--")
    ax.text(3.3, ax.get_ylim()[1] * 0.85, "threshold z = 3\n(3 standard deviations)", fontsize=8.5, color=INK)
    ax.set_yscale("log")
    ax.set_xlabel("z-score = (value − mean) / std   (clipped at 30)")
    ax.set_ylabel("windows (log scale)")
    ax.set_title(title)
    ax.legend(fontsize=8, loc="upper right")
    return save(fig, name)


def spawn_chart(name):
    e = pd.read_parquet(OUT / "openstack" / "entities.parquet").dropna(subset=["f_spawn_s"])
    an = pd.read_parquet(OUT / "openstack" / "anomalies.parquet")
    flagged = set(an.loc[an["scope"] == "entity", "scope_value"])
    mean, std = e["f_spawn_s"].mean(), e["f_spawn_s"].std()
    fig, ax = plt.subplots(figsize=(10, 3.6))
    ax.hist(e["f_spawn_s"], bins=80, color=GRAY, label=f"{len(e):,} VMs")
    for k, ls in ((0, "-"), (3, "--")):
        ax.axvline(mean + k * std, color=BLUE, linestyle=ls, linewidth=1.2)
    tr = ax.get_xaxis_transform()                     # x in data units, y in axes fraction
    ax.text(mean - 0.4, 0.95, f"mean {mean:.1f}s", color=BLUE, fontsize=8.5, ha="right", va="top", transform=tr)
    ax.text(mean + 3 * std + 0.4, 0.95, f"mean + 3·std = {mean + 3 * std:.1f}s\n(std {std:.2f}s)", color=BLUE,
            fontsize=8.5, va="top", transform=tr)
    hit = e[e["entity_id"].isin(flagged)]
    for r in hit.itertuples():
        c = RED if r.label == 1 else ORANGE
        ax.axvline(r.f_spawn_s, color=c, linewidth=2)
        ax.text(r.f_spawn_s + 0.3, 0.35, f"z = {(r.f_spawn_s - mean) / std:.0f}", color=c, fontsize=8.5, rotation=90, transform=tr)
    ax.plot([], [], color=RED, linewidth=2, label="flagged, truly anomalous (label)")
    ax.plot([], [], color=ORANGE, linewidth=2, label="flagged, labelled normal")
    ax.set_yscale("log")
    ax.set_xlabel("seconds to spawn a VM")
    ax.set_ylabel("VMs (log scale)")
    ax.set_title("OpenStack: VM spawn time, z-score detector catches all 4 injected anomalies")
    ax.legend(fontsize=8, loc="upper center", bbox_to_anchor=(0.5, -0.22), ncol=3)
    return save(fig, name)


def bars(name, title, labels, series, ylabel, fmt="{:.0f}%"):
    fig, ax = plt.subplots(figsize=(8, 3.4))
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
    return save(fig, name)


def openstack_timeline(ows, name):
    """Full OpenStack timeline: p95 latency + error events, every anomaly marked by severity."""
    an = pd.read_parquet(OUT / "openstack" / "anomalies.parquet")
    w = ows.sort_values("window_start").set_index("window_start")
    # the 3 log files are separate captures: put NaN rows in the gaps so lines break instead of bridging them
    w = w.reindex(pd.date_range(w.index.min(), w.index.max(), freq="5min")).rename_axis("window_start").reset_index()
    fig, (a1, a2) = plt.subplots(2, 1, figsize=(10, 4.8), sharex=True)
    a1.plot(w["window_start"], w["latency_p95_ms"], color=BLUE, linewidth=1.2)
    a1.set_ylabel("p95 latency (ms)")
    a1.set_title("OpenStack (2.7 days): where the agent found anomalies")
    a2.plot(w["window_start"], w["n_error"], color=RED, linewidth=1.2, label="error events / window")
    a2.plot(w["window_start"], w["n_warn"], color=YELLOW, linewidth=1, label="warnings / window")
    a2.set_ylabel("events / window")
    for r in an.itertuples():
        c = SEV[r.severity]
        if r.scope == "entity":
            a2.axvline(r.start, color=c, linewidth=1.5, linestyle=":")
        else:                       # 5-min spans are invisible over 2.7 days: draw a solid marker line instead
            for ax in (a1, a2):
                ax.axvline(r.start, color=c, linewidth=1.8, alpha=0.9)
    a2.plot([], [], color=ORANGE, linestyle=":", linewidth=1.5, label="slow VM (spawn-time z-score)")
    for s, c in SEV.items():
        a2.plot([], [], color=c, linewidth=1.8, label=f"{s} window anomaly")
    a2.legend(loc="upper center", bbox_to_anchor=(0.5, -0.32), fontsize=8, ncol=3)
    fig.autofmt_xdate()
    return save(fig, name)


def vm_ranking(name, top=12):
    """VMs ranked by spawn-time z-score: the 4 labelled anomalies are the top 4 of 2,066."""
    e = pd.read_parquet(OUT / "openstack" / "entities.parquet").dropna(subset=["f_spawn_s"])
    mean, std = e["f_spawn_s"].mean(), e["f_spawn_s"].std()
    n_vms = len(e)
    e = e.assign(z=(e["f_spawn_s"] - mean) / std).sort_values("z", ascending=False).head(top)
    fig, ax = plt.subplots(figsize=(10, 3.6))
    cols = [RED if l == 1 else GRAY for l in e["label"]]
    ax.bar(range(len(e)), e["z"], color=cols)
    for i, r in enumerate(e.itertuples()):
        if r.z >= 3:                # label only the flagged VMs; the rest sit below the line
            ax.text(i, r.z, f"z={r.z:.0f}\n{r.f_spawn_s:.0f}s", ha="center", va="bottom", fontsize=8, color=INK)
    ax.axhline(3, color=INK, linestyle="--", linewidth=1)
    ax.text(len(e) - 0.5, 3.6, "threshold z = 3 (3·std); the VMs below it spawn in ~22s", ha="right", fontsize=8.5, color=INK)
    ax.set_xticks(range(len(e)), [f"VM {str(v)[:8]}" for v in e["entity_id"]], rotation=35, ha="right", fontsize=8)
    ax.set_ylabel(f"z = (spawn − {mean:.1f}s) / {std:.2f}s")
    ax.set_ylim(0, e["z"].max() * 1.25)
    ax.set_title(f"OpenStack: top {top} of {n_vms:,} VMs by spawn-time z-score (red = labelled anomalous)")
    ax.grid(axis="x", visible=False)
    return save(fig, name)


def main():
    RES.mkdir(exist_ok=True)
    b, bws = load("bgl")
    o, ows = load("openstack")
    ev, oev = b["evaluation"], o["evaluation"]
    il, ih = ev["incident_level"], ev["incident_level_high"]
    charts = []

    top = pd.Timestamp(b["top_anomalies"][0]["start"])
    peak = bws.loc[bws["z_n_error"].idxmax(), "window_start"]
    charts.append(("Z-score on BGL errors around the biggest spike", zscore_band(
        bws, "n_error", peak, 6, "BGL: error events per 5-min window vs normal band (mean ± 3·std)",
        "error events / window", "01_bgl_error_zscore_band.png", log=True)))
    lat_peak = ows.loc[ows["z_latency_p95_ms"].idxmax(), "window_start"]
    charts.append(("Z-score on OpenStack API latency", zscore_band(
        ows, "latency_p95_ms", lat_peak, 3, "OpenStack: p95 API latency vs normal band (mean ± 3·std)",
        "p95 latency (ms)", "02_openstack_latency_zscore_band.png")))
    charts.append(("Distribution of z-scores (BGL errors)", zscore_hist(
        bws, "n_error", "03_bgl_zscore_distribution.png", "BGL: z-scores of error counts across 61,841 windows")))
    charts.append(("VM spawn time, mean and std", spawn_chart("04_openstack_vm_spawn_zscore.png")))
    charts.append(("Detection results on ground truth", bars(
        "05_bgl_detection_results.png", "BGL: detection against 614 labelled incidents",
        ["incidents detected", "flagged ≥1 window early", "precision"],
        [("all anomalies", [il["detected_pct"], il["early_pct"], 100 * il["precision"]], BLUE),
         ("High severity only", [ih["detected_pct"], ih["early_pct"], 100 * ih["precision"]], RED)], "%")))
    pbs = ev["precision_by_severity"]
    charts.append(("Severity grading is meaningful", bars(
        "06_bgl_precision_by_severity.png", "BGL: share of anomalies that are real, by severity",
        list(pbs), [("precision", [100 * v for v in pbs.values()], RED)], "% real (matches a labelled incident)")))
    sig = [m for m in b["early_signals"]["metric_precursors"] if m["elevated"] and m["ratio"]][:6]
    names = {"n_fatal": "fatal events", "n_error": "error events", "f_n_timeout": "timeouts", "f_n_restart": "restarts",
             "n_warn": "warnings", "n_new_templates": "new message\ntypes", "n_events": "log volume"}
    charts.append(("Early warning signals", bars(
        "07_bgl_early_warning_signals.png", "BGL: metrics in the 25 min BEFORE failures vs normal windows",
        [names.get(m["metric"], m["metric"]) for m in sig], [("× normal", [m["ratio"] for m in sig], ORANGE)],
        "times higher than normal", fmt="{:.1f}×")))
    sev_counts = pd.DataFrame({"BGL": b["detection"]["by_severity"], "OpenStack": o["detection"]["by_severity"]}).reindex(["High", "Medium", "Low"]).fillna(0)
    charts.append(("Anomalies found, by severity", bars(
        "08_anomalies_by_severity.png", "Anomalies found by the agent, by severity",
        ["High", "Medium", "Low"], [(c, sev_counts[c].tolist(), col) for c, col in (("BGL", BLUE), ("OpenStack", ORANGE))],
        "anomalies", fmt="{:.0f}")))

    # ---------------------------------------------------------------- OpenStack
    oel, owl = oev["entity_level"], oev.get("window_level", {}).get("incident_gate", {})
    os_charts = [
        ("OpenStack timeline: where the anomalies are", openstack_timeline(ows, "09_openstack_timeline.png")),
        ("OpenStack: VMs ranked by spawn-time z-score", vm_ranking("10_openstack_vm_zscore_ranking.png")),
        ("OpenStack: which detector catches the injected failures", bars(
            "11_openstack_detectors_vs_failures.png", "OpenStack: catching the 4 injected VM failures",
            ["failures caught (recall)", "precision"],
            [("VM spawn-time z-score", [100 * oel["recall"], 100 * oel["precision"]], RED),
             ("time-window detectors", [100 * owl.get("recall", 0), 100 * owl.get("precision", 0)], GRAY)], "%")),
    ]
    charts += os_charts

    spawn = pd.read_parquet(OUT / "openstack" / "entities.parquet")["f_spawn_s"].dropna()
    rows = [("BGL", "events", f"{b['overview']['events']:,}"), ("BGL", "5-min windows", f"{b['detection']['windows']:,}"),
            ("BGL", "windows flagged by any detector", f"{b['detection']['flagged_windows']:,}"),
            ("BGL", "windows passing the false-alarm gate", f"{b['detection']['incident_windows']:,}"),
            ("BGL", "anomalies (High / Medium / Low)", " / ".join(str(b["detection"]["by_severity"].get(k, 0)) for k in ("High", "Medium", "Low"))),
            ("BGL", "labelled incidents detected", f"{il['detected_pct']}%"),
            ("BGL", "flagged ≥1 window before the failure", f"{il['early_pct']}% (median {il['median_lead_min']} min)"),
            ("BGL", "precision, all / High", f"{il['precision']:.2f} / {ih['precision']:.2f}"),
            ("BGL", "false alarms per day, all / High", f"{il['false_alarms_per_day']} / {ih['false_alarms_per_day']}"),
            ("BGL", "per-window errors: mean / std", f"{b['baselines']['per_window_mean_std']['n_error']['mean']:.1f} / {b['baselines']['per_window_mean_std']['n_error']['std']:.1f}"),
            ("OpenStack", "events", f"{o['overview']['events']:,}"),
            ("OpenStack", "injected VM anomalies caught", f"{round(oev['entity_level']['recall'] * oev['entity_level']['positives'])} of {oev['entity_level']['positives']} (precision {oev['entity_level']['precision']})"),
            ("OpenStack", "VM spawn time: mean / std", f"{spawn.mean():.1f} s / {spawn.std():.2f} s"),
            ("OpenStack", "p95 API latency: mean / std per window", f"{o['baselines']['per_window_mean_std']['latency_p95_ms']['mean']:.0f} / {o['baselines']['per_window_mean_std']['latency_p95_ms']['std']:.0f} ms")]
    try:
        pd.DataFrame(rows, columns=["dataset", "metric", "value"]).to_csv(RES / "metrics.csv", index=False)
    except PermissionError:   # Windows: the file is open in Excel
        print("  ! metrics.csv is open in another program (Excel?): close it and rerun to refresh it")

    md = ["# LogPulse: Log Analysis Agent results", "",
          "Full BGL (4.7M events, 215 days) and full OpenStack (208k events), checked against the datasets' real labels.", "",
          "## Key numbers", "", "| Dataset | Metric | Value |", "|---|---|---|"]
    md += [f"| {d} | {m} | {v} |" for d, m, v in rows]
    ew = ev.get("early_warnings", [])
    md += ["", f"**Early warnings (BGL):** {len(ew)} of {il['ground_truth']} incidents had an alert at least one window before "
           f"they started (median {il['median_lead_min']} min). Every one is listed in `bgl_early_warnings.csv` with the "
           "alert, its lead time and its evidence lines."]
    md += ["", "## How detection works", "",
           "- **z-score** per metric and 5-min window: `z = (value − mean) / std`, mean and std over the previous 20 windows; flagged at z ≥ 3 (3-sigma). A median-based robust z is computed alongside.",
           "- **Isolation Forest** (100 trees) on the window's mix of message types + metrics; **novelty** (never-seen WARN+ message); **VM spawn-time z-score**.",
           "- An anomaly needs 2+ detectors to agree or one extreme signal; it is graded High / Medium / Low and cites the log lines (event_ids) as evidence.", "",
           "## Charts", ""]
    md += [f"### {t}\n![{t}]({f})\n" for t, f in charts if (t, f) not in os_charts]
    an = pd.read_parquet(OUT / "openstack" / "anomalies.parquet")
    oil = oev["incident_level"]
    md += ["## OpenStack in detail", "",
           f"- **Injected failures (the ground truth): 4 VMs that spawn slowly. They log NO errors.** "
           f"The VM spawn-time z-score caught **{round(oel['recall'] * oel['positives'])} of {oel['positives']}** "
           f"with {oel['flagged'] - round(oel['recall'] * oel['positives'])} false alarm (precision {oel['precision']}); "
           f"the 4 real ones are the top 4 of 2,066 VMs (chart 10). Time-window detectors catch 0 of them (chart 11).",
           f"- **The agent also found {int((an['scope'] == 'all').sum())} time-window anomalies**: latency spikes "
           "(worst: p95 2,240 ms vs mean 383 ms, z = 130) and an error-rate spike. They are real events in the "
           "'normal' log files, but the labels only cover the 4 VMs, so they count as false alarms "
           f"({oil['false_alarms_per_day']}/day).",
           f"- **Early sign:** {(o.get('degradation') or {}).get('note', 'no entity degradation found')} "
           "Log metrics give no warning before a slow VM (warnings 1.3x, everything else ~1x).", "",
           "| Anomaly | Severity | Type | What the agent saw |", "|---|---|---|---|"]
    md += [f"| {r.anomaly_id} | {r.severity} | {'slow VM' if r.scope == 'entity' else r.signal} | {r.explanation} |"
           for r in an.itertuples()]
    md += [""] + [f"### {t}\n![{t}]({f})\n" for t, f in os_charts]
    md += ["## Top anomalies with evidence", "", "- BGL: [bgl_summary.md](bgl_summary.md)", "- OpenStack: [openstack_summary.md](openstack_summary.md)", "",
           "## Honest limits", "",
           f"- Only {il['early_pct']}% of BGL incidents are flagged a full window before they start; most are caught as they happen. Turning the early-warning signals (chart 07) into earlier alerts is Day 2's prediction job.",
           f"- Low-severity anomalies are mostly noise ({100 * pbs.get('Low', 0):.0f}% real): alert on High, review Medium.",
           "- OpenStack labels cover only the 4 injected VMs, so real error/latency spikes in its 'normal' files count as false alarms."]
    (RES / "RESULTS.md").write_text("\n".join(md), encoding="utf-8")
    for ds in ("bgl", "openstack"):
        shutil.copy(OUT / ds / "summary.md", RES / f"{ds}_summary.md")
        shutil.copy(OUT / ds / "summary.json", RES / f"{ds}_summary.json")
        if (OUT / ds / "early_warnings.csv").exists():
            shutil.copy(OUT / ds / "early_warnings.csv", RES / f"{ds}_early_warnings.csv")
    print("results written to", RES)
    for t, f in charts:
        print(" ", f, "-", t)


if __name__ == "__main__":
    main()
