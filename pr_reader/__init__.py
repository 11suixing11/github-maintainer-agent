"""pr_reader - local, read-only GitHub pull request comprehension.

Understand what a pull request actually does - locally. `scan` explains
one PR on demand; `watch` probes for new PRs and runs a three-agent
pipeline (intent + changes in parallel, then a simplifier) on each new
one, archiving plain-language reports and serving a local web inbox.
Everything is read-only toward GitHub.
"""

__version__ = "0.3.0"


class PrReaderError(Exception):
    """A recoverable, user-facing error."""
