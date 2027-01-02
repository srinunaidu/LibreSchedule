#!/usr/bin/env node
// SPDX-License-Identifier: Apache-2.0
/**
 * Generates sitemap.xml and robots.txt in dist/ using the configured public
 * base URL. Runs after `vite build` so the dist/ copies from public/ are
 * overwritten with the resolved base URL (default: https://openschedule.in).
 */
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const distDir = path.resolve(__dirname, "../dist");

function normalizeBaseUrl(value) {
  return String(value || "https://openschedule.in").replace(/\/+$/, "");
}

const baseUrl = normalizeBaseUrl(
  process.env.PUBLIC_BASE_URL || process.env.VITE_PUBLIC_BASE_URL || "https://openschedule.in",
);

const sitemap = `<?xml version="1.0" encoding="UTF-8"?>
<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
  <url>
    <loc>${baseUrl}/</loc>
    <changefreq>weekly</changefreq>
    <priority>1.0</priority>
  </url>
  <url>
    <loc>${baseUrl}/compare</loc>
    <changefreq>monthly</changefreq>
    <priority>0.7</priority>
  </url>
  <url>
    <loc>${baseUrl}/docs</loc>
    <changefreq>monthly</changefreq>
    <priority>0.7</priority>
  </url>
  <url>
    <loc>${baseUrl}/signup</loc>
    <changefreq>monthly</changefreq>
    <priority>0.4</priority>
  </url>
</urlset>
`;

const robots = `User-agent: *
Allow: /

Disallow: /api/
Disallow: /dashboard
Disallow: /my-schedule
Disallow: /my-availability
Disallow: /me/
Disallow: /associates
Disallow: /org/
Disallow: /holidays
Disallow: /demand
Disallow: /forecast
Disallow: /schedules
Disallow: /reports
Disallow: /insights
Disallow: /settings
Disallow: /time-off
Disallow: /audit-log
Disallow: /imports
Disallow: /system-status
Disallow: /users
Disallow: /admin/
Disallow: /setup
Disallow: /backups
Disallow: /home
Disallow: /change-password
Disallow: /signup/received/
Disallow: /403
Disallow: /404
Disallow: /500

Sitemap: ${baseUrl}/sitemap.xml
`;

if (!fs.existsSync(distDir)) {
  console.error(`[seo-assets] dist/ not found at ${distDir}`);
  process.exit(1);
}

fs.writeFileSync(path.join(distDir, "sitemap.xml"), sitemap, "utf-8");
fs.writeFileSync(path.join(distDir, "robots.txt"), robots, "utf-8");
console.log(`[seo-assets] wrote sitemap.xml and robots.txt for ${baseUrl}`);
