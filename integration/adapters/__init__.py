"""Agent adapters. Each turns one Agent's output into an `AgentRun` (integration/contract.py).

To swap Agents: write `integration/adapters/<name>.py` with `run(dataset) -> AgentRun`,
add it below, and publish with `python -m integration.publish --agent <name>`.
"""
from importlib import import_module

ADAPTERS = {
    "log_analysis": "integration.adapters.log_analysis_agent",
}
DEFAULT = "log_analysis"


def get(name: str = DEFAULT):
    if name not in ADAPTERS:
        raise KeyError(f"Unknown agent adapter '{name}'. Known: {', '.join(ADAPTERS)}")
    return import_module(ADAPTERS[name])
