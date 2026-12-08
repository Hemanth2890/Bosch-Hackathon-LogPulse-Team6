"""The `recommendations` table: one row per recommended action.

The definition lives in schema.py (TABLES["recommendations"]), the single source of truth for every
table. This module re-exports it and adds the checks schema.validate cannot express.
"""
from backend.config import schema

ACTION_TYPES = schema.ACTION_TYPES
SOURCE_KINDS = schema.SOURCE_KINDS
if "recommendations" not in schema.TABLES:
    raise RuntimeError(f"{schema.__file__} has no `recommendations` table: an old schema.py is being imported first")
RECOMMENDATION_COLUMNS = schema.TABLES["recommendations"]


def ensure_registered() -> bool:
    """Kept for callers: True when schema.py defines `recommendations` (always, since it was added there)."""
    return "recommendations" in schema.TABLES


def check(df) -> list[str]:
    """Rules schema.validate cannot express: evidence is never empty, confidence within 0..1."""
    problems = []
    empty = int(df["evidence_event_ids"].isin(["[]", ""]).sum())
    if empty:
        problems.append(f"{empty} recommendations cite no evidence")
    if len(df) and not df["confidence"].between(0, 1).all():
        problems.append("confidence outside 0..1")
    return problems
