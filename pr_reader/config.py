"""Configuration for watch mode.

watch needs a repository list and a poll interval; scan stays fully
flag-driven. The configuration is a local, git-ignored TOML file:

    [watch]
    interval_seconds = 60
    language = "zh"

    [[repositories]]
    name = "OWNER/REPOSITORY"
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from . import PrReaderError

DEFAULT_CONFIG_NAME = "config.toml"
DEFAULT_INTERVAL_SECONDS = 60


@dataclass
class WatchConfig:
    language: str = "zh"
    interval_seconds: int = DEFAULT_INTERVAL_SECONDS
    repositories: list[str] = field(default_factory=list)

    def repository_list(self) -> list[str]:
        entries: list[str] = []
        for name in self.repositories:
            clean = str(name).strip()
            if clean and clean not in entries:
                entries.append(clean)
        return entries


def load_watch_config(path: Path) -> WatchConfig:
    """Parse a watch configuration file with safe defaults."""
    if not path.exists():
        raise PrReaderError(
            f"configuration file not found: {path} (copy config.toml.example to config.toml and edit it)"
        )
    try:
        import tomllib
    except ImportError as exc:  # pragma: no cover - Python 3.10
        raise PrReaderError("watch mode requires Python 3.11+ (tomllib)") from exc
    try:
        with open(path, "rb") as handle:
            data = tomllib.load(handle)
    except OSError as exc:
        raise PrReaderError(f"cannot read configuration file {path}: {exc}") from exc
    except ValueError as exc:
        raise PrReaderError(f"invalid TOML in {path}: {exc}") from exc

    config = WatchConfig()
    watch = data.get("watch") or {}
    if not isinstance(watch, dict):
        raise PrReaderError(f"[watch] must be a table in {path}")
    config.language = str(watch.get("language", config.language))
    if config.language not in ("zh", "en"):
        raise PrReaderError(f"unsupported watch.language in {path}: {config.language}")
    interval = watch.get("interval_seconds", config.interval_seconds)
    try:
        config.interval_seconds = int(interval)
    except (TypeError, ValueError) as exc:
        raise PrReaderError(f"watch.interval_seconds must be an integer in {path}") from exc
    if config.interval_seconds < 10:
        raise PrReaderError(f"watch.interval_seconds must be >= 10 (got {config.interval_seconds})")

    repositories = data.get("repositories") or []
    if not isinstance(repositories, list):
        raise PrReaderError(f"[[repositories]] must be an array of tables in {path}")
    for entry in repositories:
        if isinstance(entry, dict):
            name = str(entry.get("name") or "").strip()
        else:
            name = str(entry).strip()
        if not name or "/" not in name:
            raise PrReaderError(f"repository entries in {path} must look like OWNER/REPOSITORY")
        config.repositories.append(name)
    if not config.repositories:
        raise PrReaderError(f"no [[repositories]] entries in {path}; watch has nothing to monitor")
    return config
