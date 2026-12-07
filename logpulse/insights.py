"""Plain-language findings, built only from computed facts.

Deterministic by default. With use_llm=True (env LOGPULSE_LLM=ollama, OLLAMA_MODEL,
OLLAMA_URL) a local LLM rewrites the same bullet facts into a short paragraph; it is
told not to add facts, and on any failure the deterministic text is used.
"""
from __future__ import annotations

import json
import os
import urllib.request


def _fmt_s(sec) -> str:
    if sec is None:
        return "n/a"
    sec = float(sec)
    for unit, n in (("d", 86400), ("h", 3600), ("min", 60)):
        if sec >= n:
            return f"{sec / n:.1f} {unit}"
    return f"{sec:.0f} s"


def system_facts(a: dict) -> list[str]:
    ex, ev, sig = a["exploration"], a["evaluation"], a["early_signals"]
    f = [f"{ex['lines']:,} lines from {ex['services']['count']} services, {ex['templates']['count']} event templates, "
         f"{ex['time_start'][:19]} to {ex['time_end'][:19]} (window {a['window']})."]
    sc = ex.get("severity_classes", {})
    if sc:
        f.append("Event severity (classifier): " + ", ".join(f"{k} {v:,}" for k, v in sc.items()) + ".")
    lv = ex.get("native_level_vs_label")
    if lv and "FATAL" in lv:
        fat = lv["FATAL"]
        tot = fat.get("normal", 0) + fat.get("anomaly", 0)
        f.append(f"Native level is unreliable: {fat.get('normal', 0)} of {tot} FATAL lines are not real alerts "
                 f"({100 * fat.get('normal', 0) / max(tot, 1):.0f}%).")
    lab = ex["labels"]
    f.append(f"Labels: {lab['source']}, {lab['positive_lines']} anomalous lines ({100 * lab['positive_rate']:.1f}%)."
             + (f" Alert types: {', '.join(list(lab['alert_types'])[:4])}." if lab["alert_types"] else ""))
    inc = a["incidents"]
    by = a["counts"]["by_severity"]
    f.append(f"{len(inc)} incidents from {a['counts']['flagged_windows']} flagged windows"
             + (": " + ", ".join(f"{k} x{v}" for k, v in sorted(by.items())) if by else "") + ".")
    for i in inc[:3]:
        svc = ", ".join(list(i["top_services"])[:2]) or "-"
        ent = ", ".join(list(i["top_entities"])[:2]) or "-"
        tt = i["top_templates"][0]["template"][:90] if i["top_templates"] else "-"
        f.append(f"{i['id']} {i.get('severity', i['risk'])} {i['start'][:19]} ({i['duration']}): {i['lines']} lines, "
                 f"{i.get('critical_lines', 0)} critical; services {svc}; entities {ent}; dominant event '{tt}'.")
    prec = [p for p in sig["template_precursors"] if not p["is_failure_template"]][:2]
    for p in prec:
        f.append(f"Early signal: '{p['template'][:80]}' appears before {p['precedes_pct']}% of failure onsets "
                 f"(baseline {p['baseline_pct']}%, lift {p['lift']}x, median lead {_fmt_s(p['median_lead_s'])}).")
    for m in [m for m in sig["metric_precursors"] if m["elevated"]][:2]:
        f.append(f"Early signal: {m['metric']} is {m['ratio'] or 'far'}x normal in the {sig['lookback']} before failures.")
    on = ev.get("onset_level")
    if on and on.get("onsets"):
        f.append(f"Detection vs {ev['label_source']} labels: {on['detected_pct']}% of failure onsets flagged, "
                 f"{on['early_pct']}% flagged before onset (median lead {_fmt_s(on['median_lead_s'])}).")
    return f


def _ollama(prompt: str) -> str | None:
    url = os.environ.get("OLLAMA_URL", "http://localhost:11434") + "/api/generate"
    body = json.dumps({"model": os.environ.get("OLLAMA_MODEL", "llama3.1"), "prompt": prompt,
                       "stream": False, "options": {"temperature": 0}}).encode()
    try:
        req = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.loads(r.read())["response"].strip()
    except Exception:
        return None


def summarize_system(a: dict, use_llm: bool = False) -> dict:
    facts = system_facts(a)
    text = None
    if use_llm and os.environ.get("LOGPULSE_LLM", "ollama") == "ollama":
        text = _ollama("Rewrite these log-analysis findings as a 4-sentence briefing for an on-call engineer. "
                       "Use ONLY these facts, keep every number exact, add nothing.\n- " + "\n- ".join(facts))
    return {"facts": facts, "narrative": text or " ".join(facts[:1] + facts[3:6]), "llm_used": bool(text)}


def summarize_overall(analyses: dict, sev: dict) -> list[str]:
    out = []
    cv = sev["unseen_template_cv"]
    out.append(f"Severity classifier on unseen templates: accuracy {cv['accuracy']}, macro-F1 {cv['macro_f1']} "
               f"across {len(cv['per_system'])} systems.")
    g, b = sev.get("gold_critical"), sev.get("bgl_native_fatal_baseline")
    if g and b:
        out.append(f"BGL real alerts: classifier CRITICAL F1 {g['f1']} (P {g['precision']}, R {g['recall']}) vs "
                   f"native FATAL F1 {b['f1']} (P {b['precision']}): {b['fatal_but_normal']} false FATALs removed.")
    sev_counts: dict = {}
    for a in analyses.values():
        for k, v in a["counts"]["by_severity"].items():
            sev_counts[k] = sev_counts.get(k, 0) + v
    out.append("Incidents across all systems: " + ", ".join(f"{k} x{v}" for k, v in sorted(sev_counts.items())) + ".")
    top = sorted((i for a in analyses.values() for i in a["incidents"]),
                 key=lambda i: (i.get("severity", "SEV9"), -i.get("severity_points", 0)))[:5]
    for i in top:
        out.append(f"{i['id']} ({i.get('severity')}, {i.get('severity_points')} pts): {i['start'][:19]}, "
                   f"{i['lines']} lines, {i.get('critical_lines', 0)} critical.")
    return out
