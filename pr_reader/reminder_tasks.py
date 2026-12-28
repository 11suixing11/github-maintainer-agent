"""Independent decisions for one pull request. Only identical tasks share a list row."""
from __future__ import annotations

import hashlib
import json
from pathlib import PurePosixPath
import re

from .reminder_actions import check_status, dependency_subject
from .reminder_evidence import Failure, LockMismatch, tip


def digest(*values) -> str:
    return hashlib.sha256(json.dumps(values, sort_keys=True).encode()).hexdigest()[:24]


def _task(pr: dict, base: dict, kind: str, group, change, action: str, reason: str, step: str,
          *, target="conversation", related=None, checks=None) -> dict:
    scope = (base["repo"].casefold(), pr.get("baseRefName"), kind, group)
    guide = dict(action=action, reason=reason, step=step, target=target, related=related,
                 checks=checks or check_status(pr)[1])
    event = "" if kind == "upstream" else digest(scope, base["head"], change)
    return dict(base, id=base["id"] + ":" + kind, kind=kind, detail=reason, guide=guide,
                group=digest(scope), event=event)


def _unchecked(body: str) -> tuple[str, ...]:
    # Exclude quoted examples, fenced snippets and HTML template instructions.
    body = re.sub(r"<!--.*?(?:-->|\Z)", "", body, flags=re.S)
    lines, fence = [], ""
    for line in body.splitlines():
        if marker := re.match(r"^ {0,3}([~]{3,}|[\x60]{3,})", line):
            if not fence:
                fence = marker[1]
            elif marker[1].startswith(fence):
                fence = ""
        elif not fence:
            lines.append(line.rstrip())
    checklist = "\n".join(lines)
    boxes = re.findall(r"^ {0,3}[-*+] +\[ \] +(.+)$", checklist, re.M)
    pending = set()
    for item in boxes:
        if re.fullmatch(r"I reviewed and understand every submitted change\.?", item, re.I):
            pending.add("all")
        if (re.fullmatch(r"I reviewed and understand the AI-assisted changes and can explain and maintain them\.?", item, re.I)
                and re.search(r"^#{1,6} +AI Assistance\s.*?^ {0,3}[-*+] +\[x\] +Yes\b", checklist, re.I | re.M | re.S)
                and not re.search(r"^ {0,3}[-*+] +\[x\] +No\b", checklist, re.I | re.M)):
            pending.add("ai")
    return tuple(sorted(pending))


def _review_focus(pr: dict) -> str:
    paths = [f["path"] for f in (pr.get("files") or {}).get("nodes", []) if f and f.get("path")]
    for pattern, focus in (
        ("arrow-scale", "分开调整两端箭头，撤销再重做，刷新后核对比例。"),
        ("markdown-preview", "切换预览和编辑，核对原文与对齐方式是否保留。"),
        ("shape-library", "插入组合图形，修改其中一项，核对其他图形是否受影响。"),
    ):
        if any(pattern in p.lower() for p in paths):
            return focus
    filename = next((PurePosixPath(p).name for p in paths if not p.endswith((".lock", "-lock.json", ".md"))), "")
    if filename and len(filename) <= 26 and filename.isprintable():
        return f"从 {filename} 开始，对照差异和测试。"
    return "逐项对照文件差异、测试结果和 PR 描述。"


def confirmation(pr: dict, base: dict) -> dict | None:
    if pr.get("isDraft") or not (pending := _unchecked(pr.get("body") or "")):
        return None
    what = {("ai", "all"): "全部改动和 AI 辅助部分的声明均未勾选。",
            ("ai",): "AI 辅助改动的个人复核声明未勾选。",
            ("all",): "全部改动的个人复核声明未勾选。"}[pending]
    step = _review_focus(pr) + "确认自己能解释和维护改动后，再到原 PR 勾选。"
    return _task(pr, base, "confirm", "declarations", pending, "逐条核对作者声明", what, step,
                 checks=f"本人确认 · {len(pending)} 项未勾选")


def obsolete(pr: dict, base: dict, paths: tuple[str, ...]) -> dict:
    branch = " ".join(pr["baseRefName"].split())[:24]
    target = "npm 清单和锁文件" if len(paths) == 2 else "package.json"
    where = str(PurePosixPath(paths[0]).parent)
    area = "" if where == "." else f"（{where[:30]}）"
    reason = f"{dependency_subject(pr)}与 {branch} 冲突。该分支已删除 {target}{area}。"
    step = "先确认旧版是否还维护。若已停更，可关闭此 PR。若仍维护，改在旧版分支核对升级。"
    return _task(pr, base, "obsolete", paths, "deleted", "决定是否关闭旧版依赖 PR", reason, step,
                 checks=f"合并冲突 · 旧基准 {pr['baseRefOid'][:7]} → {tip(pr)[:7]}")


def failure(pr: dict, base: dict, issue: Failure | LockMismatch) -> dict:
    common = (issue.workflow, issue.job, tip(pr), issue.step)
    if isinstance(issue, LockMismatch):
        return _task(pr, base, "ci", (*common, issue.signature), "lock", "同步 npm 依赖清单和锁文件",
                     "npm ci 检测到 package.json 与锁文件不一致。",
                     "对照依赖变更，用项目指定的 npm 版本更新锁文件。核对差异后重新执行 npm ci。",
                     target="checks", checks="npm ci 依赖校验失败")
    common += (issue.browser, issue.os, issue.version, issue.arch)
    step = "".join(c for c in issue.step if c.isprintable())[:42]
    reason = f"Playwright {issue.version} 无法在 Ubuntu {issue.os} 安装 {issue.browser}。"
    if issue.fix:
        return _task(pr, base, "upstream", (*common, issue.fix), None,
                     "跟踪 Playwright 安装修复", reason,
                     f"提案将运行环境固定到 Ubuntu {issue.runner}。合入后再核对分支，必要时同步并重跑检查。",
                     target="checks", related=issue.fix, checks=f"等上游 · {step} 失败")
    return _task(pr, base, "ci", common, "runner", "排查 Playwright 安装环境", reason,
                 "核对工作流的 Ubuntu 版本与 Playwright 支持范围。先检查上游是否已有修复，再决定是否调整环境。",
                 target="checks", checks=f"{step} 失败")


def coverage(item: dict, relation: tuple[int, int, int]) -> None:
    first, second, n = relation
    other = first if item["number"] == second else second
    item["group"] = digest(item["repo"].casefold(), "coverage", first, second)
    item["guide"].update(action=f"先评审 #{first} 的依赖升级", related=other,
                         reason=f"同一基准下，#{second} 的 {n} 处 JSON 字段变化均包含在 #{first} 中。",
                         step=f"确认 #{first} 的其他升级和测试结果。若已合入，再看 #{second} 是否仍有独立改动。")
