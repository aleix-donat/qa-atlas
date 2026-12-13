# QA Atlas backend. Playwright's official image ships Chromium and its system libraries.
FROM mcr.microsoft.com/playwright/python:v1.49.0-noble
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
WORKDIR /srv/app
COPY requirements.txt .
RUN pip install --break-system-packages -r requirements.txt
COPY . .
RUN useradd --create-home --uid 10001 atlas && mkdir -p /data && chown -R atlas /data /srv/app
USER atlas
# Chromium cannot use its sandbox in an unprivileged container without extra capabilities.
# This is documented in SECURITY.md; the container itself is the isolation boundary.
ENV QA_ATLAS_DATA_DIR=/data QA_ATLAS_BROWSER_NO_SANDBOX=true
EXPOSE 8000
HEALTHCHECK --interval=15s --timeout=5s --retries=5 CMD python -c "import urllib.request;urllib.request.urlopen('http://127.0.0.1:8000/health')"
CMD ["sh", "-c", "alembic upgrade head && uvicorn app.main:app --host 0.0.0.0 --port 8000"]
