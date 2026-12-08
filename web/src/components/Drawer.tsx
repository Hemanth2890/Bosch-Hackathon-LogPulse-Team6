import { useEffect } from "react";
import { api, useData } from "../api";
import { ts } from "../format";
import type { Findings, Row } from "../types";
import { Loading } from "./bits";
import { Cell } from "./Findings";
import { EvidenceGraph } from "./Graph";

export function Drawer({ ds, f, row, onClose }: { ds: string; f: Findings; row: Row; onClose: () => void }) {
  useEffect(() => {
    const k = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", k);
    return () => window.removeEventListener("keydown", k);
  }, [onClose]);
  const ids: string[] = f.evidence_key ? (row[f.evidence_key] ?? []) : [];
  const events = useData(() => (ids.length ? api.events(ds) : null), [ds, ids.length > 0]);
  const gid = f.graph_key ? row[f.graph_key] : null;
  const graph = useData(() => (gid ? api.graph(ds, gid) : null), [ds, gid]);
  const timeline: any[] = f.timeline_key ? (row[f.timeline_key] ?? []) : [];
  const head = f.columns.filter((c) => c.key !== f.id_key && c.key !== f.title_key);

  return (
    <>
      <div className="scrim" onClick={onClose} />
      <aside className="drawer" role="dialog" aria-modal="true" aria-label={`${f.title} ${row[f.id_key]}`}>
        <header>
          <div className="row">
            <span className="eyebrow">{f.title.replace(/s$/, "")} · <span className="mono">{row[f.id_key]}</span></span>
            <button className="close" onClick={onClose} aria-label="Close">×</button>
          </div>
          {f.title_key && <h2>{row[f.title_key]}</h2>}
        </header>
        <div className="body">
          <dl className="fields">
            {[...head, ...f.fields].filter((c) => c.type !== "causes" && c.type !== "factors" && c.key !== f.title_key).map((c) => (
              <div key={c.key} style={{ display: "contents" }}>
                <dt>{c.label}</dt><dd><Cell c={c} v={row[c.key]} /></dd>
              </div>
            ))}
          </dl>
          {f.fields.filter((c) => c.type === "causes" || c.type === "factors").map((c) => (
            row[c.key]?.length ? <section key={c.key} className="section"><span className="eyebrow">{c.label}</span><Cell c={c} v={row[c.key]} /></section> : null
          ))}
          {timeline.length > 0 && (
            <section className="section">
              <span className="eyebrow">Timeline</span>
              <div className="timeline">
                {timeline.map((t, i) => (
                  <div className="tl" key={i}>
                    <span className="t">{ts(t.ts, true).replace(/^\d+ \w+ \d+, /, "")}<br />{ts(t.ts).split(",")[0]}</span>
                    <span className="rail"><i className={t.kind === "anomaly" ? "anomaly" : ""} /></span>
                    <div className="c">
                      <div className="k">{String(t.kind).replace(/_/g, " ")}{t.component ? ` · ${t.component}` : ""}{t.level ? ` · ${t.level}` : ""}</div>
                      <div>{t.text ?? t.template ?? t.anomaly_id}</div>
                      {t.where && <div className="mono small muted">{t.where}</div>}
                    </div>
                  </div>
                ))}
              </div>
            </section>
          )}
          {gid && (
            <section className="section">
              <span className="eyebrow">Evidence graph</span>
              {graph.loading ? <Loading h={260} /> : graph.data ? <EvidenceGraph g={graph.data} /> : <p className="muted small">Graph not published.</p>}
            </section>
          )}
          {ids.length > 0 && (
            <section className="section">
              <span className="eyebrow">Evidence · {ids.length} log line{ids.length > 1 ? "s" : ""}</span>
              {events.loading ? <Loading h={160} /> : (
                <div className="loglines">
                  {ids.map((id) => {
                    const e = events.data?.[id];
                    return (
                      <div className="logline" key={id}>
                        <div className="meta">
                          <b>{id}</b>
                          {e && <span>{ts(e.ts, true)}</span>}
                          {e?.level && <span className={`lvl-${e.level}`}>{e.level}</span>}
                          {e?.service && <span>{e.service}</span>}
                          {e?.host && <span>{e.host}</span>}
                        </div>
                        <code>{e ? (e.raw ?? e.message) : "log line not published"}</code>
                      </div>
                    );
                  })}
                </div>
              )}
            </section>
          )}
        </div>
      </aside>
    </>
  );
}
