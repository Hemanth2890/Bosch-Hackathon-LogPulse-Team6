# LogPulse: Log Analysis Agent results

Full BGL (4.7M events, 215 days) and full OpenStack (208k events), checked against the datasets' real labels.

## Key numbers

| Dataset | Metric | Value |
|---|---|---|
| BGL | events | 4,747,950 |
| BGL | 5-min windows | 61,841 |
| BGL | anomalies (High / Medium / Low) | 325 / 660 / 503 |
| BGL | labelled incidents detected | 96.4% of 614 |
| BGL | precision, all / High | 0.51 / 0.86 |
| BGL | false alarms per day, all / High | 3.43 / 0.21 |
| BGL | High alert before a failure vs chance | 6.8% vs 1.6% (4.2x chance) |
| BGL | any alert before a failure vs chance | 13.7% vs 11.9% (not better than chance) |
| BGL | warning signs (high AND rising) | error events 8.55x, fatal events 7.58x, restarts 4.59x |
| BGL | background, not warnings | timeouts 30.37x, warnings 2.33x, new message types 2.07x |
| OpenStack | events | 207,636 |
| OpenStack | injected VM failures caught | 4 of 4 (precision 0.8) |
| OpenStack | anomalies (High / Medium / Low) | 5 / 4 / 2 |
| OpenStack | High precision | 0.80 |
| OpenStack | early warnings | no precursor alerts |

## How detection works

- **Robust z-score** per metric and 5-min window: `z = (value − median) / spread`, over the previous 20 windows; flagged at z ≥ 3.5. Half-empty windows at file edges are not flagged for volume, rate or latency.
- **Isolation Forest** (100 trees) on the window's mix of message types + metrics; **novelty** (never-seen WARN+ message); **VM duration detector** (spawn-time robust z ≥ 5).
- An anomaly needs 2+ detectors to agree or one extreme signal; it is graded High / Medium / Low with the reasons, and cites the log lines (event_ids) as evidence.
- **Every early-warning figure is checked against chance**: how often a random, incident-free moment also has an alert in the same span.

## Early warnings: what we can and cannot claim

- **High alerts come before 6.8% of BGL failures, vs 1.6% at random moments: about 4x better than chance.** This is the early-warning result to present.
- Counting all alerts, 13.7% of failures have one before them, but so do 11.9% of random moments: not a real early warning.
- Warning signs that are high AND rising before failures: error events 8.55x, fatal events 7.58x, restarts 4.59x. Already high an hour earlier (background, not warnings): timeouts, warnings, new message types.
- OpenStack: no precursor alerts; slow VMs give no sign in the logs beforehand.

## Charts

### BGL errors vs their normal band (robust z-score)
![BGL errors vs their normal band (robust z-score)](01_bgl_error_zscore_band.png)

### OpenStack API latency vs its normal band
![OpenStack API latency vs its normal band](02_openstack_latency_zscore_band.png)

### Distribution of z-scores (BGL errors)
![Distribution of z-scores (BGL errors)](03_bgl_zscore_distribution.png)

### BGL detection against ground truth
![BGL detection against ground truth](04_bgl_detection_results.png)

### Severity grading is meaningful
![Severity grading is meaningful](05_bgl_precision_by_severity.png)

### Early warnings vs chance (the honest test)
![Early warnings vs chance (the honest test)](06_bgl_early_warning_vs_chance.png)

### What rises before failures (warning signs)
![What rises before failures (warning signs)](07_bgl_warning_signs.png)

### Anomalies found, by severity
![Anomalies found, by severity](08_anomalies_by_severity.png)

### OpenStack timeline: where the anomalies are
![OpenStack timeline: where the anomalies are](09_openstack_timeline.png)

### OpenStack: VM spawn time and the detector threshold
![OpenStack: VM spawn time and the detector threshold](10_openstack_vm_spawn_zscore.png)

### OpenStack: VMs ranked by spawn-time z-score
![OpenStack: VMs ranked by spawn-time z-score](11_openstack_vm_zscore_ranking.png)

### OpenStack: which detector catches the injected failures
![OpenStack: which detector catches the injected failures](12_openstack_detectors_vs_failures.png)

## OpenStack anomalies

| Anomaly | Severity | Type | What the agent saw |
|---|---|---|---|
| OPENSTACK-A00001 | High | latency | latency_p95_ms spike (z=48.8, value=2.24e+03) |
| OPENSTACK-A00002 | High | slow VM | VM took 50.7s to spawn vs normal 19.7s (robust z=50) |
| OPENSTACK-A00003 | High | slow VM | VM took 41.8s to spawn vs normal 19.7s (robust z=35) |
| OPENSTACK-A00004 | High | slow VM | VM took 31.3s to spawn vs normal 19.7s (robust z=19) |
| OPENSTACK-A00005 | High | slow VM | VM took 29.5s to spawn vs normal 19.7s (robust z=16) |
| OPENSTACK-A00006 | Medium | new_template | 3 never-seen WARN+ template(s) |
| OPENSTACK-A00007 | Medium | new_template | 1 never-seen WARN+ template(s) |
| OPENSTACK-A00008 | Medium | latency | latency_p95_ms spike (z=39.2, value=967) |
| OPENSTACK-A00009 | Medium | slow VM | VM took 26.7s to spawn vs normal 19.7s (robust z=11) |
| OPENSTACK-A00010 | Low | latency | latency_p95_ms spike (z=9.1, value=296) |
| OPENSTACK-A00011 | Low | latency | latency_p95_ms spike (z=7.7, value=264) |

## Details

- BGL: [bgl_summary.md](bgl_summary.md), early warnings: [bgl_early_warnings.json](bgl_early_warnings.json)
- OpenStack: [openstack_summary.md](openstack_summary.md), early warnings: [openstack_early_warnings.json](openstack_early_warnings.json)

## Honest limits

- Most failures are caught as they happen; only High alerts give a real (above-chance) early warning, for 6.8% of failures. Better early warning is Day 2's prediction job.
- Low-severity anomalies are mostly noise (13% real): alert on High, review Medium.
- OpenStack labels cover only the 4 injected VMs, so the real latency / error spikes it finds in the 'normal' files count as false alarms.