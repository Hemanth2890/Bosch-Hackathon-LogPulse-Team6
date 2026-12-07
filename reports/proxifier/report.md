# Proxifier — Day 1 analysis

**Category:** Standalone software  
**Why this dataset:** The only standalone-software dataset in Loghub. Per-application connection logs with explicit connection errors and proxy failures.

## Summary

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

## Milestone 1 — exploration

- Lines: 2,000 (parse rate 100.0%); time 2016-10-30 16:49:06 → 2017-07-27 10:23:42 (269 days 17:34:36)
- Window: 15min · mean 28.99 lines/window, busiest 2016-10-30 16:45:00 (222)
- Services (31): {'chrome.exe': 1529, 'Dropbox.exe': 91, 'WeChat.exe': 69, 'YodaoDict.exe': 61, 'SogouCloud.exe': 38, 'SGTool.exe': 30, 'GitHub.exe': 28, 'firefox.exe': 26, 'SohuNews.exe': 23, 'tencentdl.exe': 21}
- Native levels: {'(none)': 2000} → normalised: {'INFO': 1903, 'ERROR': 66, 'WARN': 31}
- Classifier severity: {'INFO': 1903, 'ERROR': 66, 'WARN': 31}
- Entities: 310 (coverage 100%); top {'proxy.cse.cuhk.edu.hk': 908, 't12.baidu.com': 31, 'clients6.google.com': 30, 'api.github.com': 29, 'get.sogou.com': 27}
- Labels: {'source': 'silver', 'positive_lines': 66, 'positive_rate': 0.033, 'alert_types': {}}
- Note: Log has no year; assumed 2016 (rolls over on backward jumps > 30 days).

### Top templates

| template_id | count | level | severity_class | template |
|---|---|---|---|---|
| 16 | 488 | INFO | INFO | <*> open through proxy proxy.cse.cuhk.edu.hk:<NUM> HTTPS |
| 1 | 457 | INFO | INFO | proxy.cse.cuhk.edu.hk:<NUM> open through proxy proxy.cse.cuhk.edu.hk:<NUM> HTTPS |
| 23 | 170 | INFO | INFO | <*> close, <NUM> bytes (<NUM> KB) sent, <NUM> bytes (<NUM> <*> received, lifetime <*> |
| 25 | 130 | INFO | INFO | <*> close, <NUM> bytes <*> <*> <*> <*> <*> received, lifetime <NUM>:<NUM> |
| 28 | 113 | INFO | INFO | <*> close, <NUM> bytes sent, <NUM> bytes received, lifetime <NUM>:<NUM> |
| 2 | 110 | INFO | INFO | proxy.cse.cuhk.edu.hk:<NUM> close, <NUM> bytes sent, <NUM> bytes received, lifetime <NUM>:<NUM> |
| 5 | 107 | INFO | INFO | proxy.cse.cuhk.edu.hk:<NUM> close, <NUM> bytes (<NUM> KB) sent, <NUM> bytes (<NUM> <*> received, lifetime <NUM>:<NUM> |
| 6 | 93 | INFO | INFO | proxy.cse.cuhk.edu.hk:<NUM> close, <NUM> bytes <*> <*> <*> <*> <*> received, lifetime <NUM>:<NUM> |
| 3 | 64 | INFO | INFO | proxy.cse.cuhk.edu.hk:<NUM> close, <NUM> bytes sent, <NUM> bytes received, lifetime <<NUM> sec |
| 4 | 52 | INFO | INFO | proxy.cse.cuhk.edu.hk:<NUM> close, <NUM> bytes <*> <*> <*> <*> <*> received, lifetime <<NUM> sec |

### Most severe templates (classifier)

| template_id | count | severity_class | anomaly_rate | template |
|---|---|---|---|---|
| 36 | 32 | ERROR | 1.0 | <*> error : Could not connect to proxy proxy.cse.cuhk.edu.hk:<NUM> - <*> <*> <*> <*> error <NUM> |
| 38 | 6 | ERROR | 1.0 | <*> error : Could not connect through proxy proxy.cse.cuhk.edu.hk:<NUM> - Proxy server cannot establish a connection wit |
| 29 | 6 | ERROR | 1.0 | mtalk.google.com:<NUM> error : Could not connect through proxy proxy.cse.cuhk.edu.hk:<NUM> - Proxy server cannot establi |
| 32 | 5 | ERROR | 1.0 | www.google.com:<NUM> error : Could not connect to proxy proxy.cse.cuhk.edu.hk:<NUM> - <*> <*> <*> <*> error <NUM> |
| 30 | 4 | ERROR | 1.0 | <IP> error : Could not connect to proxy proxy.cse.cuhk.edu.hk:<NUM> - Could not resolve proxy.cse.cuhk.edu.hk error <NUM |
| 24 | 3 | ERROR | 1.0 | <IP> error : Could not connect through proxy proxy.cse.cuhk.edu.hk:<NUM> - Proxy server cannot establish a connection wi |
| 12 | 3 | ERROR | 1.0 | <*> error : Could not connect through proxy proxy.cse.cuhk.edu.hk:<NUM> - Proxy closed the connection unexpectedly. |
| 31 | 2 | ERROR | 1.0 | mtalk.google.com:<NUM> error : Could not connect to proxy proxy.cse.cuhk.edu.hk:<NUM> - <*> <*> <*> <*> error <NUM> |
| 21 | 1 | ERROR | 1.0 | formi.baidu.com:<NUM> error : Could not connect through proxy proxy.cse.cuhk.edu.hk:<NUM> - Proxy server cannot establis |
| 34 | 1 | ERROR | 1.0 | www.baidu.com:<NUM> error : Could not connect to proxy proxy.cse.cuhk.edu.hk:<NUM> - Could not resolve proxy.cse.cuhk.ed |

## Milestone 2 — anomalies & incidents

28 of 103 windows flagged → 13 incidents.

### PROXIFIER-INC-001 · SEV2 (High - act within the hour) · 2017-07-26 17:15:00 → 2017-07-26 17:30:00
- Score 0.993, detectors ['isolation_forest', 'novelty', 'statistical'], 73 lines (0 critical, 16 error-level), 13 templates
- Why flagged: error_count spike (robust z=16.0, value=16); error_rate spike (robust z=11.0, value=0.219); new_templates spike (robust z=8.0, value=8); Isolation Forest outlier (max score 0.98); 8 never-seen-before WARN+ template(s)
- Severity points: +2 highest event severity ERROR (0 critical, 16 error lines); +2 wide blast radius (37 entities, 7 services); +2 3 independent detectors agree; +1 never-seen-before message type
- Services {'chrome.exe': 61, 'WeChat.exe': 5, 'SGTool.exe': 2} · entities {'t12.baidu.com': 10, 'c.trello.com': 4, 'ss.bdimg.com': 4, 'clients4.google.com': 3, 's1.bdstatic.com': 3}
- Evidence:
  - `[07.26 17:23:55] chrome.exe *64 - awqiizxequsixgr:80 error : Could not connect to proxy proxy.cse.cuhk.edu.hk:5070 - Could not resolve proxy.cse.cuhk.edu.hk error 11001`
  - `[07.26 17:23:59] chrome.exe *64 - www.baidu.com:80 error : Could not connect to proxy proxy.cse.cuhk.edu.hk:5070 - Could not resolve proxy.cse.cuhk.edu.hk error 11001`
  - `[07.26 17:23:59] chrome.exe *64 - c.baidu.com:80 error : Could not connect to proxy proxy.cse.cuhk.edu.hk:5070 - Could not resolve proxy.cse.cuhk.edu.hk error 11001`
  - `[07.26 17:29:21] HiSuiteDownLoader.exe - update.hicloud.com:8180 error : Could not connect through proxy proxy.cse.cuhk.edu.hk:5070 - Proxy server cannot establish a connection with the target, status code 403`

### PROXIFIER-INC-002 · SEV2 (High - act within the hour) · 2016-10-30 20:30:00 → 2016-10-30 21:30:00
- Score 0.709, detectors ['isolation_forest', 'statistical'], 463 lines (0 critical, 2 error-level), 11 templates — alert storm
- Why flagged: log_count spike (robust z=6.0, value=193); log_count spike (robust z=7.4, value=160); warn_count spike (robust z=12.0, value=12); warn_count spike (robust z=5.0, value=5); Isolation Forest outlier (max score 0.74)
- Severity points: +2 highest event severity ERROR (0 critical, 2 error lines); +2 wide blast radius (17 entities, 5 services); +1 2 independent detectors agree; +1 sustained over 4 windows
- Services {'chrome.exe': 422, 'YodaoDict.exe': 33, 'WeChat.exe': 5} · entities {'proxy.cse.cuhk.edu.hk': 432, 'oimagea5.ydstatic.com': 12, '127.0.0.1': 2, 'oimagec1.ydstatic.com': 2, 'oimagec4.ydstatic.com': 2}
- Evidence:
  - `[10.30 21:08:03] spoolsv.exe *64 - 127.0.0.1:135 error : Could not connect through proxy proxy.cse.cuhk.edu.hk:5070 - Proxy server cannot establish a connection with the target, status code 403`
  - `[10.30 20:42:33] YodaoDict.exe - oimagea5.ydstatic.com:80 error : A connection request was canceled before the completion. `
  - `[10.30 20:42:34] chrome.exe - proxy.cse.cuhk.edu.hk:5070 close, 1299 bytes (1.26 KB) sent, 1029 bytes (1.00 KB) received, lifetime <1 sec`
  - `[10.30 20:40:05] chrome.exe - proxy.cse.cuhk.edu.hk:5070 close, 780 bytes sent, 1401 bytes (1.36 KB) received, lifetime <1 sec`

### PROXIFIER-INC-003 · SEV2 (High - act within the hour) · 2017-07-27 04:00:00 → 2017-07-27 05:15:00
- Score 0.675, detectors ['statistical'], 55 lines (0 critical, 28 error-level), 10 templates
- Why flagged: error_count spike (robust z=26.0, value=26); error_rate spike (robust z=10.0, value=0.2); error_rate spike (robust z=25.0, value=0.5); error_rate spike (robust z=33.3, value=0.667); log_count spike (robust z=19.5, value=39); log_count spike (robust z=3.5, value=7)
- Severity points: +2 highest event severity ERROR (0 critical, 28 error lines); +2 wide blast radius (21 entities, 5 services); +1 sustained over 4 windows
- Services {'chrome.exe': 28, 'Dropbox.exe': 16, 'SGTool.exe': 7} · entities {'bolt.dropbox.com': 10, 'tc.dl.pinyin.sogoucdn.com': 5, '13.client-channel.google.com': 4, 'www.google.com': 4, '16.client-channel.google.com': 4}
- Evidence:
  - `[07.27 05:06:22] chrome.exe *64 - mtalk.google.com:5228 error : Could not connect to proxy proxy.cse.cuhk.edu.hk:5070 - connection attempt failed with error 10061`
  - `[07.27 05:05:53] chrome.exe *64 - www.google.com:443 error : Could not connect to proxy proxy.cse.cuhk.edu.hk:5070 - connection attempt failed with error 10061`
  - `[07.27 04:17:03] chrome.exe *64 - mtalk.google.com:5228 error : Could not connect through proxy proxy.cse.cuhk.edu.hk:5070 - Proxy server cannot establish a connection with the target, status code 403`
  - `[07.27 05:05:50] chrome.exe *64 - qa.sockets.stackexchange.com:443 error : Could not connect to proxy proxy.cse.cuhk.edu.hk:5070 - connection attempt failed with error 10061`

### PROXIFIER-INC-004 · SEV2 (High - act within the hour) · 2017-07-27 06:15:00 → 2017-07-27 07:15:00
- Score 0.542, detectors ['statistical'], 22 lines (0 critical, 2 error-level), 8 templates
- Why flagged: error_rate spike (robust z=25.0, value=0.5); error_rate spike (robust z=50.0, value=1); log_count spike (robust z=5.1, value=17)
- Severity points: +2 highest event severity ERROR (0 critical, 2 error lines); +2 wide blast radius (12 entities, 5 services); +1 sustained over 3 windows
- Services {'chrome.exe': 7, 'SogouCloud.exe': 7, 'Dropbox.exe': 3} · entities {'get.sogou.com': 7, 'info.pinyin.sogou.com': 3, 'mtalk.google.com': 2, 'clients6.google.com': 2, 'block.dropbox.com': 1}
- Evidence:
  - `[07.27 06:19:08] chrome.exe *64 - mtalk.google.com:5228 error : Could not connect through proxy proxy.cse.cuhk.edu.hk:5070 - Proxy server cannot establish a connection with the target, status code 403`
  - `[07.27 07:01:13] SogouCloud.exe - get.sogou.com:80 close, 651 bytes sent, 328 bytes received, lifetime 00:01`
  - `[07.27 07:01:13] SogouCloud.exe - get.sogou.com:80 close, 651 bytes sent, 328 bytes received, lifetime <1 sec`
  - `[07.27 06:15:26] Dropbox.exe - block.dropbox.com:443 close, 0 bytes sent, 0 bytes received, lifetime <1 sec`

### PROXIFIER-INC-005 · SEV2 (High - act within the hour) · 2017-07-26 18:45:00 → 2017-07-26 19:15:00
- Score 0.536, detectors ['novelty', 'statistical'], 59 lines (0 critical, 5 error-level), 10 templates
- Why flagged: error_rate spike (robust z=6.2, value=0.125); 1 never-seen-before WARN+ template(s)
- Severity points: +2 highest event severity ERROR (0 critical, 5 error lines); +2 wide blast radius (36 entities, 7 services); +1 never-seen-before message type
- Services {'chrome.exe': 22, 'tencentdl.exe': 21, 'WeChat.exe': 7} · entities {'puui.qpic.cn': 10, 'fs-conn-doctor.qq.com': 7, 'fonts.gstatic.com': 3, 'get.sogou.com': 2, 'short.weixin.qq.com': 2}
- Evidence:
  - `[07.26 19:01:46] tencentdl.exe - local-p2p.qq.com:443 error : Could not connect through proxy proxy.cse.cuhk.edu.hk:5070 - Proxy server cannot establish a connection with the target, status code 503`
  - `[07.26 18:55:22] WeChat.exe - 120.204.0.139:8080 error : Could not connect to proxy proxy.cse.cuhk.edu.hk:5070 - Could not resolve proxy.cse.cuhk.edu.hk error 11001`
  - `[07.26 18:55:22] SogouCloud.exe - get.sogou.com:80 error : Could not connect to proxy proxy.cse.cuhk.edu.hk:5070 - Could not resolve proxy.cse.cuhk.edu.hk error 11001`
  - `[07.26 18:59:41] WeChat.exe - 203.205.151.204:80 open through proxy proxy.cse.cuhk.edu.hk:5070 HTTPS`

### PROXIFIER-INC-006 · SEV2 (High - act within the hour) · 2017-07-27 09:45:00 → 2017-07-27 10:30:00
- Score 0.535, detectors ['statistical'], 97 lines (0 critical, 3 error-level), 6 templates — alert storm
- Why flagged: error_rate spike (robust z=9.1, value=0.182); log_count spike (robust z=17.5, value=43)
- Severity points: +2 highest event severity ERROR (0 critical, 3 error lines); +2 wide blast radius (68 entities, 6 services); +1 sustained over 3 windows
- Services {'chrome.exe': 65, 'SohuNews.exe': 23, 'Dropbox.exe': 4} · entities {'pv.mini.sohu.com': 6, 't12.baidu.com': 5, 'f-log-extension.grammarly.io': 3, 'block.dropbox.com': 2, 'css.sohu.com': 2}
- Evidence:
  - `[07.27 09:49:48] SohuNews.exe - i2.itc.cn:80 error : Could not connect through proxy proxy.cse.cuhk.edu.hk:5070 - Proxy server cannot establish a connection with the target, status code 503`
  - `[07.27 10:05:03] QQProtectUpd.exe - qdun-data.qq.com:443 close, 261 bytes sent, 70 bytes received, lifetime <1 sec`
  - `[07.27 09:48:53] SohuNews.exe - txt.go.sohu.com:80 close, 606 bytes sent, 857 bytes received, lifetime 00:07`
  - `[07.27 09:48:56] SohuNews.exe - pv.mini.sohu.com:80 close, 512 bytes sent, 15495 bytes (15.1 KB) received, lifetime 00:05`

### PROXIFIER-INC-007 · SEV2 (High - act within the hour) · 2016-10-30 17:45:00 → 2016-10-30 19:00:00
- Score 0.45, detectors ['isolation_forest', 'statistical'], 127 lines (0 critical, 2 error-level), 20 templates
- Why flagged: log_count drop (robust z=-10.0, value=0); Isolation Forest outlier (max score 1.00)
- Severity points: +2 highest event severity ERROR (0 critical, 2 error lines); +2 wide blast radius (22 entities, 15 services); +1 sustained over 5 windows
- Services {'chrome.exe': 30, 'firefox.exe': 26, 'Skype.exe': 19} · entities {'proxy.cse.cuhk.edu.hk': 97, 'tcpconn6.tencent.com': 4, 'tcpconn3.tencent.com': 3, 'get.sogou.com': 3, 'cgi.qqweb.qq.com': 2}
- Evidence:
  - `[10.30 18:00:12] FlashPlayerPlugin_18_0_0_209.exe - formi.baidu.com:843 error : Could not connect through proxy proxy.cse.cuhk.edu.hk:5070 - Proxy server cannot establish a connection with the target, status code 403`
  - `[10.30 18:04:14] Skype.exe - 86.99.222.235:443 error : Could not connect through proxy proxy.cse.cuhk.edu.hk:5070 - Proxy closed the connection unexpectedly.`
  - `[10.30 17:46:23] QQ.exe - tcpconn.tencent.com:80 open through proxy proxy.cse.cuhk.edu.hk:5070 HTTPS`
  - `[10.30 17:53:43] YodaoDict.exe - impservice.dictapp.youdao.com:80 close, 666 bytes sent, 709 bytes received, lifetime 00:10`

### PROXIFIER-INC-008 · SEV2 (High - act within the hour) · 2017-07-26 14:30:00 → 2017-07-26 14:45:00
- Score 0.423, detectors ['novelty'], 36 lines (0 critical, 1 error-level), 6 templates
- Why flagged: 1 never-seen-before WARN+ template(s)
- Severity points: +2 highest event severity ERROR (0 critical, 1 error lines); +2 wide blast radius (26 entities, 3 services); +1 never-seen-before message type
- Services {'chrome.exe': 33, 'WeChat.exe': 2, 'Dropbox.exe': 1} · entities {'i9.baidu.com': 4, 't12.baidu.com': 3, 'www.baidu.com': 2, 'sestat.baidu.com': 2, 'ubmcmm.baidustatic.com': 2}
- Evidence:
  - `[07.26 14:43:52] chrome.exe *64 - mtalk.google.com:5228 error : Could not connect through proxy proxy.cse.cuhk.edu.hk:5070 - Proxy server cannot establish a connection with the target, status code 403`
  - `[07.26 14:30:44] chrome.exe *64 - ss.bdimg.com:80 close, 0 bytes sent, 0 bytes received, lifetime 00:11`
  - `[07.26 14:35:08] Dropbox.exe - block.dropbox.com:443 close, 0 bytes sent, 0 bytes received, lifetime <1 sec`
  - `[07.26 14:30:43] chrome.exe *64 - s1.bdstatic.com:80 close, 0 bytes sent, 0 bytes received, lifetime 00:11`

## Early-warning signals

Failure onsets from silver labels: 8 · look-back 0 days 01:15:00

| template | level | support | precedes_pct | baseline_pct | lift | median_lead_s | is_failure_template |
|---|---|---|---|---|---|---|---|
| proxy.cse.cuhk.edu.hk:<NUM> close, <NUM> bytes (<NUM> KB) sent, <NUM> bytes (<NUM> KB) received, lifetime <<NUM> sec | INFO | 2 | 25.0 | 11.1 | 2.25 | 1574.5 | False |
| proxy.cse.cuhk.edu.hk:<NUM> open through proxy proxy.cse.cuhk.edu.hk:<NUM> HTTPS | INFO | 3 | 37.5 | 22.2 | 1.69 | 1702.0 | False |
| proxy.cse.cuhk.edu.hk:<NUM> close, <NUM> bytes <*> <*> <*> <*> <*> received, lifetime <NUM>:<NUM> | INFO | 3 | 37.5 | 22.2 | 1.69 | 1697.0 | False |
| proxy.cse.cuhk.edu.hk:<NUM> close, <NUM> bytes sent, <NUM> bytes received, lifetime <NUM>:<NUM> | INFO | 2 | 25.0 | 16.7 | 1.5 | 1662.0 | False |
| proxy.cse.cuhk.edu.hk:<NUM> close, <NUM> bytes sent, <NUM> bytes received, lifetime <<NUM> sec | INFO | 2 | 25.0 | 16.7 | 1.5 | 1651.0 | False |
| proxy.cse.cuhk.edu.hk:<NUM> close, <NUM> bytes <*> <*> <*> <*> <*> received, lifetime <<NUM> sec | INFO | 2 | 25.0 | 16.7 | 1.5 | 1650.5 | False |
| proxy.cse.cuhk.edu.hk:<NUM> close, <NUM> bytes (<NUM> KB) sent, <NUM> bytes (<NUM> <*> received, lifetime <NUM>:<NUM> | INFO | 2 | 25.0 | 16.7 | 1.5 | 1659.0 | False |
| tcpconn.tencent.com:<NUM> close, <NUM> bytes sent, <NUM> bytes received, lifetime <<NUM> sec | INFO | 1 | 12.5 | 5.6 | 2.25 | 60.0 | False |
| get.sogou.com:<NUM> close, <NUM> bytes sent, <NUM> bytes received, lifetime <NUM>:<NUM> | INFO | 1 | 12.5 | 11.1 | 1.12 | 2466.0 | False |
| ss.bdimg.com:<NUM> close, <NUM> bytes sent, <NUM> bytes received, lifetime <NUM>:<NUM> | INFO | 1 | 12.5 | 11.1 | 1.12 | 2465.0 | False |

| metric | pre_failure_mean | normal_mean | ratio | elevated |
|---|---|---|---|---|
| new_templates | 0.364 | 0.157 | 2.32 | True |
| log_count | 25.667 | 12.255 | 2.09 | True |
| warn_count | 0.212 | 0.196 | 1.08 | False |
| error_count | 0.0 | 0.0 | 1.0 | False |
| error_rate | 0.0 | 0.0 | 1.0 | False |
| unique_entities | 5.667 | 6.333 | 0.89 | False |

## Evaluation

```
label_source                                                                                                                                                                            silver
positives_lines                                                                                                                                                                             66
lines                                                                                                                                                                                     2000
caveat                                          Silver labels come from curated severity rules; scores that use severity agree with them partly by construction. Treat as a consistency check.
line_level.line_score.average_precision                                                                                                                                                    1.0
line_level.line_score.roc_auc                                                                                                                                                              1.0
line_level.line_score.precision_at_k                                                                                                                                                       1.0
line_level.baseline_level_fatal.precision                                                                                                                                                  0.0
line_level.baseline_level_fatal.recall                                                                                                                                                     0.0
line_level.baseline_level_fatal.f1                                                                                                                                                         0.0
line_level.baseline_level_fatal.flagged                                                                                                                                                      0
line_level.baseline_level_fatal.positives                                                                                                                                                   66
line_level.baseline_level_fatal.n                                                                                                                                                         2000
line_level.baseline_level_error_plus.precision                                                                                                                                             1.0
line_level.baseline_level_error_plus.recall                                                                                                                                                1.0
line_level.baseline_level_error_plus.f1                                                                                                                                                    1.0
line_level.baseline_level_error_plus.flagged                                                                                                                                                66
line_level.baseline_level_error_plus.positives                                                                                                                                              66
line_level.baseline_level_error_plus.n                                                                                                                                                    2000
line_level.random_ap                                                                                                                                                                     0.033
window_level.statistical.precision                                                                                                                                                       0.609
window_level.statistical.recall                                                                                                                                                          0.737
window_level.statistical.f1                                                                                                                                                              0.667
window_level.statistical.flagged                                                                                                                                                            23
window_level.statistical.positives                                                                                                                                                          19
window_level.statistical.n                                                                                                                                                                 103
window_level.isolation_forest.precision                                                                                                                                                    0.5
window_level.isolation_forest.recall                                                                                                                                                     0.158
window_level.isolation_forest.f1                                                                                                                                                          0.24
window_level.isolation_forest.flagged                                                                                                                                                        6
window_level.isolation_forest.positives                                                                                                                                                     19
window_level.isolation_forest.n                                                                                                                                                            103
window_level.novelty.precision                                                                                                                                                             1.0
window_level.novelty.recall                                                                                                                                                              0.158
window_level.novelty.f1                                                                                                                                                                  0.273
window_level.novelty.flagged                                                                                                                                                                 3
window_level.novelty.positives                                                                                                                                                              19
window_level.novelty.n                                                                                                                                                                     103
window_level.ensemble_any_vote.precision                                                                                                                                                 0.607
window_level.ensemble_any_vote.recall                                                                                                                                                    0.895
window_level.ensemble_any_vote.f1                                                                                                                                                        0.723
window_level.ensemble_any_vote.flagged                                                                                                                                                      28
window_level.ensemble_any_vote.positives                                                                                                                                                    19
window_level.ensemble_any_vote.n                                                                                                                                                           103
window_level.ensemble_2plus_votes.precision                                                                                                                                              0.667
window_level.ensemble_2plus_votes.recall                                                                                                                                                 0.105
window_level.ensemble_2plus_votes.f1                                                                                                                                                     0.182
window_level.ensemble_2plus_votes.flagged                                                                                                                                                    3
window_level.ensemble_2plus_votes.positives                                                                                                                                                 19
window_level.ensemble_2plus_votes.n                                                                                                                                                        103
window_level.baseline_any_error_line.precision                                                                                                                                             1.0
window_level.baseline_any_error_line.recall                                                                                                                                                1.0
window_level.baseline_any_error_line.f1                                                                                                                                                    1.0
window_level.baseline_any_error_line.flagged                                                                                                                                                19
window_level.baseline_any_error_line.positives                                                                                                                                              19
window_level.baseline_any_error_line.n                                                                                                                                                     103
onset_level.onsets                                                                                                                                                                           8
onset_level.detected                                                                                                                                                                         7
onset_level.detected_pct                                                                                                                                                                  87.5
onset_level.flagged_before_onset                                                                                                                                                             3
onset_level.early_pct                                                                                                                                                                     37.5
onset_level.median_lead_s                                                                                                                                                               2283.0
onset_level.lookback                                                                                                                                                           0 days 01:15:00
```
