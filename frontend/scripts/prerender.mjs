#!/usr/bin/env node
// SPDX-License-Identifier: Apache-2.0
/**
 * Postbuild prerender: serves the built SPA locally, renders public routes
 * with Playwright, and writes the rendered HTML back into dist/ so crawlers
 * and non-JS clients see real content.
 *
 * Keeps the existing client-side app intact: the rendered HTML still includes
 * the JS bundles, so the SPA hydrates/mounts normally for JS users.
 */
import fs from "node:fs";
import http from "node:http";
import path from "node:path";
import { fileURLToPath } from "node:url";

import { chromium } from "@playwright/test";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const distDir = path.resolve(__dirname, "../dist");

const routes = [
  {
    route: "/",
    outFile: path.join(distDir, "index.html"),
    waitForText: "Run every shift with confidence",
  },
  {
    route: "/signin",
    outFile: path.join(distDir, "signin/index.html"),
    waitForText: "Sign in",
  },
  {
    route: "/signup",
    outFile: path.join(distDir, "signup/index.html"),
    waitForText: "Request access",
  },
  {
    route: "/compare",
    outFile: path.join(distDir, "compare/index.html"),
    waitForText: "OpenSchedule compared with spreadsheets and closed SaaS schedulers",
  },
  {
    route: "/docs",
    outFile: path.join(distDir, "docs/index.html"),
    waitForText: "Install, run and use OpenSchedule",
  },
];

const MIME = {
  ".css": "text/css; charset=utf-8",
  ".gif": "image/gif",
  ".html": "text/html; charset=utf-8",
  ".ico": "image/x-icon",
  ".jpg": "image/jpeg",
  ".jpeg": "image/jpeg",
  ".js": "text/javascript; charset=utf-8",
  ".json": "application/json; charset=utf-8",
  ".map": "application/json; charset=utf-8",
  ".png": "image/png",
  ".svg": "image/svg+xml",
  ".txt": "text/plain; charset=utf-8",
  ".webmanifest": "application/manifest+json; charset=utf-8",
  ".woff": "font/woff",
  ".woff2": "font/woff2",
  ".xml": "application/xml; charset=utf-8",
};

function safeResolve(urlPath) {
  const decoded = decodeURIComponent(urlPath.split("?")[0].split("#")[0]);
  const relative = decoded === "/" ? "/index.html" : decoded;
  const resolved = path.resolve(distDir, `.${relative}`);
  if (!resolved.startsWith(distDir + path.sep) && resolved !== distDir) {
    return null;
  }
  return resolved;
}

function serveFile(res, filePath) {
  const ext = path.extname(filePath).toLowerCase();
  const type = MIME[ext] ?? "application/octet-stream";
  const body = fs.readFileSync(filePath);
  res.writeHead(200, { "Content-Type": type, "Content-Length": body.length });
  res.end(body);
}

function startServer() {
  const server = http.createServer((req, res) => {
    const method = req.method ?? "GET";
    if (method !== "GET" && method !== "HEAD") {
      res.writeHead(405);
      res.end("Method Not Allowed");
      return;
    }

    const urlPath = (req.url ?? "/").split("?")[0];
    // API calls should fail cleanly during prerender (no backend running).
    if (urlPath.startsWith("/api/") || urlPath === "/healthz" || urlPath === "/readyz") {
      res.writeHead(404, { "Content-Type": "application/json; charset=utf-8" });
      res.end(JSON.stringify({ error: { code: "not_found", message: "prerender stub" } }));
      return;
    }

    const filePath = safeResolve(req.url ?? "/");
    if (!filePath) {
      res.writeHead(403);
      res.end("Forbidden");
      return;
    }

    // Serve existing static file.
    if (fs.existsSync(filePath) && fs.statSync(filePath).isFile()) {
      serveFile(res, filePath);
      return;
    }
    // Serve directory index.html if present.
    if (fs.existsSync(filePath) && fs.statSync(filePath).isDirectory()) {
      const index = path.join(filePath, "index.html");
      if (fs.existsSync(index)) {
        serveFile(res, index);
        return;
      }
    }

    // SPA fallback: client-side routes render from root index.html.
    const fallback = path.join(distDir, "index.html");
    if (fs.existsSync(fallback)) {
      serveFile(res, fallback);
      return;
    }

    res.writeHead(404);
    res.end("Not Found");
  });

  return new Promise((resolve, reject) => {
    server.on("error", reject);
    server.listen(0, "127.0.0.1", () => {
      const address = server.address();
      if (!address || typeof address === "string") {
        reject(new Error("Failed to bind prerender server"));
        return;
      }
      resolve({ server, port: address.port });
    });
  });
}

async function renderRoute(page, baseUrl, { route, waitForText }) {
  const url = `${baseUrl}${route}`;
  await page.goto(url, { waitUntil: "load", timeout: 30000 });

  // Wait for the real route content to render. Public pages that depend on
  // AuthProvider may briefly show a loader while /auth/me resolves (it will
  // 404 against this static server -> unauthenticated/error), so wait for text.
  await page.getByText(waitForText, { exact: false }).first().waitFor({
    state: "visible",
    timeout: 30000,
  });

  // Small settle window for React to finish committing.
  await page.waitForTimeout(100);

  const html = await page.content();
  if (!html.includes(waitForText)) {
    throw new Error(`Prerendered ${route} is missing expected text: ${waitForText}`);
  }
  return "<!doctype html>\n" + html.replace(/^<!doctype html>\s*/i, "");
}

async function main() {
  if (process.env.SKIP_PRERENDER === "1") {
    console.log("[prerender] skipped (SKIP_PRERENDER=1)");
    return;
  }

  if (!fs.existsSync(path.join(distDir, "index.html"))) {
    throw new Error(`dist/index.html not found at ${distDir}. Run vite build first.`);
  }

  const { server, port } = await startServer();
  const baseUrl = `http://127.0.0.1:${port}`;
  console.log(`[prerender] serving ${distDir} at ${baseUrl}`);

  let browser;
  try {
    browser = await chromium.launch({ headless: true });
  } catch (err) {
    // Keep builds working in environments without Playwright browsers (e.g.
    // minimal Docker builds). Production/SEO prerender should install browsers.
    console.warn("[prerender] WARNING: could not launch Chromium; skipping prerender.");
    console.warn("[prerender] Install browsers with: npx playwright install chromium");
    console.warn(String(err));
    await new Promise((resolve) => server.close(resolve));
    return;
  }
  const context = await browser.newContext({
    // Avoid leaking real cookies/storage between routes.
    locale: "en-US",
  });

  try {
    const rendered = [];
    for (const entry of routes) {
      const page = await context.newPage();
      try {
        const html = await renderRoute(page, baseUrl, entry);
        rendered.push({ ...entry, html });
        console.log(`[prerender] captured ${entry.route} (${html.length} bytes)`);
      } finally {
        await page.close();
      }
    }

    // Write after all captures so SPA fallback still sees original index.html.
    for (const { route, outFile, html, waitForText } of rendered) {
      fs.mkdirSync(path.dirname(outFile), { recursive: true });
      fs.writeFileSync(outFile, html, "utf-8");
      // Sanity check on disk.
      const written = fs.readFileSync(outFile, "utf-8");
      if (!written.includes(waitForText)) {
        throw new Error(`Written file for ${route} missing expected text`);
      }
      console.log(`[prerender] wrote ${path.relative(distDir, outFile)}`);
    }
  } finally {
    await context.close();
    await browser.close();
    await new Promise((resolve) => server.close(resolve));
  }

  console.log("[prerender] done");
}

main().catch((err) => {
  console.error("[prerender] failed:", err);
  process.exit(1);
});
