# syntax=docker/dockerfile:1
FROM python:3.12-slim

LABEL org.opencontainers.image.title="Sync Markdown to Google Docs" \
      org.opencontainers.image.description="GitHub Action that syncs repository Markdown files into native Google Docs" \
      org.opencontainers.image.source="https://github.com/marmyshev/sync-markdown-to-google-docs-action" \
      org.opencontainers.image.licenses="MIT"

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

# `git` is required by the `only-changed` input, which shells out to `git diff`.
RUN apt-get update \
    && apt-get install -y --no-install-recommends git \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /action

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY src/ ./src/

ENV PYTHONPATH=/action/src

# GitHub Actions mounts the workspace and runs the container as root by default;
# staying root avoids permission errors when reading the checked-out repository.
ENTRYPOINT ["python", "-m", "sync_md_gdocs"]
