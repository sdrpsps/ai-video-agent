import { readFile, realpath, stat } from "node:fs/promises";
import type { IncomingMessage, ServerResponse } from "node:http";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import react from "@vitejs/plugin-react";
import { defineConfig, loadEnv, type Plugin } from "vite";

const projectRoot = fileURLToPath(new URL("..", import.meta.url));
const runsRoot = join(projectRoot, "var", "runs");

async function serveReviewAsset(
  request: IncomingMessage, response: ServerResponse, next: () => void,
) {
  const pathname = (request.url ?? "").split("?", 1)[0];
  if (!pathname.startsWith("/review-assets/")) {
    next();
    return;
  }
  const match = /^\/review-assets\/([0-9a-f]{32})\/(frame-0[1-4]\.png)$/.exec(pathname);
  if (!match || (request.method !== "GET" && request.method !== "HEAD")) {
    response.writeHead(404).end();
    return;
  }
  try {
    const file = join(await realpath(runsRoot), match[1], "review", match[2]);
    if (await realpath(file) !== file || !(await stat(file)).isFile()) {
      response.writeHead(404).end();
      return;
    }
    const image = await readFile(file);
    response.writeHead(200, {
      "Content-Type": "image/png",
      "Content-Length": image.length,
      "Cache-Control": "no-store",
      "X-Content-Type-Options": "nosniff",
    }).end(request.method === "HEAD" ? undefined : image);
  } catch {
    response.writeHead(404).end();
  }
}

const reviewAssets: Plugin = {
  name: "video-review-assets",
  configureServer(server) {
    server.middlewares.use(serveReviewAsset);
  },
  configurePreviewServer(server) {
    server.middlewares.use(serveReviewAsset);
  },
};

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
    plugins: [react(), reviewAssets],
    define: {
      __AGENT_SERVER_GRAPH_ID__: JSON.stringify(
        settings.AGENT_SERVER_GRAPH_ID || "video_workflow",
      ),
    },
    server: {
      port: 5173, strictPort: true, proxy,
      watch: { ignored: ["**/var/runs/**", "**/.langgraph_api/**"] },
    },
    preview: { port: 4173, strictPort: true, proxy },
  };
});
