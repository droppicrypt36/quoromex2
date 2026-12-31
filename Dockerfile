# QUOROMEX 2.0 backend + dashboard.
FROM python:3.12-slim AS base

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

# libxrender/libxext are RDKit runtime dependencies.
RUN apt-get update && apt-get install -y --no-install-recommends \
      build-essential curl libxrender1 libxext6 \
    && rm -rf /var/lib/apt/lists/*

COPY backend/requirements.txt backend/requirements.txt
RUN pip install -r backend/requirements.txt

COPY backend/ backend/
COPY frontend/ frontend/

WORKDIR /app/backend

# Runs as a non-root user; the SQLite fallback needs a writable project root.
RUN useradd --create-home --uid 10001 quoromex && chown -R quoromex:quoromex /app
USER quoromex

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
  CMD curl -fsS http://localhost:8000/api/v1/health || exit 1

CMD ["uvicorn", "quoromex.main:app", "--host", "0.0.0.0", "--port", "8000"]
