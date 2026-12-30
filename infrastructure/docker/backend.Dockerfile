# Production image for the FastAPI backend.
FROM python:3.12-slim AS base

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    FASTEMBED_CACHE_PATH=/app/.cache/fastembed \
    HF_HOME=/app/.cache/huggingface \
    # Fewer glibc malloc arenas: noticeably less memory for a threaded Python
    # server, which matters on 512 MB hosts.
    MALLOC_ARENA_MAX=2

WORKDIR /app

COPY backend/requirements.txt .
RUN pip install -r requirements.txt

COPY backend/ .

# The RAG models (full and int8) are part of the image, so a container -
# including one waking from sleep - never downloads them.
RUN python -m app.rag.download_models

# Run as an unprivileged user; uploads and the model cache are the only writable paths.
RUN useradd --create-home --uid 10001 nexus \
    && mkdir -p /app/app/uploads /app/.cache/huggingface \
    && chown -R nexus:nexus /app/app/uploads /app/.cache
USER nexus

EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=120s --retries=3 \
    CMD python -c "import os, urllib.request; urllib.request.urlopen(f'http://localhost:{os.environ.get(\"PORT\", \"8000\")}/api/v1/health')"

# Migrations run before the server starts, so a new image never serves an old
# schema. PORT is set by hosts such as Render; 8000 otherwise.
CMD ["sh", "-c", "alembic upgrade head && uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000} --workers ${WEB_CONCURRENCY:-2} --proxy-headers --forwarded-allow-ips='*'"]
