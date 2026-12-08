"""Definition-of-done checks shared by every agent's playbook (playbooks/*.md).

Each check is Pass, Fail or Unverified (the data needed to decide is missing), with the observable
evidence behind it. Agents write the list into their report as `definition_of_done`.
"""
from __future__ import annotations


def check(name: str, ok: bool | None, evidence: str) -> dict:
    return {"check": name, "status": "Unverified" if ok is None else "Pass" if ok else "Fail", "evidence": evidence}


def summary(checks: list[dict]) -> dict:
    out = {"Pass": 0, "Fail": 0, "Unverified": 0}
    for c in checks:
        out[c["status"]] += 1
    return out


def lines(checks: list[dict]) -> list[str]:
    return [f"  [{c['status']}] {c['check']}: {c['evidence']}" for c in checks]
