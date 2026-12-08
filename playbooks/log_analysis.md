# Playbook: Log Analysis Agent (Agent 1)

## Purpose
Read a system's logs and find unusual behaviour and error spikes. Grade each finding High / Medium / Low and back it with real log lines (`event_id`s). Say which signals rise before failures, but only where that beats chance.

## When to use
First, whenever there is a new or changed events table (`events*.parquet`, schema `events`). Every other agent reads its output.

```powershell
python -m backend.agents.log_analysis_agent openstack bgl
```

## Inputs
| Input | Source |
|---|---|
| events | `events.parquet` (OpenStack), `events_bgl.parquet` (BGL): one row per log line, team schema |
| settings | `configs/analysis.yaml` |
| labels | the `label` column of the events: **scoring only**, never used to detect |

## Steps
1. Load the events and cut the timeline into 5-minute windows. Do this for the whole system, the busiest services and (BGL) the busiest racks. Write `windows.parquet`.
2. Run the four detectors on the whole-system windows:
   - robust z-score against the previous 20 windows;
   - Isolation Forest on the mix of message types and metrics;
   - novelty: a WARN/ERROR/FATAL message type never seen before;
   - VM spawn-time z-score (OpenStack, `entities.parquet`).
3. Gate: a flagged window becomes an anomaly only if 2+ detectors agree, one problem metric is extreme (z ≥ 7), or a new ERROR/FATAL type appears.
4. Merge neighbouring anomaly windows. Keep up to 5 evidence `event_id`s each: highest level first, one per message type.
5. Grade severity with the points table (level, blast radius, detectors agreeing, novelty, duration, latency, spawn-time z).
6. Write `anomalies.parquet` through `schema.write`.
7. From the labels, build the real failures (`incidents.parquet`), for scoring and for the later agents' training and evaluation.
8. Find warning signs (high **and** rising before failures) and early warnings. Compare both with random normal moments.
9. Score against the labels, write `summary.json` / `summary.md`, then run the definition-of-done checks into `summary.json`.

## Decisions
- If a window is less than `min_coverage` (50%) inside the log file, then it cannot fire on volume, rate or latency (a file edge is not a traffic drop).
- If only one detector flags a window, then the window is dropped unless the metric is extreme (z ≥ 7) or it is a new ERROR/FATAL message type.
- If anomaly windows are at most `incident_gap_windows` (1) apart, then they merge into one anomaly: one fault, one alert.
- If the severity points are ≥ 7, then the anomaly is **High**. 4 to 6 gives **Medium**, and ≤ 3 gives **Low**.
- If a metric is ≥ 1.5× normal **and** ≥ 1.5× its level an hour earlier in the 25 minutes before failures, then it is a warning sign. If it is only high, then it is background, not a warning.
- If precursor alerts do not come before failures more often than random moments do, then the summary says they are **not** better than chance and does not present them as early warnings.
- If a dataset has no labels, then every scored check is Unverified. Nothing is assumed.

## Definition of done
Checked by `backend/detection/playbook.py`. Results go to `summary.json` → `definition_of_done`, each Pass / Fail / Unverified with its evidence.

| Check | Evidence |
|---|---|
| every anomaly cites real log lines | evidence `event_id`s exist in the events file |
| every anomaly has a severity and an explanation | `anomalies.severity`, `anomalies.explanation` |
| no volume / rate / latency anomaly comes from a half-empty file-edge window alone | window `f_coverage` |
| early warnings are presented only when they beat chance | precursor rate vs chance, and the summary's verdict |
| detects ≥ 80% of labelled failures | `detected_pct` (OpenStack: VM recall) |
| High alerts are more often real than Medium, Medium than Low | precision by severity |
| High alerts are rare false alarms (≤ 1 per day) | false High alerts per day |
| High alerts come before failures more often than chance | early % vs chance % (20+ failures only) |

## Edge cases
- **OpenStack**: its failures are 4 slow VMs that log no errors. Only the spawn-time detector finds them. Latency and keystone spikes in the "normal" files are real but unlabelled, so they count as false alarms.
- **BGL**: the `component` column was empty in the first events file. Run `backend/ingestion/bgl_add_component.py` before the agent, or the rack scopes are missing.
- **Git LFS pointer instead of events**: the agent stops with a clear error. Run `git lfs pull`.
- **Low severity is mostly noise** (13% real on BGL). Alert on High and review Medium.
