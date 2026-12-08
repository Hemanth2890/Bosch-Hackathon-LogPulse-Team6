import { fmt, liftText } from "../format";
import type { Format, Test } from "../types";
import { VerdictPill } from "./bits";

/** The scale a bullet chart is drawn on: 0..1 for shares, 0..100 for %, otherwise up to the larger value. */
export function scaleMax(format: Format, a: number | null, b: number | null): number {
  if (format === "pct") return 1;
  if (format === "pct100") return 100;
  const m = Math.max(a ?? 0, b ?? 0);
  return m > 0 ? m * 1.15 : 1;
}

export function Bullet({ t }: { t: Test }) {
  if (t.value === null) return <div className="bullet"><div className="track" /></div>;
  const max = scaleMax(t.format, t.value, t.baseline);
  const pos = (x: number) => `${Math.min(100, Math.max(0, (100 * x) / max))}%`;
  const color = t.verdict === "fail" ? "var(--fail)" : t.verdict === "weak" ? "#d49a2a" : t.verdict === "pass" ? "var(--pass)" : "var(--ink-2)";
  const flip = t.baseline !== null && t.baseline / max > 0.7;
  return (
    <div className="bullet" role="img" aria-label={`${fmt(t.value, t.format)} vs ${fmt(t.baseline, t.format)}`}>
      <div className="track" />
      <div className="fill" style={{ width: pos(t.value), background: color }} />
      {t.baseline !== null && (
        <div className={`tick${flip ? " flip" : ""}`} style={{ left: `calc(${pos(t.baseline)} - 1px)` }} data-label="baseline" />
      )}
    </div>
  );
}

export function TestCard({ t }: { t: Test }) {
  return (
    <article className={`test t-${t.verdict}`}>
      <div className="top">
        <h3>{t.name}</h3>
        <VerdictPill v={t.verdict} />
      </div>
      <p className="q">{t.question}</p>
      <div className="vals">
        <span className="big num">{fmt(t.value, t.format)}</span>
        {t.baseline !== null ? (
          <span className="vs">vs <b>{fmt(t.baseline, t.format)}</b> {t.baseline_name ?? "baseline"}</span>
        ) : (
          <span className="vs">{t.verdict === "missing" ? "could not be measured" : "no baseline to compare with"}</span>
        )}
      </div>
      <Bullet t={t} />
      <div className="foot">
        <span>{liftText(t.lift, t.verdict, t.higher_is_better)}{!t.higher_is_better ? " · lower is better" : ""}</span>
        <span>{t.n !== null ? `n = ${fmt(t.n, "int")}` : ""}</span>
      </div>
      {t.note && <p className="q" style={{ fontSize: "0.78rem" }}>{t.note}</p>}
    </article>
  );
}
