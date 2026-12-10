# Base image pinned to an exact version (never :latest or a moving tag like 3.12-slim).
FROM python:3.13.18-slim-trixie AS builder
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir --prefix=/install -r requirements.txt

FROM python:3.13.18-slim-trixie AS runtime
WORKDIR /app
# Install Debian security updates, remove pip (the running app does not need it, and an
# old pip in the image shows up in the image scan), create a non-root user.
# The build cache reuses this layer while the command text stays the same, so new
# security fixes are not picked up. Change the date below to force a fresh upgrade.
RUN echo "security updates: 2026-12-10" \
 && apt-get update && apt-get upgrade -y --no-install-recommends \
 && rm -rf /var/lib/apt/lists/* \
 && python -m pip uninstall -y pip \
 && groupadd -r appgroup && useradd -r -g appgroup -u 1000 appuser
COPY --from=builder /install /usr/local
# Copy only what the app needs (no tests, docs or .vibehub samples in the image).
COPY --chown=appuser:appgroup main.py ./
COPY --chown=appuser:appgroup app ./app
USER appuser
ENV PORT=8080 \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1
EXPOSE 8080
HEALTHCHECK --interval=30s --timeout=3s CMD python -c \
  "import os, urllib.request; urllib.request.urlopen(f'http://localhost:{os.environ.get(\"PORT\", \"8080\")}/healthz')"
# exec: uvicorn becomes PID 1 and receives SIGTERM directly, so it can finish open
# requests (up to 20 s) before the pod stops.
CMD ["sh", "-c", "exec uvicorn main:app --host 0.0.0.0 --port ${PORT:-8080} --timeout-graceful-shutdown 20"]
