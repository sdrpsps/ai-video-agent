import { open, readFile, realpath, stat } from "node:fs/promises";
import type { IncomingMessage, ServerResponse } from "node:http";
import { join } from "node:path";
import { pipeline } from "node:stream/promises";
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

function videoRange(header: string, size: number): { start: number; end: number } | undefined {
  const match = /^bytes=(\d*)-(\d*)$/.exec(header);
  if (!match || (!match[1] && !match[2])) return;
  const first = Number(match[1]);
  const last = Number(match[2]);
  if (!Number.isSafeInteger(first) || !Number.isSafeInteger(last)) return;
  const start = match[1] ? first : Math.max(size - last, 0);
  const end = match[1] && match[2] ? Math.min(last, size - 1) : size - 1;
  if (start <= end && start < size) return { start, end };
}

async function serveFinalAsset(
  request: IncomingMessage, response: ServerResponse, next: () => void,
) {
  const pathname = (request.url ?? "").split("?", 1)[0];
  if (!pathname.startsWith("/final-assets/")) {
    next();
    return;
  }
  const match = /^\/final-assets\/([0-9a-f]{32})\/final\.mp4$/.exec(pathname);
  if (!match || (request.method !== "GET" && request.method !== "HEAD")) {
    response.writeHead(404).end();
    return;
  }
  try {
    const target = join(await realpath(runsRoot), match[1], "video-project", "output", "final.mp4");
    if (await realpath(target) !== target || !(await stat(target)).isFile()) {
      response.writeHead(404).end();
      return;
    }
    const file = await open(target, "r");
    try {
      const { size } = await file.stat();
      if (!size) {
        response.writeHead(404).end();
        return;
      }
      const header = request.headers.range;
      const range = header ? videoRange(header, size) : undefined;
      if (header && !range) {
        response.writeHead(416, { "Content-Range": `bytes */${size}`, "Accept-Ranges": "bytes" }).end();
        return;
      }
      response.writeHead(range ? 206 : 200, {
        "Content-Type": "video/mp4",
        "Content-Length": range ? range.end - range.start + 1 : size,
        "Cache-Control": "no-store",
        "Accept-Ranges": "bytes",
        "X-Content-Type-Options": "nosniff",
        ...(range && { "Content-Range": `bytes ${range.start}-${range.end}/${size}` }),
      });
      if (request.method === "HEAD") {
        response.end();
      } else {
        await pipeline(file.createReadStream({ ...range, autoClose: false }), response);
      }
    } finally {
      await file.close();
    }
  } catch {
    if (response.headersSent) response.destroy();
    else response.writeHead(404).end();
  }
}

const runAssets: Plugin = {
  name: "video-run-assets",
  configureServer(server) {
    server.middlewares.use(serveReviewAsset);
    server.middlewares.use(serveFinalAsset);
  },
  configurePreviewServer(server) {
    server.middlewares.use(serveReviewAsset);
    server.middlewares.use(serveFinalAsset);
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
    plugins: [react(), runAssets],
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
