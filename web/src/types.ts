// Mirrors integration/reports/contract.py (agent-report/1). The UI renders anything that follows it.

export type Verdict = "pass" | "weak" | "fail" | "info" | "missing";
export type Status = "ok" | "not_run" | "error" | "planned";
export type Format = "pct" | "pct100" | "int" | "number" | "ratio" | "minutes" | "seconds" | "text";

export interface Kpi { label: string; value: number | string | null; format: Format; hint?: string | null }

export interface Test {
  id: string; name: string; question: string;
  value: number | null; baseline: number | null; baseline_name: string | null;
  format: Format; higher_is_better: boolean; n: number | null;
  verdict: Verdict; lift: number | null; note: string | null;
}

export interface Check { name: string; status: "pass" | "warn" | "fail" | "unverified"; detail: string }

/** The agent's own definition-of-done checks, from playbooks/<agent>.md. */
export interface Playbook {
  file: string; source: string; checks: Check[];
  summary: { pass: number; fail: number; unverified: number };
}

export interface UnitTests {
  files: string[]; passed: number; failed: number; skipped: number; ran_at: string;
  cases: { name: string; outcome: "passed" | "failed" | "skipped"; seconds: number }[];
}

export interface Series { key: string; label: string; style: "line" | "area" | "bar" | "step"; axis: "left" | "right"; format: Format }
export interface TimeseriesVisual {
  kind: "timeseries"; id: string; title: string; subtitle?: string;
  points: Record<string, number | string>[]; series: Series[];
  markers: { t: string; label: string; tone: string }[];
  thresholds: { value: number; label: string; axis: string }[];
  bands: { from: string; to: string; label: string }[];
}
export interface BarRow { label: string; value: number | null; baseline?: number | null; tone?: string; note?: string }
export interface BarsVisual { kind: "bars"; id: string; title: string; subtitle?: string; format: Format; rows: BarRow[] }
export type Visual = TimeseriesVisual | BarsVisual;

export type ColumnType =
  | "text" | "mono" | "severity" | "level" | "pct" | "number" | "int" | "datetime" | "duration_s"
  | "tags" | "json" | "causes" | "factors" | "outcome" | "approval";
export interface Column { key: string; label: string; type: ColumnType; width?: number | null }

export interface Findings {
  title: string; count: number; file: string; id_key: string; title_key?: string;
  evidence_key?: string; graph_key?: string; timeline_key?: string;
  columns: Column[]; fields: Column[];
}

export interface AgentReport {
  contract: string; id: string; order: number; name: string; short: string; role: string;
  status: Status; error?: string | null; dataset: string; ran_at: string | null; seconds: number | null;
  kpis: Kpi[]; tests: Test[]; checks: Check[]; unit_tests: UnitTests | null;
  visuals: Visual[]; notes: string[]; findings: Findings | null;
  summary: Record<Verdict, number>;
  playbook?: Playbook | null;
}

export interface AgentMeta { id: string; order: number; name: string; short: string; role: string }
export interface DatasetMeta {
  id: string; name: string; domain: string; labels: string; published_at: string;
  agents: Record<string, { status: Status } & Record<Verdict, number>>;
}
export interface Index { contract: string; published_at: string; datasets: DatasetMeta[]; agents: AgentMeta[] }

export interface Overview {
  dataset: string; name: string; domain: string; labels: string;
  events: number | null; start: string | null; end: string | null; templates: number | null; window: string | null;
  levels: Record<string, number> | null; services: Record<string, number> | null;
  activity: { freq: string; points: { t: string; events: number; errors: number; warnings: number; error_rate: number }[] } | null;
  incidents: { id: string; start: string; end: string; type: string | null }[];
}

export interface LogLine {
  ts: string | null; level: string | null; service: string | null; component: string | null;
  host: string | null; template: string | null; message: string | null; raw: string | null;
}

export interface Graph {
  nodes: { id: string; kind: string; label: string; score?: number; rank?: number; level?: string; role?: string }[];
  edges: { source: string; target: string; type: string; share?: number }[];
}

export type Row = Record<string, any>;
