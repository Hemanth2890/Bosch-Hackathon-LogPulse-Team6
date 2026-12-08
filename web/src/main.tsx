import React from "react";
import ReactDOM from "react-dom/client";
import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import "@fontsource/oswald/500.css";
import "@fontsource/oswald/600.css";
import "@fontsource/ibm-plex-sans/400.css";
import "@fontsource/ibm-plex-sans/500.css";
import "@fontsource/ibm-plex-sans/600.css";
import "@fontsource/ibm-plex-mono/400.css";
import "@fontsource/ibm-plex-mono/500.css";
import "@fontsource/ibm-plex-mono/600.css";
import "./styles.css";
import { api, useData } from "./api";
import { Layout } from "./components/Layout";
import { Empty, Loading } from "./components/bits";
import { AgentPage } from "./pages/AgentPage";
import { Ask } from "./pages/Ask";
import { Home as HowItWorks } from "./pages/Home";
import { Live } from "./pages/Live";
import { Overview } from "./pages/Overview";
import { Validation } from "./pages/Validation";

function Home() {
  const idx = useData(() => api.index(), []);
  if (idx.loading) return <div className="wrap" style={{ paddingTop: 24 }}><Loading /></div>;
  const first = idx.data?.datasets[0]?.id;
  if (!first) return <div className="wrap" style={{ paddingTop: 24 }}><Empty title="No published agent reports">Run <code className="mono">python -m integration.reports --tests</code>.</Empty></div>;
  return <Navigate to={`/${first}`} replace />;
}

ReactDOM.createRoot(document.getElementById("root")!).render(
  <React.StrictMode>
    <BrowserRouter>
      <Routes>
        <Route path="/" element={<Home />} />
        <Route path="/:ds" element={<Layout />}>
          <Route index element={<HowItWorks />} />
          <Route path="live" element={<Live />} />
          <Route path="ask" element={<Ask />} />
          <Route path="report" element={<Overview />} />
          <Route path="agents/:agent" element={<AgentPage />} />
          <Route path="validation" element={<Validation />} />
        </Route>
      </Routes>
    </BrowserRouter>
  </React.StrictMode>,
);
