"""Multi-agent comprehension pipeline.

Three read-only Codex workers collaborate on one pull request:

1. Intent analyst   - reads metadata, body, and reviews (no diff).
2. Changes analyst  - reads the manifest and diff (no PR prose).
3. Simplifier       - merges both analyses into the final plain-language
                     report with a one-line summary.

The two analysts run in parallel; the simplifier runs after both. If an
analyst fails, the simplifier still runs with whatever view survived,
so a partial network hiccup degrades the report instead of losing it.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import sys
from typing import Any, Callable

from . import PrReaderError
from .codex import run_codex
from .prompt import (
    MAX_DIFF_LINES,
    build_changes_prompt,
    build_intent_prompt,
    build_simplify_prompt,
    extract_one_liner,
    truncate_diff,
)


def _safe_run(
    label: str,
    prompt: str,
    *,
    model: str | None,
    effort: str | None,
    timeout: int,
    runner: Callable[..., Any] | None,
) -> str:
    """Run one agent, returning empty output on failure (degradable)."""
    try:
        if runner is not None:
            return runner(label, prompt)
        return run_codex(prompt, model=model, effort=effort, timeout=timeout)
    except PrReaderError as exc:
        print(f"warning: {label} agent failed ({exc}); continuing without it", file=sys.stderr, flush=True)
        return ""


def run_pipeline(
    pr: dict[str, Any],
    diff: str,
    *,
    language: str = "zh",
    model: str | None = None,
    effort: str | None = None,
    timeout: int = 300,
    max_diff_lines: int = MAX_DIFF_LINES,
    runner: Callable[..., Any] | None = None,
) -> dict[str, Any]:
    """Run the three-agent pipeline and return the report plus metadata."""
    intent_prompt = build_intent_prompt(pr, language)
    changes_prompt = build_changes_prompt(pr, diff, max_diff_lines, language)

    with ThreadPoolExecutor(max_workers=2) as pool:
        intent_future = pool.submit(
            _safe_run, "intent", intent_prompt, model=model, effort=effort, timeout=timeout, runner=runner
        )
        changes_future = pool.submit(
            _safe_run, "changes", changes_prompt, model=model, effort=effort, timeout=timeout, runner=runner
        )
        intent_analysis = intent_future.result()
        changes_analysis = changes_future.result()

    if not intent_analysis and not changes_analysis:
        raise PrReaderError("both analyst agents failed; no basis for a report")

    simplify_prompt = build_simplify_prompt(pr, intent_analysis, changes_analysis, language)
    report = _safe_run("simplify", simplify_prompt, model=model, effort=effort, timeout=timeout, runner=runner)
    if not report:
        raise PrReaderError("simplifier agent failed; no report could be produced")

    warnings = []
    if truncate_diff(diff, max_diff_lines)[1]:
        warnings.append(
            f"Diff truncated after {max_diff_lines} lines; analysis is incomplete."
            if language == "en" else f"Diff 仅分析前 {max_diff_lines} 行，报告未覆盖全部改动。"
        )
    if int(pr.get("changedFiles") or 0) > len(pr.get("files") or []):
        warnings.append(
            "GitHub returned an incomplete file list."
            if language == "en" else "GitHub 返回的文件清单不完整。"
        )
    for label, analysis in (("intent", intent_analysis), ("changes", changes_analysis)):
        if not analysis:
            warnings.append(
                f"The {label} analyst was unavailable; this is a partial report."
                if language == "en" else f"{label} 分析未成功，本报告仅依据另一位分析员的结果。"
            )
    return {
        "report": report.strip(),
        "one_liner": extract_one_liner(report, language),
        "intent_analysis": intent_analysis.strip(),
        "changes_analysis": changes_analysis.strip(),
        "warnings": warnings,
    }
