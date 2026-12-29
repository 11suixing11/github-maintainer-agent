"""Patchlyra's public identity; the existing engine remains import compatible."""

from pr_reader import PrReaderError, __version__

PatchlyraError = PrReaderError

__all__ = ["PatchlyraError", "PrReaderError", "__version__"]
