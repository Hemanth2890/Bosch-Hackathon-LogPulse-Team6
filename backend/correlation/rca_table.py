"""The `rca` table: one row per correlated incident.

The Day 2 plan adds `rca` to schema.py in the hour-0 contracts. Until the team has merged it,
this module registers the same definition in memory (schema.py on disk is NOT changed) so
schema.conform / schema.validate / schema.write work on it. Once schema.py has an `rca` table,
that one is used instead. Paste-ready text for schema.py: SCHEMA_PY_SNIPPET below.
"""
import pyarrow as pa

from backend.config import schema

EVIDENCE_STRENGTH = ["errors", "warnings", "phase", "statistical"]
RCA_COLUMNS = [
    ("rca_id", pa.string(), True),            # "<DS>-C<n>"
    ("dataset", pa.string(), True),
    ("start", schema.TS, True),
    ("end", schema.TS, True),
    ("n_anomalies", pa.int64(), True),
    ("anomaly_ids", pa.string(), True),       # JSON list of anomalies.anomaly_id
    ("severity", pa.string(), True),          # Low | Medium | High (worst anomaly)
    ("services", pa.string(), True),          # JSON {service: abnormal lines}
    ("hosts", pa.string(), False),            # JSON {host: abnormal lines}, top 20
    ("racks", pa.string(), False),            # JSON {rack: abnormal lines}, top 20
    ("entity_ids", pa.string(), False),       # JSON list of VMs / blocks in the incident
    ("timeline", pa.string(), True),          # JSON list [{ts, kind, component, where, level, template, event_id}]
    ("root_causes", pa.string(), True),       # JSON ranked list [{component, score, factors, location, evidence_event_ids, explanation}]
    ("top_cause", pa.string(), True),         # component of rank 1 ("" if none)
    ("top_cause_location", pa.string(), False),  # e.g. "host R30-M0-N9-C:J16-U01"
    ("top_score", pa.float64(), True),        # 0..1
    ("confidence", pa.string(), True),        # Low | Medium | High (score and margin over rank 2)
    ("evidence_strength", pa.string(), True),  # errors | warnings | phase | statistical (no warning/error lines)
    ("suspected_dependencies", pa.string(), False),  # JSON list: dependencies of the top cause with no abnormal lines in this incident
    ("evidence_event_ids", pa.string(), True),  # JSON list of event_id, from the top 3 causes
    ("explanation", pa.string(), True),       # one line, human readable
    ("graph_path", pa.string(), False),       # graphs/<rca_id>.json
]

SCHEMA_PY_SNIPPET = '''    # correlation / root cause (Day 2, Agent 2): 1 row per correlated incident
    "rca": [
''' + "".join(f'        ("{n}", {_t}, {r}),\n' for n, _t, r in [
    (n, {"string": "pa.string()", "int64": "pa.int64()", "double": "pa.float64()"}.get(str(t), "TS"), r)
    for n, t, r in RCA_COLUMNS]) + '''    ],
# and in ENUMS:  ("rca", "severity"): RISK_LEVELS, ("rca", "confidence"): RISK_LEVELS,
#                ("rca", "evidence_strength"): ["errors", "warnings", "phase", "statistical"],
# and in UNIQUE: "rca": ["rca_id"],
'''


def ensure_registered() -> bool:
    """Make schema.write(df, "rca", path) work. Returns True if schema.py already had `rca`."""
    if "rca" in schema.TABLES:
        return True
    schema.TABLES["rca"] = RCA_COLUMNS
    schema.ENUMS[("rca", "severity")] = schema.RISK_LEVELS
    schema.ENUMS[("rca", "confidence")] = schema.RISK_LEVELS
    schema.ENUMS[("rca", "evidence_strength")] = EVIDENCE_STRENGTH
    schema.UNIQUE["rca"] = ["rca_id"]
    return False
