"""Steps 2-4: enrich, build the timeline, rank root-cause candidates (with evidence).

Candidates are the services (BGL: KERNEL, APP, MMCS...; OpenStack: nova-api, nova-compute...) that
wrote abnormal lines inside the incident. Each gets six 0..1 factors:
  earliest   went abnormal first (1 = first, 0 = last)
  upstream   share of the other affected services that depend on it (topology YAML)
  severity   worst level of its abnormal lines / 4
  impact     share of the incident's abnormal lines it wrote
  burst      its ERROR/FATAL rate now vs its own last 24 h (history.py; a chronically noisy service scores low)
  history    how often it was the real culprit in EARLIER confirmed failures (history.py; past labels only)
score = weighted sum (configs/correlation.yaml). Each candidate also gets its location
(the host / midplane / rack holding most of its abnormal lines) and evidence event_ids.
Labels enter only through `history`, and only those of failures settled before the incident started.
"""
import json
import re

import pandas as pd

from backend.correlation.grouping import abnormal, span
from backend.correlation.history import burst_scores, history_score
from backend.correlation.inputs import rows_by_entity, rows_by_id

RANK = {"High": 0, "Medium": 1, "Low": 2}
LEVEL = {4: "FATAL", 3: "ERROR", 2: "ERROR", 1: "WARN", 0: "INFO"}
CARD = {"C": "compute card", "I": "I/O card", "L": "link card"}
CARD_RX = re.compile(r"-([CI]):J\d|-(L)\d")      # R30-M0-N9-C:J16-U01 -> C, R27-M1-L3-U18-C -> L


def _iso(t) -> str:
    return pd.Timestamp(t).isoformat()


def incident_lines(cl: pd.DataFrame, ev: pd.DataFrame, coverage: str) -> pd.DataFrame:
    """All event lines of the incident: its time span, plus the lines of any VM/entity in it."""
    start, end = cl["start"].min(), cl["end"].max()
    parts = [span(ev, start, end + pd.Timedelta("1ms"))]
    ents = cl.loc[cl["scope"] == "entity", "scope_value"].astype(str).tolist()
    if ents:
        parts.append(rows_by_entity(ev, ents))
    ids = [i for e in cl["evidence"] for i in e]
    parts.append(rows_by_id(ev, ids))
    lines = pd.concat(parts).drop_duplicates("event_id")
    return lines.sort_values(["ts", "event_id"], kind="stable")


def location(lines: pd.DataFrame, share: float) -> dict:
    """Narrowest place holding >= `share` of the lines: host, then midplane, then rack.
    The most affected rack (`top_rack`) is always reported, even when the lines are spread out."""
    n = len(lines)
    top_rack = {}
    if "rack" in lines and lines["rack"].notna().any():
        vr = lines["rack"].dropna().astype(str).value_counts()
        top_rack = {"top_rack": vr.index[0], "top_rack_share": round(vr.iloc[0] / n, 2), "n_racks": int(vr.size)}
    if "host" in lines and lines["host"].notna().any():
        vh = lines["host"].dropna().astype(str).value_counts()
        top_rack.update({"top_host": vh.index[0], "top_host_share": round(vh.iloc[0] / n, 2)})
    for col, kind in (("host", "host"), ("midplane", "midplane"), ("rack", "rack")):
        if col in lines and lines[col].notna().any():
            vc = lines[col].dropna().astype(str).value_counts()
            if n and vc.iloc[0] / n >= share:
                loc = {"kind": kind, "value": vc.index[0], "share": round(vc.iloc[0] / n, 2), **top_rack}
                if kind == "host":
                    m = CARD_RX.search(vc.index[0])
                    if m:
                        loc["card"] = CARD[m.group(1) or m.group(2)]
                return loc
    if top_rack:
        return {"kind": "spread", "value": f"{top_rack['n_racks']} racks", "share": 0.0, **top_rack}
    if "entity_id" in lines and lines["entity_id"].notna().any():
        vc = lines["entity_id"].dropna().astype(str).value_counts()
        return {"kind": "entity", "value": vc.index[0], "share": round(vc.iloc[0] / n, 2) if n else 0.0}
    return {"kind": "unknown", "value": "", "share": 0.0}


def _evidence(lines: pd.DataFrame, prefer: set, k: int) -> list[str]:
    """First abnormal line, then the cited Agent 1 evidence, then worst/rarest distinct templates."""
    if lines.empty:
        return []
    first = [str(lines["event_id"].iloc[0])]
    cited = [i for i in lines["event_id"].astype(str) if i in prefer]
    rar = lines["template_id"].map(lines["template_id"].value_counts()).astype(float)
    worst = (lines.assign(_r=-rar.to_numpy()).sort_values(["severity", "_r"], ascending=False)
             .drop_duplicates("template_id")["event_id"].astype(str).tolist())
    out = []
    for i in first + cited + worst:
        if i not in out:
            out.append(i)
    return out[:k]


def rank_causes(ab: pd.DataFrame, topo, s: dict, prefer: set, burst: dict | None = None,
                prior: dict | None = None) -> list[dict]:
    if ab.empty:
        return []
    w = s["weights"]
    g = ab.groupby(ab["service"].astype(str), sort=False)
    stats = pd.DataFrame({"first": g["ts"].min(), "n": g.size(), "max_sev": g["severity"].max()})
    stats = stats.sort_values("first")
    affected = stats.index.tolist()
    order = stats["first"].rank(method="min") - 1
    span_n = max(len(stats) - 1, 1)
    out = []
    for c, r in stats.iterrows():
        f = {"earliest": 1.0 if len(stats) == 1 else round(1 - order[c] / span_n, 3),
             "upstream": round(topo.upstream_share(c, affected), 3),
             "severity": round(int(r["max_sev"]) / 4, 3),
             "impact": round(r["n"] / len(ab), 3),
             "burst": (burst or {}).get(c, 0.5) if burst is not None else 0.5,
             "history": history_score(prior, c)}
        score = round(sum(w[k] * f[k] for k in w), 3)
        mine = ab[ab["service"].astype(str) == c]
        loc = location(mine, s["location_share"])
        th = topo.hosts(c)
        if loc["kind"] in ("unknown", "entity") and len(th) == 1:
            loc = {**loc, "kind": "topology_host", "value": th[0], "share": 1.0,
                   **({"entities": loc["value"]} if loc["kind"] == "entity" else {})}
        h, n_past = (prior or {}).get(c, (0, 0))
        out.append({"component": c, "score": score, "factors": f, "past_culprit": [int(h), int(n_past)], "first_abnormal": _iso(r["first"]),
                    "worst_level": LEVEL.get(int(r["max_sev"]), str(int(r["max_sev"]))), "abnormal_lines": int(r["n"]),
                    "location": loc, "topology": topo.info(c),
                    "evidence_event_ids": _evidence(mine, prefer, s["evidence_per_cause"])})
    out.sort(key=lambda x: -x["score"])
    for i, c in enumerate(out, 1):
        c["rank"] = i
        c["explanation"] = _explain(c, affected, topo)
    return out


def _explain(c: dict, affected: list[str], topo) -> str:
    f, bits = c["factors"], []
    bits.append("first to go abnormal" if f["earliest"] == 1 else f"went abnormal at {c['first_abnormal'][11:19]}")
    deps = [o for o in affected if o != c["component"] and c["component"].lower() in topo.all_deps(o)]
    if deps:
        bits.append(f"{', '.join(deps)} depend{'s' if len(deps) == 1 else ''} on it")
    bits.append(f"worst level {c['worst_level']}")
    if f.get("burst", 0.5) >= 0.8:
        bits.append("errors far above its own last 24 h")
    elif f.get("burst", 0.5) <= 0.2:
        bits.append("logs errors like this routinely")
    h, n = c.get("past_culprit", [0, 0])
    if n >= 3:
        bits.append(f"the real cause in {h} of {n} past failures it was part of")
    if f["impact"] < 0.10:
        bits.append(f"only {c['abnormal_lines']} of the abnormal lines (the rest are elsewhere)")
    else:
        bits.append(f"{f['impact']:.0%} of abnormal lines")
    loc = c["location"]
    if loc["kind"] in ("host", "midplane", "rack"):
        card = loc.get("card", "")
        bits.append(f"concentrated on {loc['kind']} {loc['value']} ({loc['share']:.0%})"
                    + (f", {'an' if card[:1] in 'AEIOU' else 'a'} {card}" if card else ""))
    elif loc["kind"] == "spread":
        bits.append(f"spread over {loc['value']} (most on {loc['top_rack']}, {loc['top_rack_share']:.0%})")
    elif loc["kind"] == "entity":
        bits.append(f"VM {loc['value'][:8]}")
    elif loc["kind"] == "topology_host":
        bits.append(f"runs on {loc['value']} (only host of {c['component']} in the topology)")
    return f"{c['component']}: " + "; ".join(bits)


def confidence(causes: list[dict]) -> str:
    """High only when the top cause clearly beats the others AND it is pinned to one place.
    One single candidate is not "clearly beating" anything; a cause spread everywhere is not pinned."""
    if not causes:
        return "Low"
    top = causes[0]
    margin = top["score"] - (causes[1]["score"] if len(causes) > 1 else 0)
    pinned = top["location"]["kind"] in ("host", "midplane", "rack", "entity", "topology_host")
    if len(causes) == 1:                        # only one component went abnormal: nothing to beat
        return "Medium" if pinned else "Low"
    level = 0 if (top["score"] >= 0.6 and margin >= 0.2) else 1 if margin >= 0.1 else 2
    if not pinned:
        level = min(level + 1, 2)
    # Not penalised: a cause that wrote few of the abnormal lines. Tested on BGL: the 29 High-confidence
    # incidents whose top cause had < 10% of the lines were all real failures, right rack 97% vs 39% by chance
    # (one node breaks first; the other lines are noise elsewhere).
    return ["High", "Medium", "Low"][level]


def timeline(cl: pd.DataFrame, ab: pd.DataFrame, causes: list[dict], k: int) -> list[dict]:
    """Agent 1's anomaly starts + the first abnormal line per service and per rack, in time order."""
    rows = [{"ts": _iso(a.start), "kind": "anomaly", "anomaly_id": a.anomaly_id, "severity": a.severity,
             "text": str(a.explanation)[:160]} for a in cl.itertuples(index=False)]
    if len(ab):
        for col, kind in (("service", "first_abnormal_in_service"), ("rack", "first_abnormal_in_rack")):
            if ab[col].notna().any():
                firsts = ab.dropna(subset=[col]).drop_duplicates(col)
                if kind.endswith("rack"):
                    firsts = firsts.head(5)
                for e in firsts.itertuples(index=False):
                    rows.append({"ts": _iso(e.ts), "kind": kind, "component": str(e.service),
                                 "where": str(e.host) if pd.notna(e.host) else (str(e.entity_id) if pd.notna(e.entity_id) else ""),
                                 "level": LEVEL.get(int(e.severity), ""), "template": str(e.template)[:120],
                                 "event_id": str(e.event_id)})
    rows.sort(key=lambda r: (r["ts"], r["kind"] != "anomaly"))
    seen, out = set(), []
    for r in rows:
        key = r.get("event_id") or r.get("anomaly_id")
        if key not in seen:
            seen.add(key)
            out.append(r)
    return out[:k]


def phases(cl: pd.DataFrame, entities: pd.DataFrame) -> list[dict]:
    """OpenStack: which lifecycle phase of each slow VM was furthest from normal (from entities)."""
    ents = cl.loc[cl["scope"] == "entity", "scope_value"].astype(str).tolist()
    if not ents or entities.empty:
        return []
    zc = [c for c in entities.columns if c.startswith("f_") and c.endswith("_z")]
    out = []
    for e in entities[entities["entity_id"].astype(str).isin(ents)].itertuples(index=False):
        d = e._asdict()
        if not zc:
            continue
        z = {c[2:-2]: float(d[c]) for c in zc if pd.notna(d.get(c))}
        if not z:
            continue
        parts = {k: v for k, v in z.items() if k not in ("build", "lifetime")}   # build contains spawn
        ph = max(parts, key=parts.get) if parts else max(z, key=z.get)
        if "build" in z and parts and z["build"] > 1.25 * parts[ph]:
            ph = "build"                                                      # the slow part is outside the sub-phases
        worst = f"f_{ph}_z"
        out.append({"entity_id": d["entity_id"], "phase": ph, "z": round(float(d[worst]), 1),
                    "seconds": None if pd.isna(d.get(f"f_{ph}_s")) else round(float(d[f"f_{ph}_s"]), 1)})
    return out


def build(cl: pd.DataFrame, ev: pd.DataFrame, coverage: str, topo, s: dict, entities: pd.DataFrame,
          prior: dict | None = None) -> dict:
    lines = incident_lines(cl, ev, coverage)
    ids = [i for e in cl["evidence"] for i in e]
    if len(cl) and (cl["scope"] == "entity").all():
        # slow-VM incidents: only the VMs' own lines count; other lines in the same minutes
        # (e.g. routine imagecache WARNs) say nothing about these VMs
        ents = set(cl["scope_value"].astype(str))
        lines = lines[lines["entity_id"].astype(object).isin(ents) | lines["event_id"].isin(set(ids))]
    ab = abnormal(lines, ids, s["abnormal_min_severity"])
    signals = set(cl["signal"].astype(str)) if "signal" in cl else set()
    cited = lines[lines["event_id"].isin(set(ids))]
    if (ab["severity"] < 1).all() and "latency" in signals and lines["latency_ms"].notna().any():
        lat = lines["latency_ms"].astype(float)
        ab = lines[lat >= lat.quantile(0.95)]          # the slowest 5% of requests in the incident
        cited = cited[cited["latency_ms"].notna()]     # only Agent 1's evidence that is itself a request
    elif len(ab):                    # Agent 1's evidence joins only if it is at least as severe as the abnormal lines
        cited = cited[cited["severity"] >= ab["severity"].min()]
    ab = pd.concat([ab, cited]).drop_duplicates("event_id").sort_values(["ts", "event_id"], kind="stable")
    burst = burst_scores(ab, ev, cl["start"].min(), cl["end"].max(), s) if coverage == "full" else None
    causes = rank_causes(ab, topo, s, set(ids), burst, prior)
    top = causes[0] if causes else None
    silent = topo.silent_dependencies(top["component"], set(ab["service"].astype(str))) if top else []
    ph = phases(cl, entities)
    sev = min(cl["severity"], key=lambda x: RANK.get(x, 9))
    strength = evidence_strength(ab, ph)
    conf = confidence(causes)
    if strength == "statistical":
        conf = "Low"
    expl = _incident_explanation(cl, top, silent, ph, strength)
    ev_ids = []
    for c in causes[:3]:
        ev_ids += [i for i in c["evidence_event_ids"] if i not in ev_ids]
    hosts = ab["host"].dropna().astype(str).value_counts()
    ents = cl.loc[cl["scope"] == "entity", "scope_value"].astype(str).tolist()
    return {"start": cl["start"].min(), "end": cl["end"].max(), "anomaly_ids": cl["anomaly_id"].tolist(),
            "severity": sev, "services": ab["service"].astype(str).value_counts().to_dict(),
            "hosts": hosts.head(20).to_dict(), "n_hosts": int(hosts.size),
            "racks": ab["rack"].dropna().astype(str).value_counts().head(20).to_dict(),
            "entity_ids": ents, "timeline": timeline(cl, ab, causes, s["timeline_max"]), "root_causes": causes,
            "confidence": conf, "evidence_strength": strength, "suspected_dependencies": silent, "phases": ph,
            "evidence_event_ids": ev_ids or ids[:5], "explanation": expl, "n_abnormal_lines": int(len(ab)),
            "templates": ab["template"].astype(str).value_counts().head(5).to_dict()}


def evidence_strength(ab: pd.DataFrame, ph: list) -> str:
    """errors (ERROR/FATAL lines) > phase (a VM lifecycle phase far from normal) > warnings (WARN lines)
    > statistical (only a statistical signal from Agent 1: no warning or error lines at all)."""
    worst = int(ab["severity"].max()) if len(ab) else 0
    if worst >= 2:
        return "errors"
    if ph:                           # a lifecycle phase far from normal is stronger than a WARN line
        return "phase"
    return "warnings" if worst == 1 else "statistical"


def _incident_explanation(cl, top, silent, ph, strength="errors") -> str:
    n = len(cl)
    head = f"{n} related anomal{'y' if n == 1 else 'ies'}"
    if top is None:
        return head + "; no abnormal log lines to rank."
    loc = top["location"]
    where = {"host": f" on host {loc['value']}", "midplane": f" on midplane {loc['value']}", "rack": f" on rack {loc['value']}",
             "topology_host": f" on compute host {loc['value']}",
             "spread": f", system-wide ({loc['value']}; most on {loc.get('top_rack')})"}.get(loc["kind"], "")
    txt = f"{head}. Most likely root cause: {top['component']}{where} (score {top['score']:.2f})."
    if ph:
        worst = max(ph, key=lambda p: p["z"])
        txt += f" Slowest phase: {worst['phase']} ({worst['seconds']} s, z={worst['z']})."
    if silent:
        txt += f" Upstream dependencies to check (no abnormal lines of their own here): {', '.join(silent)}."
    if strength == "statistical":
        sig = str(cl.iloc[0]["explanation"])[:90]
        txt += f" Evidence is statistical only (no warning or error lines): {sig}. Treat as a lead, not a confirmed fault."
    return txt
