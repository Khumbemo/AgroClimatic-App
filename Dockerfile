# AgroClimatic in a container:
#   docker build -t agroclimatic .
#   docker run -p 8501:8501 -v agro-data:/app/data agroclimatic
# then open http://localhost:8501 (or http://<this computer's IP>:8501 from a phone on the same Wi-Fi).
# Secrets (ADMIN_USERNAME, ADMIN_PASSWORD, DATABASE_URL, ...) are passed with -e or --env-file, never baked in.
ARG BASE_IMAGE=python:3.12-slim
FROM ${BASE_IMAGE}

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 \
    STREAMLIT_BROWSER_GATHER_USAGE_STATS=false MPLCONFIGDIR=/tmp/matplotlib
WORKDIR /app

COPY requirements.txt .
RUN pip install -r requirements.txt

COPY . .
# Run as an unprivileged user (uid 1000, as Hugging Face Spaces expects); records live in /app/data.
RUN useradd --uid 1000 --create-home app && mkdir -p /app/data && chown -R app /app/data
USER app
VOLUME /app/data

EXPOSE 8501
HEALTHCHECK --interval=30s --timeout=5s --start-period=30s \
  CMD python -c "import os, urllib.request; urllib.request.urlopen(f'http://localhost:{os.environ.get(\"PORT\", \"8501\")}/_stcore/health', timeout=4)"
# Hosts such as Render set PORT; locally it defaults to 8501.
CMD ["sh", "-c", "exec streamlit run app.py --server.port=${PORT:-8501} --server.address=0.0.0.0 --server.headless=true"]
