import { NavLink, Outlet, useNavigate, useParams, useLocation } from "react-router-dom";
import { api, useData } from "../api";
import { Empty, Loading } from "./bits";

export function Logo() {
  return (
    <svg width="26" height="26" viewBox="0 0 32 32" aria-hidden="true">
      <rect width="32" height="32" rx="4" fill="#ffffff" fillOpacity="0.06" />
      <path d="M3 18h6l3-8 5 14 3-6h9" fill="none" stroke="#FF6A00" strokeWidth="2.6" strokeLinecap="square" />
    </svg>
  );
}

export function Layout() {
  const { ds = "" } = useParams();
  const idx = useData(() => api.index(), []);
  const nav = useNavigate();
  const loc = useLocation();
  const datasets = idx.data?.datasets ?? [];
  const agents = (idx.data?.agents ?? []).filter((a) => {
    const s = datasets.find((d) => d.id === ds)?.agents[a.id]?.status;
    return s && s !== "planned";
  });
  const switchTo = (id: string) => nav(loc.pathname.replace(/^\/[^/]+/, `/${id}`));
  const cls = ({ isActive }: { isActive: boolean }) => (isActive ? "active" : "");
  const inReport = /^\/[^/]+\/(report|agents|validation)/.test(loc.pathname);

  return (
    <>
      <header className="topbar">
        <div className="wrap">
          <NavLink to={`/${ds}`} className="brand" aria-label="LogPulse home"><Logo /><b>LogPulse</b></NavLink>
          <nav className="nav" aria-label="Main">
            <NavLink to={`/${ds}`} end className={cls}>How it works</NavLink>
            <NavLink to={`/${ds}/live`} className={cls}>Live demo</NavLink>
            <NavLink to={`/${ds}/ask`} className={cls}>Ask</NavLink>
            <span className="sep" />
            <NavLink to={`/${ds}/report`} className={() => (inReport ? "active" : "")}>Full report</NavLink>
          </nav>
          {datasets.length > 1 && (
            <div className="seg" role="group" aria-label="Dataset">
              {datasets.map((d) => (
                <button key={d.id} className={d.id === ds ? "on" : ""} onClick={() => switchTo(d.id)} aria-pressed={d.id === ds}>{d.name}</button>
              ))}
            </div>
          )}
        </div>
        {inReport && (
          <div className="subbar"><div className="wrap">
            <span className="eyebrow">Full report</span>
            <NavLink to={`/${ds}/report`} end className={cls}>Overview</NavLink>
            {agents.map((a) => {
              const s = datasets.find((d) => d.id === ds)?.agents[a.id];
              const judged = s ? s.pass + s.weak + s.fail : 0;
              return (
                <NavLink key={a.id} to={`/${ds}/agents/${a.id}`} className={cls}>
                  {a.short}
                  {judged > 0 && <span className="count" title="held-out tests that beat their baseline">{s!.pass}/{judged}</span>}
                </NavLink>
              );
            })}
            <NavLink to={`/${ds}/validation`} className={cls}>Test results</NavLink>
          </div></div>
        )}
      </header>
      <main>
        <div className="wrap">
          {idx.loading ? <Loading h={300} /> : idx.error ? (
            <Empty title="No published agent reports">
              Run the agents, then <code className="mono">python -m integration.reports --tests</code>. ({idx.error})
            </Empty>
          ) : !datasets.some((d) => d.id === ds) ? (
            <Empty title={`Unknown dataset “${ds}”`}>Published: {datasets.map((d) => d.name).join(", ")}</Empty>
          ) : <Outlet context={idx.data} />}
        </div>
      </main>
    </>
  );
}
