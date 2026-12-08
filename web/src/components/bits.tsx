import type { ReactNode } from "react";
import { fmt, VERDICT_LABEL } from "../format";
import type { Check, Kpi, Status, UnitTests, Verdict } from "../types";

export const VERDICTS: Verdict[] = ["pass", "weak", "fail", "info", "missing"];

export function VerdictPill({ v, label }: { v: Verdict; label?: string }) {
  return <span className={`pill v-${v}`}>{label ?? VERDICT_LABEL[v]}</span>;
}

const STATUS_LABEL: Record<Status, string> = { ok: "Ran", not_run: "No output yet", error: "Adapter error", planned: "Planned" };
export function StatusPill({ s }: { s: Status }) {
  return <span className={`pill s-${s}`}>{STATUS_LABEL[s]}</span>;
}

export function Severity({ v }: { v: string | null | undefined }) {
  if (!v) return <span className="muted">—</span>;
  return <span className={`sev sev-${v}`}><i />{v}</span>;
}

export function Kpis({ items }: { items: Kpi[] }) {
  if (!items.length) return null;
  return (
    <div className="kpis">
      {items.map((k) => (
        <div className="kpi" key={k.label}>
          <span className="eyebrow">{k.label}</span>
          <span className="v num">{fmt(k.value, k.format)}</span>
          {k.hint && <span className="h">{k.hint}</span>}
        </div>
      ))}
    </div>
  );
}

/** Stacked verdict bar: how many held-out tests pass / barely pass / fail / are only reported. */
export function VerdictBar({ counts }: { counts: Partial<Record<Verdict, number>> }) {
  const total = VERDICTS.reduce((s, k) => s + (counts[k] ?? 0), 0);
  if (!total) return <div className="vbar" />;
  return (
    <div className="vbar" role="img" aria-label={VERDICTS.map((k) => `${counts[k] ?? 0} ${k}`).join(", ")}>
      {VERDICTS.map((k) => (counts[k] ? <span key={k} className={k} style={{ width: `${(100 * counts[k]!) / total}%` }} /> : null))}
    </div>
  );
}

export function VerdictCounts({ counts }: { counts: Partial<Record<Verdict, number>> }) {
  const parts: [Verdict, string][] = [["pass", "beat"], ["weak", "barely"], ["fail", "miss"], ["info", "reported"], ["missing", "n/a"]];
  return (
    <div className="vcounts">
      {parts.filter(([k]) => counts[k]).map(([k, l]) => (
        <span key={k} style={{ color: k === "pass" ? "var(--pass)" : k === "fail" ? "var(--fail)" : k === "weak" ? "var(--weak)" : undefined }}>
          <b>{counts[k]}</b> {l}
        </span>
      ))}
    </div>
  );
}

export function Checks({ items }: { items: Check[] }) {
  if (!items.length) return <p className="muted small">No integrity checks reported.</p>;
  return (
    <div className="list">
      {items.map((c) => (
        <div key={c.name}>
          <span className={`mark ${c.status}`} title={c.status}>{c.status === "pass" ? "✓" : c.status === "warn" ? "!" : c.status === "unverified" ? "?" : "×"}</span>
          <span>
            <span>{c.name.split("`").map((p, i) => (i % 2 ? <code key={i} className="mono small">{p}</code> : p))}</span>
            {c.detail && <span className="d" style={{ display: "block" }}>{c.detail}</span>}
          </span>
        </div>
      ))}
    </div>
  );
}

export function PlaybookCounts({ s }: { s: { pass: number; fail: number; unverified: number } }) {
  return (
    <span className="pb-head">
      <span className="pb-count pass">{s.pass} pass</span>
      {s.fail > 0 && <span className="pb-count fail">{s.fail} fail</span>}
      {s.unverified > 0 && <span className="pb-count unverified">{s.unverified} unverified</span>}
    </span>
  );
}

export function Units({ u }: { u: UnitTests | null }) {
  if (!u) return <p className="muted small">Unit tests were not run for this publish. Publish with <code className="mono">--tests</code> to include them.</p>;
  const total = u.passed + u.failed + u.skipped;
  return (
    <div>
      <div className="ut-head">
        <span className="big num" style={{ color: u.failed ? "var(--fail)" : "var(--pass)" }}>{u.passed}/{total}</span>
        <span className="muted small">passed{u.failed ? `, ${u.failed} failed` : ""}{u.skipped ? `, ${u.skipped} skipped` : ""} · {u.files.length} file{u.files.length > 1 ? "s" : ""}</span>
      </div>
      <div className="cases">
        {u.cases.map((c) => (
          <div key={c.name} title={c.name}><span className={`dot ${c.outcome}`} /><span>{c.name.replace(/^test_/, "").replace(/_/g, " ")}</span></div>
        ))}
      </div>
    </div>
  );
}

export function Card({ title, sub, right, children, tight }: { title?: ReactNode; sub?: ReactNode; right?: ReactNode; children: ReactNode; tight?: boolean }) {
  return (
    <div className={`card${tight ? " tight" : ""}`}>
      {(title || right) && (
        <div className="card-title">
          <div>{title && <h3>{title}</h3>}{sub && <p>{sub}</p>}</div>
          {right}
        </div>
      )}
      {children}
    </div>
  );
}

export function Empty({ title, children }: { title: string; children?: ReactNode }) {
  return <div className="state"><h3>{title}</h3>{children && <p className="small">{children}</p>}</div>;
}

export function Loading({ h = 120 }: { h?: number }) {
  return <div className="skeleton" style={{ height: h }} aria-busy="true" />;
}

export function Notes({ items }: { items: string[] }) {
  if (!items.length) return null;
  return <div className="notes">{items.map((n) => <p key={n}>{n}</p>)}</div>;
}
