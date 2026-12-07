# LogPulse: Log Analysis Agent results

Full BGL (4.7M events, 215 days) and full OpenStack (208k events), checked against the datasets' real labels.

## Key numbers

| Dataset | Metric | Value |
|---|---|---|
| BGL | events | 4,747,950 |
| BGL | 5-min windows | 61,841 |
| BGL | windows flagged by any detector | 6,104 |
| BGL | windows passing the false-alarm gate | 2,301 |
| BGL | anomalies (High / Medium / Low) | 325 / 660 / 503 |
| BGL | labelled incidents detected | 96.3% |
| BGL | flagged ≥1 window before the failure | 13.7% (median 19.4 min) |
| BGL | precision, all / High | 0.50 / 0.86 |
| BGL | false alarms per day, all / High | 3.44 / 0.21 |
| BGL | per-window errors: mean / std | 16.0 / 374.3 |
| OpenStack | events | 207,636 |
| OpenStack | injected VM anomalies caught | 4 of 4 (precision 0.8) |
| OpenStack | VM spawn time: mean / std | 19.8 s / 1.12 s |
| OpenStack | p95 API latency: mean / std per window | 343 / 144 ms |

**Early warnings (BGL):** 84 of 614 incidents had an alert at least one window before they started (median 19.4 min). Every one is listed in `bgl_early_warnings.csv` with the alert, its lead time and its evidence lines.

## How detection works

- **z-score** per metric and 5-min window: `z = (value − mean) / std`, mean and std over the previous 20 windows; flagged at z ≥ 3 (3-sigma). A median-based robust z is computed alongside.
- **Isolation Forest** (100 trees) on the window's mix of message types + metrics; **novelty** (never-seen WARN+ message); **VM spawn-time z-score**.
- An anomaly needs 2+ detectors to agree or one extreme signal; it is graded High / Medium / Low and cites the log lines (event_ids) as evidence.

## Charts

### Z-score on BGL errors around the biggest spike
![Z-score on BGL errors around the biggest spike](01_bgl_error_zscore_band.png)

### Z-score on OpenStack API latency
![Z-score on OpenStack API latency](02_openstack_latency_zscore_band.png)

### Distribution of z-scores (BGL errors)
![Distribution of z-scores (BGL errors)](03_bgl_zscore_distribution.png)

### VM spawn time, mean and std
![VM spawn time, mean and std](04_openstack_vm_spawn_zscore.png)

### Detection results on ground truth
![Detection results on ground truth](05_bgl_detection_results.png)

### Severity grading is meaningful
![Severity grading is meaningful](06_bgl_precision_by_severity.png)

### Early warning signals
![Early warning signals](07_bgl_early_warning_signals.png)

### Anomalies found, by severity
![Anomalies found, by severity](08_anomalies_by_severity.png)

## OpenStack in detail

- **Injected failures (the ground truth): 4 VMs that spawn slowly. They log NO errors.** The VM spawn-time z-score caught **4 of 4** with 1 false alarm (precision 0.8); the 4 real ones are the top 4 of 2,066 VMs (chart 10). Time-window detectors catch 0 of them (chart 11).
- **The agent also found 5 time-window anomalies**: latency spikes (worst: p95 2,240 ms vs mean 383 ms, z = 130) and an error-rate spike. They are real events in the 'normal' log files, but the labels only cover the 4 VMs, so they count as false alarms (1.86/day).
- **Early sign:** First slow VM at 21:07; 4 more over the next 39 min. The first one is the early sign that the host is degrading. Log metrics give no warning before a slow VM (warnings 1.3x, everything else ~1x).

| Anomaly | Severity | Type | What the agent saw |
|---|---|---|---|
| OPENSTACK-A00001 | High | latency | latency_p95_ms spike: value=2.24e+03, mean=383, std=14.3, z=129.9 (robust z=48.8) |
| OPENSTACK-A00002 | High | slow VM | VM took 50.7s to spawn: mean=19.8s, std=1.12s, z=27.6 (median 19.7s, robust z=50) |
| OPENSTACK-A00003 | High | slow VM | VM took 41.8s to spawn: mean=19.8s, std=1.12s, z=19.7 (median 19.7s, robust z=35) |
| OPENSTACK-A00004 | Medium | latency | latency_p95_ms spike: value=410, mean=375, std=7.07, z=3.5 (robust z=1.0) |
| OPENSTACK-A00005 | Medium | slow VM | VM took 31.3s to spawn: mean=19.8s, std=1.12s, z=10.2 (median 19.7s, robust z=19) |
| OPENSTACK-A00006 | Medium | slow VM | VM took 29.5s to spawn: mean=19.8s, std=1.12s, z=8.6 (median 19.7s, robust z=16) |
| OPENSTACK-A00007 | Medium | slow VM | VM took 26.7s to spawn: mean=19.8s, std=1.12s, z=6.1 (median 19.7s, robust z=11) |
| OPENSTACK-A00008 | Low | latency | latency_p95_ms spike: value=967, mean=144, std=59.8, z=13.8 (robust z=39.2) |
| OPENSTACK-A00009 | Low | latency | latency_p95_ms spike: value=264, mean=118, std=13.6, z=10.7 (robust z=7.7) |
| OPENSTACK-A00010 | Low | latency | latency_p95_ms spike: value=296, mean=126, std=35.3, z=4.8 (robust z=9.1) |

### OpenStack timeline: where the anomalies are
![OpenStack timeline: where the anomalies are](09_openstack_timeline.png)

### OpenStack: VMs ranked by spawn-time z-score
![OpenStack: VMs ranked by spawn-time z-score](10_openstack_vm_zscore_ranking.png)

### OpenStack: which detector catches the injected failures
![OpenStack: which detector catches the injected failures](11_openstack_detectors_vs_failures.png)

## Top anomalies with evidence

- BGL: [bgl_summary.md](bgl_summary.md)
- OpenStack: [openstack_summary.md](openstack_summary.md)

## Honest limits

- Only 13.7% of BGL incidents are flagged a full window before they start; most are caught as they happen. Turning the early-warning signals (chart 07) into earlier alerts is Day 2's prediction job.
- Low-severity anomalies are mostly noise (13% real): alert on High, review Medium.
- OpenStack labels cover only the 4 injected VMs, so real error/latency spikes in its 'normal' files count as false alarms.