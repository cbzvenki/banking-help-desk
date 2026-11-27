# ---- 1. build the React front end ----
FROM node:22-alpine AS ui
WORKDIR /ui
COPY frontend/package.json frontend/package-lock.json* ./
RUN npm ci --no-audit --no-fund || npm install --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

# ---- 2. Python API + agent ----
FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 HOST=0.0.0.0 PORT=8765 STATE_DIR=/app/.state
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app.py ./
COPY helpdesk/ helpdesk/
COPY eval/ eval/
COPY certs/ certs/
COPY data/ data/
COPY --from=ui /ui/dist frontend/dist
RUN useradd -m helpdesk && mkdir -p /app/.state && chown -R helpdesk /app
USER helpdesk
# warm the corpus cache at build time so the container starts fast
RUN python -c "from helpdesk.config import settings; from helpdesk.corpus import Corpus; Corpus(settings.pdf_dir, settings.state_dir)"
EXPOSE 8765
HEALTHCHECK --interval=30s --timeout=5s CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8765/api/status')"
CMD ["python", "app.py", "--no-browser"]
