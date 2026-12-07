# bgl: Log Analysis Agent summary

- 4,747,950 events, 2005-06-03 22:42:52.345000 to 2006-01-04 16:00:05.233000, 388 templates, 69,249 hosts
- services: {'KERNEL': 4324954, 'APP': 228536, 'DISCOVERY': 97172, 'MMCS': 88930, 'HARDWARE': 5148, 'MONITOR': 1681, 'LINKCARD': 1170, 'CMCS': 211, 'BGLMASTER': 145, 'SERV_NET': 3}
- levels: {'INFO': 3735810, 'FATAL': 857215, 'ERROR': 131568, 'WARN': 23357}
- baselines: {'events_per_window_median': 0.0, 'error_rate_median': 0.0, 'latency_p50_ms': None, 'latency_p95_ms': None, 'busiest_window': '2005-09-20 19:05:00', 'per_window_mean_std': {'n_events': {'mean': 76.7767, 'std': 808.4249}, 'n_error': {'mean': 15.9891, 'std': 374.2879}, 'n_fatal': {'mean': 13.8616, 'std': 311.7621}, 'n_warn': {'mean': 0.3777, 'std': 5.8224}, 'error_rate': {'mean': 0.0272, 'std': 0.1525}}}
- 61,841 windows (5min), 6104 flagged, 2301 passed the gate, 1488 anomalies {'High': 325, 'Medium': 660, 'Low': 503}

- **incident_level**: {'ground_truth': 614, 'detected_pct': 96.3, 'early_pct': 13.7, 'median_lead_min': 19.4, 'incidents': 1488, 'false_alarms': 738, 'false_alarms_per_day': 3.44, 'precision': 0.504}
- **incident_level_high**: {'ground_truth': 614, 'detected_pct': 43.2, 'early_pct': 6.8, 'median_lead_min': 14.1, 'incidents': 325, 'false_alarms': 45, 'false_alarms_per_day': 0.21, 'precision': 0.862}
- **precision_by_severity**: {'High': 0.862, 'Medium': 0.615, 'Low': 0.127}

## Top anomalies
### BGL-A00001 · High (10 pts) · 2005-11-17 13:30:00 → 2005-11-17 13:45:00 · fatal_events
- why flagged: error_rate spike: value=0.208, mean=0.246, std=0.404, z=-0.1 (robust z=10.4); error_rate spike: value=0.379, mean=0.227, std=0.407, z=0.4 (robust z=19.0); error_rate spike: value=1, mean=0.256, std=0.4, z=1.9 (robust z=50.0); n_error spike: value=202, mean=53.9, std=98.8, z=1.5 (robust z=202.0)
- why this severity: +3 highest event level FATAL (554 fatal, 584 error events); +1 554 fatal events; +2 wide blast radius (911 hosts/entities, 4 services); +2 3 detectors agree; +1 never-seen-before message type; +1 sustained over 3 windows
- services {'KERNEL': 1347, 'APP': 504, 'DISCOVERY': 51} · hosts {'R50-M1-NC-I:J18-U11': 34, 'R36-M1-N5': 6, 'R36-M1-N7': 6, 'R36-M1-NE': 6, 'R36-M1-N6': 4} · racks {'R77': 164, 'R71': 164, 'R63': 163}
  - `bgl:BGL:4217609` `- 1132234897 2005.11.17 R73-M1-N5-C:J09-U11 2005-11-17-05.41.37.709424 R73-M1-N5-C:J09-U11 RAS KERNEL FATAL Target=ido://FF:F2:9F:16:D5:01:00:0D:60:E9:2A:FE/JTAG/0 Message=Invalid JtagId = ffffffff Ru`
  - `bgl:BGL:4215720` `KERNSERV 1132234367 2005.11.17 NULL 2005-11-17-05.32.47.259018 NULL RAS KERNEL FATAL Power Good signal deactivated: R73-M1-N5. A service action may be required.`
  - `bgl:BGL:4215983` `APPSEV 1132234404 2005.11.17 R77-M0-NC-I:J18-U11 2005-11-17-05.33.24.623263 R77-M0-NC-I:J18-U11 RAS APP FATAL ciod: Error reading message prefix on CioStream socket to 172.16.96.116:43572, Link has be`
  - `bgl:BGL:4216239` `- 1132234444 2005.11.17 R36-M1-N6 2005-11-17-05.34.04.682670 R36-M1-N6 NULL DISCOVERY SEVERE Can not get assembly information for node card`
  - `bgl:BGL:4216240` `- 1132234444 2005.11.17 R36-M1-N6 2005-11-17-05.34.04.712754 R36-M1-N6 NULL DISCOVERY ERROR Node card status: no ALERTs are active. Clock Mode is Low. Clock Select is Midplane. Phy JTAG Reset is asser`
### BGL-A00002 · High (9 pts) · 2005-08-03 22:30:00 → 2005-08-03 23:20:00 · fatal_events
- why flagged: error_rate spike: value=1, mean=0.211, std=0.324, z=2.4 (robust z=50.0); error_rate spike: value=1, mean=0.243, std=0.368, z=2.1 (robust z=50.0); error_rate spike: value=1, mean=0.266, std=0.408, z=1.8 (robust z=50.0); error_rate spike: value=1, mean=0.293, std=0.438, z=1.6 (robust z=50.0)
- why this severity: +3 highest event level FATAL (17 fatal, 20320 error events); +1 17 fatal events; +2 wide blast radius (17 hosts/entities, 3 services); +1 2 detectors agree; +1 never-seen-before message type; +1 sustained over 8 windows
- services {'MMCS': 20286, 'KERNEL': 17, 'DISCOVERY': 17} · hosts {'R40-M0-N4-I:J18-U01': 1, 'R40-M0-N8-I:J18-U11': 1, 'R40-M0-N0-I:J18-U11': 1, 'R40-M0-N0-I:J18-U01': 1, 'R40-M0-NC-I:J18-U11': 1} · racks {'R40': 8, 'R00': 8, 'R02': 1}
  - `bgl:BGL:2935983` `- 1123110381 2005.08.03 R02-M0-N2-C:J09-U11 2005-08-03-16.06.21.232729 R02-M0-N2-C:J09-U11 RAS KERNEL FATAL Target=ido://FF:F2:9F:16:E6:04:00:0D:60:E9:19:FB/JTAG/0 Message=JtagId All all zeros, power `
  - `bgl:BGL:2935875` `KERNMNT 1123108427 2005.08.03 R40-M0-N4-I:J18-U01 2005-08-03-15.33.47.263061 R40-M0-N4-I:J18-U01 RAS KERNEL FATAL Error: unable to mount filesystem`
  - `bgl:BGL:2935883` `KERNMNTF 1123108534 2005.08.03 R00-M0-NC-I:J18-U11 2005-08-03-15.35.34.555500 R00-M0-NC-I:J18-U11 RAS KERNEL FATAL Lustre mount FAILED : bglio11 : block_id : location`
  - `bgl:BGL:2935975` `- 1123109566 2005.08.03 UNKNOWN_LOCATION 2005-08-03-15.52.46.127336 UNKNOWN_LOCATION NULL DISCOVERY SEVERE While initializing service card iDo with LP of FF:F2:9F:15:1F:BC:00:0D:60:EA:E0:43 caught jav`
  - `bgl:BGL:2935931` `- 1123109328 2005.08.03 NULL 2005-08-03-15.48.48.524459 NULL RAS MMCS ERROR Ido packet timeout`
### BGL-A00003 · High (9 pts) · 2005-08-03 00:55:00 → 2005-08-03 01:10:00 · error_events
- why flagged: error_rate spike: value=0.5, mean=0.132, std=0.182, z=2.0 (robust z=6.6); n_error spike: value=1.14e+03, mean=41.6, std=71.5, z=15.3 (robust z=1136.0); n_error spike: value=4.74e+03, mean=98.5, std=254, z=18.3 (robust z=1598.5); n_events spike: value=2.27e+03, mean=124, std=210, z=10.2 (robust z=321.8)
- why this severity: +3 highest event level FATAL (3 fatal, 5879 error events); +2 wide blast radius (96 hosts/entities, 4 services); +2 3 detectors agree; +1 never-seen-before message type; +1 sustained over 3 windows
- services {'DISCOVERY': 11619, 'HARDWARE': 10, 'BGLMASTER': 3} · hosts {'R00-M0-NB': 325, 'R00-M0-N8': 281, 'R00-M0-N4': 279, 'R00-M0-NC': 279, 'R00-M0-N0': 279} · racks {'R00': 6689, 'R10': 3529, 'R20': 1284}
  - `bgl:BGL:2925463` `- 1123031132 2005.08.02 NULL 2005-08-02-18.05.32.652047 NULL RAS BGLMASTER FAILURE idoproxy exited normally with exit code 0`
  - `bgl:BGL:2925465` `MASNORM 1123031142 2005.08.02 NULL 2005-08-02-18.05.42.661358 NULL RAS BGLMASTER FAILURE mmcs_server exited normally with exit code 15`
  - `bgl:BGL:2925467` `MASNORM 1123031147 2005.08.02 NULL 2005-08-02-18.05.47.668332 NULL RAS BGLMASTER FAILURE ciodb exited normally with exit code 15`
  - `bgl:BGL:2915050` `- 1123030790 2005.08.02 R10-M0-NC 2005-08-02-17.59.50.088121 R10-M0-NC NULL HARDWARE SEVERE NodeCard is not fully functional`
  - `bgl:BGL:2915017` `- 1123030768 2005.08.02 R10-M0-NC 2005-08-02-17.59.28.436459 R10-M0-NC NULL HARDWARE SEVERE NodeCard power module U70 is not accessible`
### BGL-A00004 · High (9 pts) · 2005-08-29 14:25:00 → 2005-08-29 15:00:00 · fatal_events
- why flagged: error_rate spike: value=0.526, mean=0.164, std=0.346, z=1.0 (robust z=26.3); error_rate spike: value=0.609, mean=0.0333, std=0.149, z=3.9 (robust z=30.4); error_rate spike: value=0.667, mean=0, std=0, z=33.3 (robust z=33.3); error_rate spike: value=0.998, mean=0.114, std=0.286, z=3.1 (robust z=49.9)
- why this severity: +3 highest event level FATAL (1574 fatal, 1634 error events); +1 1574 fatal events; +2 wide blast radius (541 hosts/entities, 4 services); +1 2 detectors agree; +1 never-seen-before message type; +1 sustained over 5 windows
- services {'KERNEL': 1574, 'DISCOVERY': 98, 'HARDWARE': 24} · hosts {'R51-M1-N4': 11, 'R51-M1-NC': 11, 'R51-M1-N6': 7, 'R51-M1-ND': 7, 'R51-M1-N1': 7} · racks {'R51': 1696}
  - `bgl:BGL:3300106` `- 1125326980 2005.08.29 R51-M1-N5-C:J09-U11 2005-08-29-07.49.40.390362 R51-M1-N5-C:J09-U11 RAS KERNEL FATAL VALIDATE_LOAD_IMAGE_CRC_IN_DRAM`
  - `bgl:BGL:3298543` `- 1125326676 2005.08.29 R51-M1-N0-I:J18-U11 2005-08-29-07.44.36.942545 R51-M1-N0-I:J18-U11 RAS KERNEL FATAL CHECK_INITIAL_GLOBAL_INTERRUPT_VALUES`
  - `bgl:BGL:3298535` `KERNMICRO 1125326676 2005.08.29 R51-M1-N0-I:J18-U11 2005-08-29-07.44.36.269500 R51-M1-N0-I:J18-U11 RAS KERNEL FATAL Microloader Assertion`
  - `bgl:BGL:3298487` `- 1125325795 2005.08.29 R51-M1-N6 2005-08-29-07.29.55.099465 R51-M1-N6 NULL DISCOVERY SEVERE Can not get assembly information for node card`
  - `bgl:BGL:3298488` `- 1125325795 2005.08.29 R51-M1-N6 2005-08-29-07.29.55.121043 R51-M1-N6 NULL DISCOVERY ERROR Node card status: no ALERTs are active. Clock Mode is Low. Clock Select is Midplane. Phy JTAG Reset is asser`
### BGL-A00005 · High (9 pts) · 2005-09-29 09:40:00 → 2005-09-29 10:20:00 · fatal_events
- why flagged: error_rate spike: value=1, mean=0, std=0, z=50.0 (robust z=50.0); error_rate spike: value=1, mean=0.05, std=0.224, z=4.2 (robust z=50.0); error_rate spike: value=1, mean=0.1, std=0.308, z=2.9 (robust z=50.0); error_rate spike: value=1, mean=0.15, std=0.366, z=2.3 (robust z=50.0)
- why this severity: +3 highest event level FATAL (2052 fatal, 2052 error events); +1 2052 fatal events; +2 wide blast radius (1025 hosts/entities, 2 services); +1 2 detectors agree; +1 never-seen-before message type; +1 sustained over 7 windows
- services {'APP': 2041, 'KERNEL': 11} · hosts {'R40-M1-N6-C:J10-U11': 11, 'R41-M0-N4-I:J18-U11': 2, 'R71-M0-NC-I:J18-U01': 2, 'R71-M0-N8-I:J18-U11': 2, 'R71-M0-N8-I:J18-U01': 2} · racks {'R40': 41, 'R41': 32, 'R71': 32}
  - `bgl:BGL:3519551` `KERNPROG 1127988222 2005.09.29 R40-M1-N6-C:J10-U11 2005-09-29-03.03.42.465842 R40-M1-N6-C:J10-U11 RAS KERNEL FATAL program interrupt`
  - `bgl:BGL:3519552` `- 1127988222 2005.09.29 R40-M1-N6-C:J10-U11 2005-09-29-03.03.42.731603 R40-M1-N6-C:J10-U11 RAS KERNEL FATAL instruction address: 0x0000e2bc`
  - `bgl:BGL:3519553` `- 1127988223 2005.09.29 R40-M1-N6-C:J10-U11 2005-09-29-03.03.43.036262 R40-M1-N6-C:J10-U11 RAS KERNEL FATAL exception syndrome register: 0x08000000`
  - `bgl:BGL:3519554` `- 1127988223 2005.09.29 R40-M1-N6-C:J10-U11 2005-09-29-03.03.43.330235 R40-M1-N6-C:J10-U11 RAS KERNEL FATAL machine check: i-fetch......................0`
  - `bgl:BGL:3519624` `- 1127988233 2005.09.29 R40-M1-N6-C:J10-U11 2005-09-29-03.03.53.046806 R40-M1-N6-C:J10-U11 RAS KERNEL FATAL floating point operation....................0`
### BGL-A00006 · High (9 pts) · 2005-10-28 19:55:00 → 2005-10-28 20:05:00 · fatal_events
- why flagged: error_rate spike: value=1, mean=0, std=0, z=50.0 (robust z=50.0); error_rate spike: value=1, mean=0.05, std=0.224, z=4.2 (robust z=50.0); n_error spike: value=1.2e+03, mean=42.2, std=189, z=6.2 (robust z=1205.0); n_error spike: value=844, mean=0, std=0, z=844.0 (robust z=844.0)
- why this severity: +3 highest event level FATAL (2049 fatal, 2049 error events); +1 2049 fatal events; +2 wide blast radius (1024 hosts/entities, 1 services); +2 3 detectors agree; +1 never-seen-before message type
- services {'KERNEL': 2049} · hosts {'R63-M1-N7-C:J09-U11': 2, 'R63-M1-N7-C:J15-U11': 2, 'R63-M1-N7-C:J11-U11': 2, 'R63-M1-N7-C:J13-U11': 2, 'R63-M1-N7-C:J17-U11': 2} · racks {'R63': 1024, 'R62': 1024}
  - `bgl:BGL:3663696` `- 1130529874 2005.10.28 - 2005-10-28-13.04.34.333268 RAS KERNEL FATAL Kill job 47872 timed out. Block freed.`
  - `bgl:BGL:3661648` `KERNTERM 1130529570 2005.10.28 R63-M1-N7-C:J09-U11 2005-10-28-12.59.30.209158 R63-M1-N7-C:J09-U11 RAS KERNEL FATAL rts: kernel terminated for reason 1004`
  - `bgl:BGL:3662672` `KERNREC 1130529607 2005.10.28 R63-M1-N7-C:J09-U11 2005-10-28-13.00.07.036731 R63-M1-N7-C:J09-U11 RAS KERNEL FATAL Error receiving packet on tree network, expecting type 57 instead of type 3 (softheade`
### BGL-A00007 · High (9 pts) · 2005-09-19 20:50:00 → 2005-09-19 21:30:00 · fatal_events
- why flagged: error_rate spike: value=0.308, mean=0.381, std=0.475, z=-0.2 (robust z=15.4); error_rate spike: value=0.333, mean=0.364, std=0.483, z=-0.1 (robust z=16.7); error_rate spike: value=0.998, mean=0.177, std=0.364, z=2.3 (robust z=49.9); error_rate spike: value=1, mean=0.226, std=0.405, z=1.9 (robust z=50.0)
- why this severity: +3 highest event level FATAL (1729 fatal, 1757 error events); +1 1729 fatal events; +2 wide blast radius (193 hosts/entities, 5 services); +1 2 detectors agree; +1 never-seen-before message type; +1 sustained over 6 windows
- services {'APP': 1728, 'DISCOVERY': 90, 'HARDWARE': 4} · hosts {'R36-M0-N8-I:J18-U11': 13, 'R36-M0-N8-I:J18-U01': 13, 'R36-M0-NC-I:J18-U11': 13, 'R36-M0-NC-I:J18-U01': 13, 'R36-M0-N0-I:J18-U11': 13} · racks {'R36': 208, 'R32': 208, 'R50': 208}
  - `bgl:BGL:3393474` `MONPOW 1127164520 2005.09.19 R73-M0-ND 2005-09-19-14.15.20.338022 R73-M0-ND NULL MONITOR FAILURE power module status fault detected on node card. status registers are: 0/0/1/1`
  - `bgl:BGL:3393122` `- 1127163810 2005.09.19 R04-M0-N0-I:J18-U11 2005-09-19-14.03.30.206350 R04-M0-N0-I:J18-U11 RAS APP FATAL ciod: Error loading /bgl/apps/SWL/functional/PAPI/papi2/papi-234-IBM/src/ftests/high-level: inv`
  - `bgl:BGL:3391746` `- 1127163008 2005.09.19 R03-M0-N4-I:J18-U11 2005-09-19-13.50.08.728799 R03-M0-N4-I:J18-U11 RAS APP FATAL ciod: LOGIN chdir(/home/yates/SWL_tests/BGL64k_SWL_tests_develop/MPI-VAL/MPITs_v050902/rundir) `
  - `bgl:BGL:3393483` `- 1127165162 2005.09.19 R73-M0-N4 2005-09-19-14.26.02.341858 R73-M0-N4 NULL DISCOVERY SEVERE Can not get assembly information for node card`
  - `bgl:BGL:3393485` `- 1127165162 2005.09.19 R73-M0-N4 2005-09-19-14.26.02.373456 R73-M0-N4 NULL DISCOVERY ERROR Node card status: no ALERTs are active. Clock Mode is Low. Clock Select is Midplane. Phy JTAG Reset is asser`
### BGL-A00008 · High (9 pts) · 2005-11-24 14:05:00 → 2005-11-24 14:15:00 · fatal_events
- why flagged: error_rate spike: value=0.406, mean=0, std=0, z=20.3 (robust z=20.3); error_rate spike: value=0.741, mean=0.0203, std=0.0907, z=7.9 (robust z=37.1); n_error spike: value=292, mean=17, std=76, z=3.6 (robust z=292.0); n_error spike: value=340, mean=0, std=0, z=340.0 (robust z=340.0)
- why this severity: +3 highest event level FATAL (632 fatal, 632 error events); +1 632 fatal events; +2 wide blast radius (527 hosts/entities, 2 services); +2 3 detectors agree; +1 never-seen-before message type
- services {'KERNEL': 720, 'APP': 512} · hosts {'R03-M1-NF-C:J07-U01': 120, 'R10-M0-N5-C:J08-U11': 34, 'R01-M1-ND-C:J15-U11': 15, 'R06-M1-N6-C:J15-U01': 5, 'R03-M0-N8-C:J16-U01': 4} · racks {'R03': 156, 'R10': 66, 'R01': 47}
  - `bgl:BGL:4273326` `KERNMC 1132841269 2005.11.24 R03-M1-NF-C:J07-U01 2005-11-24-06.07.49.446770 R03-M1-NF-C:J07-U01 RAS KERNEL FATAL machine check interrupt (bit=0x10): L2 dcache unit read return parity error`
  - `bgl:BGL:4273327` `- 1132841269 2005.11.24 R03-M1-NF-C:J07-U01 2005-11-24-06.07.49.576129 R03-M1-NF-C:J07-U01 RAS KERNEL FATAL instruction address: 0x002a2560`
  - `bgl:BGL:4273328` `- 1132841269 2005.11.24 R03-M1-NF-C:J07-U01 2005-11-24-06.07.49.784880 R03-M1-NF-C:J07-U01 RAS KERNEL FATAL Machine Check Status Register: 0xa0000000`
  - `bgl:BGL:4273330` `- 1132841270 2005.11.24 R03-M1-NF-C:J07-U01 2005-11-24-06.07.50.063116 R03-M1-NF-C:J07-U01 RAS KERNEL FATAL instruction plb error.............0`
  - `bgl:BGL:4273333` `- 1132841270 2005.11.24 R03-M1-NF-C:J07-U01 2005-11-24-06.07.50.493811 R03-M1-NF-C:J07-U01 RAS KERNEL FATAL tlb error.........................0`
### BGL-A00009 · High (9 pts) · 2005-11-18 15:55:00 → 2005-11-18 16:30:00 · fatal_events
- why flagged: error_rate spike: value=0.88, mean=0.00667, std=0.0298, z=29.3 (robust z=44.0); error_rate spike: value=1, mean=0.0507, std=0.198, z=4.8 (robust z=50.0); error_rate spike: value=1, mean=0.101, std=0.289, z=3.1 (robust z=50.0); error_rate spike: value=1, mean=0.144, std=0.352, z=2.4 (robust z=50.0)
- why this severity: +3 highest event level FATAL (326 fatal, 342 error events); +1 326 fatal events; +2 wide blast radius (304 hosts/entities, 4 services); +1 2 detectors agree; +1 never-seen-before message type; +1 sustained over 7 windows
- services {'MONITOR': 342, 'KERNEL': 32, 'MMCS': 3} · hosts {'R01-M1-S': 12, 'R05-M1-S': 12, 'R02-M1-S': 12, 'R06-M1-S': 10, 'R07-M1-S': 10} · racks {'R02': 45, 'R01': 45, 'R05': 45}
  - `bgl:BGL:4226578` `MONILL 1132329481 2005.11.18 R03-M1-N7 2005-11-18-07.58.01.819883 R03-M1-N7 NULL MONITOR FAILURE monitor caught java.lang.IllegalStateException: while executing CONTROL Operation caught java.io.EOFExc`
  - `bgl:BGL:4226837` `- 1132329485 2005.11.18 R01-M1-S 2005-11-18-07.58.05.831732 R01-M1-S NULL MONITOR FAILURE While setting fan speed caught java.lang.IllegalStateException: while executing I2C Operation caught java.lang`
  - `bgl:BGL:4226840` `- 1132329485 2005.11.18 R01-M1-S 2005-11-18-07.58.05.867814 R01-M1-S NULL MONITOR FAILURE While reading FanModule caught java.lang.IllegalStateException: while executing I2C Operation caught java.lang`
  - `bgl:BGL:4226753` `- 1132329484 2005.11.18 R06-M0-NA 2005-11-18-07.58.04.565028 R06-M0-NA NULL MONITOR FAILURE Hardware monitor caught java.lang.IllegalStateException: while executing I2C Operation caught java.net.Socke`
  - `bgl:BGL:4226827` `- 1132329485 2005.11.18 R01-M1-S 2005-11-18-07.58.05.675565 R01-M1-S NULL MONITOR FAILURE While setting fan speed caught java.lang.IllegalStateException: while executing I2C Operation caught java.lang`
### BGL-A00010 · High (9 pts) · 2005-11-07 20:25:00 → 2005-11-07 21:05:00 · fatal_events
- why flagged: error_rate spike: value=1, mean=0.1, std=0.308, z=2.9 (robust z=50.0); error_rate spike: value=1, mean=0.15, std=0.366, z=2.3 (robust z=50.0); error_rate spike: value=1, mean=0.2, std=0.41, z=1.9 (robust z=50.0); error_rate spike: value=1, mean=0.25, std=0.444, z=1.7 (robust z=50.0)
- why this severity: +3 highest event level FATAL (356 fatal, 360 error events); +1 356 fatal events; +2 wide blast radius (2 hosts/entities, 3 services); +1 2 detectors agree; +1 never-seen-before message type; +1 sustained over 7 windows
- services {'MONITOR': 356, 'HARDWARE': 3, 'MMCS': 1} · hosts {'R63-M0-L2': 356, 'R63-M0-L1': 3} · racks {'R63': 359}
  - `bgl:BGL:4056664` `MONPOW 1131395287 2005.11.07 R63-M0-L2 2005-11-07-12.28.07.381935 R63-M0-L2 NULL MONITOR FAILURE No power module U58 found found on link card`
  - `bgl:BGL:4056665` `- 1131395288 2005.11.07 R63-M0-L2 2005-11-07-12.28.08.702456 R63-M0-L2 NULL MONITOR FAILURE Temperature Over Limit on link card`
  - `bgl:BGL:4056663` `- 1131395285 2005.11.07 R63-M0-L2 2005-11-07-12.28.05.800333 R63-M0-L2 NULL HARDWARE SEVERE LinkCard power module U58 is not accessible`
  - `bgl:BGL:4057022` `- 1131397251 2005.11.07 NULL 2005-11-07-13.00.51.565061 NULL RAS MMCS ERROR idoproxydb hit ASSERT condition: ASSERT expression=pTargetMgr Source file=idoclientmgr.cpp Source line=353 Function=int IdoC`

## Early warnings (84 incidents had an alert before they started)
- BGL-A00068 (High, fatal_events) at 2005-06-28 15:00:00 -> incident BGL-GT-0044 (KERNSOCK) at 2005-06-28 16:16:28.078000: **76.5 min early**
- BGL-A00002 (High, fatal_events) at 2005-08-03 22:30:00 -> incident BGL-GT-0131 (KERNMC) at 2005-08-03 23:38:58.627000: **69.0 min early**
- BGL-A00047 (High, error_events) at 2005-08-02 23:20:00 -> incident BGL-GT-0127 (MASNORM) at 2005-08-03 00:18:18.545000: **58.3 min early**
- BGL-A00045 (High, fatal_events) at 2005-08-05 19:20:00 -> incident BGL-GT-0137 (KERNMNT) at 2005-08-05 20:07:01.454000: **47.0 min early**
- BGL-A00621 (Medium, fatal_events) at 2005-06-13 16:50:00 -> incident BGL-GT-0022 (APPREAD) at 2005-06-13 17:34:24.145000: **44.4 min early**
- BGL-A00578 (Medium, error_events) at 2005-08-12 16:50:00 -> incident BGL-GT-0168 (MASABNORM) at 2005-08-12 17:33:31.472000: **43.5 min early**
- BGL-A00050 (High, fatal_events) at 2005-09-29 20:15:00 -> incident BGL-GT-0362 (KERNMC) at 2005-09-29 20:53:51.638000: **38.9 min early**
- BGL-A00440 (Medium, error_events) at 2005-07-01 17:45:00 -> incident BGL-GT-0059 (KERNNOETH) at 2005-07-01 18:23:43.835000: **38.7 min early**
- BGL-A00279 (High, error_events) at 2005-08-07 23:50:00 -> incident BGL-GT-0142 (LINKPAP) at 2005-08-08 00:28:18.107000: **38.3 min early**
- BGL-A00614 (Medium, fatal_events) at 2005-11-16 20:00:00 -> incident BGL-GT-0483 (KERNREC) at 2005-11-16 20:36:58.483000: **37.0 min early**

## Early signals (ground-truth incidents, 614 onsets, look-back 0 days 00:25:00)
- n_fatal: 7.01x normal before failures
  - evidence: 84140 events before the failure at 2005-06-14 18:16:17.058000 (first 25.0 min early): bgl:BGL:649350, bgl:BGL:649351, bgl:BGL:649352
  - evidence: 14297 events before the failure at 2005-08-13 06:48:41.890000 (first 25.0 min early): bgl:BGL:3019695, bgl:BGL:3019696, bgl:BGL:3019697
- n_error: 6.56x normal before failures
  - evidence: 84140 events before the failure at 2005-06-14 18:16:17.058000 (first 25.0 min early): bgl:BGL:649350, bgl:BGL:649351, bgl:BGL:649352
  - evidence: 14297 events before the failure at 2005-08-13 06:48:41.890000 (first 25.0 min early): bgl:BGL:3019695, bgl:BGL:3019696, bgl:BGL:3019697
- f_n_timeout: 4.66x normal before failures
  - evidence: 388 events before the failure at 2005-08-03 23:38:58.627000 (first 24.9 min early): bgl:BGL:2948747, bgl:BGL:2948748, bgl:BGL:2948749
  - evidence: 64 events before the failure at 2005-11-29 00:33:46.054000 (first 11.0 min early): bgl:BGL:4304303, bgl:BGL:4304304, bgl:BGL:4304305
- f_n_restart: 4.09x normal before failures
  - evidence: 50 events before the failure at 2005-07-01 18:23:43.835000 (first 23.0 min early): bgl:BGL:1289754, bgl:BGL:1289756, bgl:BGL:1289758
  - evidence: 8 events before the failure at 2005-07-01 16:46:01.961000 (first 8.4 min early): bgl:BGL:1288659, bgl:BGL:1288660, bgl:BGL:1288661
- n_warn: 1.99x normal before failures
  - evidence: 845 events before the failure at 2005-07-01 18:23:43.835000 (first 23.0 min early): bgl:BGL:1289754, bgl:BGL:1289755, bgl:BGL:1289756
  - evidence: 164 events before the failure at 2005-06-28 16:16:28.078000 (first 20.0 min early): bgl:BGL:1098627, bgl:BGL:1098628, bgl:BGL:1098629
- n_new_templates: 1.82x normal before failures
- n_events: 1.4x normal before failures
- `Kernel detected <*> integer alignment exceptions <*> iar <HEX>, dear <HEX> <*> iar <HEX>, ` precedes 0.5% of onsets (lift 5.25x, lead 673.7s)
- `EndServiceAction <NUM> performed upon <*> by <*>` precedes 4.4% of onsets (lift 1.85x, lead 972.6s)
- `ciod: <*> <*> <NUM> <*> <*> <*> <*> at line <NUM> of node map file <*>` precedes 1.0% of onsets (lift 3.15x, lead 626.4s)
- `Node card VPD check: <NUM> node in processor card slot <NUM> do not match. VPD ecid <HEX>,` precedes 5.0% of onsets (lift 1.73x, lead 835.2s)
- `ciod: In packet from node <NUM>.<NUM> <*> message code <NUM> is not <NUM> or <HEX> (softhe` precedes 1.3% of onsets (lift 2.54x, lead 95.2s)