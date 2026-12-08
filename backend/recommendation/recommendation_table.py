"""The `recommendations` table: one row per recommended action.

Like the `rca` table, it is not in schema.py yet. Until the team merges it, this module registers the
definition in memory (schema.py on disk is NOT changed) so schema.conform / validate / write work on it.
Once schema.py has a `recommendations` table, that one is used instead.
Paste-ready text for schema.py: schema_recommendations_snippet.txt (generated from SCHEMA_PY_SNIPPET).
"""
import pyarrow as pa

from backend.config import schema

ACTION_TYPES = ["diagnose", "mitigate", "fix", "prevent", "monitor"]
SOURCE_KINDS = ["anomaly", "prediction"]
RECOMMENDATION_COLUMNS = [
    ("rec_id", pa.string(), True),            # "<source_id>-R<rank>"
    ("dataset", pa.string(), True),
    ("source_kind", pa.string(), True),       # anomaly | prediction
    ("source_id", pa.string(), True),         # anomaly_id, or prediction episode id "<DS>-P<n>"
    ("incident_id", pa.string(), False),      # rca_id of the RCA incident the anomaly belongs to
    ("scope", pa.string(), True),             # as in the source anomaly / prediction
    ("scope_value", pa.string(), True),
    ("as_of", schema.TS, True),               # when the recommendation can first be made
    ("rank", pa.int8(), True),                # 1 = do first, within one source
    ("category", pa.string(), True),          # fault category (playbook)
    ("action_type", pa.string(), True),       # diagnose | mitigate | fix | prevent | monitor
    ("action", pa.string(), True),            # what to do, concrete (names the node / rack / service)
    ("target", pa.string(), True),            # node / midplane / rack / VM / service to act on
    ("approval_required", pa.bool_(), True),  # changes the system (drain, restart ...): a human decides
    ("priority", pa.string(), True),          # Low | Medium | High
    ("priority_score", pa.float64(), True),   # 0..1, urgency x confidence x action weight (for sorting)
    ("confidence", pa.float64(), True),       # 0..1, how likely the diagnosis is right
    ("expected_impact", pa.string(), True),   # what this action prevents / restores
    ("expected_recovery_s", pa.float64(), False),
    ("recovery_basis", pa.string(), True),    # where expected_recovery_s comes from
    ("reason", pa.string(), True),            # why: diagnosis + numbers (+ RCA / prediction context)
    ("invalidated_if", pa.string(), True),    # what would prove the diagnosis wrong
    ("evidence_event_ids", pa.string(), True),  # JSON list of event_id, never empty
]

_PA = {"string": "pa.string()", "int8": "pa.int8()", "int64": "pa.int64()", "double": "pa.float64()", "bool": "pa.bool_()"}
SCHEMA_PY_SNIPPET = '''    # recommendations (Day 2, Agent 5): 1 row per recommended action
    "recommendations": [
''' + "".join(f'        ("{n}", {_PA.get(str(t), "TS")}, {r}),\n' for n, t, r in RECOMMENDATION_COLUMNS) + '''    ],
# and in ENUMS:  ("recommendations", "priority"): RISK_LEVELS,
#                ("recommendations", "action_type"): ["diagnose", "mitigate", "fix", "prevent", "monitor"],
#                ("recommendations", "source_kind"): ["anomaly", "prediction"],
# and in UNIQUE: "recommendations": ["rec_id"],
'''


def ensure_registered() -> bool:
    """Make schema.write(df, "recommendations", path) work. Returns True if schema.py already had it."""
    if "recommendations" in schema.TABLES:
        return True
    schema.TABLES["recommendations"] = RECOMMENDATION_COLUMNS
    schema.ENUMS[("recommendations", "priority")] = schema.RISK_LEVELS
    schema.ENUMS[("recommendations", "action_type")] = ACTION_TYPES
    schema.ENUMS[("recommendations", "source_kind")] = SOURCE_KINDS
    schema.UNIQUE["recommendations"] = ["rec_id"]
    return False


def check(df) -> list[str]:
    """Rules schema.validate cannot express: evidence is never empty, confidence within 0..1."""
    problems = []
    empty = int(df["evidence_event_ids"].isin(["[]", ""]).sum())
    if empty:
        problems.append(f"{empty} recommendations cite no evidence")
    if len(df) and not df["confidence"].between(0, 1).all():
        problems.append("confidence outside 0..1")
    return problems
