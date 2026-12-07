# LogPulse — Day 1 summary

- Severity classifier on unseen templates: accuracy 0.938, macro-F1 0.83 across 6 systems.
- BGL real alerts: classifier CRITICAL F1 0.854 (P 0.842, R 0.866) vs native FATAL F1 0.584 (P 0.412): 204 false FATALs removed.
- Incidents across all systems: SEV1 x6, SEV2 x25, SEV3 x21, SEV4 x20.
- BGL-INC-001 (SEV1, 11 pts): 2005-11-21 00:00:00, 30 lines, 11 critical.
- BGL-INC-002 (SEV1, 10 pts): 2005-08-01 00:00:00, 82 lines, 3 critical.
- BGL-INC-003 (SEV1, 10 pts): 2005-12-01 00:00:00, 167 lines, 2 critical.
- BGL-INC-004 (SEV1, 9 pts): 2005-06-12 00:00:00, 190 lines, 31 critical.
- BGL-INC-005 (SEV1, 8 pts): 2005-08-31 00:00:00, 13 lines, 6 critical.

## BGL (Blue Gene/L)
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

## OpenStack (Nova)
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

## Linux syslog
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

## Android framework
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

## OpenSSH server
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

## Proxifier
- 2,000 lines from 31 services, 38 event templates, 2016-10-30 16:49:06 to 2017-07-27 10:23:42 (window 15min).
- Event severity (classifier): INFO 1,903, ERROR 66, WARN 31.
- Labels: silver, 66 anomalous lines (3.3%).
- 13 incidents from 28 flagged windows: SEV2 x8, SEV3 x4, SEV4 x1.
- PROXIFIER-INC-001 SEV2 2017-07-26 17:15:00 (0 days 00:15:00): 73 lines, 0 critical; services chrome.exe, WeChat.exe; entities t12.baidu.com, c.trello.com; dominant event 'awqiizxequsixgr:<NUM> error : Could not connect to proxy proxy.cse.cuhk.edu.hk:<NUM> - Cou'.
- PROXIFIER-INC-002 SEV2 2016-10-30 20:30:00 (0 days 01:00:00): 463 lines, 0 critical; services chrome.exe, YodaoDict.exe; entities proxy.cse.cuhk.edu.hk, oimagea5.ydstatic.com; dominant event 'proxy.cse.cuhk.edu.hk:<NUM> close, <NUM> bytes sent, <NUM> bytes received, lifetime <NUM>:'.
- PROXIFIER-INC-003 SEV2 2017-07-27 04:00:00 (0 days 01:15:00): 55 lines, 0 critical; services chrome.exe, Dropbox.exe; entities bolt.dropbox.com, tc.dl.pinyin.sogoucdn.com; dominant event '<*> error : Could not connect to proxy proxy.cse.cuhk.edu.hk:<NUM> - <*> <*> <*> <*> error'.
- Early signal: 'proxy.cse.cuhk.edu.hk:<NUM> close, <NUM> bytes (<NUM> KB) sent, <NUM> bytes (<NU' appears before 25.0% of failure onsets (baseline 11.1%, lift 2.25x, median lead 26.2 min).
- Early signal: 'proxy.cse.cuhk.edu.hk:<NUM> open through proxy proxy.cse.cuhk.edu.hk:<NUM> HTTPS' appears before 37.5% of failure onsets (baseline 22.2%, lift 1.69x, median lead 28.4 min).
- Early signal: new_templates is 2.32x normal in the 0 days 01:15:00 before failures.
- Early signal: log_count is 2.09x normal in the 0 days 01:15:00 before failures.
- Detection vs silver labels: 87.5% of failure onsets flagged, 37.5% flagged before onset (median lead 38.0 min).
