# syntax=docker/dockerfile:1
FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    CAMPAIGN_DB_PATH=/data/pharos.sqlite3 \
    REDIS_URL=redis://redis:6379/0

WORKDIR /app

# Instala curl para healthcheck
RUN apt-get update && apt-get install -y --no-install-recommends curl \
    && rm -rf /var/lib/apt/lists/*

# Instala dependências Python com cache de buildkit, timeout estendido e retries resilientes
COPY requirements.txt .
RUN --mount=type=cache,target=/root/.cache/pip \
    pip install --upgrade pip && \
    pip install --default-timeout=120 --retries 10 --prefer-binary -r requirements.txt

# Copia código da aplicação
COPY app ./app

# Identificação imutável da build para validação pós-deploy em /health
# (declarada após COPY app para preservar o cache das camadas anteriores).
ARG PHAROS_BUILD_SHA=unknown
ENV PHAROS_BUILD_SHA=${PHAROS_BUILD_SHA}

# Garante o diretório de persistência para o SQLite
RUN mkdir -p /data

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=5s --retries=3 \
  CMD curl --fail --silent --show-error http://127.0.0.1:8000/health || exit 1

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
