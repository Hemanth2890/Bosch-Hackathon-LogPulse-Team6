"""The pipeline as the frontend shows it. One entry per agent, in pipeline order.

To add an agent: write integration/reports/agents/<id>.py with `build(ctx) -> dict` (see contract.py)
and add a line here. To change what an agent reports: edit only its adapter. The frontend reads
index.json and renders whatever is listed, so it never needs a change for either.

`adapter: None` marks a stage that is planned but not built; it shows as "planned".
`tests`: the pytest files that test this agent; `--tests` runs them and puts the results on its page.
`playbook`: (playbook markdown, the agent output holding its `definition_of_done`); shown on its page.
"""

AGENTS = [
    {"id": "orchestrator", "order": 0, "name": "Orchestrator", "short": "Orchestrator",
     "role": "Runs the agents in order, checks every hand-off, retries transient errors and keeps an audit trail.",
     "adapter": "integration.reports.agents.orchestrator", "tests": ["tests/test_orchestrator.py"],
     "playbook": ("playbooks/orchestrator.md", "orchestrator_run.json")},
    {"id": "log_analysis", "order": 1, "name": "Log Analysis Agent", "short": "Log Analysis",
     "role": "Finds abnormal 5-minute windows and slow VM lifecycles; scores severity; cites log lines.",
     "adapter": "integration.reports.agents.log_analysis", "tests": ["tests/test_log_analysis_agent.py", "tests/test_agent_fixes.py"],
     "playbook": ("playbooks/log_analysis.md", "summary.json")},
    {"id": "correlation", "order": 2, "name": "Correlation / Root-cause Agent", "short": "Correlation",
     "role": "Groups related anomalies into incidents, builds a timeline and ranks likely root causes.",
     "adapter": "integration.reports.agents.correlation", "tests": ["tests/test_correlation_agent.py", "tests/test_agent_fixes.py"],
     "playbook": ("playbooks/correlation.md", "rca_report.json")},
    {"id": "prediction", "order": 3, "name": "Incident Prediction Agent", "short": "Prediction",
     "role": "Scores the risk of an incident in the next 30 minutes for every component and window.",
     "adapter": "integration.reports.agents.prediction",
     "tests": ["tests/test_prediction_agent.py", "tests/test_prediction_features.py",
               "tests/test_prediction_labels.py", "tests/test_prediction_schema_adapter.py",
               "tests/test_temporal_split.py", "tests/test_agent_fixes.py"],
     "playbook": ("playbooks/prediction.md", "prediction_report.json")},
    {"id": "recommendation", "order": 4, "name": "Recommendation Agent", "short": "Recommendation",
     "role": "Matches each problem to a playbook rule and proposes ranked actions with confidence and recovery time.",
     "adapter": "integration.reports.agents.recommendation", "tests": ["tests/test_recommendation_agent.py"],
     "playbook": ("playbooks/recommendation.md", "recommendation_report.json")},
    {"id": "advisor", "order": 5, "name": "Advisor Agent", "short": "Advisor",
     "role": "Answers questions in plain language, citing the other agents' evidence.",
     "adapter": None, "tests": []},
]

DATASETS = {
    "bgl": {"name": "BGL", "domain": "BlueGene/L supercomputer RAS log",
            "labels": "Every line is labelled, so every agent can be scored."},
    "openstack": {"name": "OpenStack", "domain": "Nova compute service logs",
                  "labels": "4 VMs with injected faults are labelled; too few failures to score prediction."},
}
