import { defineConfig, type Plugin } from "vite";
import react from "@vitejs/plugin-react";
import fs from "node:fs";
import path from "node:path";

// The app reads agent reports from /data/... In production nginx serves data/published there
// (see web/nginx.conf); in `npm run dev` this plugin serves the same folder from the repository.
const DATA_DIR = path.resolve(__dirname, process.env.LOGPULSE_DATA_DIR ?? "../data/published");

function publishedData(): Plugin {
  const serve = (req: any, res: any, next: any) => {
    if (!req.url?.startsWith("/data/")) return next();
    const rel = decodeURIComponent(req.url.slice("/data/".length).split("?")[0]);
    const file = path.join(DATA_DIR, rel);
    if (!file.startsWith(DATA_DIR) || !fs.existsSync(file) || fs.statSync(file).isDirectory()) {
      res.statusCode = 404;
      return res.end("not found");
    }
    res.setHeader("Content-Type", "application/json");
    res.setHeader("Cache-Control", "no-cache");
    fs.createReadStream(file).pipe(res);
  };
  return {
    name: "logpulse-published-data",
    configureServer: (s) => void s.middlewares.use(serve),
    configurePreviewServer: (s) => void s.middlewares.use(serve),
  };
}

export default defineConfig({
  plugins: [react(), publishedData()],
  server: { port: 5173, proxy: { "/api": "http://localhost:8000" } },   // LogPulse API in dev
  build: { chunkSizeWarningLimit: 900 },
});
