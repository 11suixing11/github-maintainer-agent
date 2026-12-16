"""pr_reader - GitHub pull request comprehension for CLI and hosted App use.

Understand what a pull request actually does - locally. `scan` explains
one PR on demand; `watch` probes for new PRs and runs a three-agent
pipeline (intent + changes in parallel, then a simplifier) on each new
one, archiving plain-language reports and serving a local web inbox.
The CLI and local inbox use read-only GitHub calls; the optional hosted App and Actions entry can publish one summary comment.
"""

__version__ = "0.3.0"


class PrReaderError(Exception):
    """A recoverable, user-facing error."""
