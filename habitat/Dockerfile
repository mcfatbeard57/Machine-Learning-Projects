# ---- 1. build the Three.js frontend (and fetch the animal models) ---------------------------
FROM node:22-slim AS web
WORKDIR /web
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
COPY scripts/fetch_models.mjs /tmp/fetch_models.mjs
# models are third-party assets, fetched at build time (stand-ins are used if this fails)
RUN node /tmp/fetch_models.mjs /web/public/models && npm run build

# ---- 2. Python API + MCP server serving the built frontend ---------------------------------
FROM python:3.13-slim
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    HABITAT_DATA_DIR=/data \
    HABITAT_CONFIG=/app/config/habitat.yaml \
    HABITAT_STATIC_DIR=/app/frontend/dist
WORKDIR /app/backend
COPY backend/requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY backend/habitat ./habitat
COPY config /app/config
COPY --from=web /web/dist /app/frontend/dist
RUN mkdir -p /data/imports
VOLUME ["/data"]
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/health', timeout=4)" || exit 1
CMD ["uvicorn", "habitat.api:app", "--host", "0.0.0.0", "--port", "8000"]
