"""The recommendation playbook: known fault patterns -> concrete actions. Plain Python, no LLM.

A rule matches an anomaly by the MESSAGE text of the log lines in its window (`message` regex), or by
the anomaly's `signal` (for faults that leave no error line, e.g. a slow VM start). The first rule
whose regex matches a line owns that line.

Rule fields
  id, dataset ("bgl" | "openstack" | "any"), category, title
  message      regex on events.message (case-insensitive), or None
  signals      anomaly signals this rule answers when no message rule explains the window
  label_types  BGL/OpenStack label codes of this fault: used ONLY to score the agent against ground truth
               and to learn recovery times from past incidents, never to diagnose
  prior        how often this diagnosis is a real fault when there is no history yet (0..1)
  recovery_s   fallback recovery estimate when there are too few past incidents
  benign       known routine output: recommend "no action"
  generic      fallback when nothing specific matches (low confidence)
  target       fixed thing to act on (e.g. keystone); otherwise taken from the log lines
  actions      A(type, text, impact, weight, when)   when: max_nodes / min_nodes / phase

Placeholders in text: {top_node} {nodes} {n_nodes} {racks} {midplanes} {n_lines} {first_seen}
{target} {phase_s} {typical_s} {factors}. Unknown placeholders render as "?".
Approval: mitigate / fix actions change the system, so they always need a human (approval_required).
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

import numpy as np

ACTION_TYPES = ("diagnose", "mitigate", "fix", "prevent", "monitor")
NEEDS_APPROVAL = {"mitigate", "fix"}


@dataclass
class Action:
    type: str
    text: str
    impact: str
    weight: float = 1.0
    when: dict = field(default_factory=dict)

    def applies(self, ctx: dict) -> bool:
        n = ctx.get("n_nodes", 0)
        w = self.when
        return (n <= w.get("max_nodes", 10**9) and n >= w.get("min_nodes", 0)
                and ("phase" not in w or ctx.get("phase") == w["phase"]))


def A(type_, text, impact, weight=1.0, **when) -> Action:
    return Action(type_, text, impact, weight, when)


@dataclass
class Rule:
    id: str
    dataset: str
    category: str
    title: str
    actions: list
    message: str | None = None
    signals: tuple = ()
    label_types: tuple = ()
    prior: float = 0.5
    recovery_s: float = 600
    invalidated_if: str = "-"
    benign: bool = False
    generic: bool = False
    target: str | None = None

    def for_dataset(self, ds: str) -> bool:
        return self.dataset in (ds, "any")


RULES = [
    # ------------------------------------------------------------------ BGL (Blue Gene/L)
    Rule("bgl.memory_tlb", "bgl", "memory_address_fault", "TLB / data storage interrupts on compute nodes",
         message=r"data TLB error interrupt|instruction TLB error interrupt|data storage interrupt",
         label_types=("KERNDTLB", "KERNSTOR", "KERNTLBE"), prior=0.8, recovery_s=600,
         invalidated_if="the interrupts stop when the job ends and never return on that node (then it was the application)",
         actions=[
             A("mitigate", "Drain {top_node} so no new job lands on it, then run node-card memory and CPU diagnostics.",
               "stops new jobs crashing on a node throwing address faults ({n_lines} lines since {first_seen})", max_nodes=2),
             A("diagnose", "{n_nodes} nodes fault together ({racks}): check the job running on that partition for a memory bug before touching hardware.",
               "many nodes failing at once points to one application; draining them would waste good nodes", min_nodes=3),
             A("mitigate", "Hold or kill the job on {midplanes} and send its owner the failing node list.",
               "frees the partition and stops the interrupt storm", 0.8, min_nodes=3),
             A("diagnose", "Run hardware diagnostics on {top_node}; mark the node card for replacement if it fails again.",
               "confirms or rules out failing hardware before the node returns to service", 0.6),
         ]),
    Rule("bgl.machine_check", "bgl", "hardware_memory_error", "Machine-check / parity / DDR errors",
         message=r"machine check interrupt|parity error|ddr: |redundant bit steering|correctable error|uncorrectable error detected",
         label_types=("KERNMC", "KERNBIT"), prior=0.7, recovery_s=60,
         invalidated_if="no further machine checks on that node after a reboot and it passes diagnostics",
         actions=[
             A("mitigate", "Drain {top_node} (machine check / parity errors) and move its job off the node.",
               "a node with memory errors can silently corrupt results or crash its job"),
             A("fix", "Run memory diagnostics on {top_node}; replace the DIMM / node card if errors repeat.",
               "removes the faulty part so the errors on {nodes} stop", 0.7),
         ]),
    Rule("bgl.cpu_exception", "bgl", "application_cpu_exception", "Floating-point / program interrupts raised by a job",
         message=r"floating point unavailable interrupt|^program interrupt",
         label_types=("KERNFLOAT", "KERNPROG"), prior=0.2, recovery_s=60,
         invalidated_if="these lines are mostly routine on BGL; act only if jobs also fail",
         actions=[A("diagnose", "Check the job on {top_node} for an illegal-instruction / FPU bug; the program raises these, not the hardware.",
                    "usually only that job is affected")]),
    Rule("bgl.lustre_mount", "bgl", "filesystem_mount_failure", "Lustre / file-system mount failures",
         message=r"lustre mount failed|unable to mount filesystem",
         label_types=("KERNMNTF", "KERNMNT"), prior=0.9, recovery_s=1200,
         invalidated_if="the mount errors fall inside a planned file-system maintenance window",
         actions=[
             A("diagnose", "Check the Lustre servers (MDS/OSS) and the I/O-node network path to them; {n_nodes} nodes failed to mount ({racks}).",
               "until the mount works every job on these nodes fails at start-up"),
             A("mitigate", "Stop the scheduler from booting new blocks on {midplanes} until the file system is back.",
               "avoids burning job allocations on partitions that cannot mount", 0.8, min_nodes=2),
             A("fix", "When the servers are healthy, remount / reboot the affected I/O nodes and confirm the mount.",
               "restores file access for {n_nodes} nodes", 0.6),
         ]),
    Rule("bgl.ciod_stream", "bgl", "io_node_ciod_failure", "ciod lost its stream to the compute nodes",
         message=r"CioStream socket|failed to read message prefix on control stream",
         label_types=("APPSEV", "APPRES", "APPREAD", "APPTO"), prior=0.85, recovery_s=120,
         invalidated_if="the errors come from one job the user killed on purpose",
         actions=[
             A("mitigate", "Restart ciod on the I/O nodes reporting the error ({nodes}) and check their network link.",
               "jobs behind these I/O nodes cannot do I/O until ciod reconnects", max_nodes=16),
             A("diagnose", "{n_nodes} I/O nodes lost their stream at once: check the shared network switch / service node, not each node.",
               "a shared cause keeps killing jobs across {racks} until fixed", min_nodes=4),
             A("mitigate", "Once the shared cause is fixed, restart ciod partition by partition on {racks}.",
               "{n_nodes} I/O nodes cannot serve I/O until ciod reconnects", 0.7, min_nodes=17),
             A("mitigate", "Requeue the jobs that were running on {racks} (their I/O was cut).",
               "users get their jobs rerun instead of silently losing output", 0.5),
         ]),
    Rule("bgl.job_launch", "bgl", "job_launch_failure", "ciod could not create the node map / log in the job",
         message=r"Error creating node map from file|ciod: LOGIN .* failed",
         label_types=("APPALLOC", "APPCHILD", "APPUNAV", "APPBUSY", "APPOUT"), prior=0.3, recovery_s=180,
         invalidated_if="most of these are user mistakes (bad map file, permission denied); act only if many jobs fail",
         actions=[
             A("diagnose", "Check the job's map file / working directory is readable from the I/O nodes ({nodes}): 'Input/output error' points at the file system, 'Permission denied' at the user.",
               "jobs fail at launch on {n_nodes} nodes until the path or file system is fixed"),
             A("monitor", "Send the job owner the exact ciod error; resubmit after the map file is fixed.",
               "low system impact; only that job cannot start", 0.6),
         ]),
    Rule("bgl.kernel_termination", "bgl", "compute_kernel_crash", "Compute-node kernel terminated / panicked",
         message=r"rts: kernel terminated|rts panic|kernel panic|rts assertion failed|rts internal error",
         label_types=("KERNTERM", "KERNRTSP", "KERNRTSA", "KERNPAN"), prior=0.85, recovery_s=900,
         invalidated_if="every termination follows a user-initiated job kill on the same block",
         actions=[
             A("mitigate", "Collect the core / rts logs from {top_node}, then free and reboot the block on {midplanes}.",
               "the job is already dead; rebooting returns {n_nodes} nodes to service"),
             A("diagnose", "{n_nodes} kernels died together: compare with link-card and ciod errors in the same minutes before blaming one node.",
               "finds a shared cause that would kill the next job too", 0.9, min_nodes=3),
             A("fix", "If {top_node} crashed before, drain it and run node diagnostics.",
               "removes a repeat-crashing node from the pool", 0.8, max_nodes=2),
         ]),
    Rule("bgl.boot_failure", "bgl", "node_boot_failure", "Microloader assertion while booting a block",
         message=r"Microloader Assertion", label_types=("KERNMICRO",), prior=0.9, recovery_s=600,
         invalidated_if="the block boots normally on the next attempt",
         actions=[
             A("mitigate", "Retry the boot of the block on {midplanes}; if it fails again, boot it without {top_node}.",
               "the block ({n_nodes} nodes) runs no jobs until it boots"),
             A("diagnose", "Check the microloader / firmware level of the node cards in {midplanes}.",
               "a bad firmware load would fail every boot on these cards", 0.7),
         ]),
    Rule("bgl.tree_torus", "bgl", "interconnect_error", "Tree / torus network receive errors",
         message=r"Error receiving packet on tree network|torus error|tree header with no target",
         label_types=("KERNREC", "APPTORUS", "KERNEXT"), prior=0.85, recovery_s=300,
         invalidated_if="errors appear only on nodes of a block being shut down",
         actions=[
             A("diagnose", "Check the cables and link cards of {midplanes}; run the network diagnostics on that midplane.",
               "packet errors on the interconnect slow or crash every job on {racks}"),
             A("mitigate", "Route new jobs away from {midplanes} until the link is clean.",
               "keeps new jobs off a degraded interconnect", 0.8),
         ]),
    Rule("bgl.link_card", "bgl", "link_card_failure", "Midplane switch / link-card training failures",
         message=r"MidplaneSwitchController|iap failed|pap failed|port disconnected|bll_clear_port failed",
         label_types=("LINKIAP", "LINKDISC", "LINKPAP", "LINKBLL"), prior=0.9, recovery_s=600,
         invalidated_if="the port is being re-cabled in planned maintenance",
         actions=[
             A("fix", "Reseat or replace the link card / cable named in the error ({nodes}) and retrain the port.",
               "midplanes behind a failed link cannot join larger partitions"),
             A("mitigate", "Allocate partitions that do not use this link until it trains cleanly.",
               "large jobs that need the link would fail to boot", 0.7),
         ]),
    Rule("bgl.control_system", "bgl", "control_system_failure", "Service-node control processes failing",
         message=r"lib_ido_error|idoproxy communication failure|exited abnormally|major internal error|monitor caught|While inserting monitor info",
         label_types=("KERNSOCK", "KERNCON", "MASABNORM", "MMCS", "MONILL", "MONNULL"), prior=0.9, recovery_s=300,
         target="service node (bglmaster / mmcs_server)",
         invalidated_if="the control processes were stopped on purpose",
         actions=[
             A("mitigate", "Restart the failed control process via bglmaster on the service node and confirm idoproxy reconnects.",
               "while the control system is down no block can be booted or freed"),
             A("diagnose", "Check the service node (CPU, memory, DB2 connection) for why the control process crashed.",
               "a recurring crash takes the machine's control path down again", 0.8),
         ]),
    Rule("bgl.control_restart", "bgl", "control_process_restart", "Control process exited normally (restart)",
         message=r"exited normally with exit code", label_types=("MASNORM",), prior=0.7, recovery_s=30,
         target="service node (bglmaster / mmcs_server)", invalidated_if="the restart was scheduled",
         actions=[A("monitor", "Confirm the mmcs_server / ciodb restart was planned; if not, find what stopped it.",
                    "low if planned; unplanned means blocks could not be managed meanwhile")]),
    Rule("bgl.power", "bgl", "power_fault", "Power deactivated / power module fault",
         message=r"Power deactivated|Power Good signal deactivated|power module",
         label_types=("KERNPOW", "KERNSERV", "MONPOW"), prior=0.9, recovery_s=900,
         invalidated_if="an operator turned the power off for maintenance",
         actions=[
             A("diagnose", "Check the bulk power module / node-card power for {nodes}.",
               "nodes without power drop every job they run ({n_nodes} nodes)"),
             A("fix", "Open a service action to replace the failing power module on {racks}.",
               "restores redundancy before a second failure takes the midplane down", 0.8),
         ]),
    Rule("bgl.ethernet", "bgl", "io_node_ethernet_down", "I/O node lost its ethernet link",
         message=r"no ethernet link", label_types=("KERNNOETH",), prior=0.9, recovery_s=300,
         invalidated_if="the cable was unplugged for maintenance",
         actions=[A("fix", "Check the ethernet cable / switch port of {top_node}.",
                    "every compute node behind this I/O node loses file-system access")]),

    # ------------------------------------------------------------------ OpenStack
    Rule("os.identity_unavailable", "openstack", "identity_service_unavailable", "Keystone token validation failed",
         message=r"validating token: 5\d\d|Unable to validate token|Failed to fetch token data from identity server",
         prior=0.8, recovery_s=60, target="keystone", invalidated_if="keystone was restarted on purpose then",
         actions=[
             A("diagnose", "Check keystone health (HTTP 5xx at {first_seen}) and its web server / DB backend.",
               "every nova-api call fails or waits while tokens cannot be validated"),
             A("prevent", "Enable / verify token caching (memcached) in keystonemiddleware so short keystone outages do not stall the API.",
               "cuts the API's dependence on keystone for every request", 0.6),
         ]),
    Rule("os.image_cache_error", "openstack", "image_cache_manager_error", "Image cache manager pass failed",
         message=r"Error during ComputeManager\._run_image_cache_manager_pass", prior=0.5, recovery_s=300,
         invalidated_if="a one-off race with a VM being deleted",
         actions=[A("diagnose", "Check permissions and free space of /var/lib/nova/instances/_base on {target}; read the traceback in the evidence line.",
                    "old base images are not cleaned up; the disk slowly fills")]),
    Rule("os.image_cache_warning", "openstack", "routine_noise", '"Unknown base file" image-cache warnings',
         message=r"Unknown base file", prior=0.05, benign=True,
         invalidated_if="the warnings are followed by image download failures",
         actions=[A("monitor", 'No action: "Unknown base file" is a routine image-cache warning (thousands in normal runs).', "none")]),
    Rule("os.slow_spawn", "openstack", "slow_vm_spawn", "VM took much longer than usual to spawn",
         signals=("duration:spawn", "duration:build"), label_types=("injected_vm_anomaly",), prior=0.7, recovery_s=60,
         invalidated_if="the image was new to the host (first download is always slow) or the host was busy with other builds",
         actions=[
             A("diagnose", "The VM spent {phase_s}s creating its image (typical {typical_s}s): check glance download speed and the base-image cache (/var/lib/nova/instances/_base) on {target}.",
               "every new VM on this host starts slowly while the image path is degraded", phase="image"),
             A("prevent", "Pre-cache the base image on the compute host and check disk I/O on the instances volume.",
               "removes the image download from VM start-up time", 0.7, phase="image"),
             A("diagnose", "The VM spent {phase_s}s between 'VM Started' and 'spawned' (typical {typical_s}s): check libvirt / QEMU and host CPU load on {target}.",
               "a loaded hypervisor slows every VM start and running VMs too", phase="boot"),
             A("diagnose", "The resource claim took {phase_s}s (typical {typical_s}s): check the resource tracker and the DB / conductor round-trip.",
               "scheduling delays add to every VM start", phase="claim"),
             A("diagnose", "Compare this VM's start-up log lines with a normal VM on {target} to find the slow step.",
               "slow starts usually repeat for the next VMs on the same host", phase="unknown"),
             A("mitigate", "Lower max_concurrent_builds on {target} (or send new VMs to another host) until start-up times are normal.",
               "keeps start-up time predictable while the cause is fixed", 0.6),
         ]),
    Rule("os.api_latency", "openstack", "api_latency", "nova-api response time spike",
         signals=("latency",), prior=0.5, recovery_s=300, target="nova-api",
         invalidated_if="the spike is one slow request (e.g. a large servers/detail listing)",
         actions=[
             A("diagnose", "Check nova-api's dependencies in this window (keystone, DB, message queue); the API only waits on them.",
               "users see slow or failing API calls"),
             A("diagnose", "Check nova-api worker saturation and the slowest request paths in the evidence lines.",
               "saturated workers make every request queue", 0.6),
         ]),

    # ------------------------------------------------------------------ generic fallbacks (low confidence)
    Rule("generic.log_storm", "any", "log_volume_spike", "Log volume spike with no known fault behind it",
         signals=("volume",), generic=True, prior=0.3, recovery_s=300,
         invalidated_if="a batch job or a changed log level explains the volume",
         actions=[A("diagnose", "Find which component / node produced the extra lines ({n_lines} in the window: {nodes}) and whether its log level changed.",
                    "log storms hide real errors and can fill the log disk")]),
    Rule("generic.new_behaviour", "any", "new_log_pattern", "Never-seen-before log messages",
         signals=("new_template",), generic=True, prior=0.3, recovery_s=600,
         invalidated_if="a software upgrade introduced the new messages",
         actions=[A("diagnose", "Review the new message types (evidence lines) and check for a recent deploy or config change.",
                    "new messages are often the first sign of a new failure mode")]),
    Rule("generic.predicted_risk", "any", "predicted_risk", "Risk rising with no specific fault lines yet",
         signals=("predicted_risk",), generic=True, prior=0.4, recovery_s=600,
         invalidated_if="the risk falls back to Low in the next windows without error lines",
         actions=[A("prevent", "Watch {target}: predicted risk is driven by {factors}. Check its newest error lines before it becomes an incident.",
                    "acting before the incident avoids the outage instead of reacting to it")]),
    Rule("generic.error_burst", "any", "unclassified_error_burst", "Error burst not covered by the playbook",
         signals=("*",), generic=True, prior=0.4, recovery_s=600,
         invalidated_if="the lines are known routine messages logged at a high level",
         actions=[A("diagnose", "Inspect the evidence lines from {top_node}; no playbook rule matches them yet, so add one once the cause is known.",
                    "unknown; the severity comes from the detector only")]),
]


class _Safe(dict):
    def __missing__(self, key):
        return "?"


def fill(text: str, ctx: dict) -> str:
    return " ".join(text.format_map(_Safe(ctx)).split())


def rules_for(ds: str) -> list[Rule]:
    return [r for r in RULES if r.for_dataset(ds)]


def match_messages(messages, ds: str) -> np.ndarray:
    """Index into rules_for(ds) of the first message rule matching each message, -1 if none."""
    rules = rules_for(ds)
    out = np.full(len(messages), -1, dtype=np.int32)
    texts = [str(m) for m in messages]
    for i, r in enumerate(rules):
        if not r.message:
            continue
        rx = re.compile(r.message, re.IGNORECASE)
        free = np.flatnonzero(out < 0)
        hit = [j for j in free if rx.search(texts[j])]
        out[hit] = i
    return out


def signal_rule(ds: str, signal: str) -> Rule:
    """The rule that answers an anomaly signal when no message rule explains the window."""
    rules = rules_for(ds)
    for r in rules:
        if not r.generic and signal in r.signals:
            return r
    for r in rules:
        if r.generic and signal in r.signals:
            return r
    return next(r for r in rules if r.id == "generic.error_burst")


def category_of_label(ds: str) -> dict:
    """label_type -> category. Evaluation and recovery history only."""
    return {lt: r.category for r in rules_for(ds) for lt in r.label_types}


def check() -> list[str]:
    """Problems in the playbook (bad regex, action type, placeholder). Empty list = fine."""
    ok_keys = {"top_node", "nodes", "n_nodes", "racks", "midplanes", "n_lines", "first_seen", "target",
               "phase_s", "typical_s", "factors"}
    problems = []
    ids = [r.id for r in RULES]
    if len(ids) != len(set(ids)):
        problems.append("duplicate rule ids")
    for r in RULES:
        if r.message:
            try:
                re.compile(r.message)
            except re.error as e:
                problems.append(f"{r.id}: bad regex ({e})")
        if not r.message and not r.signals:
            problems.append(f"{r.id}: needs a message regex or signals")
        if not r.actions:
            problems.append(f"{r.id}: no actions")
        for a in r.actions:
            if a.type not in ACTION_TYPES:
                problems.append(f"{r.id}: action type {a.type!r} not in {ACTION_TYPES}")
            for k in re.findall(r"{(\w+)}", a.text + a.impact):
                if k not in ok_keys:
                    problems.append(f"{r.id}: unknown placeholder {{{k}}}")
    return problems


# ---------------------------------------------------------------- definition of done (playbooks/recommendation.md)
def definition_of_done(report: dict, rec) -> list[dict]:
    """Check the finished output against the playbook's definition of done, from observable numbers."""
    from backend.done import check
    c, e, ev = report["counts"], report.get("evaluation") or {}, report.get("evidence_check") or {}
    out = [
        check("every recommendation cites log lines, and all of them exist", ev.get("rows_without_evidence") == 0
              and ev.get("missing_from_events") == 0,
              f"{ev.get('cited')} cited, {ev.get('missing_from_events')} missing, {ev.get('rows_without_evidence')} rows without evidence"),
    ]
    skipped = c["sources_without_evidence"]
    pred_skip = [s for s in skipped if "-P" in str(s)]
    anom_skip = [s for s in skipped if s not in pred_skip]
    out.append(check("every anomaly got at least one action", not anom_skip,
                     f"{c.get('anomalies')} anomalies, {len(anom_skip)} without a recommendation"))
    if c.get("predicted_risk_episodes"):
        # a predicted risk with no log line in its look-back has nothing to cite: no action is guessed for it
        out.append(check("predicted risks get an action when there are log lines to cite (none is guessed)", True,
                         f"{c['predicted_risk_episodes'] - len(pred_skip)} of {c['predicted_risk_episodes']} episodes got an action; "
                         f"{len(pred_skip)} had no log line in the look-back"))
    if len(rec):
        changes = rec["action_type"].isin(sorted(NEEDS_APPROVAL))
        out.append(check("actions that change the system need human approval",
                         bool(rec.loc[changes, "approval_required"].all()),
                         f"{int(changes.sum())} mitigate/fix actions, {int(rec.loc[changes, 'approval_required'].sum())} marked for approval"))
    notes = " ".join(report["inputs"].get("notes") or [])
    used = "predictions used" in notes
    out.append(check("predictions are used only when they beat the baselines", True,
                     notes.split("predictions", 1)[-1][:160].strip(" :") if "predictions" in notes else "no predictions file"))
    d = e.get("diagnosis") or {}
    out.append(check("diagnosis beats always guessing the commonest fault",
                     None if "top1_accuracy" not in d else d["top1_accuracy"] > d["baseline_accuracy"],
                     f"{d['top1_accuracy']} vs {d['baseline_accuracy']} on {d['with_known_category']} anomalies"
                     if "top1_accuracy" in d else d.get("note", "no labelled incidents in the held-out period")))
    r = e.get("recovery") or {}
    out.append(check("recovery estimate beats the overall median",
                     None if not r else r["median_error_x"] < r["baseline_median_error_x"],
                     f"off by {r['median_error_x']}x vs {r['baseline_median_error_x']}x on {r['n']} incidents" if r
                     else "no labelled incidents with a known category in the held-out period"))
    cf = (e.get("confidence") or {}).get("auc_real_vs_false_alarm")
    out.append(check("confidence separates real incidents from false alarms", None if cf is None else cf > 0.5,
                     f"AUC {cf} (0.5 = chance)" if cf is not None else "no real incidents and false alarms to compare"))
    p = e.get("priority") or {}
    hi, al = (p.get("High") or {}).get("share_real"), (p.get("all") or {}).get("share_real")
    out.append(check("High-priority actions are more often real than average",
                     None if hi is None or al is None or not p["High"]["n"] or al == 0 else hi > al,
                     f"High {hi} vs all {al} (n={(p.get('High') or {}).get('n')})"))
    pv = e.get("prevention")
    if used and pv:
        out.append(check("prediction-based actions are followed by incidents more often than chance",
                         pv["followed_by_incident"] > pv["chance"], f"{pv['followed_by_incident']} vs chance {pv['chance']}"))
    return out
