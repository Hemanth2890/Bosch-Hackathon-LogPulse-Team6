import { useEffect, useState } from "react";
import type { AgentReport, Graph, Index, LogLine, Overview, Row } from "./types";

// Everything comes from data/published (written by `python -m integration.reports`).
const cache = new Map<string, Promise<any>>();

export function load<T>(path: string): Promise<T> {
  if (!cache.has(path)) {
    const p = fetch(`/data/${path}`, { cache: "no-cache" }).then((r) => {
      if (!r.ok) throw new Error(`${path}: ${r.status} ${r.statusText}`);
      return r.json();
    });
    p.catch(() => cache.delete(path));
    cache.set(path, p);
  }
  return cache.get(path)!;
}

export const api = {
  index: () => load<Index>("index.json"),
  overview: (ds: string) => load<Overview>(`${ds}/overview.json`),
  report: (ds: string, agent: string) => load<AgentReport>(`${ds}/agents/${agent}.json`),
  findings: (ds: string, file: string) => load<Row[]>(`${ds}/${file}`),
  events: (ds: string) => load<Record<string, LogLine>>(`${ds}/events.json`),
  graph: (ds: string, id: string) =>
    load<Record<string, Graph>>(`${ds}/graphs.json`).then((all) => {
      if (!all[id]) throw new Error(`no evidence graph ${id}`);
      return all[id];
    }),
};

export interface Async<T> { data: T | undefined; error: string | undefined; loading: boolean }

export function useData<T>(fn: () => Promise<T> | null, deps: unknown[]): Async<T> {
  const [state, set] = useState<Async<T>>({ data: undefined, error: undefined, loading: true });
  useEffect(() => {
    let live = true;
    const p = fn();
    if (!p) {
      set({ data: undefined, error: undefined, loading: false });
      return;
    }
    set((s) => ({ ...s, loading: true, error: undefined }));
    p.then((data) => live && set({ data, error: undefined, loading: false }))
      .catch((e) => live && set({ data: undefined, error: String(e.message ?? e), loading: false }));
    return () => { live = false; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, deps);
  return state;
}

export function useReports(ds: string, ids: string[]) {
  return useData(() => Promise.all(ids.map((id) => api.report(ds, id).catch(() => null))), [ds, ids.join(",")]);
}
