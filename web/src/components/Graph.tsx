import { useMemo, useState } from "react";
import type { Graph } from "../types";

// Layered layout: anomalies -> components -> locations / upstream dependencies / message types.
const COLUMN: Record<string, number> = { anomaly: 0, component: 1, location: 2, external: 2, template: 3 };
const COLOR: Record<string, string> = { anomaly: "#b42318", component: "#14181d", location: "#5a6470", external: "#ffffff", template: "#8a939d" };
const COLX = [112, 290, 480, 640];
const COL_LABEL = ["Anomalies", "Components", "Location / upstream", "Message types"];

export function EvidenceGraph({ g }: { g: Graph }) {
  const [hover, setHover] = useState<string | null>(null);
  const layout = useMemo(() => {
    const cols: Record<number, typeof g.nodes> = {};
    g.nodes.forEach((n) => { const c = COLUMN[n.kind] ?? 3; (cols[c] ??= []).push(n); });
    Object.values(cols).forEach((ns) => ns.sort((a, b) => (a.rank ?? 99) - (b.rank ?? 99) || a.label.localeCompare(b.label)));
    const maxRows = Math.max(...Object.values(cols).map((c) => c.length), 1);
    const W = 860, rowH = 34, H = Math.max(160, maxRows * rowH + 40);
    const colX = COLX;
    const pos: Record<string, { x: number; y: number }> = {};
    Object.entries(cols).forEach(([c, ns]) => {
      const top = (H - ns.length * rowH) / 2 + rowH / 2 + 10;
      ns.forEach((n, i) => { pos[n.id] = { x: colX[Number(c)], y: top + i * rowH }; });
    });
    return { W, H, pos, cols };
  }, [g]);
  const near = (id: string) => !hover || id === hover || g.edges.some((e) => (e.source === hover && e.target === id) || (e.target === hover && e.source === id));

  return (
    <svg className="graph" viewBox={`0 0 ${layout.W} ${layout.H}`} role="img" aria-label="Evidence graph">
      {Object.keys(layout.cols).map((c) => (
        <text key={c} x={COLX[Number(c)]} y={18} textAnchor="middle" fontSize="10" fontFamily="IBM Plex Mono" fill="#8a939d" letterSpacing="0.06em">{COL_LABEL[Number(c)].toUpperCase()}</text>
      ))}
      {g.edges.map((e, i) => {
        const a = layout.pos[e.source], b = layout.pos[e.target];
        if (!a || !b) return null;
        const on = !hover || e.source === hover || e.target === hover;
        const mx = (a.x + b.x) / 2;
        return <path key={i} d={`M${a.x},${a.y} C${mx},${a.y} ${mx},${b.y} ${b.x},${b.y}`} fill="none"
          stroke={e.type === "depends_on" ? "#8a939d" : "#39414a"} strokeDasharray={e.type === "depends_on" ? "4 3" : undefined}
          strokeOpacity={on ? 0.55 : 0.08} strokeWidth={e.share ? 1 + 2.5 * e.share : 1.2} />;
      })}
      {g.nodes.map((n) => {
        const p = layout.pos[n.id];
        if (!p) return null;
        const r = n.kind === "component" ? 7 + 7 * (n.score ?? 0) : 6;
        const fill = COLOR[n.kind] ?? "#8a939d";
        return (
          <g key={n.id} transform={`translate(${p.x},${p.y})`} opacity={near(n.id) ? 1 : 0.25}
            onMouseEnter={() => setHover(n.id)} onMouseLeave={() => setHover(null)} style={{ cursor: "default" }}>
            {n.kind === "anomaly" ? <rect x={-6} y={-6} width={12} height={12} fill={fill} transform="rotate(45)" />
              : <circle r={r} fill={fill} stroke={n.kind === "external" ? "#5a6470" : "none"} strokeDasharray={n.kind === "external" ? "2 2" : undefined} />}
            <text x={n.kind === "anomaly" ? -14 : r + 6} y={4} textAnchor={n.kind === "anomaly" ? "end" : "start"} fontSize="11"
              fontFamily="IBM Plex Mono" fill="#14181d">
              {n.label.length > 26 ? `${n.label.slice(0, 25)}…` : n.label}
              {n.rank === 1 ? " ★" : ""}
            </text>
            <title>{`${n.kind}: ${n.label}${n.score !== undefined ? ` (score ${n.score})` : ""}${n.role ? ` · ${n.role}` : ""}`}</title>
          </g>
        );
      })}
    </svg>
  );
}
