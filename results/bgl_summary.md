# bgl: Log Analysis Agent summary

- 4,747,950 events, 2005-06-03 22:42:52.345000 to 2006-01-04 16:00:05.233000, 388 templates, 69,249 hosts
- services: {'KERNEL': 4324954, 'APP': 228536, 'DISCOVERY': 97172, 'MMCS': 88930, 'HARDWARE': 5148, 'MONITOR': 1681, 'LINKCARD': 1170, 'CMCS': 211, 'BGLMASTER': 145, 'SERV_NET': 3}
- levels: {'INFO': 3735810, 'FATAL': 857215, 'ERROR': 131568, 'WARN': 23357}
- baselines: {'events_per_window_median': 0.0, 'error_rate_median': 0.0, 'latency_p50_ms': None, 'latency_p95_ms': None, 'busiest_window': '2005-09-20 19:05:00'}
- 61,841 windows (5min), 6079 flagged, 2301 passed the gate, 1488 anomalies {'High': 325, 'Medium': 660, 'Low': 503}

- **incident_level**: {'ground_truth': 614, 'detected_pct': 96.4, 'early_pct': 13.7, 'early_chance_pct': 11.9, 'median_lead_min': 19.4, 'incidents': 1488, 'false_alarms': 737, 'false_alarms_per_day': 3.43, 'precision': 0.505}
- **incident_level_high**: {'ground_truth': 614, 'detected_pct': 43.2, 'early_pct': 6.8, 'early_chance_pct': 1.6, 'median_lead_min': 14.1, 'incidents': 325, 'false_alarms': 45, 'false_alarms_per_day': 0.21, 'precision': 0.862}
- **precision_by_severity**: {'High': 0.862, 'Medium': 0.617, 'Low': 0.127}

## Top anomalies
### BGL-A00001 · High (10 pts) · 2005-11-17 13:30:00 → 2005-11-17 13:45:00 · fatal_events
- why flagged: error_rate spike (z=10.4, value=0.208); error_rate spike (z=19.0, value=0.379); error_rate spike (z=50.0, value=1); n_error spike (z=202.0, value=202)
- why this severity: +3 highest event level FATAL (554 fatal, 584 error events); +1 554 fatal events; +2 wide blast radius (911 hosts/entities, 4 services); +2 3 detectors agree; +1 never-seen-before message type; +1 sustained over 3 windows
- services {'KERNEL': 1347, 'APP': 504, 'DISCOVERY': 51} · hosts {'R50-M1-NC-I:J18-U11': 34, 'R36-M1-N5': 6, 'R36-M1-N7': 6, 'R36-M1-NE': 6, 'R36-M1-N6': 4} · racks {'R77': 164, 'R71': 164, 'R63': 163}
  - `bgl:BGL:4217609` `- 1132234897 2005.11.17 R73-M1-N5-C:J09-U11 2005-11-17-05.41.37.709424 R73-M1-N5-C:J09-U11 RAS KERNEL FATAL Target=ido://FF:F2:9F:16:D5:01:00:0D:60:E9:2A:FE/JTAG/0 Message=Invalid JtagId = ffffffff Ru`
  - `bgl:BGL:4215720` `KERNSERV 1132234367 2005.11.17 NULL 2005-11-17-05.32.47.259018 NULL RAS KERNEL FATAL Power Good signal deactivated: R73-M1-N5. A service action may be required.`
  - `bgl:BGL:4215983` `APPSEV 1132234404 2005.11.17 R77-M0-NC-I:J18-U11 2005-11-17-05.33.24.623263 R77-M0-NC-I:J18-U11 RAS APP FATAL ciod: Error reading message prefix on CioStream socket to 172.16.96.116:43572, Link has be`
  - `bgl:BGL:4216239` `- 1132234444 2005.11.17 R36-M1-N6 2005-11-17-05.34.04.682670 R36-M1-N6 NULL DISCOVERY SEVERE Can not get assembly information for node card`
  - `bgl:BGL:4216240` `- 1132234444 2005.11.17 R36-M1-N6 2005-11-17-05.34.04.712754 R36-M1-N6 NULL DISCOVERY ERROR Node card status: no ALERTs are active. Clock Mode is Low. Clock Select is Midplane. Phy JTAG Reset is asser`
### BGL-A00002 · High (9 pts) · 2005-08-03 22:30:00 → 2005-08-03 23:20:00 · fatal_events
- why flagged: error_rate spike (z=50.0, value=1); f_n_timeout spike (z=260.0, value=260); f_n_timeout spike (z=710.0, value=710); f_n_timeout spike (z=8.0, value=8)
- why this severity: +3 highest event level FATAL (17 fatal, 20320 error events); +1 17 fatal events; +2 wide blast radius (17 hosts/entities, 3 services); +1 2 detectors agree; +1 never-seen-before message type; +1 sustained over 8 windows
- services {'MMCS': 20286, 'KERNEL': 17, 'DISCOVERY': 17} · hosts {'R40-M0-N4-I:J18-U01': 1, 'R40-M0-N8-I:J18-U11': 1, 'R40-M0-N0-I:J18-U11': 1, 'R40-M0-N0-I:J18-U01': 1, 'R40-M0-NC-I:J18-U11': 1} · racks {'R40': 8, 'R00': 8, 'R02': 1}
  - `bgl:BGL:2935983` `- 1123110381 2005.08.03 R02-M0-N2-C:J09-U11 2005-08-03-16.06.21.232729 R02-M0-N2-C:J09-U11 RAS KERNEL FATAL Target=ido://FF:F2:9F:16:E6:04:00:0D:60:E9:19:FB/JTAG/0 Message=JtagId All all zeros, power `
  - `bgl:BGL:2935875` `KERNMNT 1123108427 2005.08.03 R40-M0-N4-I:J18-U01 2005-08-03-15.33.47.263061 R40-M0-N4-I:J18-U01 RAS KERNEL FATAL Error: unable to mount filesystem`
  - `bgl:BGL:2935883` `KERNMNTF 1123108534 2005.08.03 R00-M0-NC-I:J18-U11 2005-08-03-15.35.34.555500 R00-M0-NC-I:J18-U11 RAS KERNEL FATAL Lustre mount FAILED : bglio11 : block_id : location`
  - `bgl:BGL:2935975` `- 1123109566 2005.08.03 UNKNOWN_LOCATION 2005-08-03-15.52.46.127336 UNKNOWN_LOCATION NULL DISCOVERY SEVERE While initializing service card iDo with LP of FF:F2:9F:15:1F:BC:00:0D:60:EA:E0:43 caught jav`
  - `bgl:BGL:2935931` `- 1123109328 2005.08.03 NULL 2005-08-03-15.48.48.524459 NULL RAS MMCS ERROR Ido packet timeout`
### BGL-A00003 · High (9 pts) · 2005-08-03 00:55:00 → 2005-08-03 01:10:00 · error_events
- why flagged: error_rate spike (z=6.6, value=0.5); n_error spike (z=1136.0, value=1.14e+03); n_error spike (z=1598.5, value=4.74e+03); n_events spike (z=1146.3, value=9.35e+03)
- why this severity: +3 highest event level FATAL (3 fatal, 5879 error events); +2 wide blast radius (96 hosts/entities, 4 services); +2 3 detectors agree; +1 never-seen-before message type; +1 sustained over 3 windows
- services {'DISCOVERY': 11619, 'HARDWARE': 10, 'BGLMASTER': 3} · hosts {'R00-M0-NB': 325, 'R00-M0-N8': 281, 'R00-M0-N4': 279, 'R00-M0-NC': 279, 'R00-M0-N0': 279} · racks {'R00': 6689, 'R10': 3529, 'R20': 1284}
  - `bgl:BGL:2925463` `- 1123031132 2005.08.02 NULL 2005-08-02-18.05.32.652047 NULL RAS BGLMASTER FAILURE idoproxy exited normally with exit code 0`
  - `bgl:BGL:2925465` `MASNORM 1123031142 2005.08.02 NULL 2005-08-02-18.05.42.661358 NULL RAS BGLMASTER FAILURE mmcs_server exited normally with exit code 15`
  - `bgl:BGL:2925467` `MASNORM 1123031147 2005.08.02 NULL 2005-08-02-18.05.47.668332 NULL RAS BGLMASTER FAILURE ciodb exited normally with exit code 15`
  - `bgl:BGL:2915050` `- 1123030790 2005.08.02 R10-M0-NC 2005-08-02-17.59.50.088121 R10-M0-NC NULL HARDWARE SEVERE NodeCard is not fully functional`
  - `bgl:BGL:2915017` `- 1123030768 2005.08.02 R10-M0-NC 2005-08-02-17.59.28.436459 R10-M0-NC NULL HARDWARE SEVERE NodeCard power module U70 is not accessible`
### BGL-A00004 · High (9 pts) · 2005-08-29 14:25:00 → 2005-08-29 15:00:00 · fatal_events
- why flagged: error_rate spike (z=26.3, value=0.526); error_rate spike (z=30.4, value=0.609); error_rate spike (z=33.3, value=0.667); error_rate spike (z=49.9, value=0.998)
- why this severity: +3 highest event level FATAL (1574 fatal, 1634 error events); +1 1574 fatal events; +2 wide blast radius (541 hosts/entities, 4 services); +1 2 detectors agree; +1 never-seen-before message type; +1 sustained over 5 windows
- services {'KERNEL': 1574, 'DISCOVERY': 98, 'HARDWARE': 24} · hosts {'R51-M1-N4': 11, 'R51-M1-NC': 11, 'R51-M1-N6': 7, 'R51-M1-ND': 7, 'R51-M1-N1': 7} · racks {'R51': 1696}
  - `bgl:BGL:3300106` `- 1125326980 2005.08.29 R51-M1-N5-C:J09-U11 2005-08-29-07.49.40.390362 R51-M1-N5-C:J09-U11 RAS KERNEL FATAL VALIDATE_LOAD_IMAGE_CRC_IN_DRAM`
  - `bgl:BGL:3298543` `- 1125326676 2005.08.29 R51-M1-N0-I:J18-U11 2005-08-29-07.44.36.942545 R51-M1-N0-I:J18-U11 RAS KERNEL FATAL CHECK_INITIAL_GLOBAL_INTERRUPT_VALUES`
  - `bgl:BGL:3298535` `KERNMICRO 1125326676 2005.08.29 R51-M1-N0-I:J18-U11 2005-08-29-07.44.36.269500 R51-M1-N0-I:J18-U11 RAS KERNEL FATAL Microloader Assertion`
  - `bgl:BGL:3298487` `- 1125325795 2005.08.29 R51-M1-N6 2005-08-29-07.29.55.099465 R51-M1-N6 NULL DISCOVERY SEVERE Can not get assembly information for node card`
  - `bgl:BGL:3298488` `- 1125325795 2005.08.29 R51-M1-N6 2005-08-29-07.29.55.121043 R51-M1-N6 NULL DISCOVERY ERROR Node card status: no ALERTs are active. Clock Mode is Low. Clock Select is Midplane. Phy JTAG Reset is asser`
### BGL-A00005 · High (9 pts) · 2005-09-29 09:40:00 → 2005-09-29 10:20:00 · fatal_events
- why flagged: error_rate spike (z=50.0, value=1); n_error spike (z=1533.0, value=1.53e+03); n_error spike (z=16.0, value=16); n_error spike (z=20.0, value=20)
- why this severity: +3 highest event level FATAL (2052 fatal, 2052 error events); +1 2052 fatal events; +2 wide blast radius (1025 hosts/entities, 2 services); +1 2 detectors agree; +1 never-seen-before message type; +1 sustained over 7 windows
- services {'APP': 2041, 'KERNEL': 11} · hosts {'R40-M1-N6-C:J10-U11': 11, 'R41-M0-N4-I:J18-U11': 2, 'R71-M0-NC-I:J18-U01': 2, 'R71-M0-N8-I:J18-U11': 2, 'R71-M0-N8-I:J18-U01': 2} · racks {'R40': 41, 'R41': 32, 'R71': 32}
  - `bgl:BGL:3519551` `KERNPROG 1127988222 2005.09.29 R40-M1-N6-C:J10-U11 2005-09-29-03.03.42.465842 R40-M1-N6-C:J10-U11 RAS KERNEL FATAL program interrupt`
  - `bgl:BGL:3519552` `- 1127988222 2005.09.29 R40-M1-N6-C:J10-U11 2005-09-29-03.03.42.731603 R40-M1-N6-C:J10-U11 RAS KERNEL FATAL instruction address: 0x0000e2bc`
  - `bgl:BGL:3519553` `- 1127988223 2005.09.29 R40-M1-N6-C:J10-U11 2005-09-29-03.03.43.036262 R40-M1-N6-C:J10-U11 RAS KERNEL FATAL exception syndrome register: 0x08000000`
  - `bgl:BGL:3519554` `- 1127988223 2005.09.29 R40-M1-N6-C:J10-U11 2005-09-29-03.03.43.330235 R40-M1-N6-C:J10-U11 RAS KERNEL FATAL machine check: i-fetch......................0`
  - `bgl:BGL:3519624` `- 1127988233 2005.09.29 R40-M1-N6-C:J10-U11 2005-09-29-03.03.53.046806 R40-M1-N6-C:J10-U11 RAS KERNEL FATAL floating point operation....................0`
### BGL-A00006 · High (9 pts) · 2005-10-28 19:55:00 → 2005-10-28 20:05:00 · fatal_events
- why flagged: error_rate spike (z=50.0, value=1); n_error spike (z=1205.0, value=1.2e+03); n_error spike (z=844.0, value=844); n_events spike (z=422.0, value=844)
- why this severity: +3 highest event level FATAL (2049 fatal, 2049 error events); +1 2049 fatal events; +2 wide blast radius (1024 hosts/entities, 1 services); +2 3 detectors agree; +1 never-seen-before message type
- services {'KERNEL': 2049} · hosts {'R63-M1-N7-C:J09-U11': 2, 'R63-M1-N7-C:J15-U11': 2, 'R63-M1-N7-C:J11-U11': 2, 'R63-M1-N7-C:J13-U11': 2, 'R63-M1-N7-C:J17-U11': 2} · racks {'R63': 1024, 'R62': 1024}
  - `bgl:BGL:3663696` `- 1130529874 2005.10.28 - 2005-10-28-13.04.34.333268 RAS KERNEL FATAL Kill job 47872 timed out. Block freed.`
  - `bgl:BGL:3661648` `KERNTERM 1130529570 2005.10.28 R63-M1-N7-C:J09-U11 2005-10-28-12.59.30.209158 R63-M1-N7-C:J09-U11 RAS KERNEL FATAL rts: kernel terminated for reason 1004`
  - `bgl:BGL:3662672` `KERNREC 1130529607 2005.10.28 R63-M1-N7-C:J09-U11 2005-10-28-13.00.07.036731 R63-M1-N7-C:J09-U11 RAS KERNEL FATAL Error receiving packet on tree network, expecting type 57 instead of type 3 (softheade`
### BGL-A00007 · High (9 pts) · 2005-09-19 20:50:00 → 2005-09-19 21:30:00 · fatal_events
- why flagged: error_rate spike (z=15.4, value=0.308); error_rate spike (z=16.7, value=0.333); error_rate spike (z=49.9, value=0.998); error_rate spike (z=50.0, value=1)
- why this severity: +3 highest event level FATAL (1729 fatal, 1757 error events); +1 1729 fatal events; +2 wide blast radius (193 hosts/entities, 5 services); +1 2 detectors agree; +1 never-seen-before message type; +1 sustained over 6 windows
- services {'APP': 1728, 'DISCOVERY': 90, 'HARDWARE': 4} · hosts {'R36-M0-N8-I:J18-U11': 13, 'R36-M0-N8-I:J18-U01': 13, 'R36-M0-NC-I:J18-U11': 13, 'R36-M0-NC-I:J18-U01': 13, 'R36-M0-N0-I:J18-U11': 13} · racks {'R36': 208, 'R32': 208, 'R50': 208}
  - `bgl:BGL:3393474` `MONPOW 1127164520 2005.09.19 R73-M0-ND 2005-09-19-14.15.20.338022 R73-M0-ND NULL MONITOR FAILURE power module status fault detected on node card. status registers are: 0/0/1/1`
  - `bgl:BGL:3393122` `- 1127163810 2005.09.19 R04-M0-N0-I:J18-U11 2005-09-19-14.03.30.206350 R04-M0-N0-I:J18-U11 RAS APP FATAL ciod: Error loading /bgl/apps/SWL/functional/PAPI/papi2/papi-234-IBM/src/ftests/high-level: inv`
  - `bgl:BGL:3391746` `- 1127163008 2005.09.19 R03-M0-N4-I:J18-U11 2005-09-19-13.50.08.728799 R03-M0-N4-I:J18-U11 RAS APP FATAL ciod: LOGIN chdir(/home/yates/SWL_tests/BGL64k_SWL_tests_develop/MPI-VAL/MPITs_v050902/rundir) `
  - `bgl:BGL:3393483` `- 1127165162 2005.09.19 R73-M0-N4 2005-09-19-14.26.02.341858 R73-M0-N4 NULL DISCOVERY SEVERE Can not get assembly information for node card`
  - `bgl:BGL:3393485` `- 1127165162 2005.09.19 R73-M0-N4 2005-09-19-14.26.02.373456 R73-M0-N4 NULL DISCOVERY ERROR Node card status: no ALERTs are active. Clock Mode is Low. Clock Select is Midplane. Phy JTAG Reset is asser`
### BGL-A00008 · High (9 pts) · 2005-11-24 14:05:00 → 2005-11-24 14:15:00 · fatal_events
- why flagged: error_rate spike (z=20.3, value=0.406); error_rate spike (z=37.1, value=0.741); n_error spike (z=292.0, value=292); n_error spike (z=340.0, value=340)
- why this severity: +3 highest event level FATAL (632 fatal, 632 error events); +1 632 fatal events; +2 wide blast radius (527 hosts/entities, 2 services); +2 3 detectors agree; +1 never-seen-before message type
- services {'KERNEL': 720, 'APP': 512} · hosts {'R03-M1-NF-C:J07-U01': 120, 'R10-M0-N5-C:J08-U11': 34, 'R01-M1-ND-C:J15-U11': 15, 'R06-M1-N6-C:J15-U01': 5, 'R03-M0-N8-C:J16-U01': 4} · racks {'R03': 156, 'R10': 66, 'R01': 47}
  - `bgl:BGL:4273326` `KERNMC 1132841269 2005.11.24 R03-M1-NF-C:J07-U01 2005-11-24-06.07.49.446770 R03-M1-NF-C:J07-U01 RAS KERNEL FATAL machine check interrupt (bit=0x10): L2 dcache unit read return parity error`
  - `bgl:BGL:4273327` `- 1132841269 2005.11.24 R03-M1-NF-C:J07-U01 2005-11-24-06.07.49.576129 R03-M1-NF-C:J07-U01 RAS KERNEL FATAL instruction address: 0x002a2560`
  - `bgl:BGL:4273328` `- 1132841269 2005.11.24 R03-M1-NF-C:J07-U01 2005-11-24-06.07.49.784880 R03-M1-NF-C:J07-U01 RAS KERNEL FATAL Machine Check Status Register: 0xa0000000`
  - `bgl:BGL:4273330` `- 1132841270 2005.11.24 R03-M1-NF-C:J07-U01 2005-11-24-06.07.50.063116 R03-M1-NF-C:J07-U01 RAS KERNEL FATAL instruction plb error.............0`
  - `bgl:BGL:4273333` `- 1132841270 2005.11.24 R03-M1-NF-C:J07-U01 2005-11-24-06.07.50.493811 R03-M1-NF-C:J07-U01 RAS KERNEL FATAL tlb error.........................0`
### BGL-A00009 · High (9 pts) · 2005-11-18 15:55:00 → 2005-11-18 16:30:00 · fatal_events
- why flagged: error_rate spike (z=44.0, value=0.88); error_rate spike (z=50.0, value=1); n_error spike (z=19.0, value=19); n_error spike (z=265.0, value=265)
- why this severity: +3 highest event level FATAL (326 fatal, 342 error events); +1 326 fatal events; +2 wide blast radius (304 hosts/entities, 4 services); +1 2 detectors agree; +1 never-seen-before message type; +1 sustained over 7 windows
- services {'MONITOR': 342, 'KERNEL': 32, 'MMCS': 3} · hosts {'R01-M1-S': 12, 'R05-M1-S': 12, 'R02-M1-S': 12, 'R06-M1-S': 10, 'R07-M1-S': 10} · racks {'R02': 45, 'R01': 45, 'R05': 45}
  - `bgl:BGL:4226578` `MONILL 1132329481 2005.11.18 R03-M1-N7 2005-11-18-07.58.01.819883 R03-M1-N7 NULL MONITOR FAILURE monitor caught java.lang.IllegalStateException: while executing CONTROL Operation caught java.io.EOFExc`
  - `bgl:BGL:4226837` `- 1132329485 2005.11.18 R01-M1-S 2005-11-18-07.58.05.831732 R01-M1-S NULL MONITOR FAILURE While setting fan speed caught java.lang.IllegalStateException: while executing I2C Operation caught java.lang`
  - `bgl:BGL:4226840` `- 1132329485 2005.11.18 R01-M1-S 2005-11-18-07.58.05.867814 R01-M1-S NULL MONITOR FAILURE While reading FanModule caught java.lang.IllegalStateException: while executing I2C Operation caught java.lang`
  - `bgl:BGL:4226753` `- 1132329484 2005.11.18 R06-M0-NA 2005-11-18-07.58.04.565028 R06-M0-NA NULL MONITOR FAILURE Hardware monitor caught java.lang.IllegalStateException: while executing I2C Operation caught java.net.Socke`
  - `bgl:BGL:4226827` `- 1132329485 2005.11.18 R01-M1-S 2005-11-18-07.58.05.675565 R01-M1-S NULL MONITOR FAILURE While setting fan speed caught java.lang.IllegalStateException: while executing I2C Operation caught java.lang`
### BGL-A00010 · High (9 pts) · 2005-11-07 20:25:00 → 2005-11-07 21:05:00 · fatal_events
- why flagged: error_rate spike (z=50.0, value=1); n_error spike (z=100.0, value=100); n_error spike (z=206.0, value=206); n_error spike (z=48.0, value=48)
- why this severity: +3 highest event level FATAL (356 fatal, 360 error events); +1 356 fatal events; +2 wide blast radius (2 hosts/entities, 3 services); +1 2 detectors agree; +1 never-seen-before message type; +1 sustained over 7 windows
- services {'MONITOR': 356, 'HARDWARE': 3, 'MMCS': 1} · hosts {'R63-M0-L2': 356, 'R63-M0-L1': 3} · racks {'R63': 359}
  - `bgl:BGL:4056664` `MONPOW 1131395287 2005.11.07 R63-M0-L2 2005-11-07-12.28.07.381935 R63-M0-L2 NULL MONITOR FAILURE No power module U58 found found on link card`
  - `bgl:BGL:4056665` `- 1131395288 2005.11.07 R63-M0-L2 2005-11-07-12.28.08.702456 R63-M0-L2 NULL MONITOR FAILURE Temperature Over Limit on link card`
  - `bgl:BGL:4056663` `- 1131395285 2005.11.07 R63-M0-L2 2005-11-07-12.28.05.800333 R63-M0-L2 NULL HARDWARE SEVERE LinkCard power module U58 is not accessible`
  - `bgl:BGL:4057022` `- 1131397251 2005.11.07 NULL 2005-11-07-13.00.51.565061 NULL RAS MMCS ERROR idoproxydb hit ASSERT condition: ASSERT expression=pTargetMgr Source file=idoclientmgr.cpp Source line=353 Function=int IdoC`

## Early signals (ground-truth incidents, 614 onsets, look-back 0 days 00:25:00)
- n_error: 8.55x normal in the last look-back before failures, and 2.0x the level a little earlier (still rising)
  - before 2005-06-14 18:15:00: 87691 events, first 25.0 min ahead: `bgl:BGL:644879` `bgl:BGL:644880` `bgl:BGL:644881`
  - before 2005-08-03 23:35:00: 19897 events, first 25.0 min ahead: `bgl:BGL:2936299` `bgl:BGL:2936300` `bgl:BGL:2936301`
- n_fatal: 7.58x normal in the last look-back before failures, and 4.04x the level a little earlier (still rising)
  - before 2005-06-14 18:15:00: 87691 events, first 25.0 min ahead: `bgl:BGL:644879` `bgl:BGL:644880` `bgl:BGL:644881`
  - before 2005-08-13 06:45:00: 14799 events, first 25.0 min ahead: `bgl:BGL:3017561` `bgl:BGL:3017562` `bgl:BGL:3017563`
- f_n_restart: 4.59x normal in the last look-back before failures, and 1.97x the level a little earlier (still rising)
  - before 2005-07-01 18:20:00: 50 events, first 19.3 min ahead: `bgl:BGL:1289754` `bgl:BGL:1289756` `bgl:BGL:1289758`
  - before 2005-07-01 16:45:00: 8 events, first 7.4 min ahead: `bgl:BGL:1288659` `bgl:BGL:1288660` `bgl:BGL:1288661`
- high before failures but already high earlier (background, not a warning): f_n_timeout, n_warn, n_new_templates
- template precursors (median lead >= 60s, lift >= 2.0x): 5
  - `Kernel detected <*> integer alignment exceptions <*> iar <HEX>, dear <HEX> <*> iar <HEX>, ` precedes 0.5% of onsets (lift 5.25x, lead 673.7s, e.g. `bgl:BGL:4603173`)
  - `ciod: <*> <*> <NUM> <*> <*> <*> <*> at line <NUM> of node map file <*>` precedes 1.0% of onsets (lift 3.15x, lead 626.4s, e.g. `bgl:BGL:886581`)
  - `ciod: In packet from node <NUM>.<NUM> <*> message code <NUM> is not <NUM> or <HEX> (softhe` precedes 1.3% of onsets (lift 2.54x, lead 95.2s, e.g. `bgl:BGL:2735801`)
  - `LinkCard power module <NUM> is not accessible` precedes 0.8% of onsets (lift 2.5x, lead 100.9s, e.g. `bgl:BGL:1290205`)
  - `ciod: Message code <NUM> is not <NUM> or <HEX>` precedes 0.5% of onsets (lift 3.15x, lead 633.7s, e.g. `bgl:BGL:123224`)

## Early warnings (an anomaly up to 0 days 01:00:00 before a labelled incident)
- 179 of 614 incidents (29.2%) had a warning; median lead 38.9 min
- true precursors (system still looked healthy): 88 (14.3%), median lead 37.1 min, 5 of them High
- earlier failure on the same system: 91
- chance check: a random normal moment has such an alert 22.2% of the time (precursor rate / chance = 0.64) -> **precursor alerts are NOT better than chance: do not present them as early warnings**
  - BGL-GT-0493 (2005-11-18 13:34:57.893000): BGL-A00355 60.0 min earlier, precursor, Medium: error_rate spike (z=50.0, value=1) · evidence `bgl:BGL:4220450`
  - BGL-GT-0605 (2005-12-26 20:49:58.309000): BGL-A00705 60.0 min earlier, precursor, Medium: error_rate spike (z=25.4, value=0.508) · evidence `bgl:BGL:4706960` `bgl:BGL:4706961` `bgl:BGL:4706955`
  - BGL-GT-0059 (2005-07-01 18:23:43.835000): BGL-A00707 58.7 min earlier, precursor, Medium: error_rate spike (z=28.6, value=0.571) · evidence `bgl:BGL:1289045` `bgl:BGL:1289046` `bgl:BGL:1289038`
  - BGL-GT-0467 (2005-11-11 18:48:26.765000): BGL-A00572 58.4 min earlier, precursor, Medium: error_rate spike (z=50.0, value=1) · evidence `bgl:BGL:4188974`
  - BGL-GT-0127 (2005-08-03 00:18:18.545000): BGL-A00047 58.3 min earlier, precursor, High: error_rate spike (z=10.3, value=0.206) · evidence `bgl:BGL:2913003` `bgl:BGL:2911552` `bgl:BGL:2911538`