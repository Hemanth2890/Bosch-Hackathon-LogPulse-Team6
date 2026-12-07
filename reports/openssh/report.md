# OpenSSH server — Day 1 analysis

**Category:** Server applications  
**Why this dataset:** Real internet-facing server under brute-force attack: repeated failed logins, invalid users and break-in warnings, each tied to a source IP. Picked over Apache (only 6 templates, a single repeating mod_jk error).

## Summary

- 2,000 lines from 1 services, 23 event templates, 2017-12-10 06:55:46 to 2017-12-10 11:04:45 (window 2min).
- Event severity (classifier): WARN 1,447, INFO 457, ERROR 96.
- Labels: silver, 96 anomalous lines (4.8%).
- 16 incidents from 40 flagged windows: SEV2 x4, SEV3 x2, SEV4 x10.
- OPENSSH-INC-001 SEV2 2017-12-10 09:06:00 (0 days 00:16:00): 651 lines, 0 critical; services sshd; entities 187.141.143.180, 103.99.0.122; dominant event 'reverse mapping checking getaddrinfo for <*> [<IP>] failed - POSSIBLE BREAK-IN ATTEMPT!'.
- OPENSSH-INC-002 SEV2 2017-12-10 10:54:00 (0 days 00:12:00): 981 lines, 0 critical; services sshd; entities 183.62.140.253, 103.99.0.122; dominant event 'pam_unix(sshd:auth): authentication failure; logname= uid=<NUM> euid=<NUM> tty=ssh ruser= '.
- OPENSSH-INC-003 SEV2 2017-12-10 07:48:00 (0 days 00:10:00): 30 lines, 0 critical; services sshd; entities 195.154.37.122, 103.207.39.165; dominant event 'error: Received disconnect from <IP>: <NUM>: com.jcraft.jsch.JSchException: Auth fail [pre'.
- Early signal: 'pam_unix(sshd:auth): check pass; user unknown' appears before 87.5% of failure onsets (baseline 82.6%, lift 1.06x, median lead 2.6 min).
- Early signal: 'pam_unix(sshd:auth): authentication failure; logname= uid=<NUM> euid=<NUM> tty=s' appears before 87.5% of failure onsets (baseline 82.6%, lift 1.06x, median lead 2.6 min).
- Early signal: log_count is 5.38x normal in the 0 days 00:10:00 before failures.
- Early signal: warn_count is 4.99x normal in the 0 days 00:10:00 before failures.
- Detection vs silver labels: 87.5% of failure onsets flagged, 75.0% flagged before onset (median lead 7.0 min).

## Milestone 1 — exploration

- Lines: 2,000 (parse rate 100.0%); time 2017-12-10 06:55:46 → 2017-12-10 11:04:45 (0 days 04:08:59)
- Window: 2min · mean 39.22 lines/window, busiest 2017-12-10 11:00:00 (186)
- Services (1): {'sshd': 2000}
- Native levels: {'(none)': 2000} → normalised: {'WARN': 1446, 'INFO': 458, 'ERROR': 96}
- Classifier severity: {'WARN': 1447, 'INFO': 457, 'ERROR': 96}
- Entities: 30 (coverage 87%); top {'183.62.140.253': 867, '187.141.143.180': 349, '103.99.0.122': 172, '112.95.230.3': 80, '5.188.10.180': 53}
- Labels: {'source': 'silver', 'positive_lines': 96, 'positive_rate': 0.048, 'alert_types': {}}
- Note: Log has no year; assumed 2017 (rolls over on backward jumps > 30 days).

### Top templates

| template_id | count | level | severity_class | template |
|---|---|---|---|---|
| 8 | 414 | INFO | INFO | Received disconnect from <IP>: <NUM>: <*> <*> <*> |
| 9 | 384 | WARN | WARN | pam_unix(sshd:auth): authentication failure; logname= uid=<NUM> euid=<NUM> tty=ssh ruser= <*> <*> |
| 10 | 383 | WARN | WARN | Failed password for <*> from <IP> port <NUM> ssh2 |
| 6 | 139 | WARN | WARN | Failed <*> for invalid user <*> from <IP> port <NUM> ssh2 |
| 4 | 135 | WARN | WARN | pam_unix(sshd:auth): check pass; user unknown |
| 3 | 113 | WARN | WARN | input_userauth_request: invalid user <*> [preauth] |
| 2 | 113 | WARN | WARN | Invalid user <*> from <IP> |
| 5 | 110 | WARN | WARN | pam_unix(sshd:auth): authentication failure; logname= uid=<NUM> euid=<NUM> tty=ssh ruser= <*> |
| 1 | 85 | ERROR | ERROR | reverse mapping checking getaddrinfo for <*> [<IP>] failed - POSSIBLE BREAK-IN ATTEMPT! |
| 19 | 45 | WARN | WARN | error: Received disconnect from <IP>: <NUM>: No more user authentication methods available. [preauth] |

### Most severe templates (classifier)

| template_id | count | severity_class | anomaly_rate | template |
|---|---|---|---|---|
| 1 | 85 | ERROR | 1.0 | reverse mapping checking getaddrinfo for <*> [<IP>] failed - POSSIBLE BREAK-IN ATTEMPT! |
| 14 | 7 | ERROR | 1.0 | PAM service(sshd) ignoring max retries; <NUM> > <NUM> |
| 12 | 3 | ERROR | 1.0 | Disconnecting: Too many authentication failures for <*> [preauth] |
| 23 | 1 | ERROR | 1.0 | fatal: Write failed: Connection reset by peer [preauth] |

## Milestone 2 — anomalies & incidents

40 of 126 windows flagged → 16 incidents.

### OPENSSH-INC-001 · SEV2 (High - act within the hour) · 2017-12-10 09:06:00 → 2017-12-10 09:22:00
- Score 0.997, detectors ['isolation_forest', 'novelty', 'statistical'], 651 lines (0 critical, 82 error-level), 15 templates — alert storm
- Why flagged: error_count spike (robust z=14.0, value=14); error_count spike (robust z=20.0, value=20); error_count spike (robust z=22.0, value=22); error_count spike (robust z=23.0, value=23); error_rate spike (robust z=12.2, value=0.244); error_rate spike (robust z=4.4, value=0.0881); error_rate spike (robust z=6.8, value=0.137); error_rate spike (robust z=7.1, value=0.143); error_rate spike (robust z=9.1, value=0.183); log_count spike (robust z=3.5, value=7); log_count spike (robust z=4.5, value=9); log_count spike (robust z=45.0, value=90); log_count spike (robust z=47.5, value=95); log_count spike (robust z=63.0, value=126); log_count spike (robust z=73.0, value=146); log_count spike (robust z=79.5, value=159); log_count spike (robust z=9.5, value=19); warn_count spike (robust z=102.0, value=102); warn_count spike (robust z=130.0, value=130); warn_count spike (robust z=17.0, value=17); warn_count spike (robust z=45.0, value=45); warn_count spike (robust z=5.0, value=5); warn_count spike (robust z=8.0, value=8); warn_count spike (robust z=81.0, value=81); warn_count spike (robust z=91.0, value=91); Isolation Forest outlier (max score 1.00); 1 never-seen-before WARN+ template(s)
- Severity points: +2 highest event severity ERROR (0 critical, 82 error lines); +2 3 independent detectors agree; +1 never-seen-before message type; +1 sustained over 8 windows
- Services {'sshd': 651} · entities {'187.141.143.180': 349, '103.99.0.122': 113, '185.190.58.151': 43, '103.207.39.16': 12}
- Evidence:
  - `Dec 10 09:10:32 LabSZ sshd[24421]: PAM service(sshd) ignoring max retries; 5 > 3`
  - `Dec 10 09:11:22 LabSZ sshd[24439]: error: Received disconnect from 103.99.0.122: 14: No more user authentication methods available. [preauth]`
  - `Dec 10 09:12:46 LabSZ sshd[24503]: reverse mapping checking getaddrinfo for customer-187-141-143-180-sta.uninet-ide.com.mx [187.141.143.180] failed - POSSIBLE BREAK-IN ATTEMPT!`
  - `Dec 10 09:08:59 LabSZ sshd[24419]: PAM 2 more authentication failures; logname= uid=0 euid=0 tty=ssh ruser= rhost=185.190.58.151 `

### OPENSSH-INC-002 · SEV2 (High - act within the hour) · 2017-12-10 10:54:00 → 2017-12-10 11:06:00
- Score 0.974, detectors ['isolation_forest', 'novelty', 'statistical'], 981 lines (0 critical, 1 error-level), 11 templates — alert storm
- Why flagged: log_count spike (robust z=57.5, value=115); log_count spike (robust z=82.5, value=165); log_count spike (robust z=83.0, value=166); log_count spike (robust z=87.0, value=174); log_count spike (robust z=87.5, value=175); log_count spike (robust z=93.0, value=186); warn_count spike (robust z=110.0, value=110); warn_count spike (robust z=116.0, value=116); warn_count spike (robust z=121.0, value=121); warn_count spike (robust z=125.0, value=125); warn_count spike (robust z=126.0, value=126); warn_count spike (robust z=95.0, value=95); Isolation Forest outlier (max score 0.93); 1 never-seen-before WARN+ template(s)
- Severity points: +2 highest event severity ERROR (0 critical, 1 error lines); +2 3 independent detectors agree; +1 never-seen-before message type; +1 sustained over 6 windows
- Services {'sshd': 981} · entities {'183.62.140.253': 867, '103.99.0.122': 59, '202.100.179.208': 4, '88.147.143.242': 4}
- Evidence:
  - `Dec 10 11:03:53 LabSZ sshd[25457]: fatal: Write failed: Connection reset by peer [preauth]`
  - `Dec 10 11:03:40 LabSZ sshd[25448]: error: Received disconnect from 103.99.0.122: 14: No more user authentication methods available. [preauth]`
  - `Dec 10 10:54:27 LabSZ sshd[24868]: pam_unix(sshd:auth): authentication failure; logname= uid=0 euid=0 tty=ssh ruser= rhost=183.62.140.253 `
  - `Dec 10 10:54:27 LabSZ sshd[24868]: Invalid user zhangyan from 183.62.140.253`

### OPENSSH-INC-003 · SEV2 (High - act within the hour) · 2017-12-10 07:48:00 → 2017-12-10 07:58:00
- Score 0.891, detectors ['novelty', 'statistical'], 30 lines (0 critical, 3 error-level), 13 templates
- Why flagged: error_rate spike (robust z=12.5, value=0.25); error_rate spike (robust z=8.3, value=0.167); log_count spike (robust z=4.5, value=9); log_count spike (robust z=6.0, value=12); warn_count spike (robust z=10.0, value=10); warn_count spike (robust z=4.0, value=4); warn_count spike (robust z=7.0, value=7); 1 never-seen-before WARN+ template(s)
- Severity points: +2 highest event severity ERROR (0 critical, 3 error lines); +1 several entities/services affected (5 entities, 1 services); +1 2 independent detectors agree; +1 never-seen-before message type; +1 sustained over 4 windows
- Services {'sshd': 30} · entities {'195.154.37.122': 10, '103.207.39.165': 5, '191.210.223.172': 4, '52.80.34.196': 3, '194.190.163.22': 1}
- Evidence:
  - `Dec 10 07:51:15 LabSZ sshd[24324]: error: Received disconnect from 195.154.37.122: 3: com.jcraft.jsch.JSchException: Auth fail [preauth]`
  - `Dec 10 07:48:00 LabSZ sshd[24321]: reverse mapping checking getaddrinfo for 191-210-223-172.user.vivozap.com.br [191.210.223.172] failed - POSSIBLE BREAK-IN ATTEMPT!`
  - `Dec 10 07:56:15 LabSZ sshd[24334]: Received disconnect from 103.207.39.165: 11: Closed due to user request. [preauth]`
  - `Dec 10 07:51:09 LabSZ sshd[24323]: Did not receive identification string from 195.154.37.122`

### OPENSSH-INC-004 · SEV2 (High - act within the hour) · 2017-12-10 08:24:00 → 2017-12-10 08:28:00
- Score 0.989, detectors ['isolation_forest', 'novelty', 'statistical'], 81 lines (0 critical, 2 error-level), 11 templates
- Why flagged: log_count spike (robust z=32.5, value=65); log_count spike (robust z=8.0, value=16); warn_count spike (robust z=12.0, value=12); warn_count spike (robust z=56.0, value=56); Isolation Forest outlier (max score 0.97); 1 never-seen-before WARN+ template(s)
- Severity points: +2 highest event severity ERROR (0 critical, 2 error lines); +2 3 independent detectors agree; +1 never-seen-before message type
- Services {'sshd': 81} · entities {'5.188.10.180': 53}
- Evidence:
  - `Dec 10 08:25:22 LabSZ sshd[24369]: PAM service(sshd) ignoring max retries; 5 > 3`
  - `Dec 10 08:25:22 LabSZ sshd[24369]: PAM 4 more authentication failures; logname= uid=0 euid=0 tty=ssh ruser= rhost=5.188.10.180 `
  - `Dec 10 08:26:40 LabSZ sshd[24383]: Did not receive identification string from 5.188.10.180`
  - `Dec 10 08:24:32 LabSZ sshd[24361]: pam_unix(sshd:auth): authentication failure; logname= uid=0 euid=0 tty=ssh ruser= rhost=5.188.10.180 `

### OPENSSH-INC-005 · SEV3 (Medium - investigate today) · 2017-12-10 07:06:00 → 2017-12-10 07:14:00
- Score 0.785, detectors ['isolation_forest', 'statistical'], 25 lines (0 critical, 3 error-level), 14 templates
- Why flagged: error_rate spike (robust z=16.7, value=0.333); error_rate spike (robust z=7.1, value=0.143); log_count spike (robust z=3.5, value=7); new_templates spike (robust z=6.0, value=6); warn_count spike (robust z=5.0, value=5); Isolation Forest outlier (max score 0.96)
- Severity points: +2 highest event severity ERROR (0 critical, 3 error lines); +1 2 independent detectors agree; +1 sustained over 4 windows
- Services {'sshd': 25} · entities {'173.234.31.186': 5, '202.100.179.208': 4, '5.36.59.76': 4, '52.80.34.196': 3}
- Evidence:
  - `Dec 10 07:13:56 LabSZ sshd[24227]: Disconnecting: Too many authentication failures for root [preauth]`
  - `Dec 10 07:13:56 LabSZ sshd[24227]: PAM service(sshd) ignoring max retries; 6 > 3`
  - `Dec 10 07:13:56 LabSZ sshd[24227]: message repeated 5 times: [ Failed password for root from 5.36.59.76 port 42393 ssh2]`
  - `Dec 10 07:13:56 LabSZ sshd[24227]: PAM 5 more authentication failures; logname= uid=0 euid=0 tty=ssh ruser= rhost=5.36.59.76.dynamic-dsl-ip.omantel.net.om  user=root`

### OPENSSH-INC-006 · SEV3 (Medium - investigate today) · 2017-12-10 08:38:00 → 2017-12-10 08:40:00
- Score 0.752, detectors ['isolation_forest', 'statistical'], 6 lines (0 critical, 2 error-level), 6 templates
- Why flagged: error_rate spike (robust z=16.7, value=0.333); warn_count spike (robust z=4.0, value=4); Isolation Forest outlier (max score 0.86)
- Severity points: +2 highest event severity ERROR (0 critical, 2 error lines); +1 2 independent detectors agree
- Services {'sshd': 6} · entities {'106.5.5.195': 4}
- Evidence:
  - `Dec 10 08:39:59 LabSZ sshd[24408]: Disconnecting: Too many authentication failures for root [preauth]`
  - `Dec 10 08:39:59 LabSZ sshd[24408]: PAM service(sshd) ignoring max retries; 6 > 3`
  - `Dec 10 08:39:59 LabSZ sshd[24408]: message repeated 5 times: [ Failed password for root from 106.5.5.195 port 50719 ssh2]`
  - `Dec 10 08:39:59 LabSZ sshd[24408]: PAM 5 more authentication failures; logname= uid=0 euid=0 tty=ssh ruser= rhost=106.5.5.195  user=root`

### OPENSSH-INC-007 · SEV4 (Low - monitor) · 2017-12-10 10:12:00 → 2017-12-10 10:16:00
- Score 0.73, detectors ['statistical'], 18 lines (0 critical, 2 error-level), 8 templates
- Why flagged: error_rate spike (robust z=7.1, value=0.143); log_count spike (robust z=7.0, value=14); warn_count spike (robust z=12.0, value=12); warn_count spike (robust z=4.0, value=4)
- Severity points: +2 highest event severity ERROR (0 critical, 2 error lines)
- Services {'sshd': 18} · entities {'119.4.203.64': 9}
- Evidence:
  - `Dec 10 10:14:13 LabSZ sshd[24833]: Disconnecting: Too many authentication failures for admin [preauth]`
  - `Dec 10 10:14:13 LabSZ sshd[24833]: PAM service(sshd) ignoring max retries; 6 > 3`
  - `Dec 10 10:14:13 LabSZ sshd[24833]: PAM 5 more authentication failures; logname= uid=0 euid=0 tty=ssh ruser= rhost=119.4.203.64 `
  - `Dec 10 10:13:59 LabSZ sshd[24833]: pam_unix(sshd:auth): authentication failure; logname= uid=0 euid=0 tty=ssh ruser= rhost=119.4.203.64 `

### OPENSSH-INC-008 · SEV4 (Low - monitor) · 2017-12-10 07:26:00 → 2017-12-10 07:36:00
- Score 0.657, detectors ['statistical'], 107 lines (0 critical, 0 error-level), 9 templates — alert storm
- Why flagged: log_count spike (robust z=3.5, value=7); log_count spike (robust z=37.0, value=74); log_count spike (robust z=5.0, value=10); log_count spike (robust z=8.0, value=16); warn_count spike (robust z=11.0, value=11); warn_count spike (robust z=5.0, value=5); warn_count spike (robust z=51.0, value=51); warn_count spike (robust z=7.0, value=7)
- Severity points: +1 highest event severity WARN (0 critical, 0 error lines); +1 sustained over 4 windows
- Services {'sshd': 107} · entities {'112.95.230.3': 80, '123.235.32.19': 22, '177.79.82.136': 1}
- Evidence:
  - `Dec 10 07:34:33 LabSZ sshd[24301]: Did not receive identification string from 123.235.32.19`
  - `Dec 10 07:28:03 LabSZ sshd[24245]: pam_unix(sshd:auth): authentication failure; logname= uid=0 euid=0 tty=ssh ruser= rhost=112.95.230.3 `
  - `Dec 10 07:28:03 LabSZ sshd[24245]: Invalid user pgadmin from 112.95.230.3`
  - `Dec 10 07:28:03 LabSZ sshd[24245]: input_userauth_request: invalid user pgadmin [preauth]`

## Early-warning signals

Failure onsets from silver labels: 8 · look-back 0 days 00:10:00

| template | level | support | precedes_pct | baseline_pct | lift | median_lead_s | is_failure_template |
|---|---|---|---|---|---|---|---|
| pam_unix(sshd:auth): check pass; user unknown | WARN | 7 | 87.5 | 82.6 | 1.06 | 156.0 | False |
| pam_unix(sshd:auth): authentication failure; logname= uid=<NUM> euid=<NUM> tty=ssh ruser= <*> | WARN | 7 | 87.5 | 82.6 | 1.06 | 156.0 | False |
| Invalid user <*> from <IP> | WARN | 7 | 87.5 | 87.0 | 1.01 | 189.0 | False |
| input_userauth_request: invalid user <*> [preauth] | WARN | 7 | 87.5 | 87.0 | 1.01 | 189.0 | False |
| Failed <*> for invalid user <*> from <IP> port <NUM> ssh2 | WARN | 7 | 87.5 | 87.0 | 1.01 | 189.0 | False |
| Connection closed by <IP> [preauth] | INFO | 6 | 75.0 | 73.9 | 1.01 | 320.0 | False |
| error: Received disconnect from <IP>: <NUM>: No more user authentication methods available. [preauth] | WARN | 1 | 12.5 | 8.7 | 1.44 | 13.0 | False |

| metric | pre_failure_mean | normal_mean | ratio | elevated |
|---|---|---|---|---|
| log_count | 22.0 | 4.092 | 5.38 | True |
| warn_count | 15.286 | 3.066 | 4.99 | True |
| unique_entities | 0.486 | 0.355 | 1.37 | True |
| error_count | 0.0 | 0.0 | 1.0 | False |
| error_rate | 0.0 | 0.0 | 1.0 | False |
| new_templates | 0.029 | 0.066 | 0.43 | False |

## Evaluation

```
label_source                                                                                                                                                                            silver
positives_lines                                                                                                                                                                             96
lines                                                                                                                                                                                     2000
caveat                                          Silver labels come from curated severity rules; scores that use severity agree with them partly by construction. Treat as a consistency check.
line_level.line_score.average_precision                                                                                                                                                   0.88
line_level.line_score.roc_auc                                                                                                                                                            0.994
line_level.line_score.precision_at_k                                                                                                                                                     0.875
line_level.baseline_level_fatal.precision                                                                                                                                                  0.0
line_level.baseline_level_fatal.recall                                                                                                                                                     0.0
line_level.baseline_level_fatal.f1                                                                                                                                                         0.0
line_level.baseline_level_fatal.flagged                                                                                                                                                      0
line_level.baseline_level_fatal.positives                                                                                                                                                   96
line_level.baseline_level_fatal.n                                                                                                                                                         2000
line_level.baseline_level_error_plus.precision                                                                                                                                             1.0
line_level.baseline_level_error_plus.recall                                                                                                                                                1.0
line_level.baseline_level_error_plus.f1                                                                                                                                                    1.0
line_level.baseline_level_error_plus.flagged                                                                                                                                                96
line_level.baseline_level_error_plus.positives                                                                                                                                              96
line_level.baseline_level_error_plus.n                                                                                                                                                    2000
line_level.random_ap                                                                                                                                                                     0.048
window_level.statistical.precision                                                                                                                                                        0.35
window_level.statistical.recall                                                                                                                                                          0.933
window_level.statistical.f1                                                                                                                                                              0.509
window_level.statistical.flagged                                                                                                                                                            40
window_level.statistical.positives                                                                                                                                                          15
window_level.statistical.n                                                                                                                                                                 126
window_level.isolation_forest.precision                                                                                                                                                    1.0
window_level.isolation_forest.recall                                                                                                                                                     0.467
window_level.isolation_forest.f1                                                                                                                                                         0.636
window_level.isolation_forest.flagged                                                                                                                                                        7
window_level.isolation_forest.positives                                                                                                                                                     15
window_level.isolation_forest.n                                                                                                                                                            126
window_level.novelty.precision                                                                                                                                                             1.0
window_level.novelty.recall                                                                                                                                                              0.267
window_level.novelty.f1                                                                                                                                                                  0.421
window_level.novelty.flagged                                                                                                                                                                 4
window_level.novelty.positives                                                                                                                                                              15
window_level.novelty.n                                                                                                                                                                     126
window_level.ensemble_any_vote.precision                                                                                                                                                  0.35
window_level.ensemble_any_vote.recall                                                                                                                                                    0.933
window_level.ensemble_any_vote.f1                                                                                                                                                        0.509
window_level.ensemble_any_vote.flagged                                                                                                                                                      40
window_level.ensemble_any_vote.positives                                                                                                                                                    15
window_level.ensemble_any_vote.n                                                                                                                                                           126
window_level.ensemble_2plus_votes.precision                                                                                                                                                1.0
window_level.ensemble_2plus_votes.recall                                                                                                                                                 0.533
window_level.ensemble_2plus_votes.f1                                                                                                                                                     0.696
window_level.ensemble_2plus_votes.flagged                                                                                                                                                    8
window_level.ensemble_2plus_votes.positives                                                                                                                                                 15
window_level.ensemble_2plus_votes.n                                                                                                                                                        126
window_level.baseline_any_error_line.precision                                                                                                                                             1.0
window_level.baseline_any_error_line.recall                                                                                                                                                1.0
window_level.baseline_any_error_line.f1                                                                                                                                                    1.0
window_level.baseline_any_error_line.flagged                                                                                                                                                15
window_level.baseline_any_error_line.positives                                                                                                                                              15
window_level.baseline_any_error_line.n                                                                                                                                                     126
onset_level.onsets                                                                                                                                                                           8
onset_level.detected                                                                                                                                                                         7
onset_level.detected_pct                                                                                                                                                                  87.5
onset_level.flagged_before_onset                                                                                                                                                             6
onset_level.early_pct                                                                                                                                                                     75.0
onset_level.median_lead_s                                                                                                                                                                419.5
onset_level.lookback                                                                                                                                                           0 days 00:10:00
```
