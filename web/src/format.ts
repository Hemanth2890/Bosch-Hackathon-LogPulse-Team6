import type { Format, Verdict } from "./types";

const int = new Intl.NumberFormat("en-US");

export function fmt(v: number | string | null | undefined, f: Format = "number"): string {
  if (v === null || v === undefined || v === "") return "—";
  if (typeof v === "string") return v;
  if (!Number.isFinite(v)) return "—";
  switch (f) {
    case "pct": return `${(v * 100).toFixed(v * 100 >= 10 || v === 0 ? 1 : 2).replace(/\.0$/, "")}%`;
    case "pct100": return `${v.toFixed(1).replace(/\.0$/, "")}%`;
    case "int": return int.format(Math.round(v));
    case "ratio": return `${v.toFixed(2)}×`;
    case "minutes": return `${v.toFixed(v < 10 ? 1 : 0)} min`;
    case "seconds": return duration(v);
    case "text": return String(v);
    default:
      if (Math.abs(v) >= 1000) return int.format(Math.round(v));
      if (Math.abs(v) >= 1) return v.toFixed(2).replace(/\.?0+$/, "");
      return v.toFixed(Math.abs(v) < 0.1 ? 4 : 3).replace(/0+$/, "").replace(/\.$/, "");
  }
}

export function duration(s: number | null | undefined): string {
  if (s === null || s === undefined || !Number.isFinite(s)) return "—";
  if (s < 60) return `${Math.round(s)} s`;
  if (s < 5400) return `${Math.round(s / 60)} min`;
  if (s < 172800) return `${(s / 3600).toFixed(1).replace(/\.0$/, "")} h`;
  return `${(s / 86400).toFixed(1).replace(/\.0$/, "")} d`;
}

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

/** Log time is local to the system that wrote it: show it as written, never converted. */
export function ts(v: string | null | undefined, withSeconds = false): string {
  if (!v) return "—";
  const m = /^(\d{4})-(\d{2})-(\d{2})[T ](\d{2}):(\d{2}):?(\d{2})?/.exec(v);
  if (!m) return v;
  const [, y, mo, d, h, mi, s] = m;
  return `${Number(d)} ${MONTHS[Number(mo) - 1]} ${y}, ${h}:${mi}${withSeconds && s ? `:${s}` : ""}`;
}

export function shortDate(v: string | number): string {
  const s = typeof v === "number" ? new Date(v).toISOString() : v;
  const m = /^(\d{4})-(\d{2})-(\d{2})[T ](\d{2}):(\d{2})/.exec(s);
  if (!m) return String(v);
  return `${Number(m[3])} ${MONTHS[Number(m[2]) - 1]}`;
}

export function parseT(v: string): number {
  return Date.parse(v.endsWith("Z") ? v : `${v}Z`);
}

export function liftText(lift: number | null, verdict: Verdict, higherIsBetter: boolean): string {
  if (verdict === "info") return "no baseline";
  if (verdict === "missing") return "not scorable";
  if (lift === null) return verdict === "fail" ? "not better" : "better";
  if (verdict === "fail") return lift >= 0.995 ? "no better" : `${lift.toFixed(2)}× (worse)`;
  return `${lift >= 10 ? lift.toFixed(0) : lift.toFixed(2)}× ${higherIsBetter ? "baseline" : "better"}`;
}

export const VERDICT_LABEL: Record<Verdict, string> = {
  pass: "Beats baseline", weak: "Barely beats", fail: "Does not beat", info: "Reported", missing: "Not scorable",
};
