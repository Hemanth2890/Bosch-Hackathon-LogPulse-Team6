# BGL (Blue Gene/L) — Day 1 analysis

**Category:** Supercomputers  
**Why this dataset:** Only dataset whose repo sample carries real per-line anomaly labels (143 alerts / 2,000 lines, 12 alert types); 214 days of history, node + rack IDs, five subsystems. Picked over HPC (no labels) and Thunderbird (29.6 GiB; its 2k sample has zero alerts).

## Summary

- 2,000 lines from 5 services, 105 event templates, 2005-06-03 15:42:50 to 2006-01-03 07:13:09 (window 2D).
- Event severity (classifier): INFO 1,580, ERROR 270, CRITICAL 142, WARN 8.
- Native level is unreliable: 204 of 347 FATAL lines are not real alerts (59%).
- Labels: gold, 143 anomalous lines (7.1%). Alert types: KERNDTLB, KERNSTOR, APPSEV, KERNMNTF.
- 13 incidents from 40 flagged windows: SEV1 x6, SEV2 x4, SEV3 x3.
- BGL-INC-001 SEV1 2005-11-21 00:00:00 (6 days 00:00:00): 30 lines, 11 critical; services KERNEL, APP; entities R26-M0-N0-I:J18-U11, R03-M1-NF-C:J07-U01; dominant event 'MACHINE CHECK DCR read timeout (mc=e08x iar <HEX> lr <HEX>)'.
- BGL-INC-002 SEV1 2005-08-01 00:00:00 (24 days 00:00:00): 82 lines, 3 critical; services KERNEL, APP; entities UNKNOWN_LOCATION, R06-M0-NB-C:J16-U01; dominant event 'ciod: Error loading <PATH>: invalid or missing program image, Exec format error'.
- BGL-INC-003 SEV1 2005-12-01 00:00:00 (12 days 00:00:00): 167 lines, 2 critical; services KERNEL, APP; entities R23-M0-NC-C:J05-U01, R11-M1-ND-C:J08-U01; dominant event '<NUM> total interrupts. <NUM> critical input interrupts. <NUM> microseconds total spent on'.
- Early signal: 'ciod: Error loading <PATH>: invalid or missing program image, Exec format error' appears before 28.6% of failure onsets (baseline 8.7%, lift 3.29x, median lead 5.0 d).
- Early signal: 'iar <*> dear <*>' appears before 28.6% of failure onsets (baseline 8.7%, lift 3.29x, median lead 5.3 d).
- Early signal: error_count is 4.09x normal in the 10 days 00:00:00 before failures.
- Early signal: warn_count is 3.83x normal in the 10 days 00:00:00 before failures.
- Detection vs gold labels: 85.7% of failure onsets flagged, 71.4% flagged before onset (median lead 11.6 d).

## Milestone 1 — exploration

- Lines: 2,000 (parse rate 100.0%); time 2005-06-03 15:42:50.675000 → 2006-01-03 07:13:09.127000 (213 days 15:30:18.452000)
- Window: 2D · mean 19.61 lines/window, busiest 2005-07-08 00:00:00 (186)
- Services (5): {'KERNEL': 1820, 'APP': 107, 'DISCOVERY': 35, 'MMCS': 35, 'HARDWARE': 3}
- Native levels: {'INFO': 1597, 'FATAL': 347, 'ERROR': 41, 'WARNING': 8, 'SEVERE': 7} → normalised: {'INFO': 1597, 'FATAL': 347, 'ERROR': 48, 'WARN': 8}
- Classifier severity: {'INFO': 1580, 'ERROR': 270, 'CRITICAL': 142, 'WARN': 8}
- Entities: 1777 (coverage 98%); top {'R30-M0-N9-C:J16-U01': 60, 'R02-M1-N0-C:J12-U11': 30, 'UNKNOWN_LOCATION': 10, 'R16-M1-N2-C:J17-U01': 9, 'R37-M1-NC-C:J02-U11': 8}
- Labels: {'source': 'gold', 'positive_lines': 143, 'positive_rate': 0.0715, 'alert_types': {'KERNDTLB': 60, 'KERNSTOR': 30, 'APPSEV': 17, 'KERNMNTF': 11, 'KERNTERM': 7, 'KERNREC': 5, 'APPRES': 4, 'APPREAD': 3, 'KERNRTSP': 2, 'APPTO': 2}}
- Native level vs ground truth: {'ERROR': {'normal': 41, 'anomaly': 0}, 'FATAL': {'normal': 204, 'anomaly': 143}, 'INFO': {'normal': 1597, 'anomaly': 0}, 'SEVERE': {'normal': 7, 'anomaly': 0}, 'WARNING': {'normal': 8, 'anomaly': 0}}

### Top templates

| template_id | count | level | severity_class | template |
|---|---|---|---|---|
| 5 | 721 | INFO | INFO | generating core.<NUM> |
| 69 | 208 | INFO | INFO | iar <*> dear <*> |
| 55 | 121 | INFO | INFO | <NUM> floating point alignment exceptions |
| 2 | 109 | INFO | INFO | <NUM> double-hummer alignment exceptions |
| 3 | 92 | INFO | INFO | CE sym <NUM>, at <HEX>, mask <HEX> |
| 93 | 71 | INFO | INFO | <NUM> total interrupts. <NUM> critical input interrupts. <NUM> microseconds total spent on critical input interrupts, <N |
| 10 | 60 | FATAL | CRITICAL | data TLB error interrupt |
| 92 | 51 | INFO | INFO | <NUM> microseconds spent in the rbs signal handler during <NUM> calls. <NUM> microseconds was the maximum time for a sin |
| 1 | 42 | INFO | INFO | instruction cache parity error corrected |
| 60 | 35 | ERROR | ERROR | idoproxydb hit ASSERT condition: ASSERT expression=<NUM> Source file=idotransportmgr.cpp Source line=<NUM> Function=int  |

### Most severe templates (classifier)

| template_id | count | severity_class | anomaly_rate | template |
|---|---|---|---|---|
| 10 | 60 | CRITICAL | 1.0 | data TLB error interrupt |
| 60 | 35 | ERROR | 0.0 | idoproxydb hit ASSERT condition: ASSERT expression=<NUM> Source file=idotransportmgr.cpp Source line=<NUM> Function=int  |
| 12 | 30 | CRITICAL | 1.0 | data storage interrupt |
| 43 | 21 | ERROR | 0.0 | ciod: Error loading <*> invalid or missing program image, No such file or directory |
| 16 | 21 | ERROR | 0.0 | program interrupt: <*> <*> |
| 13 | 21 | ERROR | 0.0 | instruction address: <HEX> |
| 77 | 19 | ERROR | 0.0 | ciod: Error loading <PATH>: invalid or missing program image, Permission denied |
| 8 | 18 | ERROR | 0.0 | ciod: LOGIN <*> failed: No such file or directory |
| 65 | 17 | ERROR | 0.0 | ciod: Error loading <PATH>: invalid or missing program image, Exec format error |
| 88 | 12 | CRITICAL | 1.0 | ciod: Error reading message prefix on CioStream socket to <IP>, <*> <*> <*> <*> |

## Milestone 2 — anomalies & incidents

40 of 108 windows flagged → 13 incidents.

### BGL-INC-001 · SEV1 (Critical - act now) · 2005-11-21 00:00:00 → 2005-11-27 00:00:00
- Score 0.674, detectors ['isolation_forest', 'novelty', 'statistical'], 30 lines (11 critical, 13 error-level), 8 templates
- Why flagged: error_count spike (robust z=4.0, value=7); log_count spike (robust z=6.0, value=19); new_templates spike (robust z=4.0, value=4); Isolation Forest outlier (max score 0.26); 5 never-seen-before WARN+ template(s)
- Severity points: +4 highest event severity CRITICAL (11 critical, 2 error lines); +1 11 critical events in one incident; +2 wide blast radius (23 entities, 2 services); +2 3 independent detectors agree; +1 never-seen-before message type; +1 sustained over 3 windows
- Services {'KERNEL': 20, 'APP': 10} · entities {'R26-M0-N0-I:J18-U11': 7, 'R03-M1-NF-C:J07-U01': 2, 'R04-M1-N8-I:J18-U01': 1, 'R10-M1-N0-I:J18-U11': 1, 'R16-M0-NC-I:J18-U01': 1}
- Evidence:
  - `APPTO 1132600084 2005.11.21 R14-M0-NC-I:J18-U11 2005-11-21-11.08.04.944948 R14-M0-NC-I:J18-U11 RAS APP FATAL ciod: Error reading message prefix on CioStream socket to 172.16.96.116:41554, Connection timed out`
  - `KERNMNTF 1132575798 2005.11.21 R04-M1-N8-I:J18-U01 2005-11-21-04.23.18.419757 R04-M1-N8-I:J18-U01 RAS KERNEL FATAL Lustre mount FAILED : bglio78 : block_id : location`
  - `APPRES 1132609258 2005.11.21 R13-M1-N4-I:J18-U11 2005-11-21-13.40.58.052836 R13-M1-N4-I:J18-U11 RAS APP FATAL ciod: Error reading message prefix on CioStream socket to 172.16.96.116:52839, Connection reset by peer`
  - `- 1132841276 2005.11.24 R03-M1-NF-C:J07-U01 2005-11-24-06.07.56.407913 R03-M1-NF-C:J07-U01 RAS KERNEL FATAL dbcr0=0x00000000 dbsr=0x00000000 ccr0=0x40002000`

### BGL-INC-002 · SEV1 (Critical - act now) · 2005-08-01 00:00:00 → 2005-08-25 00:00:00
- Score 0.773, detectors ['isolation_forest', 'novelty', 'statistical'], 82 lines (3 critical, 44 error-level), 22 templates
- Why flagged: error_count spike (robust z=12.0, value=12); error_count spike (robust z=15.0, value=15); error_count spike (robust z=4.0, value=4); error_count spike (robust z=5.0, value=5); error_rate spike (robust z=12.4, value=0.25); error_rate spike (robust z=16.1, value=0.333); error_rate spike (robust z=20.0, value=0.4); error_rate spike (robust z=20.8, value=0.417); error_rate spike (robust z=21.4, value=0.429); error_rate spike (robust z=37.5, value=0.75); error_rate spike (robust z=44.1, value=0.882); error_rate spike (robust z=5.6, value=0.111); error_rate spike (robust z=50.0, value=1); Isolation Forest outlier (max score 0.35); 9 never-seen-before WARN+ template(s)
- Severity points: +4 highest event severity CRITICAL (3 critical, 41 error lines); +2 wide blast radius (65 entities, 5 services); +2 3 independent detectors agree; +1 never-seen-before message type; +1 sustained over 10 windows
- Services {'KERNEL': 29, 'APP': 22, 'DISCOVERY': 20} · entities {'UNKNOWN_LOCATION': 8, 'R06-M0-NB-C:J16-U01': 2, 'R23-M0-N7': 1, 'R00-M0-N2': 1, 'R00-M0-ND': 1}
- Evidence:
  - `KERNTERM 1124167519 2005.08.15 R71-M0-NA-C:J12-U11 2005-08-15-21.45.19.228173 R71-M0-NA-C:J12-U11 RAS KERNEL FATAL rts: kernel terminated for reason 1003`
  - `APPSEV 1124071359 2005.08.14 R21-M0-N8-I:J18-U11 2005-08-14-19.02.39.467287 R21-M0-N8-I:J18-U11 RAS APP FATAL ciod: Error reading message prefix after LOAD_MESSAGE on CioStream socket to 172.16.96.116:42213: Link has bee`
  - `- 1123614572 2005.08.09 R00-M0-N6-C:J03-U11 2005-08-09-12.09.32.252222 R00-M0-N6-C:J03-U11 RAS KERNEL FATAL rts tree/torus link training failed: wanted: B C X+ X- Y+ Y- Z+ Z- got: B C X- Y- Z+ Z-`
  - `- 1123030687 2005.08.02 R00-M0-N2 2005-08-02-17.58.07.084868 R00-M0-N2 NULL DISCOVERY ERROR Node card status: ALERT 0, ALERT 1, ALERT 2, ALERT 3 is (are) active. Clock Mode is Low. Clock Select is Midplane. Phy JTAG Rese`

### BGL-INC-003 · SEV1 (Critical - act now) · 2005-12-01 00:00:00 → 2005-12-13 00:00:00
- Score 0.634, detectors ['isolation_forest', 'novelty', 'statistical'], 167 lines (2 critical, 15 error-level), 17 templates
- Why flagged: error_count spike (robust z=4.0, value=8); error_rate spike (robust z=4.1, value=1); error_rate spike (robust z=4.6, value=1); log_count spike (robust z=36.9, value=126); new_templates spike (robust z=5.0, value=5); Isolation Forest outlier (max score 0.32); 5 never-seen-before WARN+ template(s)
- Severity points: +4 highest event severity CRITICAL (2 critical, 13 error lines); +2 wide blast radius (166 entities, 4 services); +2 3 independent detectors agree; +1 never-seen-before message type; +1 sustained over 6 windows
- Services {'KERNEL': 154, 'APP': 11, 'HARDWARE': 1} · entities {'R23-M0-NC-C:J05-U01': 2, 'R11-M1-ND-C:J08-U01': 1, 'R11-M1-NA-C:J13-U01': 1, 'R11-M1-NF-C:J07-U01': 1, 'R06-M0-N3-C:J13-U11': 1}
- Evidence:
  - `APPOUT 1134357549 2005.12.11 R63-M1-N0-I:J18-U11 2005-12-11-19.19.09.737509 R63-M1-N0-I:J18-U11 RAS APP FATAL ciod: LOGIN chdir(/p/gb1/stella/RAPTOR/2183) failed: Input/output error`
  - `- 1133835041 2005.12.05 R52-M1-NA-C:J03-U01 2005-12-05-18.10.41.610617 R52-M1-NA-C:J03-U01 RAS KERNEL FATAL fraction rounded.........................0`
  - `- 1133919747 2005.12.06 R03-M0-N7-C:J07-U01 2005-12-06-17.42.27.383145 R03-M0-N7-C:J07-U01 RAS KERNEL FATAL size of scratchpad portion of L3.........0 (0M)`
  - `- 1133721087 2005.12.04 R71-M0-N4-C:J14-U01 2005-12-04-10.31.27.742650 R71-M0-N4-C:J14-U01 RAS KERNEL FATAL minus normalized number..................0`

### BGL-INC-004 · SEV1 (Critical - act now) · 2005-06-12 00:00:00 → 2005-06-20 00:00:00
- Score 0.8, detectors ['isolation_forest', 'statistical'], 190 lines (31 critical, 144 error-level), 37 templates
- Why flagged: error_count spike (robust z=126.0, value=128); error_count spike (robust z=14.0, value=15); error_rate spike (robust z=39.2, value=0.831); error_rate spike (robust z=42.5, value=0.882); log_count drop (robust z=-4.5, value=17); log_count drop (robust z=-5.5, value=14); log_count drop (robust z=-7.9, value=5); log_count spike (robust z=54.2, value=154); new_templates spike (robust z=26.5, value=29); Isolation Forest outlier (max score 1.00)
- Severity points: +4 highest event severity CRITICAL (31 critical, 112 error lines); +1 31 critical events in one incident; +2 wide blast radius (175 entities, 2 services); +1 2 independent detectors agree; +1 sustained over 4 windows
- Services {'KERNEL': 189, 'APP': 1} · entities {'R02-M1-N0-C:J12-U11': 15, 'R25-M1-N3-C:J16-U01': 2, 'R26-M0-NB-C:J07-U01': 1, 'R22-M0-NC-I:J18-U01': 1, 'R10-M1-N5-C:J15-U11': 1}
- Evidence:
  - `APPREAD 1118958902 2005.06.16 R32-M1-N8-I:J18-U01 2005-06-16-14.55.02.074340 R32-M1-N8-I:J18-U01 RAS APP FATAL ciod: failed to read message prefix on control stream (CioStream socket to 172.16.96.116:51706`
  - `KERNSTOR 1118709403 2005.06.13 R10-M1-N5-C:J15-U11 2005-06-13-17.36.43.927885 R10-M1-N5-C:J15-U11 RAS KERNEL FATAL data storage interrupt`
  - `- 1118772927 2005.06.14 R27-M0-N6-C:J02-U11 2005-06-14-11.15.27.823191 R27-M0-N6-C:J02-U11 RAS KERNEL FATAL rts internal error`
  - `- 1118773618 2005.06.14 R25-M1-N7-C:J09-U11 2005-06-14-11.26.58.490506 R25-M1-N7-C:J09-U11 RAS KERNEL FATAL instruction address space.........0`

### BGL-INC-005 · SEV1 (Critical - act now) · 2005-08-31 00:00:00 → 2005-09-04 00:00:00
- Score 0.672, detectors ['novelty', 'statistical'], 13 lines (6 critical, 8 error-level), 6 templates
- Why flagged: error_count spike (robust z=5.0, value=6); error_rate spike (robust z=5.2, value=0.667); error_rate spike (robust z=9.9, value=0.5); 1 never-seen-before WARN+ template(s)
- Severity points: +4 highest event severity CRITICAL (6 critical, 2 error lines); +2 wide blast radius (13 entities, 3 services); +1 2 independent detectors agree; +1 never-seen-before message type
- Services {'KERNEL': 10, 'APP': 2, 'DISCOVERY': 1} · entities {'R00-M1-NB-C:J02-U01': 1, 'R42-M1-NC-I:J18-U11': 1, 'R25-M1-N4-I:J18-U01': 1, 'R14-M1-N7-C:J10-U01': 1, 'R72-M1-N4-I:J18-U01': 1}
- Evidence:
  - `KERNMNTF 1125552593 2005.08.31 R42-M1-NC-I:J18-U11 2005-08-31-22.29.53.058583 R42-M1-NC-I:J18-U11 RAS KERNEL FATAL Lustre mount FAILED : bglio559 : point /p/gb1`
  - `- 1125668117 2005.09.02 R72-M1-N4-I:J18-U01 2005-09-02-06.35.17.592760 R72-M1-N4-I:J18-U01 RAS APP FATAL ciod: LOGIN chdir(/bglscratch/bwallen/SWL/SYS-CALLS/testcases/kernel/syscalls/truncate) failed: No such file or dir`
  - `- 1125730913 2005.09.03 R06-M1-N6-C:J15-U01 2005-09-03-00.01.53.125988 R06-M1-N6-C:J15-U01 RAS KERNEL INFO 1 torus receiver x+ input pipe error(s) (dcr 0x02ec) detected and corrected`
  - `- 1125701454 2005.09.02 R63-M1-N0 2005-09-02-15.50.54.754016 R63-M1-N0 NULL DISCOVERY INFO Node card VPD check: U11 node in processor card slot J18 do not match. VPD ecid 04CC81389C2FFFFF03071B7048DF, found 04D780871F2FF`

### BGL-INC-006 · SEV1 (Critical - act now) · 2005-07-18 00:00:00 → 2005-07-24 00:00:00
- Score 0.506, detectors ['novelty', 'statistical'], 131 lines (1 critical, 2 error-level), 6 templates — alert storm
- Why flagged: error_rate spike (robust z=4.0, value=0.154); log_count spike (robust z=4.2, value=81); 1 never-seen-before WARN+ template(s)
- Severity points: +4 highest event severity CRITICAL (1 critical, 1 error lines); +2 wide blast radius (131 entities, 1 services); +1 2 independent detectors agree; +1 never-seen-before message type
- Services {'KERNEL': 131} · entities {'R37-M1-NE-C:J02-U11': 1, 'R21-M1-N2-C:J07-U01': 1, 'R22-M0-N2-C:J12-U11': 1, 'R30-M1-NE-C:J02-U11': 1, 'R23-M0-N2-C:J15-U01': 1}
- Evidence:
  - `KERNTERM 1121727206 2005.07.18 R20-M1-N8-C:J12-U01 2005-07-18-15.53.26.229596 R20-M1-N8-C:J12-U01 RAS KERNEL FATAL rts: kernel terminated for reason 1001rts: bad message header: invalid cpu, type=42315, cpu=105, index=12`
  - `- 1121727746 2005.07.18 R00-M1-N5-C:J03-U11 2005-07-18-16.02.26.154455 R00-M1-N5-C:J03-U11 RAS KERNEL FATAL debug wait enable.................0`
  - `- 1121900469 2005.07.20 R33-M1-N3-C:J02-U01 2005-07-20-16.01.09.861175 R33-M1-N3-C:J02-U01 RAS KERNEL INFO 8 floating point alignment exceptions`
  - `- 1122126854 2005.07.23 R27-M0-N5-C:J11-U11 2005-07-23-06.54.14.284728 R27-M0-N5-C:J11-U11 RAS KERNEL INFO total of 1 ddr error(s) detected and corrected`

### BGL-INC-007 · SEV2 (High - act within the hour) · 2005-11-03 00:00:00 → 2005-11-11 00:00:00
- Score 0.516, detectors ['statistical'], 217 lines (2 critical, 8 error-level), 13 templates — alert storm
- Why flagged: log_count spike (robust z=11.5, value=26); log_count spike (robust z=80.0, value=163); log_count spike (robust z=9.9, value=25)
- Severity points: +4 highest event severity CRITICAL (2 critical, 6 error lines); +2 wide blast radius (207 entities, 2 services); +1 sustained over 3 windows
- Services {'KERNEL': 212, 'APP': 5} · entities {'R63-M0-N3-C:J02-U11': 3, 'R67-M1-NA-C:J03-U11': 2, 'R62-M0-N9-C:J08-U11': 2, 'R62-M0-N1-C:J10-U01': 2, 'R62-M0-NB-C:J12-U01': 2}
- Evidence:
  - `KERNREC 1131499523 2005.11.08 R62-M0-N2-C:J09-U11 2005-11-08-17.25.23.131318 R62-M0-N2-C:J09-U11 RAS KERNEL FATAL Error receiving packet on tree network, expecting type 57 instead of type 3 (softheader=00589370 90990003 `
  - `KERNTERM 1131680322 2005.11.10 R63-M0-N6-C:J12-U11 2005-11-10-19.38.42.369022 R63-M0-N6-C:J12-U11 RAS KERNEL FATAL rts: kernel terminated for reason 1004`
  - `- 1131030168 2005.11.03 R54-M1-N8-I:J18-U01 2005-11-03-07.02.48.152436 R54-M1-N8-I:J18-U01 RAS APP FATAL ciod: Error loading /g/g0/spelce1/HPCC_IBM/Urgent/COP/64K/RandomAccess.64R.rts: invalid or missing program image, P`
  - `- 1131036240 2005.11.03 R06-M0-NC-I:J18-U11 2005-11-03-08.44.00.733074 R06-M0-NC-I:J18-U11 RAS APP FATAL ciod: Error loading /home.old/glosli/src/ddcMD/ddcMD1.1.17/bin/ddcMDGbglV: invalid or missing program image, No suc`

### BGL-INC-008 · SEV2 (High - act within the hour) · 2005-07-08 00:00:00 → 2005-07-14 00:00:00
- Score 0.503, detectors ['statistical'], 325 lines (2 critical, 4 error-level), 9 templates — alert storm
- Why flagged: error_rate spike (robust z=4.0, value=0.167); log_count spike (robust z=14.0, value=186); log_count spike (robust z=8.5, value=121)
- Severity points: +4 highest event severity CRITICAL (2 critical, 2 error lines); +2 wide blast radius (323 entities, 3 services); +1 sustained over 3 windows
- Services {'KERNEL': 322, 'APP': 2, 'DISCOVERY': 1} · entities {'R27-M0-N1-C:J05-U01': 2, 'R31-M0-NA-C:J03-U11': 2, 'R05-M0-N2': 1, 'R20-M0-N8-I:J18-U01': 1, 'R16-M1-NC-I:J18-U11': 1}
- Evidence:
  - `KERNRTSP 1121115817 2005.07.11 R01-M0-N1-C:J09-U11 2005-07-11-14.03.37.675251 R01-M0-N1-C:J09-U11 RAS KERNEL FATAL rts panic! - stopping execution`
  - `- 1120909906 2005.07.09 R16-M1-NC-I:J18-U11 2005-07-09-04.51.46.753675 R16-M1-NC-I:J18-U11 RAS APP FATAL ciod: Error creating node map from file /p/gb2/pakin1/sweep3d-5x5x400-10mk-3mmi-1024pes-xyzt/xyzt.map: Block device`
  - `- 1121111691 2005.07.11 R22-M0-N0-I:J18-U11 2005-07-11-12.54.51.738880 R22-M0-N0-I:J18-U11 RAS APP FATAL ciod: Error loading /home/greeno/raptor.new.dev.3d.BGL.CXX_XL.MPI.ex: invalid or missing program image, No such fil`
  - `- 1120889703 2005.07.08 R05-M0-N2 2005-07-08-23.15.03.798449 R05-M0-N2 NULL DISCOVERY WARNING Node card is not fully functional`

## Early-warning signals

Failure onsets from gold labels: 7 · look-back 10 days 00:00:00

| template | level | support | precedes_pct | baseline_pct | lift | median_lead_s | is_failure_template |
|---|---|---|---|---|---|---|---|
| ciod: Error loading <PATH>: invalid or missing program image, Exec format error | FATAL | 2 | 28.6 | 8.7 | 3.29 | 433019.0 | False |
| iar <*> dear <*> | INFO | 2 | 28.6 | 8.7 | 3.29 | 456115.8 | False |
| Node card status: no ALERTs are active. Clock Mode is Low. Clock Select is Midplane. Phy JTAG Reset is asserted. ASIC JT | ERROR | 3 | 42.9 | 17.4 | 2.46 | 460890.5 | False |
| ciod: Error loading <*> invalid or missing program image, No such file or directory | FATAL | 5 | 71.4 | 39.1 | 1.83 | 278044.1 | False |
| <NUM> double-hummer alignment exceptions | INFO | 3 | 42.9 | 21.7 | 1.97 | 469847.0 | False |
| CE sym <NUM>, at <HEX>, mask <HEX> | INFO | 7 | 100.0 | 82.6 | 1.21 | 702225.2 | False |
| <NUM> tree receiver <NUM> in re-synch state event(s) (dcr <HEX>) detected | INFO | 2 | 28.6 | 13.0 | 2.19 | 234671.1 | False |
| ciod: <*> <*> <NUM> <*> <*> <*> <*> at line <NUM> of node map file <PATH> | INFO | 1 | 14.3 | 4.3 | 3.29 | 206996.6 | False |
| PrepareForService shutting down NodeCard(mLctn(R25-M1-N2), mCardSernum(<HEX>), mLp(FF:F2:9F:<NUM>:CF:0F:<NUM>:0D:<NUM>:E | WARN | 1 | 14.3 | 4.3 | 3.29 | 808766.4 | False |
| rts tree/torus link training failed: wanted: B C X+ X- Y+ Y- Z+ Z- got: B C X- Y- Z+ Z- | FATAL | 1 | 14.3 | 4.3 | 3.29 | 456787.2 | False |

| metric | pre_failure_mean | normal_mean | ratio | elevated |
|---|---|---|---|---|
| error_count | 2.933 | 0.717 | 4.09 | True |
| warn_count | 0.167 | 0.043 | 3.83 | True |
| error_rate | 0.188 | 0.12 | 1.56 | True |
| log_count | 24.533 | 16.239 | 1.51 | True |
| unique_entities | 23.067 | 15.87 | 1.45 | True |
| new_templates | 0.6 | 0.543 | 1.1 | False |

## Evaluation

```
label_source                                                gold
positives_lines                                              143
lines                                                       2000
line_level.line_score.average_precision                    0.568
line_level.line_score.roc_auc                              0.957
line_level.line_score.precision_at_k                       0.552
line_level.baseline_level_fatal.precision                  0.412
line_level.baseline_level_fatal.recall                       1.0
line_level.baseline_level_fatal.f1                         0.584
line_level.baseline_level_fatal.flagged                      347
line_level.baseline_level_fatal.positives                    143
line_level.baseline_level_fatal.n                           2000
line_level.baseline_level_error_plus.precision             0.362
line_level.baseline_level_error_plus.recall                  1.0
line_level.baseline_level_error_plus.f1                    0.532
line_level.baseline_level_error_plus.flagged                 395
line_level.baseline_level_error_plus.positives               143
line_level.baseline_level_error_plus.n                      2000
line_level.random_ap                                       0.071
window_level.statistical.precision                         0.452
window_level.statistical.recall                            0.438
window_level.statistical.f1                                0.444
window_level.statistical.flagged                              31
window_level.statistical.positives                            32
window_level.statistical.n                                   108
window_level.isolation_forest.precision                      0.5
window_level.isolation_forest.recall                       0.094
window_level.isolation_forest.f1                           0.158
window_level.isolation_forest.flagged                          6
window_level.isolation_forest.positives                       32
window_level.isolation_forest.n                              108
window_level.novelty.precision                               0.5
window_level.novelty.recall                                0.312
window_level.novelty.f1                                    0.385
window_level.novelty.flagged                                  20
window_level.novelty.positives                                32
window_level.novelty.n                                       108
window_level.ensemble_any_vote.precision                   0.425
window_level.ensemble_any_vote.recall                      0.531
window_level.ensemble_any_vote.f1                          0.472
window_level.ensemble_any_vote.flagged                        40
window_level.ensemble_any_vote.positives                      32
window_level.ensemble_any_vote.n                             108
window_level.ensemble_2plus_votes.precision                0.571
window_level.ensemble_2plus_votes.recall                    0.25
window_level.ensemble_2plus_votes.f1                       0.348
window_level.ensemble_2plus_votes.flagged                     14
window_level.ensemble_2plus_votes.positives                   32
window_level.ensemble_2plus_votes.n                          108
window_level.baseline_any_error_line.precision             0.516
window_level.baseline_any_error_line.recall                  1.0
window_level.baseline_any_error_line.f1                    0.681
window_level.baseline_any_error_line.flagged                  62
window_level.baseline_any_error_line.positives                32
window_level.baseline_any_error_line.n                       108
onset_level.onsets                                             7
onset_level.detected                                           6
onset_level.detected_pct                                    85.7
onset_level.flagged_before_onset                               5
onset_level.early_pct                                       71.4
onset_level.median_lead_s                              1001017.7
onset_level.lookback                            10 days 00:00:00
```
