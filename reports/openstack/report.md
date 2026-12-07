# OpenStack (Nova) — Day 1 analysis

**Category:** Distributed systems  
**Why this dataset:** Only labeled distributed dataset with several cooperating services (nova-api, nova-compute, nova-scheduler), request IDs that link them, and real API latency numbers. Picked over HDFS (block-session labels, single service), Hadoop (labels per job only) and Spark/Zookeeper (unlabeled).

## Summary

- 2,000 lines from 3 services, 31 event templates, 2017-05-16 00:00:00 to 2017-05-16 00:14:47 (window 10s).
- Event severity (classifier): INFO 1,928, WARN 72.
- Labels: silver, 0 anomalous lines (0.0%).
- 7 incidents from 8 flagged windows: SEV3 x3, SEV4 x4.
- OPENSTACK-INC-001 SEV3 2017-05-16 00:00:50 (0 days 00:00:20): 48 lines, 0 critical; services nova-api, nova-compute; entities 96abccce-8d1f-4e07-b6d1-4b2ab87e23b4, req-addc1839-2ed5-4778-b57e-5854eb7b8b09; dominant event 'Running instance usage audit for host cp-<NUM>.slowvm1.tcloud-pg0.utah.cloudlab.us from <N'.
- OPENSTACK-INC-002 SEV3 2017-05-16 00:03:10 (0 days 00:00:10): 23 lines, 0 critical; services nova-compute, nova-api; entities 7e7cc42f-3cb9-4d91-804c-f5a32d54f1c5, req-addc1839-2ed5-4778-b57e-5854eb7b8b09; dominant event '[instance: <UUID>] <*> <*> <NUM> <*> <*> <NUM> <*>'.
- OPENSTACK-INC-003 SEV3 2017-05-16 00:09:40 (0 days 00:00:10): 33 lines, 0 critical; services nova-compute, nova-api; entities bf8c824d-f099-4433-a41e-e3da7578262e, req-addc1839-2ed5-4778-b57e-5854eb7b8b09; dominant event 'While synchronizing instance power states, found <NUM> instances in the database and <NUM>'.
- Early signal: 'Successfully synced instances from host 'cp-<NUM>.slowvm1.tcloud-pg0.utah.cloudl' appears before 33.3% of failure onsets (baseline 11.1%, lift 3.0x, median lead 12 s).
- Early signal: 'Base or swap file too young to remove: <PATH><HEX>' appears before 66.7% of failure onsets (baseline 44.4%, lift 1.5x, median lead 32 s).
- Early signal: new_templates is 61.53x normal in the 0 days 00:00:50 before failures.

## Milestone 1 — exploration

- Lines: 2,000 (parse rate 100.0%); time 2017-05-16 00:00:00.008000 → 2017-05-16 00:14:47.687000 (0 days 00:14:47.679000)
- Window: 10s · mean 22.47 lines/window, busiest 2017-05-16 00:07:10 (43)
- Services (3): {'nova-api': 1060, 'nova-compute': 933, 'nova-scheduler': 7}
- Native levels: {'INFO': 1969, 'WARNING': 31} → normalised: {'INFO': 1928, 'WARN': 72}
- Classifier severity: {'INFO': 1928, 'WARN': 72}
- Entities: 958 (coverage 96%); top {'req-addc1839-2ed5-4778-b57e-5854eb7b8b09': 398, 'bf8c824d-f099-4433-a41e-e3da7578262e': 26, '96abccce-8d1f-4e07-b6d1-4b2ab87e23b4': 25, 'b562ef10-ba2d-48ae-bf4a-18666cba4a51': 25, '78dc1847-8848-49cc-933e-9239b12c9dcf': 25}
- Labels: {'source': 'silver', 'positive_lines': 0, 'positive_rate': 0.0, 'alert_types': {}}
- Note: Label file data/raw/full/OpenStack/anomaly_labels.txt not present (sample data): using silver labels.
- Latency: {'n': 1017, 'p50': 259.2, 'p95': 384.4, 'max': 711.7}

### Top templates

| template_id | count | level | severity_class | template |
|---|---|---|---|---|
| 1 | 809 | INFO | INFO | <IP> <*> <*> HTTP/<NUM>" status: <NUM> len: <NUM> time: <NUM> |
| 15 | 208 | INFO | INFO | <IP>,<IP> "GET <PATH> HTTP/<NUM>" status: <NUM> len: <NUM> time: <NUM> |
| 2 | 109 | INFO | INFO | [instance: <UUID>] VM <*> (Lifecycle Event) |
| 25 | 84 | INFO | INFO | [instance: <UUID>] <*> <*> <NUM> <*> <*> <NUM> <*> |
| 6 | 82 | INFO | INFO | Active base files: <PATH><HEX> |
| 4 | 82 | INFO | INFO | image <UUID> at (<PATH><HEX>): checking |
| 5 | 82 | INFO | INFO | image <UUID> at (<PATH><HEX>): in use: on this node <NUM> local, <NUM> on other nodes sharing this instance storage |
| 16 | 64 | INFO | INFO | [instance: <UUID>] <*> <*> |
| 8 | 44 | INFO | INFO | [instance: <UUID>] Instance <*> successfully. |
| 9 | 43 | INFO | INFO | [instance: <UUID>] Took <NUM> seconds to <*> the instance on the hypervisor. |

### Most severe templates (classifier)

_none_

## Milestone 2 — anomalies & incidents

8 of 89 windows flagged → 7 incidents.

### OPENSTACK-INC-001 · SEV3 (Medium - investigate today) · 2017-05-16 00:00:50 → 2017-05-16 00:01:10
- Score 0.726, detectors ['isolation_forest', 'statistical'], 48 lines (0 critical, 0 error-level), 21 templates
- Why flagged: log_count drop (robust z=-5.0, value=11); log_count spike (robust z=8.5, value=37); Isolation Forest outlier (max score 0.79)
- Severity points: +1 highest event severity WARN (0 critical, 0 error lines); +2 wide blast radius (19 entities, 3 services); +1 2 independent detectors agree
- Services {'nova-api': 25, 'nova-compute': 22, 'nova-scheduler': 1} · entities {'96abccce-8d1f-4e07-b6d1-4b2ab87e23b4': 12, 'req-addc1839-2ed5-4778-b57e-5854eb7b8b09': 10, 'req-3e22b75e-1c4f-4579-8a73-7ede40d3f955': 2, 'req-fff6fe1a-cbb6-4b38-806a-afee069d7c13': 2, 'req-ec90bc75-c4b2-4022-a072-9c9aa8fd7fc5': 1}
- Evidence:
  - `nova-compute.log.1.2017-05-16_13:55:31 2017-05-16 00:00:59.733 2931 INFO nova.compute.manager [req-addc1839-2ed5-4778-b57e-5854eb7b8b09 - - - - -] Running instance usage audit for host cp-1.slowvm1.tcloud-pg0.utah.cloudl`
  - `nova-compute.log.1.2017-05-16_13:55:31 2017-05-16 00:01:01.698 2931 WARNING nova.virt.libvirt.imagecache [req-addc1839-2ed5-4778-b57e-5854eb7b8b09 - - - - -] Unknown base file: /var/lib/nova/instances/_base/a489c868f0c37`
  - `nova-scheduler.log.1.2017-05-16_13:53:08 2017-05-16 00:00:57.129 25998 INFO nova.scheduler.host_manager [req-d724a3bd-e314-4f81-a41c-460aa91f24ae - - - - -] Successfully synced instances from host 'cp-1.slowvm1.tcloud-pg`
  - `nova-api.log.1.2017-05-16_13:53:08 2017-05-16 00:00:58.766 25778 INFO nova.metadata.wsgi.server [req-f1603c09-bec5-418f-9b75-0f3393afea8a - - - - -] 10.11.21.123,10.11.10.1 "GET /openstack/2013-10-17/user_data HTTP/1.1" `

### OPENSTACK-INC-002 · SEV3 (Medium - investigate today) · 2017-05-16 00:03:10 → 2017-05-16 00:03:20
- Score 0.759, detectors ['isolation_forest', 'statistical'], 23 lines (0 critical, 0 error-level), 13 templates
- Why flagged: p95_latency_ms spike (robust z=7.4, value=608); Isolation Forest outlier (max score 0.88)
- Severity points: +1 highest event severity WARN (0 critical, 0 error lines); +1 several entities/services affected (9 entities, 2 services); +1 2 independent detectors agree
- Services {'nova-compute': 17, 'nova-api': 6} · entities {'7e7cc42f-3cb9-4d91-804c-f5a32d54f1c5': 9, 'req-addc1839-2ed5-4778-b57e-5854eb7b8b09': 7, 'req-2d658d2c-7eff-414e-a68f-3f1c75c9e874': 1, 'req-49348d37-0ea0-4804-b3d1-fe84b2fdfa12': 1, 'req-c77665c9-8474-4c2c-94e9-da8b5eccc4a4': 1}
- Evidence:
  - `nova-compute.log.1.2017-05-16_13:55:31 2017-05-16 00:03:10.318 2931 WARNING nova.virt.libvirt.imagecache [req-addc1839-2ed5-4778-b57e-5854eb7b8b09 - - - - -] Unknown base file: /var/lib/nova/instances/_base/a489c868f0c37`
  - `nova-compute.log.1.2017-05-16_13:55:31 2017-05-16 00:03:16.610 2931 INFO nova.compute.resource_tracker [req-addc1839-2ed5-4778-b57e-5854eb7b8b09 - - - - -] Total usable vcpus: 16, total allocated vcpus: 0`
  - `nova-compute.log.1.2017-05-16_13:55:31 2017-05-16 00:03:16.161 2931 INFO nova.compute.resource_tracker [req-addc1839-2ed5-4778-b57e-5854eb7b8b09 - - - - -] Auditing locally available compute resources for node cp-1.slowv`
  - `nova-compute.log.1.2017-05-16_13:55:31 2017-05-16 00:03:16.676 2931 INFO nova.compute.resource_tracker [req-addc1839-2ed5-4778-b57e-5854eb7b8b09 - - - - -] Compute_service record updated for cp-1.slowvm1.tcloud-pg0.utah.`

### OPENSTACK-INC-003 · SEV3 (Medium - investigate today) · 2017-05-16 00:09:40 → 2017-05-16 00:09:50
- Score 0.516, detectors ['novelty'], 33 lines (0 critical, 0 error-level), 11 templates
- Why flagged: 1 never-seen-before WARN+ template(s)
- Severity points: +1 highest event severity WARN (0 critical, 0 error lines); +1 several entities/services affected (17 entities, 2 services); +1 never-seen-before message type
- Services {'nova-compute': 17, 'nova-api': 16} · entities {'bf8c824d-f099-4433-a41e-e3da7578262e': 10, 'req-addc1839-2ed5-4778-b57e-5854eb7b8b09': 7, 'req-fed0e14d-7871-4f5c-8445-d4fbc93c48a3': 2, 'req-493775eb-1dd2-40ef-b924-0bf937b83836': 1, 'req-2b589ba2-b7e0-4ed4-8169-372247f99be8': 1}
- Evidence:
  - `nova-compute.log.1.2017-05-16_13:55:31 2017-05-16 00:09:41.850 2931 WARNING nova.compute.manager [req-addc1839-2ed5-4778-b57e-5854eb7b8b09 - - - - -] While synchronizing instance power states, found 1 instances in the da`
  - `nova-api.log.1.2017-05-16_13:53:08 2017-05-16 00:09:49.404 25743 INFO nova.api.openstack.compute.server_external_events [req-fed0e14d-7871-4f5c-8445-d4fbc93c48a3 f7b8d1f1d4d44643b07fa10ca7d021fb e9746973ac574c6b8a9e8857f`
  - `nova-compute.log.1.2017-05-16_13:55:31 2017-05-16 00:09:49.566 2931 INFO nova.compute.manager [req-a07ac654-8e81-416d-bfbb-189116b07969 113d3a99c3da401fbd62cc2caa5b96d2 54fadb412c4e40cdbaed9335e4c35a9e - - -] [instance: `
  - `nova-compute.log.1.2017-05-16_13:55:31 2017-05-16 00:09:43.627 2931 INFO nova.compute.manager [req-3ea4052c-895d-4b64-9e2d-04d64c4d94ab - - - - -] [instance: bf8c824d-f099-4433-a41e-e3da7578262e] During sync_power_state `

### OPENSTACK-INC-004 · SEV4 (Low - monitor) · 2017-05-16 00:05:50 → 2017-05-16 00:06:00
- Score 0.457, detectors ['isolation_forest'], 9 lines (0 critical, 0 error-level), 6 templates
- Why flagged: Isolation Forest outlier (max score 0.85)
- Severity points: +1 highest event severity WARN (0 critical, 0 error lines); +1 several entities/services affected (3 entities, 2 services)
- Services {'nova-compute': 6, 'nova-api': 3} · entities {'req-addc1839-2ed5-4778-b57e-5854eb7b8b09': 6, 'req-3e88afc7-0acc-498b-b3ab-9a74aad4e4fa': 2, 'req-4633379f-e44c-47c6-a6d0-2aa71067f9db': 1}
- Evidence:
  - `nova-compute.log.1.2017-05-16_13:55:31 2017-05-16 00:05:50.114 2931 WARNING nova.virt.libvirt.imagecache [req-addc1839-2ed5-4778-b57e-5854eb7b8b09 - - - - -] Unknown base file: /var/lib/nova/instances/_base/a489c868f0c37`
  - `nova-compute.log.1.2017-05-16_13:55:31 2017-05-16 00:05:50.116 2931 INFO nova.virt.libvirt.imagecache [req-addc1839-2ed5-4778-b57e-5854eb7b8b09 - - - - -] Base or swap file too young to remove: /var/lib/nova/instances/_b`
  - `nova-api.log.1.2017-05-16_13:53:08 2017-05-16 00:05:51.742 25746 INFO nova.api.openstack.wsgi [req-3e88afc7-0acc-498b-b3ab-9a74aad4e4fa f7b8d1f1d4d44643b07fa10ca7d021fb e9746973ac574c6b8a9e8857f56a7608 - - -] HTTP except`
  - `nova-compute.log.1.2017-05-16_13:55:31 2017-05-16 00:05:55.147 2931 INFO nova.virt.libvirt.imagecache [req-addc1839-2ed5-4778-b57e-5854eb7b8b09 - - - - -] Removing base or swap file: /var/lib/nova/instances/_base/a489c86`

### OPENSTACK-INC-005 · SEV4 (Low - monitor) · 2017-05-16 00:11:20 → 2017-05-16 00:11:30
- Score 0.377, detectors ['isolation_forest'], 18 lines (0 critical, 0 error-level), 16 templates
- Why flagged: Isolation Forest outlier (max score 0.80)
- Severity points: +1 highest event severity WARN (0 critical, 0 error lines); +1 several entities/services affected (5 entities, 2 services)
- Services {'nova-compute': 14, 'nova-api': 4} · entities {'req-addc1839-2ed5-4778-b57e-5854eb7b8b09': 10, 'a015cf14-84bb-4156-a48d-7c4824ac7a9d': 4, 'req-033d97b9-69e4-4acd-9029-f0d7b9370645': 2, 'req-8e6482cd-ad01-4a71-92f9-2d218d014a8f': 1, 'req-31b99b97-cf99-4845-9481-b8b3719a11e4': 1}
- Evidence:
  - `nova-compute.log.1.2017-05-16_13:55:31 2017-05-16 00:11:25.147 2931 WARNING nova.virt.libvirt.imagecache [req-addc1839-2ed5-4778-b57e-5854eb7b8b09 - - - - -] Unknown base file: /var/lib/nova/instances/_base/a489c868f0c37`
  - `nova-compute.log.1.2017-05-16_13:55:31 2017-05-16 00:11:25.148 2931 INFO nova.virt.libvirt.imagecache [req-addc1839-2ed5-4778-b57e-5854eb7b8b09 - - - - -] Base or swap file too young to remove: /var/lib/nova/instances/_b`
  - `nova-compute.log.1.2017-05-16_13:55:31 2017-05-16 00:11:23.428 2931 INFO nova.compute.resource_tracker [req-addc1839-2ed5-4778-b57e-5854eb7b8b09 - - - - -] Total usable vcpus: 16, total allocated vcpus: 0`
  - `nova-api.log.1.2017-05-16_13:53:08 2017-05-16 00:11:23.292 25746 INFO nova.api.openstack.wsgi [req-033d97b9-69e4-4acd-9029-f0d7b9370645 f7b8d1f1d4d44643b07fa10ca7d021fb e9746973ac574c6b8a9e8857f56a7608 - - -] HTTP except`

### OPENSTACK-INC-006 · SEV4 (Low - monitor) · 2017-05-16 00:08:40 → 2017-05-16 00:08:50
- Score 0.365, detectors ['statistical'], 19 lines (0 critical, 0 error-level), 9 templates
- Why flagged: p95_latency_ms spike (robust z=3.7, value=593)
- Severity points: +1 highest event severity WARN (0 critical, 0 error lines); +1 several entities/services affected (9 entities, 2 services)
- Services {'nova-compute': 13, 'nova-api': 6} · entities {'70c1714b-c11b-4c88-b300-239afe1f5ff8': 9, 'req-addc1839-2ed5-4778-b57e-5854eb7b8b09': 3, 'req-98474cd9-61e1-4afe-bd52-676a577b058f': 1, 'req-f25b814c-14fb-49a7-8bdd-1f2ffb3483e6': 1, 'req-981d4d23-d12e-47a6-b1d7-590f5a586156': 1}
- Evidence:
  - `nova-compute.log.1.2017-05-16_13:55:31 2017-05-16 00:08:40.276 2931 WARNING nova.virt.libvirt.imagecache [req-addc1839-2ed5-4778-b57e-5854eb7b8b09 - - - - -] Unknown base file: /var/lib/nova/instances/_base/a489c868f0c37`
  - `nova-compute.log.1.2017-05-16_13:55:31 2017-05-16 00:08:40.278 2931 INFO nova.virt.libvirt.imagecache [req-addc1839-2ed5-4778-b57e-5854eb7b8b09 - - - - -] Removing base or swap file: /var/lib/nova/instances/_base/a489c86`
  - `nova-compute.log.1.2017-05-16_13:55:31 2017-05-16 00:08:47.371 2931 INFO nova.compute.claims [req-98474cd9-61e1-4afe-bd52-676a577b058f 113d3a99c3da401fbd62cc2caa5b96d2 54fadb412c4e40cdbaed9335e4c35a9e - - -] [instance: 7`
  - `nova-compute.log.1.2017-05-16_13:55:31 2017-05-16 00:08:40.277 2931 INFO nova.virt.libvirt.imagecache [req-addc1839-2ed5-4778-b57e-5854eb7b8b09 - - - - -] Removable base files: /var/lib/nova/instances/_base/a489c868f0c37`

### OPENSTACK-INC-007 · SEV4 (Low - monitor) · 2017-05-16 00:00:10 → 2017-05-16 00:00:20
- Score 0.35, detectors ['isolation_forest'], 35 lines (0 critical, 0 error-level), 19 templates
- Why flagged: Isolation Forest outlier (max score 1.00)
- Severity points: +1 highest event severity WARN (0 critical, 0 error lines); +1 several entities/services affected (12 entities, 2 services)
- Services {'nova-compute': 22, 'nova-api': 13} · entities {'b9000564-fe1a-409b-b8cc-1e88b294cd1d': 12, 'req-addc1839-2ed5-4778-b57e-5854eb7b8b09': 10, 'req-ab451068-9756-4ad9-9d18-5ceaa6424627': 2, 'req-d81279b2-d9df-48b7-9c36-edab3801c067': 1, 'req-22455aab-13cf-4045-92e8-65371ef51485': 1}
- Evidence:
  - `nova-api.log.1.2017-05-16_13:53:08 2017-05-16 00:00:17.531 25793 INFO nova.metadata.wsgi.server [-] 10.11.21.122,10.11.10.1 "GET /openstack/2013-10-17/user_data HTTP/1.1" status: 404 len: 176 time: 0.0010660`
  - `nova-compute.log.1.2017-05-16_13:55:31 2017-05-16 00:00:14.265 2931 INFO nova.compute.resource_tracker [req-addc1839-2ed5-4778-b57e-5854eb7b8b09 - - - - -] Total usable vcpus: 16, total allocated vcpus: 1`
  - `nova-compute.log.1.2017-05-16_13:55:31 2017-05-16 00:00:13.658 2931 INFO nova.compute.resource_tracker [req-addc1839-2ed5-4778-b57e-5854eb7b8b09 - - - - -] Auditing locally available compute resources for node cp-1.slowv`
  - `nova-compute.log.1.2017-05-16_13:55:31 2017-05-16 00:00:14.329 2931 INFO nova.compute.resource_tracker [req-addc1839-2ed5-4778-b57e-5854eb7b8b09 - - - - -] Compute_service record updated for cp-1.slowvm1.tcloud-pg0.utah.`

## Early-warning signals

Failure onsets from detected incidents: 3 · look-back 0 days 00:00:50

| template | level | support | precedes_pct | baseline_pct | lift | median_lead_s | is_failure_template |
|---|---|---|---|---|---|---|---|
| Successfully synced instances from host 'cp-<NUM>.slowvm1.tcloud-pg0.utah.cloudlab.us'. | INFO | 1 | 33.3 | 11.1 | 3.0 | 11.5 | False |
| Base or swap file too young to remove: <PATH><HEX> | INFO | 2 | 66.7 | 44.4 | 1.5 | 32.4 | False |
| [instance: <UUID>] Deleting instance files <PATH><UUID>_del | INFO | 3 | 100.0 | 94.4 | 1.06 | 31.6 | False |
| [instance: <UUID>] Deletion of <PATH><UUID>_del complete | INFO | 3 | 100.0 | 94.4 | 1.06 | 31.5 | False |
| [instance: <UUID>] Took <NUM> seconds to deallocate network for instance. | INFO | 3 | 100.0 | 94.4 | 1.06 | 30.9 | False |
| HTTP exception thrown: No instances found for any event | INFO | 3 | 100.0 | 94.4 | 1.06 | 28.9 | False |
| The instance sync for host 'cp-<NUM>.slowvm1.tcloud-pg0.utah.cloudlab.us' did not match. Re-created its InstanceList. | INFO | 1 | 33.3 | 27.8 | 1.2 | 35.8 | False |

| metric | pre_failure_mean | normal_mean | ratio | elevated |
|---|---|---|---|---|
| new_templates | 1.733 | 0.028 | 61.53 | True |
| unique_entities | 12.533 | 12.296 | 1.02 | False |
| warn_count | 0.8 | 0.803 | 1.0 | False |
| error_count | 0.0 | 0.0 | 1.0 | False |
| error_rate | 0.0 | 0.0 | 1.0 | False |
| log_count | 22.133 | 22.183 | 1.0 | False |
| p95_latency_ms | 323.908 | 334.152 | 0.97 | False |

## Evaluation

```
label_source                                                                                                                                             silver
positives_lines                                                                                                                                               0
lines                                                                                                                                                      2000
caveat           Silver labels come from curated severity rules; scores that use severity agree with them partly by construction. Treat as a consistency check.
note                                                                                             No positive labels in this data: precision/recall not defined.
```
