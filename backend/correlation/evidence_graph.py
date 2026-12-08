"""Step 5 (stretch): evidence graph per incident, saved as JSON for the dashboard.

nodes: anomaly | component | location | template | external (a dependency that writes no logs)
edges: observed_in (anomaly -> component), depends_on (component -> component, topology),
       came_before (component -> component, order of first abnormal line),
       located_on (component -> location), emitted (component -> template)
Every component node carries its evidence event_ids, so the UI can open the real log lines.
"""


def build(rca_id: str, inc: dict, topo) -> dict:
    nodes, edges = {}, []

    def node(nid, kind, label, **extra):
        nodes.setdefault(nid, {"id": nid, "kind": kind, "label": label, **extra})

    causes = inc["root_causes"]
    for c in causes:
        node(f"c:{c['component']}", "component", c["component"], score=c["score"], rank=c["rank"],
             role=c["topology"]["role"], layer=c["topology"]["layer"], evidence_event_ids=c["evidence_event_ids"])
        loc = c["location"]
        if loc["kind"] in ("host", "midplane", "rack", "entity"):
            node(f"l:{loc['value']}", "location", loc["value"], level=loc["kind"])
            edges.append({"source": f"c:{c['component']}", "target": f"l:{loc['value']}", "type": "located_on",
                          "share": loc["share"]})
    for aid in inc["anomaly_ids"]:
        node(f"a:{aid}", "anomaly", aid)
    comps = [c["component"] for c in causes]
    for e in inc["timeline"]:
        if e["kind"] == "first_abnormal_in_service":
            for aid in inc["anomaly_ids"][:1]:
                edges.append({"source": f"a:{aid}", "target": f"c:{e['component']}", "type": "observed_in"})
    ordered = sorted(causes, key=lambda c: c["first_abnormal"])
    for a, b in zip(ordered, ordered[1:]):
        edges.append({"source": f"c:{a['component']}", "target": f"c:{b['component']}", "type": "came_before"})
    for c in comps:
        for d in topo.deps(c):
            name = topo.name(d)
            if name.lower() not in {x.lower() for x in comps}:
                node(f"x:{name}", "external", name, role=topo.info(name)["role"], logs=False)
                tgt = f"x:{name}"
            else:
                tgt = f"c:{next(x for x in comps if x.lower() == name.lower())}"
            edges.append({"source": f"c:{c}", "target": tgt, "type": "depends_on"})
    if causes:
        for t, n in list(inc["templates"].items())[:5]:
            tid = f"t:{t[:60]}"
            node(tid, "template", t[:120], count=int(n))
            edges.append({"source": f"c:{causes[0]['component']}", "target": tid, "type": "emitted"})
    return {"rca_id": rca_id, "explanation": inc["explanation"], "nodes": list(nodes.values()), "edges": edges}
