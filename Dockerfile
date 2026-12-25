# syntax=docker/dockerfile:1

FROM node:22-bookworm-slim AS client-build
WORKDIR /app/client
COPY client/package.json client/package-lock.json ./
RUN npm ci
COPY client/ ./
RUN npm run build

FROM python:3.11-slim AS runtime

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    HOST=0.0.0.0 \
    PORT=8787

WORKDIR /app

RUN apt-get update \
    && apt-get install -y --no-install-recommends ca-certificates \
    && rm -rf /var/lib/apt/lists/*

COPY backend/requirements.txt backend/requirements-sar.txt ./backend/
RUN python -m pip install --upgrade pip \
    && python -m pip install -r backend/requirements.txt \
    && python -m pip install -r backend/requirements-sar.txt

COPY backend/ ./backend/
COPY --from=client-build /app/client/dist ./client/dist

RUN groupadd --gid 10001 floodguard \
    && useradd --uid 10001 --gid floodguard --create-home --shell /usr/sbin/nologin floodguard \
    && mkdir -p /app/backend/.cache \
    && chown -R floodguard:floodguard /app

USER 10001:10001
EXPOSE 8787

CMD ["python", "backend/server.py"]
