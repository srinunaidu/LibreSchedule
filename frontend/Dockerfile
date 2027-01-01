# syntax=docker/dockerfile:1
# SPDX-License-Identifier: Apache-2.0
# LibreSchedule web image: build the SPA with Node, serve it from Caddy with
# /api/*, /healthz and /readyz reverse-proxied to the `api` service.
# Build context is the repository root so deploy/Caddyfile can be copied in.
# Multi-arch friendly: no --platform pinning; CI builds linux/amd64 + linux/arm64.

FROM node:22-alpine AS build

WORKDIR /app

COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci

COPY frontend/tsconfig.json frontend/vite.config.ts frontend/eslint.config.js frontend/index.html ./
COPY frontend/public ./public
COPY frontend/src ./src

RUN npm run build

FROM caddy:2-alpine

COPY --from=build /app/dist /srv
COPY deploy/Caddyfile /etc/caddy/Caddyfile

EXPOSE 80

CMD ["caddy", "run", "--config", "/etc/caddy/Caddyfile", "--adapter", "caddyfile"]
