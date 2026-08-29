# syntax=docker/dockerfile:1
# One origin: React static files + FastAPI /api in a single container.

FROM node:20-bookworm-slim AS frontend
WORKDIR /frontend
COPY frontend/package.json ./
# visual-edits is dev-only (craco skips it in production); omit to avoid Emergent CDN.
RUN node -e "const p=require('./package.json'); delete p.devDependencies['@emergentbase/visual-edits']; require('fs').writeFileSync('package.json', JSON.stringify(p,null,2));"
RUN npm install --legacy-peer-deps
COPY frontend/ ./
ENV CI=false
ENV GENERATE_SOURCEMAP=false
ENV REACT_APP_BACKEND_URL=
# Inline CI=false so Render/host CI=true cannot turn CRA warnings into errors.
RUN CI=false GENERATE_SOURCEMAP=false npm run build

FROM python:3.11-slim-bookworm
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends \
    ca-certificates \
    openssl \
    fonts-liberation \
    && update-ca-certificates \
    && rm -rf /var/lib/apt/lists/*
COPY backend/requirements.prod.txt /tmp/requirements.prod.txt
RUN pip install --no-cache-dir -r /tmp/requirements.prod.txt
COPY backend/ /app/backend/
COPY --from=frontend /frontend/build /app/frontend/build
ENV FRONTEND_BUILD_DIR=/app/frontend/build
ENV PYTHONUNBUFFERED=1
WORKDIR /app/backend
EXPOSE 8000
CMD ["sh", "-c", "exec uvicorn server:app --host 0.0.0.0 --port ${PORT:-8000}"]
