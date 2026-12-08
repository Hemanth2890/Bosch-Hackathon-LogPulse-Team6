# Correlation / Root-cause Agent (Day 2, Agent 2)

```powershell
python -m backend.agents.log_analysis_agent openstack bgl      # Agent 1 first (writes the anomalies)
python -m backend.agents.correlation_agent openstack bgl       # then this agent
python -m pytest -q tests/test_correlation_agent.py
```

Reads what the Log Analysis Agent wrote and answers: **which anomalies belong to the same problem, what went wrong first, and where.** Every answer cites real log lines (`event_id`). No LLM decides anything and nothing is trained; labels are used only to score the result.

| Day 2 milestone | File |
|---|---|
| Correlate related events across services and time | `backend/correlation/grouping.py` |
| Enrich events (role, layer, dependencies) | `backend/correlation/topology.py` on the team's `backend/enrichment/` loader + `data/metadata/topology/*.yaml` |
| Event timeline per incident | `backend/correlation/root_cause.py` (`timeline`) |
| Root cause with evidence | `backend/correlation/root_cause.py` (`rank_causes`) |
| Evidence graph (stretch) | `backend/correlation/evidence_graph.py` |
| Scoring against labels | `backend/correlation/evaluate.py` |
| Agent + LangGraph node | `backend/agents/correlation_agent.py` (`analyze(dataset)`, `run(state)`) |

Settings: `configs/correlation.yaml`.

## Inputs (first one found is used)

| Input | Where |
|---|---|
| anomalies | `data/processed/<ds>/anomalies.parquet` (Agent 1 run) → `data/published/<ds>/anomalies.parquet` |
| events | the full events file Agent 1 used (`events_bgl.parquet`, `events.parquet`) → `data/published/<ds>/events.parquet` |
| labelled failures | `data/processed/<ds>/incidents.parquet` → `data/published/<ds>/ground_truth.parquet` |
| VM lifecycles | `data/processed/openstack/entities.parquet` → `data/published/openstack/entities.parquet` |

**The events must be the same file Agent 1 used.** Evidence `event_id`s are line numbers of that file. `rca_report.json` → `evidence_check` counts cited ids that are missing from the events; it must be 0. Git LFS pointers are detected and skipped. With only the published events (evidence lines ±10), timelines are thinner and `events_coverage` says `evidence_only`.

## How it works

### 1. Group anomalies into incidents (`grouping.py`)
Anomalies are taken in time order. One joins the current incident when:
- it starts at most **15 min** after the incident's end, **and**
- it shares a **service, rack, host or VM** with it, or the two services are linked in the topology.

Footprints come from the abnormal lines (ERROR/FATAL; else WARN; else Agent 1's evidence) inside each anomaly. A VM anomaly's footprint is that VM's own lines.

### 2. Enrich (`topology.py`)
Each service gets its role, layer and dependencies from `data/metadata/topology/<ds>_topology.yaml`. Dependencies are followed transitively: APP → KERNEL → HARDWARE.

### 3. Timeline (`root_cause.timeline`)
In time order: Agent 1's anomaly starts, the first abnormal line of each service, and the first abnormal line in each of the first 5 racks hit. Each entry has the `event_id`.

### 4. Root-cause ranking (`root_cause.rank_causes`)
Every service with abnormal lines in the incident is a candidate. It gets four factors from 0 to 1:

| Factor | Weight | Meaning |
|---|---|---|
| earliest | 0.35 | went abnormal first (1) … last (0) |
| upstream | 0.25 | share of the other affected services that depend on it |
| severity | 0.20 | worst level of its abnormal lines ÷ 4 |
| impact | 0.20 | share of the incident's abnormal lines it wrote |

- **Location:** the narrowest place holding ≥ 50% of the candidate's abnormal lines (host → midplane → rack). Otherwise it is `spread` and the most affected rack and host are still reported. BGL card type comes from the host name: C compute, I I/O, L link. OpenStack logs carry no host, so the topology's only compute host is used.
- **Evidence:** the candidate's first abnormal line, Agent 1's cited lines, then the worst and rarest distinct templates. Up to 5 per candidate.
- **Evidence strength**, strongest first: `errors` (ERROR/FATAL lines), `phase` (a VM lifecycle phase far from normal), `warnings` (WARN lines) or `statistical` (only Agent 1's statistical signal, no warning or error line). **Latency spikes** with no errors use the slowest 5% of requests as their abnormal lines, so the cause is where the slowness was measured (nova-api). **Slow-VM incidents** look only at those VMs' own lines, so routine warnings from the same minutes (imagecache "Unknown base file") are not taken as their evidence.
- **Confidence:**
  - **High:** the top cause beats rank 2 by ≥ 0.2 with a score ≥ 0.6, **and** it is pinned to one place.
  - **Medium / Low:** otherwise. A single candidate is at most Medium, and a cause spread across racks loses one level.
  - **Statistical evidence is always Low,** and the explanation says it is a lead, not a confirmed fault. On BGL, 0 of the 280 statistical-only incidents were real failures.
  - **A cause with few of the abnormal lines is not penalised.** Tested: the 29 High-confidence BGL incidents whose top cause had < 10% of the lines were all real failures, right rack 97% vs 39% by chance. One node breaks first; the other lines are noise elsewhere.
- **Upstream dependencies to check:** dependencies of the top cause with no abnormal lines in the incident, e.g. libvirt, glance and neutron behind a slow nova-compute.
- **OpenStack slow VMs:** the slowest lifecycle phase (spawn, destroy, …) from `entities`. The specific phase is preferred over `build`, which contains it.

### 5. Evidence graph (`evidence_graph.py`)
`graphs/<rca_id>.json` holds nodes (`anomaly`, `component`, `location`, `template`, `external`) and edges (`observed_in`, `depends_on`, `came_before`, `located_on`, `emitted`). Component nodes carry their evidence `event_id`s.

## Output (`data/processed/<dataset>/`)

| File | Contents |
|---|---|
| `rca.parquet` | one row per incident, incl. `confidence` and `evidence_strength` (table `rca`, columns in `backend/correlation/rca_table.py`) + `f_gt_incident_ids` (evaluation only) |
| `graphs/<rca_id>.json` | evidence graph per incident |
| `rca_report.json` | inputs used, counts, evidence check, evaluation, top 10 incidents |
| `rca_summary.md` | the same, readable |

`rca` is not in `schema.py` yet. Until the team adds it (paste `SCHEMA_PY_SNIPPET` from `rca_table.py`), the agent registers the same definition **in memory only**. `schema.write` then conforms and validates it as for every other table; `schema.py` on disk is not changed.

LangGraph: `CorrelationAgent().run({"dataset": "bgl"})` returns `{"correlation": {"bgl": {rca, graphs, report, counts, evaluation, top_incidents}}}`. On failure it returns `{"errors": [...]}` and the graph keeps going.

## Results (full data, checked against labels)

| | BGL (1,481 anomalies) | OpenStack (11 anomalies) |
|---|---|---|
| Incidents | 1,280 | 8 |
| Labelled failures covered | 96.4% | 4 of 4 |
| Incidents that are real failures | 48.8% (High severity: 86.3%) | 2 of 8 (labels cover only the 4 injected VMs) |
| …by confidence | **High 93%** · Medium 69.8% · Low 26.4% | Medium 2 of 3 · Low 0 of 5 |
| …by evidence strength | errors 62.6% · **statistical 0%** (280 incidents) | phase 2 of 2 · errors 0 of 3 · statistical 0 of 3 |
| Root cause rack correct, **High confidence** (100 incidents) | **94.6%** vs 66.5% by chance | — |
| Root cause rack correct, all incidents | 84.2% vs 80.5% by chance | — |
| Root cause host correct | 79.9% vs 83.6% by chance (**not** better) | — |
| Root cause service correct | 86.7% vs 89.8% by chance (**not** better: 91% of BGL lines are KERNEL) | nova-compute for both labelled incidents |
| Failing VMs in the right incident | — | 4 of 4, as 2 incidents on the one compute host |
| Evidence ids missing from events | 0 of 4,391 | 0 |
| Run time | ~70–180 s (most of it loading 4.7M events) | < 2 s |

Numbers above are from the published Agent 1 anomalies; a fresh local Agent 1 run gives slightly different counts (e.g. 1,488 anomalies) with the same picture.

"Chance" means picking a random affected rack, host or service of the same incident.

## Limits
- **Confidence is the useful signal.** High-confidence root causes find the right rack 94.6% of the time (28 points above chance), and 93% of them are real failures. Medium-confidence ones are no better than chance; Low-confidence ones are only slightly better.
- **Host-level and service-level picks do not beat chance on BGL.** Present the rack and midplane, and say so.
- **Grouping barely compresses BGL** (1,481 → 1,280): Agent 1 already merges back-to-back windows, and the remaining anomalies are a median 100 min apart.
- **The BGL topology's roles and dependencies are the team's reading of the Blue Gene/L design,** not something the logs state. Review `bgl_topology.yaml`.
- **The evaluation uses the labelled hosts of each failure** (capped at 50 by `ground_truth.py`). It measures *where* the failure was, not that the agent found its true cause.
