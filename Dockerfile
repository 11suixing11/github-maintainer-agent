FROM python:3.12-slim-bookworm

ARG CODEX_VERSION=0.177.4

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    VIRTUAL_ENV=/opt/venv \
    PATH="/opt/venv/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin" \
    HOME=/home/prreader \
    CODEX_HOME=/home/prreader/.codex

RUN apt-get update \
    && apt-get install -y --no-install-recommends ca-certificates curl gnupg adduser nodejs npm \
    && curl -fsSL https://cli.github.com/packages/githubcli-archive-keyring.gpg -o /usr/share/keyrings/githubcli-archive-keyring.gpg \
    && chmod go+r /usr/share/keyrings/githubcli-archive-keyring.gpg \
    && printf '%s\n' "deb [arch=$(dpkg --print-architecture) signed-by=/usr/share/keyrings/githubcli-archive-keyring.gpg] https://cli.github.com/packages stable main" > /etc/apt/sources.list.d/github-cli.list \
    && apt-get update \
    && apt-get install -y --no-install-recommends gh \
    && rm -rf /var/lib/apt/lists/*

RUN python -m venv /opt/venv

WORKDIR /opt/pr-reader
COPY pyproject.toml README.md LICENSE MANIFEST.in ./
COPY pr_reader ./pr_reader
COPY patchlyra ./patchlyra
RUN pip install --no-cache-dir ".[app]" \
    && npm install --global --no-fund --no-audit @openai/codex@${CODEX_VERSION}

RUN addgroup --system prreader \
    && adduser --system --ingroup prreader --home /home/prreader prreader \
    && mkdir -p /home/prreader/.codex /data /workspace \
    && chown -R prreader:prreader /home/prreader /data /workspace

COPY docker/entrypoint.sh /usr/local/bin/pr-reader-docker
RUN chmod 755 /usr/local/bin/pr-reader-docker

USER prreader
WORKDIR /workspace
EXPOSE 8787 8080
ENTRYPOINT ["pr-reader-docker"]
CMD ["watch"]
