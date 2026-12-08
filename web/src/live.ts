// Client for the LogPulse API (backend/service.py): live replay through the orchestrator, and the Advisor.

export interface Preset { id: string; title: string; incident: string; start: string; end: string; story: string }
export interface Step {
  id: string; name: string; status: "waiting" | "running" | "ok" | "failed" | "skipped" | "reused";
  seconds?: number | null; headline?: string | null; note?: string | null; errors?: string[]; problems?: string[];
  definition_of_done?: Record<string, number> | null;
}
export interface Heatmap {
  id: string; title: string; subtitle: string; rows: string[]; cols: string[]; values: number[][];
  raw?: number[][]; counts?: number[][]; row_totals?: number[]; row_tags?: string[]; mark?: [number, number]; scale: string;
}
export interface Proof { name: string; value: number; baseline: number; baseline_name: string; verdict: string; lift: number; format: string }
export interface Explanation {
  incident: { id: string; start: string; end: string; severity: string; confidence: string; root_cause: string; where: string;
    score: number | null; explanation: string; also_check: string[] };
  anomalies: { id: string; severity: string; start: string; signal: string; explanation: string; why_severe: string[] }[];
  root_causes: { component: string; score: number; explanation: string }[];
  risk: { component?: string; peak_risk?: number; peak_level?: string; first_high_at?: string | null; lead_minutes?: number | null; note?: string };
  actions: { id: string; priority: string; action_type: string; action: string; approval_required: boolean; confidence: number;
    recovery_s: number | null; wrong_if: string }[];
  labelled_failure: { id: string; type: string; start: string } | null;
  reason_chain: { agent: string; text: string; ids: string[] }[];
  evidence_lines: { event_id: string; ts: string; level: string; service: string; host: string; message: string }[];
  heatmaps: Heatmap[];
}
export interface WindowView {
  activity: { t: string; lines: number; errors: number }[];
  anomalies: { id: string; start: string; end: string; severity: string; signal: string; explanation: string }[];
  risk: { t: string; risk: number }[]; risk_thresholds: { High?: number; Medium?: number };
  actions: { id: string; priority: string; action: string; incident: string | null; approval_required: boolean }[];
}
export interface ReplayResult { proof: Record<string, Proof>; incidents: { id: string; start: string; severity: string; confidence: string; root_cause: string; where: string }[];
  main: Explanation | null; window: WindowView }
export interface ReplayStatus {
  meta: { run_id: string; dataset: string; start: string; end: string; preset: string | null };
  status: string; stage: string; seconds: number | null; error: string | null; steps: Step[];
  orchestrator: { engine?: string; status?: string; definition_of_done?: { summary: Record<string, number> } | null };
  result?: ReplayResult | null;
}
export interface Bundle {
  plan: Record<string, string | null>; source: string; dataset: string; proof: Record<string, Proof>; found?: string;
  explanation?: Explanation; summary?: { counts: Record<string, any>; period: string[] | null; top_incidents: any[] };
  reports?: Record<string, { agent: string; role: string; tests: any[]; notes: string[] }>;
  docs?: { glossary: Record<string, string>; sections: { file: string; section: string; text: string }[] };
}
export interface AskResult { question: string; answer: string; evidence: Bundle; parsed_by: string; worded_by: string; notes: string[]; seconds: number }

async function j<T>(r: Response): Promise<T> {
  const body = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error((body as any).detail ?? `${r.status} ${r.statusText}`);
  return body as T;
}

export const live = {
  health: () => fetch("/api/health").then((r) => j<{ ok: boolean; llm: boolean; model: string | null; replay_running: boolean }>(r)),
  presets: () => fetch("/api/presets").then((r) => j<{ presets: Record<string, Preset[]> }>(r)),
  start: (dataset: string, preset: string) => fetch("/api/replay", { method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ dataset, preset }) }).then((r) => j<{ run_id: string }>(r)),
  status: (id: string) => fetch(`/api/replay/${id}`).then((r) => j<ReplayStatus>(r)),
  lines: (id: string, offset: number, limit = 400) => fetch(`/api/replay/${id}/lines?offset=${offset}&limit=${limit}`)
    .then((r) => j<{ total: number; pending?: boolean; lines: { event_id: string; ts: string; level: string; service: string; host: string; message: string }[] }>(r)),
  ask: (question: string, dataset: string, run_id?: string) => fetch("/api/ask", { method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ question, dataset, run_id }) }).then((r) => j<AskResult>(r)),
};

export const apiDown = (e: string) => /502|503|504|Failed to fetch|NetworkError|Bad Gateway/i.test(e);
