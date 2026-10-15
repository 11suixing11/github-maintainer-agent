"""pr_reader - local, read-only GitHub pull request comprehension.

Understand what a pull request actually does - locally. Fetch a PR's
metadata and diff with the GitHub CLI, ask the user's own Codex CLI
(read-only sandbox) to explain it, and print a plain report.
"""

__version__ = "0.1.0"


class PrReaderError(Exception):
    """A recoverable, user-facing error."""
