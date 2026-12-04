import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

// The browser always calls the API at /api on the same address as the page, and Vite forwards
// it to the backend. One port is enough (5173): no CORS and no public API port, which also makes
// it work as-is in GitHub Codespaces.
const apiTarget = process.env.API_PROXY_TARGET ?? "http://localhost:8000";

export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    // Codespaces serves the dev server from *.app.github.dev
    allowedHosts: [".app.github.dev"],
    proxy: {
      "/api": { target: apiTarget, changeOrigin: true, rewrite: (path) => path.replace(/^\/api/, "") },
    },
  },
});
