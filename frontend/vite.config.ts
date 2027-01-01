// SPDX-License-Identifier: Apache-2.0
import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

function normalizeBaseUrl(value: string): string {
  return value.replace(/\/+$/, "");
}

const env = (globalThis as unknown as { process?: { env?: Record<string, string | undefined> } }).process?.env ?? {};
const publicBaseUrl = normalizeBaseUrl(
  env.PUBLIC_BASE_URL || env.VITE_PUBLIC_BASE_URL || "https://openschedule.in",
);

function seoBaseUrlPlugin() {
  return {
    name: "seo-base-url",
    transformIndexHtml(html: string) {
      return html.replaceAll("%PUBLIC_BASE_URL%", publicBaseUrl);
    },
  };
}

// Dev server proxies the same routes Caddy proxies in compose (deploy/Caddyfile).
export default defineConfig({
  plugins: [react(), seoBaseUrlPlugin()],
  build: {
    rollupOptions: {
      output: {
        manualChunks(id) {
          if (!id.includes("node_modules")) {
            return undefined;
          }
          if (id.includes("@tanstack")) {
            return "vendor-query";
          }
          if (id.includes("react-router")) {
            return "vendor-router";
          }
          if (id.includes("react-dom") || id.includes("/react/")) {
            return "vendor-react";
          }
          return "vendor";
        },
      },
    },
  },
  server: {
    port: 5173,
    proxy: {
      "/api": "http://127.0.0.1:8000",
      "/healthz": "http://127.0.0.1:8000",
      "/readyz": "http://127.0.0.1:8000",
    },
  },
  test: {
    environment: "jsdom",
    setupFiles: "./src/test/setup.ts",
    include: ["src/**/*.test.{ts,tsx}"],
  },
});
