# ---- Stage 1: build the React frontend --------------------------------------
FROM node:20-slim AS frontend

WORKDIR /build
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci

COPY frontend/ ./
# API_BASE resolves to '' in a production build, so the bundle calls the same
# origin it was served from — no backend URL is baked in.
RUN npm run build


# ---- Stage 2: python runtime -------------------------------------------------
FROM python:3.12-slim AS runtime

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1

# libgomp1 is required by XGBoost's OpenMP runtime; the slim image omits it.
RUN apt-get update \
    && apt-get install -y --no-install-recommends libgomp1 curl \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app/backend

COPY backend/requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY backend/ ./
COPY --from=frontend /build/dist /app/frontend/dist

# How the C allocator hands memory back.  Left alone, glibc raises the size above
# which a block gets a mapping of its own each time it frees a larger one, up to
# 32 MB, and gives heap memory back only once twice that is free at the end of a
# heap.  The arrays here are below that (~10 MB a feature matrix, ~2 MB a DEM
# block), so they end up in the heaps, and what is freed behind a longer-lived
# block stays with the process.  Setting either threshold stops the drift; these
# are glibc's own starting values.  Two heaps, not up to eight per core, for the
# same reason.  The trailing underscores belong to the names: without them the
# setting is ignored, silently.  Whether it works shows in /training/status,
# memory_mb.heap.held_free.
#
# After the pip install, so that a change here does not reinstall anything.
ENV MALLOC_ARENA_MAX=2 \
    MALLOC_MMAP_THRESHOLD_=131072 \
    MALLOC_TRIM_THRESHOLD_=131072

# Writable state lives here — mount a volume at /data so the trained model,
# training buffer and beacon history survive redeploys.
ENV THERMALSENSE_DATA_DIR=/data \
    STATIC_DIR=/app/frontend/dist
RUN mkdir -p /data/models /data/data

EXPOSE 8000

# Generous timeout on purpose: the app is single-process and predict() runs 50
# synchronous Monte Carlo passes over the grid, which blocks the event loop long
# enough on a burstable vCPU that a 5 s probe times out and the container is
# wrongly marked unhealthy while serving fine.
HEALTHCHECK --interval=30s --timeout=15s --start-period=90s --retries=5 \
    CMD curl -fsS http://localhost:8000/healthz || exit 1

# --workers 1 is mandatory, not a default: the APRS thread and the in-memory
# glider state are per-process, so a second worker would open a duplicate
# upstream connection and serve divergent data.
#
# --proxy-headers with --forwarded-allow-ips: Caddy terminates TLS, so without
# these every log line and any future rate limiting sees Caddy's container IP
# instead of the client's.  Trusting the header from any peer is only safe
# because port 8000 is never published to the host (docker-compose uses `expose`,
# not `ports`) — Caddy is the sole route in.  Publish the port and this becomes a
# spoofing vector; pin it to Caddy's address if that ever changes.
#
# --limit-concurrency is a backstop, not the main defence: PREDICT_CONCURRENCY
# already queues the expensive path.  This bounds everything else, so a flood of
# cheap requests returns 503 rather than accumulating buffers until the OOM
# killer picks a process on a 896 MB box.
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1", \
     "--proxy-headers", "--forwarded-allow-ips", "*", "--limit-concurrency", "64"]
