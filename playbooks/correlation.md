# Playbook: Correlation / Root-cause Agent (Agent 2)

## Purpose
Turn the Log Analysis Agent's anomalies into incidents and, for each incident, name what went wrong first and where, citing real log lines.

## When to use
After the Log Analysis Agent has written `anomalies.parquet` for a dataset, and before Recommendation runs (it reads `rca.parquet`).

```powershell
python -m backend.agents.correlation_agent openstack bgl
```

## Inputs
| Input | Source |
|---|---|
| anomalies | `data/processed/<ds>/anomalies.parquet` (Agent 1), else `data/published/<ds>/anomalies.parquet` |
| events | the events file Agent 1 used (`events_bgl.parquet`, `events.parquet`), else the published evidence lines |
| topology | `data/metadata/topology/<ds>_topology.yaml` |
| VM lifecycles (OpenStack) | `data/processed/openstack/entities.parquet` |
| labelled failures | `incidents.parquet` / `ground_truth.parquet`: **evaluation only** |

## Steps
1. Load the anomalies in time order, and the events Agent 1 used.
2. For each anomaly, take its footprint: services, racks and hosts/VMs of its abnormal lines (ERROR/FATAL; else WARN; else Agent 1's evidence).
3. Group: an anomaly joins the latest open incident if it starts within `group_gap` of its end **and** shares a service, rack, host/VM or topology dependency.
4. Enrich every service with its role, layer and dependencies from the topology.
5. Build the timeline: anomaly starts, the first abnormal line per service, the first abnormal line in each of the first 5 racks.
6. Rank root-cause candidates (every service with abnormal lines) by `0.35 earliest + 0.25 upstream + 0.20 severity + 0.20 impact`.
7. Locate each candidate, give the incident a confidence and an evidence strength, and keep 5 `event_id`s per candidate.
8. Write `rca.parquet` through `schema.write` (table `rca` in `schema.py`), evidence graphs, `rca_report.json` and `rca_summary.md`.
9. Score against the labels, then run the definition-of-done checks into the report.

## Decisions
- If an anomaly starts more than `group_gap` (15 min) after the incident's end, then it starts a new incident.
- If it starts in time but shares nothing (service, rack, host/VM, dependency) with the incident, then it starts a new incident.
- If an anomaly is a VM anomaly, then its footprint is that VM's own lines.
- If one host, midplane or rack holds at least `location_share` (50%) of a candidate's abnormal lines, then that is its location (narrowest first). Otherwise the location is "spread", with the most affected rack still reported.
- If the location is unknown but the topology names exactly one host for the service, then that host is the location.
- If the top cause scores at least 0.6 and beats rank 2 by at least 0.2, then confidence is High. A 0.1 margin gives Medium; anything less gives Low.
- If the top cause is not pinned to one place, then confidence drops one level.
- If only one service went abnormal, then confidence is Medium when pinned and Low otherwise: there is nothing to beat.
- If there are ERROR/FATAL lines, evidence strength is `errors`. Else, if a VM phase is far from normal, it is `phase`. Else WARN lines give `warnings`, and nothing at all gives `statistical`, which is always Low confidence.
- If a dependency of the top cause has no abnormal lines, then list it in `suspected_dependencies` (check it; it may be failing silently).

Settings: `configs/correlation.yaml`.

## Definition of done
Checked by `backend/correlation/playbook.py`. Results go to `rca_report.json` → `definition_of_done` as Pass, Fail or Unverified, each with its evidence.

| Check | Evidence |
|---|---|
| every anomaly is in exactly one incident | anomalies vs `anomaly_ids` of all incidents |
| every cited `event_id` exists in the events file | `evidence_check.missing_from_events` = 0 |
| incidents with abnormal lines cite evidence | only `statistical` incidents may have no `event_id` |
| timelines built from the full events file | `events_coverage` = full |
| root-cause service beats picking a random affected service | hit rate vs chance, labelled incidents |
| root-cause rack beats picking a random affected rack | rack hit rate vs chance |
| confidence is ordered | precision High ≥ Medium ≥ Low |

A Fail is reported, not hidden. On BGL the service check currently fails: the cause is almost always KERNEL, so guessing it does as well as the agent.

## Edge cases
- **Published evidence only** (no full events file): timelines are thinner, the report says `evidence_only`, and the coverage check is Fail.
- **Git LFS pointer instead of events**: detected and skipped; the next source is used.
- **Topology stores a host count, not a list** (BGL): `hosts()` returns no hosts instead of crashing.
- **No labelled failures** (e.g. OpenStack's later period): accuracy checks are Unverified, never assumed.
- **Labels**: used only by the evaluation. `f_gt_incident_ids` is written for scoring and no other agent may read it.
