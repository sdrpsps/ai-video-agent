import { fileURLToPath } from "node:url";
import react from "@vitejs/plugin-react";
import { defineConfig, loadEnv } from "vite";

const projectRoot = fileURLToPath(new URL("..", import.meta.url));

export default defineConfig(({ mode }) => {
  const settings = loadEnv(mode, projectRoot, "AGENT_SERVER_");
  const proxy = {
    "/agent-api": {
      target: settings.AGENT_SERVER_URL || "http://127.0.0.1:2024",
      changeOrigin: true,
      rewrite: (path: string) => path.replace(/^\/agent-api/, ""),
    },
  };

  return {
    plugins: [react()],
    define: {
      __AGENT_SERVER_GRAPH_ID__: JSON.stringify(
        settings.AGENT_SERVER_GRAPH_ID || "video_workflow",
      ),
    },
    server: { port: 5173, strictPort: true, proxy },
    preview: { port: 4173, strictPort: true, proxy },
  };
});
