"""Incident severity: transparent points -> Low | Medium | High (schema `anomalies.severity`).

No training (rule-based, instant). Ground-truth labels are never used. Every result carries
the points breakdown so the advisor/UI can say WHY.

points: highest event level (FATAL +3, ERROR +2, WARN +1); >= 10 fatal events +1;
blast radius (>= 20 hosts or >= 3 services +2, >= 5 or >= 2 +1); detectors agreeing (+votes-1);
never-seen template +1; sustained >= 3 windows +1; p95 latency > 2x baseline +1;
lifecycle duration z >= 15 +7 (a user-visible failure on its own) / >= 10 +4 / >= 5 +2.        High >= 7 | Medium 4..6 | Low <= 3
"""


def classify(f: dict) -> dict:
    pts, why = 0, []

    def add(p, text):
        nonlocal pts
        pts += p
        why.append(f"+{p} {text}")

    mx = f.get("max_severity", 0)
    lvl = {4: (3, "FATAL"), 3: (2, "ERROR"), 2: (2, "ERROR"), 1: (1, "WARN")}.get(mx)
    if lvl:
        add(lvl[0], f"highest event level {lvl[1]} ({f.get('n_fatal', 0)} fatal, {f.get('n_error', 0)} error events)")
    if f.get("n_fatal", 0) >= 10:
        add(1, f"{f['n_fatal']} fatal events")
    h, s = f.get("n_hosts", 0), f.get("n_services", 0)
    if h >= 20 or s >= 3:
        add(2, f"wide blast radius ({h} hosts/entities, {s} services)")
    elif h >= 5 or s >= 2:
        add(1, f"several hosts/services affected ({h}, {s})")
    if f.get("votes", 1) >= 2:
        add(f["votes"] - 1, f"{f['votes']} detectors agree")
    if f.get("novel"):
        add(1, "never-seen-before message type")
    if f.get("windows", 1) >= 3:
        add(1, f"sustained over {f['windows']} windows")
    lat, base = f.get("latency_p95_ms"), f.get("baseline_latency_ms")
    if lat and base and lat > 2 * base:
        add(1, f"p95 latency {lat:.0f} ms vs baseline {base:.0f} ms")
    dz = f.get("duration_z")
    if dz and dz >= 15:
        add(7, f"lifecycle duration extremely far outside normal (z={dz:.0f})")
    elif dz and dz >= 10:
        add(4, f"lifecycle duration far outside normal (z={dz:.0f})")
    elif dz and dz >= 5:
        add(2, f"lifecycle duration outside normal (z={dz:.0f})")
    sev = "High" if pts >= 7 else "Medium" if pts >= 4 else "Low"
    return {"severity": sev, "points": pts, "breakdown": why}
