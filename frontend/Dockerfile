# syntax=docker/dockerfile:1
# SPDX-License-Identifier: Apache-2.0
# OpenSchedule web image: build the SPA with Node, prerender the public routes
# with Playwright Chromium, then serve the result from Caddy with /api/*,
# /healthz and /readyz reverse-proxied to the `api` service.
# Build context is the repository root so deploy/Caddyfile can be copied in.
# Multi-arch friendly: no --platform pinning; CI builds linux/amd64 + linux/arm64.

FROM node:22-bookworm-slim AS build

WORKDIR /app

# PUBLIC_BASE_URL is baked into HTML/SEO assets at build time (default: production).
ARG PUBLIC_BASE_URL=https://openschedule.in
ENV PUBLIC_BASE_URL=$PUBLIC_BASE_URL

# Prerendering runs during the image build so the runtime image ships real body
# HTML for crawlers and non-JS clients. Set SKIP_PRERENDER=1 only for an
# emergency fast build (search engines then receive the SPA shell only).
ARG SKIP_PRERENDER=0
ENV SKIP_PRERENDER=$SKIP_PRERENDER

# Optional privacy-friendly portal analytics (default OFF). These are build
# args because Vite exposes VITE_* variables in the static bundle.
ARG VITE_ANALYTICS_PROVIDER=
ENV VITE_ANALYTICS_PROVIDER=$VITE_ANALYTICS_PROVIDER
ARG VITE_ANALYTICS_SITE_ID=
ENV VITE_ANALYTICS_SITE_ID=$VITE_ANALYTICS_SITE_ID
ARG VITE_ANALYTICS_SRC=
ENV VITE_ANALYTICS_SRC=$VITE_ANALYTICS_SRC

COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci

# Chromium + OS dependencies are only needed in the build stage for prerender.
RUN npx playwright install --with-deps chromium

COPY frontend/tsconfig.json frontend/vite.config.ts frontend/eslint.config.js frontend/index.html ./
COPY frontend/public ./public
COPY frontend/scripts ./scripts
COPY frontend/src ./src

RUN npm run build

FROM caddy:2-alpine

COPY --from=build /app/dist /srv
COPY deploy/Caddyfile /etc/caddy/Caddyfile

EXPOSE 80

CMD ["caddy", "run", "--config", "/etc/caddy/Caddyfile", "--adapter", "caddyfile"]
