# syntax=docker/dockerfile:1
# Imagen de produccion de la API (Render Free, 512 MB). Contexto de build: apps/api
#   docker build -t erp-api apps/api
# Multi-etapa: el builder instala dependencias en un venv; la imagen final solo lleva el venv,
# las migraciones y las librerias de sistema de WeasyPrint (Pango/HarfBuzz/fuentes).

ARG PYTHON_IMAGE=python:3.13.18-slim-trixie

# ---------------------------------------------------------------- builder
FROM ${PYTHON_IMAGE} AS builder
ENV PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PYTHONDONTWRITEBYTECODE=1
RUN python -m venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH"
WORKDIR /build

# 1) Dependencias (capa cacheada mientras no cambie pyproject.toml)
COPY pyproject.toml ./
RUN python -c "import tomllib; print('\n'.join(tomllib.load(open('pyproject.toml','rb'))['project']['dependencies']))" > requirements.txt \
 && pip install -r requirements.txt

# 2) Codigo de la aplicacion (sin dependencias: ya estan instaladas)
COPY src ./src
RUN pip install --no-deps .

# ---------------------------------------------------------------- runtime
FROM ${PYTHON_IMAGE} AS runtime
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PATH="/opt/venv/bin:$PATH" \
    ENVIRONMENT=production \
    PORT=8000

# WeasyPrint (PDF): Pango + HarfBuzz (subset) + fontconfig y fuentes libres.
RUN apt-get update \
 && apt-get install -y --no-install-recommends \
      libpango-1.0-0 libpangoft2-1.0-0 libharfbuzz-subset0 \
      fontconfig fonts-dejavu-core fonts-liberation \
 && rm -rf /var/lib/apt/lists/*

RUN groupadd --system --gid 10001 app \
 && useradd --system --uid 10001 --gid app --no-create-home --shell /usr/sbin/nologin app

COPY --from=builder /opt/venv /opt/venv
WORKDIR /app
COPY --chown=app:app alembic.ini ./
COPY --chown=app:app migrations ./migrations
COPY --chown=app:app docker-entrypoint.sh /usr/local/bin/docker-entrypoint.sh
RUN chmod 0755 /usr/local/bin/docker-entrypoint.sh

USER app
EXPOSE 8000

# Render usa healthCheckPath (render.yaml); este HEALTHCHECK sirve para docker run / compose.
HEALTHCHECK --interval=30s --timeout=5s --start-period=60s --retries=3 \
  CMD ["python", "-c", "import os,sys,urllib.request; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:%s/api/v1/health' % os.environ.get('PORT','8000'), timeout=4).status == 200 else 1)"]

ENTRYPOINT ["docker-entrypoint.sh"]
