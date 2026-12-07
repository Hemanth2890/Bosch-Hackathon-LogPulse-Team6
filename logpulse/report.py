"""Day 1 reports: per-system markdown + PNG charts, and one self-contained HTML report
for the checkpoint ("how we explored the logs, what patterns we found, what early
signals indicate risk")."""
from __future__ import annotations

import base64
import html
import io
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import pandas as pd  # noqa: E402

from .agents import PROCESSED, REPORTS  # noqa: E402
from .graph import mermaid  # noqa: E402

INK, INK2, GRID, AXIS = "#191919", "#666666", "#e7e7e7", "#c2c2c2"
BLUE, GRAY = "#257de0", "#a8a8a8"
SEV_COLORS = {"INFO": "#c9d6e3", "WARN": "#fbb315", "ERROR": "#f18a59", "CRITICAL": "#dc3c3d"}
INC_COLORS = {"SEV1": "#dc3c3d", "SEV2": "#f18a59", "SEV3": "#fbb315", "SEV4": "#c2c2c2"}

plt.rcParams.update({
    "font.size": 9, "axes.edgecolor": AXIS, "axes.labelcolor": INK2, "xtick.color": INK2, "ytick.color": INK2,
    "axes.grid": True, "grid.color": GRID, "grid.linewidth": 0.6, "axes.spines.top": False,
    "axes.spines.right": False, "axes.titlesize": 10, "axes.titleweight": "bold", "axes.titlecolor": INK,
    "legend.frameon": False, "figure.dpi": 110,
})


def _save(fig, path: Path) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, bbox_inches="tight", facecolor="white")
    buf = io.BytesIO()
    fig.savefig(buf, format="png", bbox_inches="tight", facecolor="white")
    plt.close(fig)
    return base64.b64encode(buf.getvalue()).decode()


def timeline_chart(a: dict, out: Path) -> str:
    s = a["system"]
    w = pd.read_parquet(PROCESSED / s / "windows.parquet")
    has_lat = w["p95_latency_ms"].notna().any()
    n = 3 if has_lat else 2
    fig, axes = plt.subplots(n, 1, figsize=(10, 1.9 * n + 0.6), sharex=True)
    x = w["window_start"]
    width = pd.Timedelta(a["window"]) * 0.8
    ax = axes[0]
    ax.bar(x, w["log_count"], width=width, color=BLUE, align="edge", linewidth=0)
    ax.set_ylabel("lines / window")
    ax.set_title(f"{a['name']}: log volume, problems and incidents", pad=28)
    for i in a["incidents"]:
        c = INC_COLORS.get(i.get("severity", "SEV4"), GRAY)
        for axx in axes:
            axx.axvspan(pd.Timestamp(i["start"]), pd.Timestamp(i["end"]), color=c, alpha=0.22, linewidth=0)
    ax2 = axes[1]
    ax2.plot(x, w["error_count"], color="#dc3c3d", linewidth=2, label="ERROR+ lines")
    ax2.plot(x, w["warn_count"], color="#d28e05", linewidth=2, label="WARN lines")
    lab = w["label_count"] > 0
    ax2.scatter(x[lab], w.loc[lab, "label_count"], s=14, color=INK, zorder=3,
                label=f"{a['evaluation']['label_source']}-labelled anomalies")
    ax2.set_ylabel("lines / window")
    ax2.legend(loc="upper left", ncol=3, fontsize=8)
    if has_lat:
        axes[2].plot(x, w["p95_latency_ms"], color=BLUE, linewidth=2)
        axes[2].set_ylabel("p95 latency (ms)")
    handles = [plt.Rectangle((0, 0), 1, 1, color=c, alpha=0.4) for c in INC_COLORS.values()]
    ax.legend(handles, [f"{k} incident" for k in INC_COLORS], loc="lower center", bbox_to_anchor=(0.5, 1.12),
              ncol=4, fontsize=8)
    fig.autofmt_xdate()
    return _save(fig, out)


def severity_mix_chart(sev: dict, out: Path) -> str:
    dist = pd.DataFrame(sev["predicted_distribution"]).T[list(SEV_COLORS)]
    pct = dist.div(dist.sum(1), axis=0) * 100
    fig, ax = plt.subplots(figsize=(9, 0.45 * len(pct) + 1.2))
    left = pd.Series(0.0, index=pct.index)
    for cls, col in SEV_COLORS.items():
        ax.barh(pct.index, pct[cls], left=left, color=col, edgecolor="white", linewidth=2, label=cls)
        left += pct[cls]
    ax.set_xlim(0, 100)
    ax.set_xlabel("% of lines")
    ax.grid(axis="y", visible=False)
    ax.set_title("Event severity per system (classifier output)")
    ax.legend(ncol=4, loc="lower center", bbox_to_anchor=(0.5, 1.08), fontsize=8)
    for i, sys_ in enumerate(pct.index):
        crit = int(dist.loc[sys_, "CRITICAL"])
        err = int(dist.loc[sys_, "ERROR"])
        ax.text(101, i, f"{crit} crit / {err} err", va="center", fontsize=8, color=INK2)
    return _save(fig, out)


def bgl_baseline_chart(sev: dict, out: Path) -> str | None:
    g, b = sev.get("gold_critical"), sev.get("bgl_native_fatal_baseline")
    if not (g and b):
        return None
    metrics = ["precision", "recall", "f1"]
    fig, ax = plt.subplots(figsize=(6, 2.6))
    xs = range(len(metrics))
    ax.bar([i - 0.2 for i in xs], [b[m] for m in metrics], width=0.38, color=GRAY, label="native level = FATAL")
    ax.bar([i + 0.2 for i in xs], [g[m] for m in metrics], width=0.38, color=BLUE,
           label="LogPulse classifier = CRITICAL (unseen templates)")
    for i, m in enumerate(metrics):
        ax.text(i - 0.2, b[m] + 0.02, f"{b[m]:.2f}", ha="center", fontsize=8, color=INK2)
        ax.text(i + 0.2, g[m] + 0.02, f"{g[m]:.2f}", ha="center", fontsize=8, color=INK)
    ax.set_xticks(list(xs), [m.upper() if m == "f1" else m for m in metrics])
    ax.set_ylim(0, 1.15)
    ax.grid(axis="x", visible=False)
    ax.set_title("BGL: finding the real alerts")
    ax.legend(loc="upper center", bbox_to_anchor=(0.5, -0.12), ncol=1, fontsize=8)
    return _save(fig, out)


# ------------------------------------------------------------------------- markdown
def _md_table(rows: list[dict], cols: list[str]) -> str:
    if not rows:
        return "_none_\n"
    out = "| " + " | ".join(cols) + " |\n|" + "---|" * len(cols) + "\n"
    for r in rows:
        out += "| " + " | ".join(str(r.get(c, "")).replace("|", "\\|").replace("\n", " ")[:120] for c in cols) + " |\n"
    return out


def system_markdown(a: dict) -> str:
    ex, ev, sig = a["exploration"], a["evaluation"], a["early_signals"]
    md = [f"# {a['name']} — Day 1 analysis\n",
          f"**Category:** {a['category']}  \n**Why this dataset:** {a['why']}\n",
          "## Summary\n", *[f"- {f}" for f in a.get("summary", {}).get("facts", [])], "",
          "## Milestone 1 — exploration\n",
          f"- Lines: {ex['lines']:,} (parse rate {ex['parse']['parse_rate']:.1%}); time {ex['time_start']} → {ex['time_end']} ({ex['span']})",
          f"- Window: {a['window']} · mean {ex['lines_per_window']['mean']} lines/window, busiest {ex['lines_per_window']['busiest_window']} ({ex['lines_per_window']['max']})",
          f"- Services ({ex['services']['count']}): {ex['services']['top']}",
          f"- Native levels: {ex['native_levels']} → normalised: {ex['levels']}",
          f"- Classifier severity: {ex.get('severity_classes')}",
          f"- Entities: {ex['entities']['count']} (coverage {ex['entities']['coverage']:.0%}); top {dict(list(ex['entities']['top'].items())[:5])}",
          f"- Labels: {ex['labels']}"]
    for n in ex["parse"].get("notes", []):
        md.append(f"- Note: {n}")
    if "latency_ms" in ex:
        md.append(f"- Latency: {ex['latency_ms']}")
    if "native_level_vs_label" in ex:
        md.append(f"- Native level vs ground truth: {ex['native_level_vs_label']}")
    md += ["\n### Top templates\n", _md_table(ex["templates"]["top"], ["template_id", "count", "level", "severity_class", "template"]),
           "### Most severe templates (classifier)\n",
           _md_table(ex["templates"].get("critical_and_error", []), ["template_id", "count", "severity_class", "anomaly_rate", "template"]),
           "## Milestone 2 — anomalies & incidents\n",
           f"{a['counts']['flagged_windows']} of {a['counts']['windows']} windows flagged → {a['counts']['incidents']} incidents.\n"]
    for i in a["incidents"][:8]:
        md += [f"### {i['id']} · {i.get('severity', '')} ({i.get('severity_meaning', '')}) · {i['start']} → {i['end']}",
               f"- Score {i['score']}, detectors {i['detectors']}, {i['lines']} lines ({i.get('critical_lines', 0)} critical, {i['error_lines']} error-level), "
               f"{i['distinct_templates']} templates{' — alert storm' if i['storm'] else ''}{' — recurring (expected)' if i['recurring'] else ''}",
               f"- Why flagged: {'; '.join(i['reasons'])}",
               f"- Severity points: {'; '.join(i.get('severity_breakdown', []))}",
               f"- Services {i['top_services']} · entities {i['top_entities']}",
               "- Evidence:"]
        md += [f"  - `{e['raw'][:220]}`" for e in i["evidence"][:4]]
        md.append("")
    md += ["## Early-warning signals\n",
           f"Failure onsets from {sig['onset_source']}: {sig['onsets']} · look-back {sig['lookback']}\n",
           _md_table(sig["template_precursors"], ["template", "level", "support", "precedes_pct", "baseline_pct", "lift", "median_lead_s", "is_failure_template"]),
           _md_table(sig["metric_precursors"], ["metric", "pre_failure_mean", "normal_mean", "ratio", "elevated"]),
           "## Evaluation\n", f"```\n{pd.json_normalize(ev, sep='.').T.to_string(header=False)}\n```\n"]
    return "\n".join(md)


# ------------------------------------------------------------------------- html
CSS = """
:root{--bg:#f9f9f9;--card:#fff;--ink:#191919;--ink2:#666;--line:#e7e7e7;--accent:#257de0}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:14px/1.5 system-ui,-apple-system,Segoe UI,Roboto,sans-serif}
main{max-width:1100px;margin:0 auto;padding:24px 16px 64px}h1{font-size:26px;margin:0 0 4px}h2{font-size:19px;margin:36px 0 10px;border-bottom:1px solid var(--line);padding-bottom:6px}
h3{font-size:15px;margin:18px 0 6px}.sub{color:var(--ink2)}.card{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:14px 16px;margin:10px 0}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(160px,1fr));gap:10px}.kpi b{display:block;font-size:22px}.kpi span{color:var(--ink2);font-size:12px}
table{border-collapse:collapse;width:100%;font-size:12.5px}td,th{border-bottom:1px solid var(--line);padding:5px 6px;text-align:left;vertical-align:top}th{color:var(--ink2);font-weight:600}
code,pre{font:12px/1.45 ui-monospace,Consolas,monospace;background:#f3f3f3;border-radius:4px}code{padding:1px 4px}pre{padding:10px;overflow-x:auto;white-space:pre-wrap}
img{max-width:100%;height:auto}.pill{display:inline-block;padding:1px 8px;border-radius:10px;font-size:12px;font-weight:600;color:#fff}
.SEV1{background:#dc3c3d}.SEV2{background:#f18a59}.SEV3{background:#fbb315;color:#0b0b0b}.SEV4{background:#c2c2c2;color:#0b0b0b}
.ev{font:12px ui-monospace,Consolas,monospace;color:#333;margin:2px 0;overflow-wrap:anywhere}.tblwrap{overflow-x:auto}
"""


def _tbl(rows: list[dict], cols: list[str], trunc: int = 110) -> str:
    if not rows:
        return "<p class='sub'>none</p>"
    h = "<div class='tblwrap'><table><tr>" + "".join(f"<th>{html.escape(c)}</th>" for c in cols) + "</tr>"
    for r in rows:
        h += "<tr>" + "".join(f"<td>{html.escape(str(r.get(c, ''))[:trunc])}</td>" for c in cols) + "</tr>"
    return h + "</table></div>"


def write_reports(analyses: dict, sev: dict, overall: list[str]) -> list[str]:
    REPORTS.mkdir(parents=True, exist_ok=True)
    imgs = {}
    for s, a in analyses.items():
        imgs[s] = timeline_chart(a, REPORTS / s / "timeline.png")
        (REPORTS / s / "report.md").write_text(system_markdown(a), encoding="utf-8")
    mix = severity_mix_chart(sev, REPORTS / "severity_mix.png")
    bgl = bgl_baseline_chart(sev, REPORTS / "bgl_fatal_vs_classifier.png")
    (REPORTS / "langgraph_day1.mmd").write_text(mermaid(), encoding="utf-8")

    cv = sev["unseen_template_cv"]
    total_inc = sum(len(a["incidents"]) for a in analyses.values())
    total_lines = sum(a["exploration"]["lines"] for a in analyses.values())
    body = [f"<h1>LogPulse — Day 1: Build the System's Eyes</h1>"
            f"<p class='sub'>{len(analyses)} systems (one per Loghub category) · {total_lines:,} lines · "
            f"severity classification + anomaly detection · orchestrated with LangGraph</p>",
            "<div class='grid'>",
            f"<div class='card kpi'><b>{len(analyses)}</b><span>systems analysed</span></div>",
            f"<div class='card kpi'><b>{total_lines:,}</b><span>log lines parsed</span></div>",
            f"<div class='card kpi'><b>{cv['accuracy']:.0%}</b><span>severity accuracy on unseen templates</span></div>",
            f"<div class='card kpi'><b>{total_inc}</b><span>incidents (SEV1–SEV4)</span></div>"]
    if sev.get("gold_critical"):
        body.append(f"<div class='card kpi'><b>{sev['gold_critical']['f1']:.2f}</b><span>BGL alert F1 (native FATAL: "
                    f"{sev['bgl_native_fatal_baseline']['f1']:.2f})</span></div>")
    body.append("</div><h2>Key findings</h2><div class='card'><ul>" + "".join(f"<li>{html.escape(o)}</li>" for o in overall) + "</ul></div>")

    body.append("<h2>Datasets: one per system category</h2>" + _tbl(
        [{"system": a["name"], "category": a["category"], "lines": a["exploration"]["lines"],
          "labels": a["exploration"]["labels"]["source"], "why": a["why"]} for a in analyses.values()],
        ["system", "category", "lines", "labels", "why"], 400))

    body.append("<h2>Severity classification</h2>")
    body.append(f"<div class='card'><img alt='severity mix per system' src='data:image/png;base64,{mix}'></div>")
    if bgl:
        body.append(f"<div class='card'><img alt='BGL native FATAL vs classifier' src='data:image/png;base64,{bgl}'></div>")
    per_cls = [{"class": c, **{k: v for k, v in m.items() if k in ("precision", "recall", "f1-score", "support")}}
               for c, m in cv["per_class"].items()]
    body.append("<div class='card'><h3>Unseen-template cross-validation</h3>" + _tbl(per_cls, ["class", "precision", "recall", "f1-score", "support"])
                + "<h3>Leave-one-system-out (train on 5, classify the 6th)</h3>"
                + _tbl([{"held-out system": k, **v} for k, v in sev["leave_one_system_out"].items()], ["held-out system", "macro_f1", "accuracy"])
                + "</div>")

    body.append("<h2>Multi-agent orchestration (LangGraph)</h2><div class='card'><pre>"
                + html.escape(mermaid()) + "</pre></div>")

    for s, a in analyses.items():
        ex, sig = a["exploration"], a["early_signals"]
        body.append(f"<h2>{html.escape(a['name'])} <span class='sub'>· {html.escape(a['category'])}</span></h2>")
        body.append("<div class='card'><ul>" + "".join(f"<li>{html.escape(f)}</li>" for f in a.get("summary", {}).get("facts", [])) + "</ul></div>")
        body.append(f"<div class='card'><img alt='{s} timeline' src='data:image/png;base64,{imgs[s]}'></div>")
        body.append("<h3>Top incidents</h3>")
        for i in a["incidents"][:4]:
            ev = "".join(f"<div class='ev'>{html.escape(e['raw'][:240])}</div>" for e in i["evidence"][:3])
            body.append(f"<div class='card'><span class='pill {i.get('severity', 'SEV4')}'>{i.get('severity', '')}</span> "
                        f"<b>{i['id']}</b> · {i['start'][:19]} → {i['end'][:19]} · {i['lines']} lines, "
                        f"{i.get('critical_lines', 0)} critical<br><span class='sub'>{html.escape('; '.join(i.get('severity_breakdown', [])))}</span>"
                        f"<br><span class='sub'>Detected by: {html.escape('; '.join(i['reasons']))}</span>{ev}</div>")
        body.append("<h3>Early-warning signals</h3>" + _tbl(
            sig["template_precursors"][:6], ["template", "level", "support", "precedes_pct", "baseline_pct", "lift", "median_lead_s"]))
        body.append(_tbl([m for m in sig["metric_precursors"]], ["metric", "pre_failure_mean", "normal_mean", "ratio", "elevated"]))

    page = (f"<!doctype html><html lang='en'><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'>"
            f"<title>LogPulse Day 1</title><style>{CSS}</style></head><body><main>{''.join(body)}</main></body></html>")
    (REPORTS / "day1_report.html").write_text(page, encoding="utf-8")
    md = ["# LogPulse — Day 1 summary\n", *[f"- {o}" for o in overall], "",
          *[f"## {a['name']}\n" + "\n".join(f"- {f}" for f in a.get("summary", {}).get("facts", [])) + "\n" for a in analyses.values()]]
    (REPORTS / "day1_summary.md").write_text("\n".join(md), encoding="utf-8")
    return ["reports/day1_report.html", "reports/day1_summary.md"] + [f"reports/{s}/report.md" for s in analyses]
