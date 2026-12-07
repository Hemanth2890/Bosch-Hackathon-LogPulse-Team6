# openstack: Log Analysis Agent summary

- 207,636 events, 2017-05-14 19:39:01.445000 to 2017-05-17 12:02:35.320000, 37 templates, 0 hosts
- services: {'nova-compute': 103902, 'nova-api': 102868, 'nova-scheduler': 866}
- levels: {'INFO': 204506, 'WARN': 3118, 'ERROR': 10, 'FATAL': 2}
- baselines: {'events_per_window_median': 672.0, 'error_rate_median': 0.0, 'latency_p50_ms': 259.6, 'latency_p95_ms': 381.8, 'busiest_window': '2017-05-16 05:30:00', 'per_window_mean_std': {'n_events': {'mean': 581.6134, 'std': 192.2215}, 'n_error': {'mean': 0.0336, 'std': 0.2093}, 'n_fatal': {'mean': 0.0056, 'std': 0.0747}, 'n_warn': {'mean': 8.7339, 'std': 4.5369}, 'error_rate': {'mean': 0.0006, 'std': 0.0106}, 'latency_p95_ms': {'mean': 343.3737, 'std': 144.4233}}}
- 357 windows (5min), 24 flagged, 5 passed the gate, 10 anomalies {'High': 3, 'Medium': 4, 'Low': 3}

- **incident_level**: {'ground_truth': 4, 'detected_pct': 100.0, 'early_pct': 0.0, 'median_lead_min': None, 'incidents': 10, 'false_alarms': 5, 'false_alarms_per_day': 1.86, 'precision': 0.5}
- **incident_level_high**: {'ground_truth': 4, 'detected_pct': 100.0, 'early_pct': 0.0, 'median_lead_min': None, 'incidents': 3, 'false_alarms': 1, 'false_alarms_per_day': 0.37, 'precision': 0.667}
- **precision_by_severity**: {'High': 0.667, 'Medium': 0.75, 'Low': 0.0}
- **entity_level**: {'precision': 0.8, 'recall': 1.0, 'f1': 0.889, 'flagged': 5, 'positives': 4}

## Top anomalies
### OPENSTACK-A00001 · High (7 pts) · 2017-05-17 06:25:00 → 2017-05-17 06:30:00 · latency
- why flagged: latency_p95_ms spike: value=2.24e+03, mean=383, std=14.3, z=129.9 (robust z=48.8); n_events drop: value=248, mean=676, std=14.4, z=-29.7 (robust z=-6.3); Isolation Forest outlier (score 0.87)
- why this severity: +3 highest event level FATAL (1 fatal, 2 error events); +2 wide blast radius (1 hosts/entities, 3 services); +1 2 detectors agree; +1 p95 latency 2240 ms vs baseline 375 ms
- services {'nova-compute': 206, 'nova-api': 39, 'nova-scheduler': 3} · hosts {'96c58299-fc8f-4be0-942e-8bcf09431769': 6} · racks {}
  - `openstack:openstack_normal2:123318` `nova-api.log.1.2017-05-17_12:02:19 2017-05-17 06:25:03.046 25749 CRITICAL keystonemiddleware.auth_token [req-abcdb287-429c-40a5-8e79-d490d4fb7410 113d3a99c3da401fbd62cc2caa5b96d2 54fadb412c4e40cdbaed9`
  - `openstack:openstack_normal2:123316` `nova-api.log.1.2017-05-17_12:02:19 2017-05-17 06:25:03.044 25749 ERROR keystonemiddleware.auth_token [req-abcdb287-429c-40a5-8e79-d490d4fb7410 113d3a99c3da401fbd62cc2caa5b96d2 54fadb412c4e40cdbaed9335`
  - `openstack:openstack_normal2:123317` `nova-api.log.1.2017-05-17_12:02:19 2017-05-17 06:25:03.045 25749 WARNING keystonemiddleware.auth_token [req-abcdb287-429c-40a5-8e79-d490d4fb7410 113d3a99c3da401fbd62cc2caa5b96d2 54fadb412c4e40cdbaed93`
  - `openstack:openstack_normal2:123323` `nova-api.log.2017-05-17_12:02:19 2017-05-17 06:25:06.592 25750 INFO nova.api.openstack.compute.server_external_events [req-33a38e9d-fbb3-4ea0-a776-56021cf6ee66 f7b8d1f1d4d44643b07fa10ca7d021fb e974697`
  - `openstack:openstack_normal2:123326` `nova-compute.log.2017-05-17_12:02:35 2017-05-17 06:25:06.615 2931 INFO nova.virt.libvirt.driver [-] [instance: 96c58299-fc8f-4be0-942e-8bcf09431769] Instance spawned successfully.`
### OPENSTACK-A00002 · High (7 pts) · 2017-05-14 21:42:42.319000 → 2017-05-14 21:43:56.880000 · duration:spawn
- why flagged: VM took 50.7s to spawn: mean=19.8s, std=1.12s, z=27.6 (median 19.7s, robust z=50)
- why this severity: +7 lifecycle duration extremely far outside normal (z=50)
- services {} · hosts {'a445709b-6ad0-40ec-8860-bec60b6ca0c2': 1} · racks {}
  - `openstack:openstack_abnormal:16728` `nova-compute.log.2017-05-14_21:56:26 2017-05-14 21:43:33.762 2931 INFO nova.compute.manager [req-5b5b0c22-ccce-41fc-8438-ceb520b5a8c2 113d3a99c3da401fbd62cc2caa5b96d2 54fadb412c4e40cdbaed9335e4c35a9e `
### OPENSTACK-A00003 · High (7 pts) · 2017-05-14 21:07:37.102000 → 2017-05-14 21:08:42.508000 · duration:spawn
- why flagged: VM took 41.8s to spawn: mean=19.8s, std=1.12s, z=19.7 (median 19.7s, robust z=35)
- why this severity: +7 lifecycle duration extremely far outside normal (z=35)
- services {} · hosts {'544fd51c-4edc-4780-baae-ba1d80a0acfc': 1} · racks {}
  - `openstack:openstack_abnormal:11980` `nova-compute.log.2017-05-14_21:27:09 2017-05-14 21:08:19.736 2931 INFO nova.compute.manager [req-d6143bd4-9784-4e95-a0c8-83fba00530b6 113d3a99c3da401fbd62cc2caa5b96d2 54fadb412c4e40cdbaed9335e4c35a9e `
### OPENSTACK-A00004 · Medium (6 pts) · 2017-05-16 03:15:00 → 2017-05-16 03:20:00 · latency
- why flagged: latency_p95_ms spike: value=410, mean=375, std=7.07, z=3.5 (robust z=1.0); 1 never-seen WARN+ template(s)
- why this severity: +2 highest event level ERROR (0 fatal, 1 error events); +2 wide blast radius (9 hosts/entities, 3 services); +1 2 detectors agree; +1 never-seen-before message type
- services {'nova-api': 338, 'nova-compute': 331, 'nova-scheduler': 2} · hosts {'354c58d0-5bce-4d3b-a5cc-7ec86dd19ff8': 25, '40260cde-fb03-4cbf-a092-72c0567adab8': 25, '4c1e9eb1-d8c1-4a16-b0f6-4e6996cfe2af': 25, '76162958-8610-4988-a3ff-2647c28ca028': 25, '6b83490d-8d23-49dd-901c-3d25a72d54ac': 25} · racks {}
  - `openstack:openstack_normal1:27179` `nova-compute.log.1.2017-05-16_13:55:31 2017-05-16 03:19:45.356 2931 ERROR oslo_service.periodic_task [req-addc1839-2ed5-4778-b57e-5854eb7b8b09 - - - - -] Error during ComputeManager._run_image_cache_m`
  - `openstack:openstack_normal1:26534` `nova-compute.log.1.2017-05-16_13:55:31 2017-05-16 03:15:00.113 2931 WARNING nova.virt.libvirt.imagecache [req-addc1839-2ed5-4778-b57e-5854eb7b8b09 - - - - -] Unknown base file: /var/lib/nova/instances`
  - `openstack:openstack_normal1:26721` `nova-scheduler.log.1.2017-05-16_13:53:08 2017-05-16 03:16:23.145 25998 INFO nova.scheduler.host_manager [req-6c5d8ddc-37c9-45d6-a445-6dbdbade832a - - - - -] Successfully synced instances from host 'cp`
  - `openstack:openstack_normal1:26588` `nova-compute.log.1.2017-05-16_13:55:31 2017-05-16 03:15:26.374 2931 INFO nova.compute.resource_tracker [req-addc1839-2ed5-4778-b57e-5854eb7b8b09 - - - - -] Auditing locally available compute resources`
  - `openstack:openstack_normal1:26589` `nova-compute.log.1.2017-05-16_13:55:31 2017-05-16 03:15:26.926 2931 INFO nova.compute.resource_tracker [req-addc1839-2ed5-4778-b57e-5854eb7b8b09 - - - - -] Total usable vcpus: 16, total allocated vcpu`
### OPENSTACK-A00005 · Medium (4 pts) · 2017-05-14 21:46:48.622000 → 2017-05-14 21:47:43.028000 · duration:spawn
- why flagged: VM took 31.3s to spawn: mean=19.8s, std=1.12s, z=10.2 (median 19.7s, robust z=19)
- why this severity: +4 lifecycle duration far outside normal (z=19)
- services {} · hosts {'1643649d-2f42-4303-bfcd-7798baec19f9': 1} · racks {}
  - `openstack:openstack_abnormal:17234` `nova-compute.log.2017-05-14_21:56:26 2017-05-14 21:47:20.593 2931 INFO nova.compute.manager [req-1f32a51e-24e0-4848-9e29-14127a9a6d9a 113d3a99c3da401fbd62cc2caa5b96d2 54fadb412c4e40cdbaed9335e4c35a9e `
### OPENSTACK-A00006 · Medium (4 pts) · 2017-05-14 21:08:40.907000 → 2017-05-14 21:09:33.816000 · duration:spawn
- why flagged: VM took 29.5s to spawn: mean=19.8s, std=1.12s, z=8.6 (median 19.7s, robust z=16)
- why this severity: +4 lifecycle duration far outside normal (z=16)
- services {} · hosts {'ae651dff-c7ad-43d6-ac96-bbcd820ccca8': 1} · racks {}
  - `openstack:openstack_abnormal:12086` `nova-compute.log.2017-05-14_21:27:09 2017-05-14 21:09:11.081 2931 INFO nova.compute.manager [req-16d20912-7091-4f34-98c5-c48af9cfb809 113d3a99c3da401fbd62cc2caa5b96d2 54fadb412c4e40cdbaed9335e4c35a9e `
### OPENSTACK-A00007 · Medium (4 pts) · 2017-05-14 21:44:37.040000 → 2017-05-14 21:45:26.729000 · duration:spawn
- why flagged: VM took 26.7s to spawn: mean=19.8s, std=1.12s, z=6.1 (median 19.7s, robust z=11)
- why this severity: +4 lifecycle duration far outside normal (z=11)
- services {} · hosts {'d7d68893-c44f-4e7c-8d4b-0e7801d62776': 1} · racks {}
  - `openstack:openstack_abnormal:16935` `nova-compute.log.2017-05-14_21:56:26 2017-05-14 21:45:04.509 2931 INFO nova.compute.manager [req-f9361a00-2b5e-4384-8f0f-8321342ef004 113d3a99c3da401fbd62cc2caa5b96d2 54fadb412c4e40cdbaed9335e4c35a9e `
### OPENSTACK-A00008 · Low (3 pts) · 2017-05-17 11:55:00 → 2017-05-17 12:00:00 · latency
- why flagged: latency_p95_ms spike: value=967, mean=144, std=59.8, z=13.8 (robust z=39.2)
- why this severity: +2 wide blast radius (0 hosts/entities, 3 services); +1 p95 latency 967 ms vs baseline 375 ms
- services {'nova-compute': 200, 'nova-api': 2, 'nova-scheduler': 2} · hosts {} · racks {}
  - `openstack:openstack_normal2:136763` `nova-api.log.2017-05-17_12:02:19 2017-05-17 11:55:01.004 25751 INFO nova.osapi_compute.wsgi.server [req-bf61e32a-7827-442f-85e3-708bfb56fc7d d16a600c5e2a47fe98aee00ee4cb9743 e9746973ac574c6b8a9e8857f5`
  - `openstack:openstack_normal2:136825` `nova-scheduler.log.2017-05-17_12:02:19 2017-05-17 11:56:29.126 25998 INFO nova.scheduler.host_manager [req-babdd83a-1e0e-40fa-bade-171fdf8fb4b4 - - - - -] Successfully synced instances from host 'cp-1`
  - `openstack:openstack_normal2:136765` `nova-compute.log.2017-05-17_12:02:35 2017-05-17 11:55:03.431 2931 INFO nova.compute.resource_tracker [req-addc1839-2ed5-4778-b57e-5854eb7b8b09 - - - - -] Auditing locally available compute resources f`
  - `openstack:openstack_normal2:136766` `nova-compute.log.2017-05-17_12:02:35 2017-05-17 11:55:04.000 2931 INFO nova.compute.resource_tracker [req-addc1839-2ed5-4778-b57e-5854eb7b8b09 - - - - -] Total usable vcpus: 16, total allocated vcpus:`
  - `openstack:openstack_normal2:136767` `nova-compute.log.2017-05-17_12:02:35 2017-05-17 11:55:04.001 2931 INFO nova.compute.resource_tracker [req-addc1839-2ed5-4778-b57e-5854eb7b8b09 - - - - -] Final resource view: name=cp-1.slowvm1.tcloud-`
### OPENSTACK-A00009 · Low (2 pts) · 2017-05-17 10:20:00 → 2017-05-17 10:25:00 · latency
- why flagged: latency_p95_ms spike: value=264, mean=118, std=13.6, z=10.7 (robust z=7.7)
- why this severity: +2 wide blast radius (0 hosts/entities, 3 services)
- services {'nova-compute': 200, 'nova-scheduler': 3, 'nova-api': 1} · hosts {} · racks {}
  - `openstack:openstack_normal2:133106` `nova-api.log.2017-05-17_12:02:19 2017-05-17 10:24:58.638 25751 INFO nova.osapi_compute.wsgi.server [req-ca0124af-b34c-4b71-8408-e1c3dd5ee7d7 d16a600c5e2a47fe98aee00ee4cb9743 e9746973ac574c6b8a9e8857f5`
  - `openstack:openstack_normal2:132928` `nova-scheduler.log.2017-05-17_12:02:19 2017-05-17 10:20:32.360 25998 INFO nova.scheduler.host_manager [req-443f6eba-e882-41a0-a91b-88d618e5a054 - - - - -] Successfully synced instances from host 'cp-1`
  - `openstack:openstack_normal2:132915` `nova-compute.log.2017-05-17_12:02:35 2017-05-17 10:20:18.371 2931 INFO nova.compute.resource_tracker [req-addc1839-2ed5-4778-b57e-5854eb7b8b09 - - - - -] Auditing locally available compute resources f`
  - `openstack:openstack_normal2:132916` `nova-compute.log.2017-05-17_12:02:35 2017-05-17 10:20:18.921 2931 INFO nova.compute.resource_tracker [req-addc1839-2ed5-4778-b57e-5854eb7b8b09 - - - - -] Total usable vcpus: 16, total allocated vcpus:`
  - `openstack:openstack_normal2:132917` `nova-compute.log.2017-05-17_12:02:35 2017-05-17 10:20:18.922 2931 INFO nova.compute.resource_tracker [req-addc1839-2ed5-4778-b57e-5854eb7b8b09 - - - - -] Final resource view: name=cp-1.slowvm1.tcloud-`
### OPENSTACK-A00010 · Low (2 pts) · 2017-05-17 11:25:00 → 2017-05-17 11:30:00 · latency
- why flagged: latency_p95_ms spike: value=296, mean=126, std=35.3, z=4.8 (robust z=9.1)
- why this severity: +2 wide blast radius (0 hosts/entities, 3 services)
- services {'nova-compute': 200, 'nova-scheduler': 3, 'nova-api': 1} · hosts {} · racks {}
  - `openstack:openstack_normal2:135554` `nova-api.log.2017-05-17_12:02:19 2017-05-17 11:25:12.052 25740 INFO nova.osapi_compute.wsgi.server [req-9a0aca84-ca99-4765-b7f5-5bd4f8008769 d16a600c5e2a47fe98aee00ee4cb9743 e9746973ac574c6b8a9e8857f5`
  - `openstack:openstack_normal2:135580` `nova-scheduler.log.2017-05-17_12:02:19 2017-05-17 11:25:50.358 25998 INFO nova.scheduler.host_manager [req-b3cba48a-126f-419b-abae-ef668bb4270d - - - - -] Successfully synced instances from host 'cp-1`
  - `openstack:openstack_normal2:135564` `nova-compute.log.2017-05-17_12:02:35 2017-05-17 11:25:28.371 2931 INFO nova.compute.resource_tracker [req-addc1839-2ed5-4778-b57e-5854eb7b8b09 - - - - -] Auditing locally available compute resources f`
  - `openstack:openstack_normal2:135565` `nova-compute.log.2017-05-17_12:02:35 2017-05-17 11:25:28.911 2931 INFO nova.compute.resource_tracker [req-addc1839-2ed5-4778-b57e-5854eb7b8b09 - - - - -] Total usable vcpus: 16, total allocated vcpus:`
  - `openstack:openstack_normal2:135566` `nova-compute.log.2017-05-17_12:02:35 2017-05-17 11:25:28.912 2931 INFO nova.compute.resource_tracker [req-addc1839-2ed5-4778-b57e-5854eb7b8b09 - - - - -] Final resource view: name=cp-1.slowvm1.tcloud-`

## Degradation timeline
- First slow VM at 21:07; 4 more over the next 39 min. The first one is the early sign that the host is degrading.
  - 2017-05-14 21:07:37.102000 VM took 41.8s to spawn: mean=19.8s, std=1.12s, z=19.7 (median 19.7s, robust z=35)
  - 2017-05-14 21:08:40.907000 VM took 29.5s to spawn: mean=19.8s, std=1.12s, z=8.6 (median 19.7s, robust z=16)
  - 2017-05-14 21:42:42.319000 VM took 50.7s to spawn: mean=19.8s, std=1.12s, z=27.6 (median 19.7s, robust z=50)
  - 2017-05-14 21:44:37.040000 VM took 26.7s to spawn: mean=19.8s, std=1.12s, z=6.1 (median 19.7s, robust z=11)
  - 2017-05-14 21:46:48.622000 VM took 31.3s to spawn: mean=19.8s, std=1.12s, z=10.2 (median 19.7s, robust z=19)

## Early signals (ground-truth incidents, 2 onsets, look-back 0 days 00:25:00)
- n_warn: 1.26x normal before failures
  - evidence: 53 events before the failure at 2017-05-14 21:42:42.319000 (first 24.9 min early): openstack:openstack_abnormal:13225, openstack:openstack_abnormal:13314, openstack:openstack_abnormal:13419
  - evidence: 52 events before the failure at 2017-05-14 21:07:37.102000 (first 24.4 min early): openstack:openstack_abnormal:8616, openstack:openstack_abnormal:8715, openstack:openstack_abnormal:8718
- `While synchronizing instance power states, found <NUM> instances in the database and <NUM>` precedes 100.0% of onsets (lift 1.97x, lead 846.1s)
- `The instance sync for host 'cp-<NUM>.slowvm1.tcloud-pg0.utah.cloudlab.us' did not match. R` precedes 100.0% of onsets (lift 1.24x, lead 813.4s)
- `[instance: <UUID>] <*> <*>` precedes 100.0% of onsets (lift 1.22x, lead 1493.3s)
- `[instance: <UUID>] VM <*> (Lifecycle Event)` precedes 100.0% of onsets (lift 1.22x, lead 1491.5s)
- `[instance: <UUID>] During sync_power_state the instance has a pending task <*> Skip.` precedes 100.0% of onsets (lift 1.22x, lead 1478.7s)