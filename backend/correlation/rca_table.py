"""The `rca` table: one row per correlated incident.

The definition lives in schema.py (TABLES["rca"]), the single source of truth for every table.
This module only re-exports it for the agent.
"""
from backend.config import schema

EVIDENCE_STRENGTH = schema.EVIDENCE_STRENGTH


def _columns():
    if "rca" not in schema.TABLES:
        raise RuntimeError(f"{schema.__file__} has no `rca` table: an old schema.py is being imported first")
    return schema.TABLES["rca"]


RCA_COLUMNS = _columns()


def ensure_registered() -> bool:
    """Kept for callers: True when schema.py defines `rca` (always, since it was added there)."""
    return "rca" in schema.TABLES
