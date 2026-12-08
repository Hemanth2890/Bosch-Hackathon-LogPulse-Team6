import { useEffect, useMemo, useState } from "react";
import { api, useData } from "../api";
import { duration, fmt, ts } from "../format";
import type { Column, Findings as F, Row } from "../types";
import { Empty, Loading, Severity } from "./bits";
import { Drawer } from "./Drawer";

const PAGE = 25;

export function Cell({ c, v }: { c: Column; v: any }) {
  if (v === null || v === undefined || v === "") return <span className="muted">—</span>;
  switch (c.type) {
    case "severity": return <Severity v={v} />;
    case "level": return <span className={`sev sev-${v}`} style={{ fontWeight: 500 }}>{v}</span>;
    case "pct": return <span className="num mono">{fmt(Number(v), "pct")}</span>;
    case "number": return <span className="num mono">{fmt(Number(v), "number")}</span>;
    case "int": return <span className="num mono">{fmt(Number(v), "int")}</span>;
    case "datetime": return <span className="mono" style={{ whiteSpace: "nowrap" }}>{ts(v)}</span>;
    case "duration_s": return <span className="mono">{duration(Number(v))}</span>;
    case "mono": return <span className="mono">{String(v)}</span>;
    case "outcome": return <span className={String(v).startsWith("failure") ? "outcome-yes" : "outcome-no"}>{String(v)}</span>;
    case "approval": return <span className={`pill plain ${String(v).startsWith("needs") ? "v-weak" : "v-info"}`}>{String(v)}</span>;
    case "tags": return <span>{(Array.isArray(v) ? v : [v]).map((x: any) => <span className="tag" key={String(x)}>{String(x)}</span>)}</span>;
    case "causes":
      return (
        <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
          {(v as any[]).map((cz, i) => (
            <div className="cause" key={i}>
              <div className="top"><b>#{i + 1} {cz.component}</b><span>score {fmt(cz.score, "number")}</span></div>
              <span className="small">{cz.explanation}</span>
              {cz.factors && <div className="factors">{Object.entries(cz.factors).map(([k, x]) => <span key={k}>{k} {fmt(Number(x), "number")}</span>)}</div>}
            </div>
          ))}
        </div>
      );
    case "factors":
      return (
        <div className="bars" style={{ gap: 6 }}>
          {(v as any[]).map((f, i) => (
            <div className="row" key={i} style={{ gridTemplateColumns: "minmax(90px, 46%) 1fr 54px" }}>
              <span className="lab">{String(f.feature).startsWith("component_") ? `component ${String(f.feature).slice(10)}` : f.feature}</span>
              <span className="bar"><span style={{ width: `${Math.min(100, 25 * Number(f.contribution))}%` }} /></span>
              <span className="val">+{fmt(Number(f.contribution), "number")}</span>
            </div>
          ))}
        </div>
      );
    case "json": return <code className="mono small">{JSON.stringify(v)}</code>;
    default: return <span>{String(v)}</span>;
  }
}

function filterKey(f: F): Column | undefined {
  return f.columns.find((c) => c.type === "severity") ?? f.columns.find((c) => c.type === "level" || c.type === "outcome" || c.type === "approval");
}

export function FindingsTable({ ds, f }: { ds: string; f: F }) {
  const rows = useData(() => api.findings(ds, f.file), [ds, f.file]);
  const [q, setQ] = useState("");
  const [only, setOnly] = useState<string | null>(null);
  const [page, setPage] = useState(0);
  const [open, setOpen] = useState<Row | null>(null);
  const fk = filterKey(f);
  useEffect(() => { setPage(0); }, [q, only, ds, f.file]);
  useEffect(() => { setOpen(null); setQ(""); setOnly(null); }, [ds, f.file]);

  const values = useMemo(() => {
    if (!fk || !rows.data) return [];
    const seen = new Map<string, number>();
    rows.data.forEach((r) => { const k = String(r[fk.key] ?? "—"); seen.set(k, (seen.get(k) ?? 0) + 1); });
    const order = ["High", "Medium", "Low"];
    return [...seen.entries()].sort((a, b) => (order.indexOf(a[0]) + 10 * +(order.indexOf(a[0]) < 0)) - (order.indexOf(b[0]) + 10 * +(order.indexOf(b[0]) < 0)) || b[1] - a[1]);
  }, [rows.data, fk]);

  const shown = useMemo(() => {
    if (!rows.data) return [];
    const needle = q.trim().toLowerCase();
    return rows.data.filter((r) => (!only || !fk || String(r[fk.key] ?? "—") === only)
      && (!needle || JSON.stringify(r).toLowerCase().includes(needle)));
  }, [rows.data, q, only, fk]);

  if (rows.loading) return <Loading h={360} />;
  if (rows.error) return <Empty title="Could not load findings">{rows.error}</Empty>;
  const pages = Math.max(1, Math.ceil(shown.length / PAGE));
  const slice = shown.slice(page * PAGE, page * PAGE + PAGE);

  return (
    <div>
      <div className="toolbar">
        <input className="input" placeholder={`Search ${f.count.toLocaleString()} ${f.title.toLowerCase()}…`} value={q}
          onChange={(e) => setQ(e.target.value)} aria-label="Search findings" />
        {fk && values.length > 1 && values.length < 8 && (
          <div className="chips" role="group" aria-label={`Filter by ${fk.label}`}>
            <button className={`chip${only === null ? " on" : ""}`} onClick={() => setOnly(null)}>All</button>
            {values.map(([v, n]) => (
              <button key={v} className={`chip${only === v ? " on" : ""}`} onClick={() => setOnly(only === v ? null : v)}>{v} · {n}</button>
            ))}
          </div>
        )}
      </div>
      {shown.length === 0 ? <Empty title="Nothing matches">Try a different search.</Empty> : (
        <div className="table-wrap">
          <table>
            <thead><tr>{f.columns.map((c) => <th key={c.key} style={c.width ? { width: c.width } : undefined}>{c.label}</th>)}</tr></thead>
            <tbody>
              {slice.map((r) => (
                <tr key={r[f.id_key]} className={open && open[f.id_key] === r[f.id_key] ? "sel" : ""} onClick={() => setOpen(r)}
                  tabIndex={0} onKeyDown={(e) => e.key === "Enter" && setOpen(r)}>
                  {f.columns.map((c) => (
                    <td key={c.key} className={c.type === "text" && !c.width ? "wrap-text" : undefined}><Cell c={c} v={r[c.key]} /></td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <div className="pager">
        <span>{shown.length.toLocaleString()} shown{shown.length !== f.count ? ` of ${f.count.toLocaleString()}` : ""} · click a row for evidence</span>
        <span style={{ display: "flex", gap: 8, alignItems: "center" }}>
          <button onClick={() => setPage((p) => p - 1)} disabled={page === 0}>Prev</button>
          <span>{page + 1} / {pages}</span>
          <button onClick={() => setPage((p) => p + 1)} disabled={page >= pages - 1}>Next</button>
        </span>
      </div>
      {open && <Drawer ds={ds} f={f} row={open} onClose={() => setOpen(null)} />}
    </div>
  );
}
