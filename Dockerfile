# Multi-stage Dockerfile for TideProof (FastAPI + built React SPA + persistent SQLite/uploads)
FROM node:22-slim AS frontend-builder
WORKDIR /app/frontend
COPY frontend/package*.json ./
RUN npm ci
COPY frontend/ ./
ARG VITE_API_BASE_URL=
ARG VITE_ENABLE_DEMO_ACCOUNTS=false
ENV VITE_API_BASE_URL=${VITE_API_BASE_URL}
ENV VITE_ENABLE_DEMO_ACCOUNTS=${VITE_ENABLE_DEMO_ACCOUNTS}
RUN npm run build

FROM python:3.12-slim
WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    TIDEPROOF_ENV=production \
    TIDEPROOF_SERVE_FRONTEND=true \
    TIDEPROOF_DB_PATH=/data/tideproof.db \
    TIDEPROOF_UPLOAD_DIR=/data/uploads

COPY backend/requirements.txt ./backend/requirements.txt
RUN pip install --no-cache-dir -r backend/requirements.txt

COPY backend/ ./backend/
COPY --from=frontend-builder /app/frontend/dist ./frontend/dist

RUN mkdir -p /data/uploads
VOLUME ["/data"]
EXPOSE 8000

CMD ["sh", "-c", "uvicorn backend.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
