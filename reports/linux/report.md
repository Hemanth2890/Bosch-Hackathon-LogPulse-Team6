# Linux syslog — Day 1 analysis

**Category:** Operating systems  
**Why this dataset:** Mix of kernel, auth (sshd, su, klogind), ftp and cron events over 264 days, with clear failure vocabulary and remote IPs to group by. Picked over Windows (26 GiB, the sample is 100% CBS 'Info') and Mac (noisy desktop apps, 7 days).

## Summary

- 2,000 lines from 30 services, 111 event templates, 2005-06-14 15:16:01 to 2005-07-27 14:42:00 (window 12h).
- Event severity (classifier): INFO 1,459, WARN 540, ERROR 1.
- Labels: silver, 1 anomalous lines (0.1%).
- 11 incidents from 23 flagged windows: SEV2 x3, SEV3 x5, SEV4 x3.
- LINUX-INC-001 SEV2 2005-07-27 12:00:00 (0 days 12:00:00): 93 lines, 0 critical; services kernel, network; entities kernel, network; dominant event 'BIOS-e820: <HEX> - <HEX> <*>'.
- LINUX-INC-002 SEV2 2005-06-30 12:00:00 (1 days 00:00:00): 161 lines, 0 critical; services sshd, klogind; entities sshd(pam_unix), 163.27.187.39; dominant event 'Kerberos authentication failed'.
- LINUX-INC-003 SEV2 2005-07-25 12:00:00 (1 days 00:00:00): 92 lines, 0 critical; services ftpd, sshd; entities 172.181.208.156, 207.243.167.114; dominant event 'notify question section contains no SOA'.
- Early signal: 'notify question section contains no SOA' appears before 100.0% of failure onsets (baseline 5.6%, lift 18.0x, median lead 2.1 d).
- Early signal: 'getpeername (ftpd): Transport endpoint is not connected' appears before 100.0% of failure onsets (baseline 5.6%, lift 18.0x, median lead 1.6 d).
- Early signal: new_templates is 2.31x normal in the 2 days 12:00:00 before failures.
- Detection vs silver labels: 100.0% of failure onsets flagged, 100.0% flagged before onset (median lead 2.1 d).

## Milestone 1 — exploration

- Lines: 2,000 (parse rate 100.0%); time 2005-06-14 15:16:01 → 2005-07-27 14:42:00 (42 days 23:25:59)
- Window: 12h · mean 27.03 lines/window, busiest 2005-07-17 12:00:00 (115)
- Services (30): {'ftpd': 916, 'sshd': 677, 'su': 172, 'kernel': 76, 'klogind': 46, 'logrotate': 43, 'named': 16, 'cups': 12, 'udev': 8, 'syslogd': 7}
- Native levels: {'(none)': 2000} → normalised: {'INFO': 1460, 'WARN': 539, 'ERROR': 1}
- Classifier severity: {'INFO': 1459, 'WARN': 540, 'ERROR': 1}
- Entities: 97 (coverage 100%); top {'sshd(pam_unix)': 367, 'su(pam_unix)': 172, '150.183.249.110': 80, 'kernel': 76, '203.101.45.59': 46}
- Labels: {'source': 'silver', 'positive_lines': 1, 'positive_rate': 0.0005, 'alert_types': {}}
- Note: Log has no year; assumed 2005 (rolls over on backward jumps > 30 days).

### Top templates

| template_id | count | level | severity_class | template |
|---|---|---|---|---|
| 7 | 909 | INFO | INFO | connection from <IP> <*> at <*> <*> <NUM> <NUM>:<NUM>:<NUM> <NUM> |
| 3 | 372 | WARN | WARN | authentication failure; logname= uid=<NUM> euid=<NUM> tty=NODEVssh ruser= <*> <*> |
| 4 | 123 | INFO | INFO | session opened for user <*> by <*> |
| 5 | 123 | INFO | INFO | session closed for user <*> |
| 1 | 118 | WARN | WARN | authentication failure; logname= uid=<NUM> euid=<NUM> <*> ruser= <*> |
| 2 | 117 | INFO | INFO | check pass; user unknown |
| 6 | 43 | INFO | INFO | ALERT exited abnormally with [<NUM>] |
| 13 | 23 | WARN | WARN | Kerberos authentication failed |
| 22 | 16 | INFO | INFO | notify question section contains no SOA |
| 14 | 15 | WARN | WARN | Authentication failed from <IP> (<IP>): Software caused connection abort |

### Most severe templates (classifier)

| template_id | count | severity_class | anomaly_rate | template |
|---|---|---|---|---|
| 60 | 1 | ERROR | 1.0 | Failure registering capabilities with the kernel |

## Milestone 2 — anomalies & incidents

23 of 87 windows flagged → 11 incidents.

### LINUX-INC-001 · SEV2 (High - act within the hour) · 2005-07-27 12:00:00 → 2005-07-28 00:00:00
- Score 1.0, detectors ['isolation_forest', 'novelty', 'statistical'], 93 lines (0 critical, 1 error-level), 88 templates
- Why flagged: log_count spike (robust z=4.8, value=93); new_templates spike (robust z=87.0, value=87); Isolation Forest outlier (max score 1.00); 2 never-seen-before WARN+ template(s)
- Severity points: +2 highest event severity ERROR (0 critical, 1 error lines); +2 wide blast radius (15 entities, 15 services); +2 3 independent detectors agree; +1 never-seen-before message type
- Services {'kernel': 76, 'network': 2, 'syslog': 2} · entities {'kernel': 76, 'network': 2, 'syslog': 2, 'bluetooth': 2, 'sysctl': 1}
- Evidence:
  - `Jul 27 14:41:58 combo kernel: Failure registering capabilities with the kernel`
  - `Jul 27 14:41:58 combo kernel: There is already a security framework initialized, register_security failed.`
  - `Jul 27 14:41:57 combo kernel: You can enable it with acpi=force`
  - `Jul 27 14:41:58 combo kernel: NET: Registered protocol family 16`

### LINUX-INC-002 · SEV2 (High - act within the hour) · 2005-06-30 12:00:00 → 2005-07-01 12:00:00
- Score 0.859, detectors ['isolation_forest', 'novelty', 'statistical'], 161 lines (0 critical, 0 error-level), 10 templates — alert storm
- Why flagged: log_count spike (robust z=4.9, value=64); log_count spike (robust z=8.2, value=97); warn_count spike (robust z=12.0, value=69); Isolation Forest outlier (max score 0.60); 3 never-seen-before WARN+ template(s)
- Severity points: +1 highest event severity WARN (0 critical, 0 error lines); +2 wide blast radius (8 entities, 5 services); +2 3 independent detectors agree; +1 never-seen-before message type
- Services {'sshd': 87, 'klogind': 46, 'ftpd': 23} · entities {'sshd(pam_unix)': 52, '163.27.187.39': 23, 'klogind': 23, '202.82.200.188': 23, '60.30.224.116': 20}
- Evidence:
  - `Jun 30 20:53:04 combo klogind[19272]: Authentication failed from 163.27.187.39 (163.27.187.39): Permission denied in replay cache code `
  - `Jun 30 20:53:04 combo klogind[19274]: Authentication failed from 163.27.187.39 (163.27.187.39): Software caused connection abort `
  - `Jun 30 20:53:04 combo klogind[19272]: Kerberos authentication failed `
  - `Jun 30 12:48:38 combo sshd(pam_unix)[18559]: authentication failure; logname= uid=0 euid=0 tty=NODEVssh ruser= rhost=biblioteka.wsi.edu.pl `

### LINUX-INC-003 · SEV2 (High - act within the hour) · 2005-07-25 12:00:00 → 2005-07-26 12:00:00
- Score 0.558, detectors ['isolation_forest', 'novelty', 'statistical'], 92 lines (0 critical, 0 error-level), 8 templates — alert storm
- Why flagged: warn_count spike (robust z=20.2, value=23); Isolation Forest outlier (max score 0.47); 1 never-seen-before WARN+ template(s)
- Severity points: +1 highest event severity WARN (0 critical, 0 error lines); +2 wide blast radius (8 entities, 6 services); +1 2 independent detectors agree; +1 never-seen-before message type
- Services {'ftpd': 46, 'sshd': 23, 'named': 16} · entities {'172.181.208.156': 23, '207.243.167.114': 23, '217.187.83.50': 19, 'named': 16, 'ftpd': 4}
- Evidence:
  - `Jul 25 23:23:13 combo xinetd[26482]: warning: can't get client address: Connection reset by peer`
  - `Jul 25 23:23:13 combo ftpd[26463]: getpeername (ftpd): Transport endpoint is not connected`
  - `Jul 25 12:09:06 combo named[2306]: notify question section contains no SOA`
  - `Jul 26 07:02:27 combo sshd(pam_unix)[28842]: authentication failure; logname= uid=0 euid=0 tty=NODEVssh ruser= rhost=207.243.167.114  user=root`

### LINUX-INC-004 · SEV3 (Medium - investigate today) · 2005-06-17 00:00:00 → 2005-06-19 00:00:00
- Score 0.541, detectors ['statistical'], 64 lines (0 critical, 0 error-level), 8 templates
- Why flagged: log_count drop (robust z=-5.8, value=0); log_count spike (robust z=15.5, value=41); log_count spike (robust z=4.0, value=13); warn_count spike (robust z=9.0, value=10)
- Severity points: +1 highest event severity WARN (0 critical, 0 error lines); +2 wide blast radius (7 entities, 4 services); +1 sustained over 3 windows
- Services {'ftpd': 31, 'sshd': 23, 'su': 8} · entities {'sshd(pam_unix)': 22, '82.252.162.81': 22, 'su(pam_unix)': 8, '24.54.76.216': 8, 'logrotate': 2}
- Evidence:
  - `Jun 18 02:23:10 combo ftpd[31277]: User unknown timed out after 900 seconds at Sat Jun 18 02:23:10 2005 `
  - `Jun 18 01:30:59 combo sshd(pam_unix)[31201]: authentication failure; logname= uid=0 euid=0 tty=NODEVssh ruser= rhost=adsl-70-242-75-179.dsl.ksc2mo.swbell.net `
  - `Jun 17 19:43:13 combo sshd(pam_unix)[30565]: authentication failure; logname= uid=0 euid=0 tty=NODEVssh ruser= rhost=211.46.224.253  user=guest`
  - `Jun 17 04:03:36 combo logrotate: ALERT exited abnormally with [1]`

### LINUX-INC-005 · SEV3 (Medium - investigate today) · 2005-06-20 00:00:00 → 2005-06-24 00:00:00
- Score 0.528, detectors ['statistical'], 146 lines (0 critical, 0 error-level), 8 templates — alert storm
- Why flagged: log_count spike (robust z=4.0, value=38); warn_count spike (robust z=22.3, value=33); warn_count spike (robust z=4.0, value=6); warn_count spike (robust z=5.7, value=9); warn_count spike (robust z=6.7, value=10); warn_count spike (robust z=7.4, value=11)
- Severity points: +1 highest event severity WARN (0 critical, 0 error lines); +2 wide blast radius (11 entities, 5 services); +1 sustained over 5 windows
- Services {'sshd': 90, 'ftpd': 35, 'su': 16} · entities {'sshd(pam_unix)': 54, '210.245.165.136': 23, 'su(pam_unix)': 16, '222.33.90.199': 12, '65.166.159.14': 10}
- Evidence:
  - `Jun 20 04:44:39 combo snmpd[2318]: Received SNMP packet(s) from 67.170.148.126 `
  - `Jun 20 09:20:05 combo sshd(pam_unix)[10035]: authentication failure; logname= uid=0 euid=0 tty=NODEVssh ruser= rhost=65.166.159.14 `
  - `Jun 21 08:56:36 combo sshd(pam_unix)[14281]: authentication failure; logname= uid=0 euid=0 tty=NODEVssh ruser= rhost=217.60.212.66  user=guest`
  - `Jun 20 04:02:55 combo logrotate: ALERT exited abnormally with [1]`

### LINUX-INC-006 · SEV3 (Medium - investigate today) · 2005-06-27 00:00:00 → 2005-06-29 12:00:00
- Score 0.501, detectors ['statistical'], 105 lines (0 critical, 0 error-level), 7 templates — alert storm
- Why flagged: log_count spike (robust z=4.7, value=61); warn_count spike (robust z=10.0, value=10); warn_count spike (robust z=15.0, value=15); warn_count spike (robust z=5.0, value=5); warn_count spike (robust z=9.0, value=9)
- Severity points: +1 highest event severity WARN (0 critical, 0 error lines); +2 wide blast radius (7 entities, 4 services); +1 sustained over 4 windows
- Services {'ftpd': 46, 'sshd': 44, 'su': 12} · entities {'sshd(pam_unix)': 30, '61.74.96.178': 23, '208.62.55.75': 23, 'su(pam_unix)': 12, '61.53.154.93': 9}
- Evidence:
  - `Jun 28 21:42:46 combo sshd(pam_unix)[12756]: authentication failure; logname= uid=0 euid=0 tty=NODEVssh ruser= rhost=211.115.206.155 `
  - `Jun 27 08:05:37 combo sshd(pam_unix)[8660]: authentication failure; logname= uid=0 euid=0 tty=NODEVssh ruser= rhost=troi.bluesky-technologies.com  user=root`
  - `Jun 27 04:02:49 combo logrotate: ALERT exited abnormally with [1]`
  - `Jun 28 21:42:46 combo sshd(pam_unix)[12756]: check pass; user unknown`

### LINUX-INC-007 · SEV3 (Medium - investigate today) · 2005-06-25 00:00:00 → 2005-06-25 12:00:00
- Score 0.477, detectors ['statistical'], 43 lines (0 critical, 0 error-level), 6 templates
- Why flagged: warn_count spike (robust z=6.7, value=10)
- Severity points: +1 highest event severity WARN (0 critical, 0 error lines); +2 wide blast radius (4 entities, 4 services)
- Services {'sshd': 20, 'ftpd': 18, 'su': 4} · entities {'sshd(pam_unix)': 20, '210.118.170.95': 18, 'su(pam_unix)': 4, 'logrotate': 1}
- Evidence:
  - `Jun 25 04:41:49 combo sshd(pam_unix)[31031]: authentication failure; logname= uid=0 euid=0 tty=NODEVssh ruser= rhost=massive.merukuru.org `
  - `Jun 25 04:04:26 combo logrotate: ALERT exited abnormally with [1]`
  - `Jun 25 04:41:49 combo sshd(pam_unix)[31031]: check pass; user unknown`
  - `Jun 25 04:04:25 combo su(pam_unix)[29690]: session closed for user cyrus`

### LINUX-INC-008 · SEV3 (Medium - investigate today) · 2005-07-23 12:00:00 → 2005-07-24 12:00:00
- Score 0.263, detectors ['isolation_forest', 'statistical'], 48 lines (0 critical, 0 error-level), 8 templates
- Why flagged: warn_count spike (robust z=3.9, value=10); Isolation Forest outlier (max score 0.33)
- Severity points: +1 highest event severity WARN (0 critical, 0 error lines); +2 wide blast radius (7 entities, 6 services)
- Services {'ftpd': 25, 'sshd': 15, 'su': 4} · entities {'84.102.20.2': 25, '211.9.58.217': 10, '203.251.225.101': 5, 'su(pam_unix)': 4, 'cups': 2}
- Evidence:
  - `Jul 24 02:38:23 combo ftpd[16781]: ANONYMOUS FTP LOGIN FROM 84.102.20.2,  (anonymous)`
  - `Jul 24 04:20:42 combo syslogd 1.4.1: restart.`
  - `Jul 24 04:20:21 combo cups: cupsd shutdown succeeded`
  - `Jul 23 20:04:41 combo sshd(pam_unix)[16159]: authentication failure; logname= uid=0 euid=0 tty=NODEVssh ruser= rhost=211.9.58.217  user=root`

## Early-warning signals

Failure onsets from silver labels: 1 · look-back 2 days 12:00:00

| template | level | support | precedes_pct | baseline_pct | lift | median_lead_s | is_failure_template |
|---|---|---|---|---|---|---|---|
| notify question section contains no SOA | INFO | 1 | 100.0 | 5.6 | 18.0 | 181972.0 | False |
| getpeername (ftpd): Transport endpoint is not connected | INFO | 1 | 100.0 | 5.6 | 18.0 | 141525.0 | False |
| warning: can't get client address: Connection reset by peer | WARN | 1 | 100.0 | 5.6 | 18.0 | 141525.0 | False |
| kernel.core_uses_pid = <NUM> | INFO | 1 | 100.0 | 5.6 | 18.0 | 4.0 | False |
| Setting network parameters: succeeded | INFO | 1 | 100.0 | 5.6 | 18.0 | 4.0 | False |
| Bringing up loopback interface: succeeded | INFO | 1 | 100.0 | 5.6 | 18.0 | 4.0 | False |
| syslogd startup succeeded | INFO | 1 | 100.0 | 5.6 | 18.0 | 1.0 | False |
| klogd <NUM>.<NUM>, log source = <PATH> started. | INFO | 1 | 100.0 | 5.6 | 18.0 | 1.0 | False |
| Linux version <NUM>.<NUM>-<NUM> (bhcompile@bugs.build.redhat.com) (gcc version <NUM>.<NUM> <NUM> (Red Hat Linux <NUM>.<N | INFO | 1 | 100.0 | 5.6 | 18.0 | 1.0 | False |
| BIOS-provided physical RAM map: | INFO | 1 | 100.0 | 5.6 | 18.0 | 1.0 | False |

| metric | pre_failure_mean | normal_mean | ratio | elevated |
|---|---|---|---|---|
| new_templates | 0.6 | 0.259 | 2.31 | True |
| log_count | 25.2 | 21.988 | 1.15 | False |
| unique_entities | 2.8 | 2.469 | 1.13 | False |
| error_count | 0.0 | 0.0 | 1.0 | False |
| error_rate | 0.0 | 0.0 | 1.0 | False |
| warn_count | 5.0 | 6.333 | 0.79 | False |

## Evaluation

```
label_source                                                                                                                                                                            silver
positives_lines                                                                                                                                                                              1
lines                                                                                                                                                                                     2000
caveat                                          Silver labels come from curated severity rules; scores that use severity agree with them partly by construction. Treat as a consistency check.
line_level.line_score.average_precision                                                                                                                                                    0.5
line_level.line_score.roc_auc                                                                                                                                                            0.999
line_level.line_score.precision_at_k                                                                                                                                                       0.0
line_level.baseline_level_fatal.precision                                                                                                                                                  0.0
line_level.baseline_level_fatal.recall                                                                                                                                                     0.0
line_level.baseline_level_fatal.f1                                                                                                                                                         0.0
line_level.baseline_level_fatal.flagged                                                                                                                                                      0
line_level.baseline_level_fatal.positives                                                                                                                                                    1
line_level.baseline_level_fatal.n                                                                                                                                                         2000
line_level.baseline_level_error_plus.precision                                                                                                                                             1.0
line_level.baseline_level_error_plus.recall                                                                                                                                                1.0
line_level.baseline_level_error_plus.f1                                                                                                                                                    1.0
line_level.baseline_level_error_plus.flagged                                                                                                                                                 1
line_level.baseline_level_error_plus.positives                                                                                                                                               1
line_level.baseline_level_error_plus.n                                                                                                                                                    2000
line_level.random_ap                                                                                                                                                                     0.001
window_level.statistical.precision                                                                                                                                                       0.048
window_level.statistical.recall                                                                                                                                                            1.0
window_level.statistical.f1                                                                                                                                                              0.091
window_level.statistical.flagged                                                                                                                                                            21
window_level.statistical.positives                                                                                                                                                           1
window_level.statistical.n                                                                                                                                                                  87
window_level.isolation_forest.precision                                                                                                                                                    0.2
window_level.isolation_forest.recall                                                                                                                                                       1.0
window_level.isolation_forest.f1                                                                                                                                                         0.333
window_level.isolation_forest.flagged                                                                                                                                                        5
window_level.isolation_forest.positives                                                                                                                                                      1
window_level.isolation_forest.n                                                                                                                                                             87
window_level.novelty.precision                                                                                                                                                           0.333
window_level.novelty.recall                                                                                                                                                                1.0
window_level.novelty.f1                                                                                                                                                                    0.5
window_level.novelty.flagged                                                                                                                                                                 3
window_level.novelty.positives                                                                                                                                                               1
window_level.novelty.n                                                                                                                                                                      87
window_level.ensemble_any_vote.precision                                                                                                                                                 0.043
window_level.ensemble_any_vote.recall                                                                                                                                                      1.0
window_level.ensemble_any_vote.f1                                                                                                                                                        0.083
window_level.ensemble_any_vote.flagged                                                                                                                                                      23
window_level.ensemble_any_vote.positives                                                                                                                                                     1
window_level.ensemble_any_vote.n                                                                                                                                                            87
window_level.ensemble_2plus_votes.precision                                                                                                                                               0.25
window_level.ensemble_2plus_votes.recall                                                                                                                                                   1.0
window_level.ensemble_2plus_votes.f1                                                                                                                                                       0.4
window_level.ensemble_2plus_votes.flagged                                                                                                                                                    4
window_level.ensemble_2plus_votes.positives                                                                                                                                                  1
window_level.ensemble_2plus_votes.n                                                                                                                                                         87
window_level.baseline_any_error_line.precision                                                                                                                                             1.0
window_level.baseline_any_error_line.recall                                                                                                                                                1.0
window_level.baseline_any_error_line.f1                                                                                                                                                    1.0
window_level.baseline_any_error_line.flagged                                                                                                                                                 1
window_level.baseline_any_error_line.positives                                                                                                                                               1
window_level.baseline_any_error_line.n                                                                                                                                                      87
onset_level.onsets                                                                                                                                                                           1
onset_level.detected                                                                                                                                                                         1
onset_level.detected_pct                                                                                                                                                                 100.0
onset_level.flagged_before_onset                                                                                                                                                             1
onset_level.early_pct                                                                                                                                                                    100.0
onset_level.median_lead_s                                                                                                                                                             182518.0
onset_level.lookback                                                                                                                                                           2 days 12:00:00
```
