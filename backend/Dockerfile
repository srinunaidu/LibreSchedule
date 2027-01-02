# syntax=docker/dockerfile:1
# SPDX-License-Identifier: Apache-2.0
# LibreSchedule API image (used by `api` and one-shot `migrate` services).
# Multi-arch friendly: no --platform pinning; CI builds linux/amd64 + linux/arm64.

FROM python:3.12-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

# Backup/restore jobs need pg_dump/pg_restore/psql and zstd in the API/worker image.
RUN apt-get update \
    && apt-get install -y --no-install-recommends postgresql-client zstd \
    && rm -rf /var/lib/apt/lists/*

# Non-root runtime user.
RUN groupadd --system --gid 1001 libreschedule \
    && useradd --system --uid 1001 --gid libreschedule --create-home --home-dir /home/libreschedule libreschedule

COPY pyproject.toml ./
COPY libreschedule ./libreschedule
RUN pip install --no-cache-dir .

COPY alembic.ini ./
COPY migrations ./migrations

RUN mkdir -p /app/data /app/backups \
    && chown -R libreschedule:libreschedule /app/data /app/backups

USER libreschedule

EXPOSE 8000

# compose overrides the command for the one-shot `migrate` service.
CMD ["uvicorn", "libreschedule.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "2"]
