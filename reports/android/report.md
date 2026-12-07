# Android framework — Day 1 analysis

**Category:** Mobile systems  
**Why this dataset:** Native V/D/I/W/E levels, many framework components (ActivityManager, PowerManager, WindowManager...) and per-process IDs. Picked over HealthApp (no levels, one app) and Android_v2 (3.4 GiB).

## Summary

- 2,000 lines from 19 services, 148 event templates, 2017-03-17 16:13:38 to 2017-03-17 16:16:09 (window 1s).
- Event severity (classifier): INFO 1,826, WARN 169, ERROR 5.
- Labels: silver, 5 anomalous lines (0.2%).
- 12 incidents from 35 flagged windows: SEV2 x6, SEV3 x4, SEV4 x2.
- ANDROID-INC-001 SEV2 2017-03-17 16:15:18 (0 days 00:00:05): 49 lines, 0 critical; services ActivityManager, DisplayPowerController; entities 1702, 28601; dominant event 'unregisterAudioFocusListener...'.
- ANDROID-INC-002 SEV2 2017-03-17 16:16:00 (0 days 00:00:07): 280 lines, 0 critical; services PhoneStatusBar, PowerManagerService; entities 1702, 2227; dominant event 'RefreshBatteryInfo isBatteryLow: <NUM>'.
- ANDROID-INC-003 SEV2 2017-03-17 16:13:43 (0 days 00:00:05): 281 lines, 0 critical; services StackScrollAlgorithm, PhoneStatusBar; entities 2227, 1702; dominant event 'updateClipping <*> getTopPadding=<NUM>, Translation=<NUM>'.
- Early signal: 'overlapAmount:<NUM>, previousNotificationEnd:<NUM>, newYTranslation:<NUM>, locat' appears before 66.7% of failure onsets (baseline 9.7%, lift 6.89x, median lead 0 s).
- Early signal: 'state.clipTopAmount:<NUM>, i:<NUM>' appears before 66.7% of failure onsets (baseline 9.7%, lift 6.89x, median lead 0 s).
- Early signal: new_templates is 3.57x normal in the 0 days 00:00:05 before failures.
- Early signal: log_count is 1.3x normal in the 0 days 00:00:05 before failures.
- Detection vs silver labels: 100.0% of failure onsets flagged, 100.0% flagged before onset (median lead 4 s).

## Milestone 1 — exploration

- Lines: 2,000 (parse rate 100.0%); time 2017-03-17 16:13:38.811000 → 2017-03-17 16:16:09.141000 (0 days 00:02:30.330000)
- Window: 1s · mean 17.39 lines/window, busiest 2017-03-17 16:13:47 (145)
- Services (19): {'PhoneStatusBar': 507, 'PowerManagerService': 387, 'DisplayPowerController': 255, 'ActivityManager': 253, 'StackScrollAlgorithm': 156, 'WindowManager': 86, 'PhoneInterfaceManager': 80, 'NotificationManager': 79, 'AudioManager': 66, 'PanelView': 60}
- Native levels: {'I': 920, 'D': 650, 'V': 257, 'W': 170, 'E': 3} → normalised: {'INFO': 1826, 'WARN': 169, 'ERROR': 5}
- Classifier severity: {'INFO': 1826, 'WARN': 169, 'ERROR': 5}
- Entities: 10 (coverage 100%); top {'1702': 1095, '2227': 777, '2626': 80, '28601': 17, '23650': 12}
- Labels: {'source': 'silver', 'positive_lines': 5, 'positive_rate': 0.0025, 'alert_types': {}}
- Note: Log has no year; assumed 2017 (rolls over on backward jumps > 30 days).

### Top templates

| template_id | count | level | severity_class | template |
|---|---|---|---|---|
| 13 | 200 | INFO | INFO | setSystemUiVisibility <*> <*> <*> <*> <*> fullscreenStackVis=<NUM> dockedStackVis=<NUM>, fullscreenStackBounds=Rect(<NUM |
| 3 | 199 | INFO | INFO | ready=true,policy=<NUM>,wakefulness=<NUM>,wksummary=<HEX>,uasummary=<HEX>,bootcompleted=true,boostinprogress=false,waitm |
| 78 | 181 | INFO | INFO | setLightsOn(true) |
| 30 | 170 | INFO | INFO | HBM <*> =<NUM> |
| 31 | 85 | INFO | INFO | Animating brightness: target=<NUM>, rate=<NUM> |
| 11 | 81 | WARN | WARN | getRunningAppProcesses: caller <NUM> does not hold REAL_GET_TASKS; limiting output |
| 18 | 69 | INFO | INFO | userActivityNoUpdateLocked: eventTime=<NUM>, event=<NUM>, flags=<HEX>, uid=<NUM> |
| 10 | 65 | INFO | INFO | updateDimmedActivatedHideSensitive <*> |
| 9 | 65 | INFO | INFO | updateClipping <*> getTopPadding=<NUM>, Translation=<NUM> |
| 27 | 37 | INFO | INFO | shouldBlockLocation <*> |

### Most severe templates (classifier)

| template_id | count | severity_class | anomaly_rate | template |
|---|---|---|---|---|
| 73 | 2 | ERROR | 1.0 | applyOptionsLocked: Unknown animationType=<NUM> |
| 57 | 1 | ERROR | 1.0 | isSimPinSecure mSimDatas is null or empty |
| 117 | 1 | ERROR | 1.0 | Process com.tencent.mobileqq:qzone (pid <NUM>) has died |
| 118 | 1 | ERROR | 1.0 | Scheduling restart of crashed service com.tencent.mobileqq/cooperation.qzone.remote.logic.QzoneWebPluginProxyService in  |

## Milestone 2 — anomalies & incidents

35 of 152 windows flagged → 12 incidents.

### ANDROID-INC-001 · SEV2 (High - act within the hour) · 2017-03-17 16:15:18 → 2017-03-17 16:15:23
- Score 0.804, detectors ['novelty', 'statistical'], 49 lines (0 critical, 2 error-level), 18 templates
- Why flagged: error_rate spike (robust z=11.1, value=0.222); new_templates spike (robust z=4.0, value=4); warn_count spike (robust z=10.5, value=11); warn_count spike (robust z=3.5, value=4); 2 never-seen-before WARN+ template(s)
- Severity points: +2 highest event severity ERROR (0 critical, 2 error lines); +2 wide blast radius (3 entities, 5 services); +1 2 independent detectors agree; +1 never-seen-before message type; +1 sustained over 4 windows
- Services {'ActivityManager': 27, 'DisplayPowerController': 15, 'AudioManager': 3} · entities {'1702': 44, '28601': 4, '23650': 1}
- Evidence:
  - `03-17 16:15:19.992  1702  2644 I ActivityManager: Process com.tencent.mobileqq:qzone (pid 12236) has died`
  - `03-17 16:15:19.993  1702  2644 W ActivityManager: Scheduling restart of crashed service com.tencent.mobileqq/cooperation.qzone.remote.logic.QzoneWebPluginProxyService in 1000ms`
  - `03-17 16:15:21.065  1702  1765 I ActivityManager: Start proc 13003:com.tencent.mobileqq:qzone/u0a111 for service com.tencent.mobileqq/cooperation.qzone.remote.logic.QzoneWebPluginProxyService`
  - `03-17 16:15:20.995  1702  1765 I ActivityManager: new Process app=ProcessRecord{6eaaf00 0:com.tencent.mobileqq:qzone/u0a111}, name: com.tencent.mobileqq:qzone, euid: 0`

### ANDROID-INC-002 · SEV2 (High - act within the hour) · 2017-03-17 16:16:00 → 2017-03-17 16:16:07
- Score 0.765, detectors ['isolation_forest', 'novelty', 'statistical'], 280 lines (0 critical, 1 error-level), 79 templates
- Why flagged: log_count spike (robust z=5.7, value=53); log_count spike (robust z=6.5, value=82); new_templates spike (robust z=11.0, value=11); warn_count spike (robust z=3.5, value=4); Isolation Forest outlier (max score 0.85); 3 never-seen-before WARN+ template(s)
- Severity points: +2 highest event severity ERROR (0 critical, 1 error lines); +2 wide blast radius (4 entities, 15 services); +1 2 independent detectors agree; +1 never-seen-before message type; +1 sustained over 4 windows
- Services {'PhoneStatusBar': 61, 'PowerManagerService': 58, 'DisplayPowerController': 42} · entities {'1702': 162, '2227': 110, '28601': 4, '7111': 4}
- Evidence:
  - `03-17 16:16:02.899  2227  2227 W KeyguardUpdateMonitor: ChargingSpeed  Wattage: -1 ST: 5000000 --> 7500000`
  - `03-17 16:16:02.897  2227  2227 W KeyguardUpdateMonitor: ACTION_BATTERY_CHANGED AMP: 0; Volt: 0`
  - `03-17 16:16:06.785  1702  3137 W ActivityManager: startActivity called from non-Activity context; forcing Intent.FLAG_ACTIVITY_NEW_TASK for: Intent { flg=0x24000000 cmp=com.tencent.mm/.ui.LauncherUI (has extras) }`
  - `03-17 16:16:06.872  1702  2639 E ActivityManager: applyOptionsLocked: Unknown animationType=0`

### ANDROID-INC-003 · SEV2 (High - act within the hour) · 2017-03-17 16:13:43 → 2017-03-17 16:13:48
- Score 0.79, detectors ['isolation_forest', 'statistical'], 281 lines (0 critical, 2 error-level), 71 templates
- Why flagged: log_count drop (robust z=-4.8, value=0); log_count drop (robust z=-6.5, value=0); log_count spike (robust z=10.5, value=27); log_count spike (robust z=49.8, value=109); log_count spike (robust z=6.8, value=145); new_templates spike (robust z=18.5, value=22); new_templates spike (robust z=4.0, value=28); new_templates spike (robust z=5.0, value=8); warn_count spike (robust z=4.0, value=4); warn_count spike (robust z=6.0, value=6); Isolation Forest outlier (max score 1.00)
- Severity points: +2 highest event severity ERROR (0 critical, 2 error lines); +2 wide blast radius (3 entities, 10 services); +1 2 independent detectors agree; +1 sustained over 5 windows
- Services {'StackScrollAlgorithm': 98, 'PhoneStatusBar': 60, 'NotificationManager': 32} · entities {'2227': 191, '1702': 88, '2626': 2}
- Evidence:
  - `03-17 16:13:46.764  2227  2794 E KeyguardUpdateMonitor: isSimPinSecure mSimDatas is null or empty `
  - `03-17 16:13:47.150  1702 17633 E ActivityManager: applyOptionsLocked: Unknown animationType=0`
  - `03-17 16:13:45.466  1702 17632 W ActivityManager: java.lang.ClassCastException: android.os.BinderProxy cannot be cast to com.android.server.am.ActivityRecord$Token`
  - `03-17 16:13:45.466  1702 17632 W ActivityManager: Bad activity token: android.os.BinderProxy@2bd79ce`

### ANDROID-INC-004 · SEV2 (High - act within the hour) · 2017-03-17 16:15:47 → 2017-03-17 16:15:52
- Score 0.744, detectors ['isolation_forest', 'statistical'], 234 lines (0 critical, 0 error-level), 57 templates
- Why flagged: log_count spike (robust z=10.1, value=88); log_count spike (robust z=3.6, value=33); log_count spike (robust z=5.2, value=50); log_count spike (robust z=6.1, value=51); warn_count spike (robust z=3.6, value=4); Isolation Forest outlier (max score 0.84)
- Severity points: +1 highest event severity WARN (0 critical, 0 error lines); +2 wide blast radius (7 entities, 10 services); +1 2 independent detectors agree; +1 sustained over 4 windows
- Services {'PhoneStatusBar': 76, 'ActivityManager': 35, 'PowerManagerService': 34} · entities {'1702': 123, '2227': 96, '2626': 9, '3714': 2, '28601': 2}
- Evidence:
  - `03-17 16:15:51.200  2626  2643 D PhoneInterfaceManager: getCellLocation is blocked by permission manager uid:10111 pid:28601`
  - `03-17 16:15:49.595  2626  2808 D PhoneInterfaceManager: getAllCellInfo is blocked by permission manager . callingPackage = com.tencent.mobileqq`
  - `03-17 16:15:49.527  1702  1702 I NotificationManager: cancelNotificationLocked called,tell the app,reason = 8`
  - `03-17 16:15:48.077  1702  2395 W ActivityManager: getTasks: caller 10020 does not hold REAL_GET_TASKS; limiting output`

### ANDROID-INC-005 · SEV2 (High - act within the hour) · 2017-03-17 16:15:25 → 2017-03-17 16:15:28
- Score 0.722, detectors ['isolation_forest', 'statistical'], 135 lines (0 critical, 0 error-level), 42 templates
- Why flagged: log_count spike (robust z=10.0, value=37); log_count spike (robust z=20.2, value=71); log_count spike (robust z=7.0, value=27); warn_count spike (robust z=5.0, value=6); warn_count spike (robust z=9.0, value=10); Isolation Forest outlier (max score 0.78)
- Severity points: +1 highest event severity WARN (0 critical, 0 error lines); +2 wide blast radius (4 entities, 10 services); +1 2 independent detectors agree; +1 sustained over 3 windows
- Services {'PhoneStatusBar': 33, 'ActivityManager': 31, 'PowerManagerService': 26} · entities {'1702': 80, '2227': 42, '2626': 12, '23650': 1}
- Evidence:
  - `03-17 16:15:26.277  2227  2227 I PhoneStatusBar: animateCollapsePanels:flags=0, force=false, delayed=false, mExpandedVisible=false`
  - `03-17 16:15:25.011  1702  2556 W ActivityManager: getTasks: caller 10111 does not hold REAL_GET_TASKS; limiting output`
  - `03-17 16:15:26.698  2626  3848 W PhoneInterfaceManager: shouldBlockLocation running ...`
  - `03-17 16:15:26.889  1702  2644 D ActivityManager: ActivityManagerService,attachApplication,callingPid = 13094`

### ANDROID-INC-006 · SEV2 (High - act within the hour) · 2017-03-17 16:15:00 → 2017-03-17 16:15:09
- Score 0.564, detectors ['novelty', 'statistical'], 139 lines (0 critical, 0 error-level), 20 templates
- Why flagged: log_count spike (robust z=12.2, value=25); log_count spike (robust z=16.5, value=34); log_count spike (robust z=5.2, value=12); log_count spike (robust z=7.2, value=15); log_count spike (robust z=7.2, value=16); log_count spike (robust z=9.0, value=18); warn_count spike (robust z=4.0, value=4); warn_count spike (robust z=5.0, value=5); 1 never-seen-before WARN+ template(s)
- Severity points: +1 highest event severity WARN (0 critical, 0 error lines); +2 wide blast radius (4 entities, 8 services); +1 never-seen-before message type; +1 sustained over 8 windows
- Services {'PowerManagerService': 85, 'PhoneInterfaceManager': 30, 'DisplayPowerController': 6} · entities {'1702': 100, '2626': 30, '2227': 6, '3664': 3}
- Evidence:
  - `03-17 16:15:03.502  1702  2639 W ActivityManager: Unable to start service Intent { act=com.tencent.android.tpush.action.keepalive cmp=com.qqgame.hlddz/com.tencent.android.tpush.service.XGPushService } U=0: not found`
  - `03-17 16:15:00.064  2227  2227 D KeyguardUpdateMonitor: handleTimeUpdate`
  - `03-17 16:15:00.967  1702  3137 I AlarmManager: remove(PendingIntent{e4e2534: PendingIntentRecord{e204f60 com.android.phone broadcastIntent}}) changed bounds; rebatching`
  - `03-17 16:15:01.939  2626  2839 W PhoneInterfaceManager: shouldBlockLocation running ...`

### ANDROID-INC-007 · SEV3 (Medium - investigate today) · 2017-03-17 16:13:55 → 2017-03-17 16:13:56
- Score 0.633, detectors ['statistical'], 43 lines (0 critical, 0 error-level), 19 templates
- Why flagged: warn_count spike (robust z=9.0, value=9)
- Severity points: +1 highest event severity WARN (0 critical, 0 error lines); +2 wide blast radius (5 entities, 6 services)
- Services {'AudioManager': 17, 'ActivityManager': 12, 'PowerManagerService': 8} · entities {'1702': 26, '2227': 11, '30852': 3, '28601': 2, '23650': 1}
- Evidence:
  - `03-17 16:13:55.800 28601 28601 V AudioManager: isBluetoothA2dpOn...`
  - `03-17 16:13:55.813 28601 28601 V AudioManager: isBluetoothScoOn...`
  - `03-17 16:13:55.941 30852 30852 V AudioManager: getMode...`
  - `03-17 16:13:55.944 30852 30852 V AudioManager: setSpeakerphoneOn  on: true`

### ANDROID-INC-008 · SEV3 (Medium - investigate today) · 2017-03-17 16:15:33 → 2017-03-17 16:15:34
- Score 0.616, detectors ['statistical'], 24 lines (0 critical, 0 error-level), 18 templates
- Why flagged: new_templates spike (robust z=7.0, value=7)
- Severity points: +1 highest event severity WARN (0 critical, 0 error lines); +2 wide blast radius (3 entities, 6 services)
- Services {'NotificationManager': 10, 'PhoneStatusBar': 7, 'StackScrollAlgorithm': 4} · entities {'2227': 12, '1702': 11, '28601': 1}
- Evidence:
  - `03-17 16:15:33.419  1702  8290 I NotificationManager: enqueueNotificationInternal: pkg=com.tencent.mobileqq id=121 notification=Notification(pri=1 contentView=null vibrate=[100] sound=null tick defaults=0x0 flags=0x11 co`
  - `03-17 16:15:33.530  1702  2113 I NotificationManager: Marking notification as seen 0|com.tencent.mobileqq|121|null|10111`
  - `03-17 16:15:33.424  1702  1702 I NotificationManager: enqueueNotificationInternal: n.getKey = 0|com.tencent.mobileqq|121|null|10111`
  - `03-17 16:15:33.438  2227  2227 I PhoneStatusBar: addNotification key=0|com.tencent.mobileqq|121|null|10111`

## Early-warning signals

Failure onsets from silver labels: 3 · look-back 0 days 00:00:05

| template | level | support | precedes_pct | baseline_pct | lift | median_lead_s | is_failure_template |
|---|---|---|---|---|---|---|---|
| overlapAmount:<NUM>, previousNotificationEnd:<NUM>, newYTranslation:<NUM>, location:<NUM>, i:<NUM>, getTopPadding:<NUM>, | INFO | 2 | 66.7 | 9.7 | 6.89 | 0.3 | False |
| state.clipTopAmount:<NUM>, i:<NUM> | INFO | 2 | 66.7 | 9.7 | 6.89 | 0.3 | False |
| Bad activity token: android.os.BinderProxy@2bd79ce | WARN | 1 | 33.3 | 3.2 | 10.33 | 1.3 | False |
| java.lang.ClassCastException: android.os.BinderProxy cannot be cast to com.android.server.am.ActivityRecord$Token | WARN | 1 | 33.3 | 3.2 | 10.33 | 1.3 | False |
| onTouchEvent::<NUM>, x=<NUM>, y=<NUM> | INFO | 1 | 33.3 | 3.2 | 10.33 | 0.6 | False |
| schedulePeek | INFO | 1 | 33.3 | 3.2 | 10.33 | 0.6 | False |
| getRingtonePlayer... | INFO | 1 | 33.3 | 3.2 | 10.33 | 0.6 | False |
| onExpandingStarted | INFO | 1 | 33.3 | 3.2 | 10.33 | 0.5 | False |
| onTrackingStarted | INFO | 1 | 33.3 | 3.2 | 10.33 | 0.5 | False |
| flingToHeight: vel=<NUM>, <*> target=<NUM>, collapseSpeedUpFactor=<NUM>, expandBecauseOfFalsing=false | INFO | 1 | 33.3 | 3.2 | 10.33 | 0.4 | False |

| metric | pre_failure_mean | normal_mean | ratio | elevated |
|---|---|---|---|---|
| new_templates | 1.8 | 0.504 | 3.57 | True |
| log_count | 14.4 | 11.045 | 1.3 | True |
| warn_count | 1.133 | 1.038 | 1.09 | False |
| error_count | 0.0 | 0.0 | 1.0 | False |
| error_rate | 0.0 | 0.0 | 1.0 | False |
| unique_entities | 1.2 | 1.391 | 0.86 | False |

## Evaluation

```
label_source                                                                                                                                                                            silver
positives_lines                                                                                                                                                                              5
lines                                                                                                                                                                                     2000
caveat                                          Silver labels come from curated severity rules; scores that use severity agree with them partly by construction. Treat as a consistency check.
line_level.line_score.average_precision                                                                                                                                                  0.457
line_level.line_score.roc_auc                                                                                                                                                            0.988
line_level.line_score.precision_at_k                                                                                                                                                       0.4
line_level.baseline_level_fatal.precision                                                                                                                                                  0.0
line_level.baseline_level_fatal.recall                                                                                                                                                     0.0
line_level.baseline_level_fatal.f1                                                                                                                                                         0.0
line_level.baseline_level_fatal.flagged                                                                                                                                                      0
line_level.baseline_level_fatal.positives                                                                                                                                                    5
line_level.baseline_level_fatal.n                                                                                                                                                         2000
line_level.baseline_level_error_plus.precision                                                                                                                                             1.0
line_level.baseline_level_error_plus.recall                                                                                                                                                1.0
line_level.baseline_level_error_plus.f1                                                                                                                                                    1.0
line_level.baseline_level_error_plus.flagged                                                                                                                                                 5
line_level.baseline_level_error_plus.positives                                                                                                                                               5
line_level.baseline_level_error_plus.n                                                                                                                                                    2000
line_level.random_ap                                                                                                                                                                     0.003
window_level.statistical.precision                                                                                                                                                       0.091
window_level.statistical.recall                                                                                                                                                           0.75
window_level.statistical.f1                                                                                                                                                              0.162
window_level.statistical.flagged                                                                                                                                                            33
window_level.statistical.positives                                                                                                                                                           4
window_level.statistical.n                                                                                                                                                                 152
window_level.isolation_forest.precision                                                                                                                                                  0.375
window_level.isolation_forest.recall                                                                                                                                                      0.75
window_level.isolation_forest.f1                                                                                                                                                           0.5
window_level.isolation_forest.flagged                                                                                                                                                        8
window_level.isolation_forest.positives                                                                                                                                                      4
window_level.isolation_forest.n                                                                                                                                                            152
window_level.novelty.precision                                                                                                                                                             0.5
window_level.novelty.recall                                                                                                                                                                0.5
window_level.novelty.f1                                                                                                                                                                    0.5
window_level.novelty.flagged                                                                                                                                                                 4
window_level.novelty.positives                                                                                                                                                               4
window_level.novelty.n                                                                                                                                                                     152
window_level.ensemble_any_vote.precision                                                                                                                                                 0.114
window_level.ensemble_any_vote.recall                                                                                                                                                      1.0
window_level.ensemble_any_vote.f1                                                                                                                                                        0.205
window_level.ensemble_any_vote.flagged                                                                                                                                                      35
window_level.ensemble_any_vote.positives                                                                                                                                                     4
window_level.ensemble_any_vote.n                                                                                                                                                           152
window_level.ensemble_2plus_votes.precision                                                                                                                                                0.4
window_level.ensemble_2plus_votes.recall                                                                                                                                                   1.0
window_level.ensemble_2plus_votes.f1                                                                                                                                                     0.571
window_level.ensemble_2plus_votes.flagged                                                                                                                                                   10
window_level.ensemble_2plus_votes.positives                                                                                                                                                  4
window_level.ensemble_2plus_votes.n                                                                                                                                                        152
window_level.baseline_any_error_line.precision                                                                                                                                             1.0
window_level.baseline_any_error_line.recall                                                                                                                                                1.0
window_level.baseline_any_error_line.f1                                                                                                                                                    1.0
window_level.baseline_any_error_line.flagged                                                                                                                                                 4
window_level.baseline_any_error_line.positives                                                                                                                                               4
window_level.baseline_any_error_line.n                                                                                                                                                     152
onset_level.onsets                                                                                                                                                                           3
onset_level.detected                                                                                                                                                                         3
onset_level.detected_pct                                                                                                                                                                 100.0
onset_level.flagged_before_onset                                                                                                                                                             3
onset_level.early_pct                                                                                                                                                                    100.0
onset_level.median_lead_s                                                                                                                                                                  3.8
onset_level.lookback                                                                                                                                                           0 days 00:00:05
```
