"""Step 1: group related anomalies into incidents.

Two anomalies belong to one incident when
  1. the next one starts no later than `group_gap` after the incident's current end, AND
  2. (if require_shared_context) they share a service, a rack, a host or VM, or one's service
     depends on the other's through the topology.
Anomalies are processed in time order; an incident's footprint grows as anomalies join it.
"""
import json

import numpy as np
import pandas as pd

from backend.correlation.inputs import plain, rows_by_entity, rows_by_id, ts_array

TOP = 5  # top services / racks / hosts kept per anomaly footprint


def span(ev: pd.DataFrame, start, end) -> pd.DataFrame:
    """Event rows with start <= ts < end (events are sorted by ts)."""
    ts = ts_array(ev)
    a = np.datetime64(pd.Timestamp(start).as_unit("ns"))
    b = np.datetime64(pd.Timestamp(end).as_unit("ns"))
    return plain(ev.iloc[np.searchsorted(ts, a):np.searchsorted(ts, b)])


def abnormal(lines: pd.DataFrame, evidence: list[str], min_sev: int = 2) -> pd.DataFrame:
    """ERROR/FATAL lines; else WARN+; else the evidence lines themselves."""
    for s in (min_sev, 1):
        x = lines[lines["severity"] >= s]
        if len(x):
            return x
    return lines[lines["event_id"].isin(set(evidence))]


def _top(s: pd.Series) -> list[str]:
    return [str(v) for v in s.dropna().astype(str).value_counts().head(TOP).index]


def _json_keys(v) -> list[str]:
    try:
        return list(json.loads(v).keys()) if isinstance(v, str) and v else []
    except (ValueError, AttributeError):
        return []


def footprint(a: pd.Series, ev: pd.DataFrame, coverage: str, min_sev: int = 2) -> dict:
    """Where an anomaly happened: services, racks, hosts/VMs (top 5 each)."""
    if a.get("scope") == "entity":
        lines = rows_by_entity(ev, [a["scope_value"]])
        return {"services": set(_top(lines["service"])) or set(_json_keys(a.get("services"))), "racks": set(),
                "hosts": {str(a["scope_value"])} | set(_top(lines["host"]))}
    if coverage == "full":
        lines = abnormal(span(ev, a["start"], a["end"]), a["evidence"], min_sev)
        return {"services": set(_top(lines["service"])), "racks": set(_top(lines["rack"])),
                "hosts": set(_top(lines["host"])) | set(_top(lines["entity_id"]))}
    if "services" in a.index and isinstance(a.get("services"), str):          # published anomalies carry these
        return {"services": set(_json_keys(a["services"])), "racks": set(_json_keys(a.get("racks"))),
                "hosts": set(_json_keys(a.get("hosts")))}
    lines = rows_by_id(ev, a["evidence"])
    return {"services": set(_top(lines["service"])), "racks": set(_top(lines["rack"])),
            "hosts": set(_top(lines["host"])) | set(_top(lines["entity_id"]))}


def _shares(fp: dict, cl: dict, topo) -> bool:
    if fp["racks"] & cl["racks"] or fp["hosts"] & cl["hosts"] or fp["services"] & cl["services"]:
        return True
    if topo is not None and fp["services"] and cl["services"]:
        return topo.related(fp["services"], cl["services"])
    return not (fp["services"] or fp["racks"] or fp["hosts"])   # nothing known: time alone decides


def group(anoms: pd.DataFrame, fps: list[dict], gap: str, topo=None, require_context: bool = True) -> list[list[int]]:
    """Return lists of row positions in `anoms` (sorted by start), one list per incident."""
    gap = pd.Timedelta(gap)
    clusters: list[dict] = []
    for i, a in enumerate(anoms.itertuples(index=False)):
        fp = fps[i]
        target = None
        for cl in reversed(clusters[-10:]):                     # only recent incidents can still be open
            if a.start - cl["end"] <= gap and (not require_context or _shares(fp, cl, topo)):
                target = cl
                break
        if target is None:
            clusters.append({"rows": [i], "end": a.end, "services": set(fp["services"]),
                             "racks": set(fp["racks"]), "hosts": set(fp["hosts"])})
        else:
            target["rows"].append(i)
            target["end"] = max(target["end"], a.end)
            for k in ("services", "racks", "hosts"):
                target[k] |= fp[k]
    return [c["rows"] for c in clusters]
