#!/bin/sh
set -eu

case "${1:-}" in
    app)
        exec pr-reader app
        ;;
    auth-codex)
        shift
        exec codex login --device-auth "$@"
        ;;
    auth-github)
        exec gh auth status
        ;;
    doctor)
        shift
        exec pr-reader doctor "$@"
        ;;
esac

if [ "${1:-}" = "watch" ]; then
    if [ -z "${PR_READER_REPOSITORIES:-}" ]; then
        printf '%s\n' 'Set PR_READER_REPOSITORIES in .env (comma-separated OWNER/REPOSITORY values).' >&2
        exit 2
    fi
    if [ -z "${GH_TOKEN:-}" ]; then
        printf '%s\n' 'Set GH_TOKEN in .env to a fine-grained token with Pull requests: Read-only.' >&2
        exit 2
    fi
    if ! gh auth status >/dev/null 2>&1; then
        printf '%s\n' 'GitHub authentication failed; check the fine-grained GH_TOKEN in .env.' >&2
        exit 2
    fi
    if ! codex login status >/dev/null 2>&1; then
        printf '%s\n' 'Codex is not signed in. Run: docker compose run --rm -it pr-reader auth-codex' >&2
        exit 2
    fi
    python - <<'PY'
import json
import os
from pathlib import Path

from pr_reader.targets import validate_repository

raw_repositories = os.environ['PR_READER_REPOSITORIES']
repositories = []
for value in raw_repositories.split(','):
    repository = validate_repository(value)
    if repository not in repositories:
        repositories.append(repository)
if not repositories:
    raise SystemExit('Set at least one GitHub repository to monitor.')
language = os.environ.get('PR_READER_LANGUAGE', 'zh')
if language not in ('zh', 'en'):
    raise SystemExit('PR_READER_LANGUAGE must be zh or en.')
interval = int(os.environ.get('PR_READER_INTERVAL_SECONDS', '300'))
if interval < 10:
    raise SystemExit('PR_READER_INTERVAL_SECONDS must be at least 10.')
max_per_cycle = int(os.environ.get('PR_READER_MAX_PER_CYCLE', '1'))
if max_per_cycle < 1:
    raise SystemExit('PR_READER_MAX_PER_CYCLE must be positive.')
lines = ['[watch]', f'interval_seconds = {interval}', f'language = {json.dumps(language)}', '']
for repository in repositories:
    lines.extend(['[[repositories]]', f'name = {json.dumps(repository)}', ''])
Path('/tmp/pr-reader-config.toml').write_text('\n'.join(lines), encoding='utf-8')
PY
    set -- "$@" --config /tmp/pr-reader-config.toml --root /data --serve --host 0.0.0.0 --port "${PR_READER_PORT:-8787}" --max-per-cycle "${PR_READER_MAX_PER_CYCLE:-1}"
fi

exec pr-reader "$@"
