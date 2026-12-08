"""Scoring the Correlation Agent against labelled failures (evaluation only; never used to decide).

  coverage     share of labelled failures that overlap a correlated incident
  precision    share of correlated incidents that overlap a labelled failure
  compression  anomalies per incident (how much alert noise the grouping removes)
  location     BGL: is the top cause's rack / host among the failure's labelled hosts?
               compared with chance = picking a random affected rack / host of that incident
  service      is the top cause's service among the failure's labelled services? (+ chance)
  entity       OpenStack: do the incident's VMs match the labelled VMs?
"""
import json

import pandas as pd


def _lst(v) -> list[str]:
    try:
        return [x for x in json.loads(v) if x != "..."] if isinstance(v, str) else []
    except ValueError:
        return []


def evaluate(rca: pd.DataFrame, incs: list[dict], gt: pd.DataFrame, tol: str = "15min") -> dict:
    out = {"incidents": len(rca), "anomalies": int(rca["n_anomalies"].sum()) if len(rca) else 0}
    out["anomalies_per_incident"] = round(out["anomalies"] / max(len(rca), 1), 2)
    if gt.empty or rca.empty:
        out["note"] = "no labelled failures to score against"
        return out, [[] for _ in range(len(rca))]
    tol = pd.Timedelta(tol)
    gs, ge = pd.to_datetime(gt["start"]), pd.to_datetime(gt["end"])
    matches = []
    for r in rca.itertuples(index=False):
        hit = gt.index[(gs <= r.end + tol) & (ge >= r.start - tol)]
        matches.append(gt.loc[hit, "incident_id"].tolist())
    covered = {g for m in matches for g in m}
    out["coverage"] = round(len(covered) / len(gt), 3)
    out["precision"] = round(sum(bool(m) for m in matches) / len(rca), 3)
    by_sev = {}
    for sev in ("High", "Medium", "Low"):
        idx = [i for i, r in enumerate(rca.itertuples(index=False)) if r.severity == sev]
        if idx:
            by_sev[sev] = {"incidents": len(idx), "precision": round(sum(bool(matches[i]) for i in idx) / len(idx), 3)}
    out["precision_by_severity"] = by_sev

    gti = gt.set_index("incident_id")
    rack_hit = host_hit = svc_hit = ent_hit = 0
    rack_ch, host_ch, svc_ch = [], [], []
    n_loc = n_svc = n_ent = 0
    by_conf = {}
    for i, inc in enumerate(incs):
        b = by_conf.setdefault(inc["confidence"], {"incidents": 0, "matched": 0, "rack_hits": 0, "rack_scored": 0, "chance": []})
        b["incidents"] += 1
        b["matched"] += bool(matches[i])
    for m, inc in zip(matches, incs):
        if not m or not inc["root_causes"]:
            continue
        g_hosts = {h for gid in m for h in _lst(gti.loc[gid, "hosts"])}
        g_racks = {h.split("-")[0] for h in g_hosts if h.startswith("R")}
        g_svcs = {s for gid in m for s in _lst(gti.loc[gid, "services"])}
        g_ents = {e for gid in m for e in _lst(gti.loc[gid, "entity_ids"])}
        top = inc["root_causes"][0]
        if g_svcs:
            n_svc += 1
            svc_hit += top["component"] in g_svcs
            svcs = list(inc["services"])
            svc_ch.append(sum(s in g_svcs for s in svcs) / len(svcs) if svcs else 0)
        top_host = top["location"].get("value", "")
        if g_racks and inc["racks"]:
            n_loc += 1
            loc = top["location"]
            rack = loc.get("top_rack") or (loc["value"].split("-")[0] if loc["kind"] in ("host", "midplane", "rack") else None)
            rack_hit += rack in g_racks if rack else 0
            host_hit += (loc.get("top_host") or top_host) in g_hosts
            racks = list(inc["racks"])
            rack_ch.append(sum(r in g_racks for r in racks) / len(racks))
            b = by_conf[inc["confidence"]]
            b["rack_scored"] += 1
            b["rack_hits"] += bool(rack and rack in g_racks)
            b["chance"].append(rack_ch[-1])
            hosts = list(inc["hosts"])
            host_ch.append(sum(h in g_hosts for h in hosts) / len(hosts) if hosts else 0)
        if g_ents and inc["entity_ids"]:
            n_ent += 1
            ent_hit += bool(set(inc["entity_ids"]) & g_ents)
    if n_svc:
        out["root_cause_service"] = {"scored": n_svc, "hit_rate": round(svc_hit / n_svc, 3),
                                     "chance": round(sum(svc_ch) / len(svc_ch), 3)}
    if n_loc:
        out["root_cause_location"] = {"scored": n_loc, "rack_hit_rate": round(rack_hit / n_loc, 3),
                                      "rack_chance": round(sum(rack_ch) / len(rack_ch), 3),
                                      "host_hit_rate": round(host_hit / n_loc, 3),
                                      "host_chance": round(sum(host_ch) / len(host_ch), 3)}
    out["by_confidence"] = {k: {"incidents": v["incidents"], "precision": round(v["matched"] / v["incidents"], 3),
                                **({"rack_hit_rate": round(v["rack_hits"] / v["rack_scored"], 3),
                                    "rack_chance": round(sum(v["chance"]) / len(v["chance"]), 3)} if v["rack_scored"] else {})}
                            for k, v in sorted(by_conf.items(), key=lambda kv: ["High", "Medium", "Low"].index(kv[0]))}
    if n_ent:
        out["root_cause_entity"] = {"scored": n_ent, "hit_rate": round(ent_hit / n_ent, 3)}
    out["note"] = ("Labels are used only here. 'chance' = picking a random affected rack/host/service of the "
                   "same incident; the agent's choice is useful only where hit_rate clearly beats chance.")
    return out, matches
