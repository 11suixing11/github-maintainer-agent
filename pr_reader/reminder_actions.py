"""Local review guidance. Only report evidence present in the current snapshot."""
from __future__ import annotations

import re
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import PurePosixPath

from .prompt import is_dependency_update


_FAILED = {"ERROR", "FAILURE", "CANCELLED", "ACTION_REQUIRED", "TIMED_OUT", "STARTUP_FAILURE"}
_PENDING = {"PENDING", "IN_PROGRESS", "QUEUED", "WAITING", "REQUESTED", "EXPECTED"}


def check_status(pr: dict) -> tuple[list[str], str]:
    commits = (pr.get("commits") or {}).get("nodes") or []
    rollup = (commits[-1]["commit"].get("statusCheckRollup") if commits else None) or {}
    contexts = rollup.get("contexts") or {}
    counts, failures = Counter(), set()
    for row in contexts.get("nodes") or []:
        if not row:
            continue
        state = row.get("conclusion") or row.get("state") or row.get("status")
        if state in _FAILED:
            failures.add(" ".join((row.get("name") or row.get("context") or "检查").split())[:55])
            counts["失败"] += 1
        elif state == "SUCCESS":
            counts["通过"] += 1
        elif state == "SKIPPED":
            counts["跳过"] += 1
        elif state in _PENDING:
            counts["进行中"] += 1
        else:
            counts["其他"] += 1
    state = rollup.get("state")
    if state in _FAILED and not failures:
        return ["请打开 Checks 查看详情"], "检查失败，查看完整结果"
    parts = [f"{counts[k]} 项{k}" for k in ("失败", "进行中", "通过", "跳过", "其他") if counts[k]]
    if state in _PENDING and not counts["进行中"]:
        parts.insert(0, "检查进行中")
    if (contexts.get("totalCount") or 0) > sum(counts.values()):
        parts.append("仅部分结果")
    label = " · ".join(parts) or ("检查通过" if state == "SUCCESS" else "暂无检查结果")
    return sorted(failures) if state in _FAILED or state in _PENDING else [], label


# Match the package and both versions, never a package mentioned in release notes.
_PACKAGE = r"[\w@./+-]{1,90}"
_VERSION = r"v?\d[\w.+-]{0,39}"
_TABLE = re.compile(
    rf"^\|\s*\[({_PACKAGE})\]\([^\n|]*\)\s*\|\s*\x60?({_VERSION})\x60?\s*\|\s*\x60?({_VERSION})\x60?\s*\|",
    re.M,
)
_SINGLE = re.compile(rf"\bbump\s+({_PACKAGE})\s+from\s+({_VERSION})\s+to\s+({_VERSION})(?=\s|$)", re.I)
_GROUP = re.compile(r"\bbump the ([\w.-]+) group with (\d{1,4}) updates?\b", re.I)
_MANIFESTS = {"package.json", "pyproject.toml", "requirements.txt", "Cargo.toml", "go.mod", "pom.xml", "composer.json"}


def _files(pr: dict) -> list[dict]:
    return [f for f in (pr.get("files") or {}).get("nodes", []) if f and f.get("path")]


def _updates(pr: dict) -> list[tuple[str, str, str]]:
    if not is_dependency_update(pr):
        return []
    # Dependabot places its summary before the release notes and changelogs.
    intro = (pr.get("body") or "")[:16000].split("<details", 1)[0]
    rows = _TABLE.findall(intro)
    single = _SINGLE.search(pr["title"])
    return rows or ([single.groups()] if single else [])


@dataclass(frozen=True)
class Overlap:
    number: int
    change: tuple[str, str, str]
    other_group: bool


def overlaps(prs: list[dict]) -> dict[str, Overlap]:
    """Only flag candidates targeting the same repo, branch, manifest and versions."""
    index = defaultdict(list)
    for pr in prs:
        if pr["state"] != "OPEN" or pr.get("isDraft") or not pr.get("baseRefName"):
            continue
        manifests = [f["path"] for f in _files(pr) if PurePosixPath(f["path"]).name in _MANIFESTS]
        if len(manifests) != 1 or len(_files(pr)) != pr.get("changedFiles"):
            continue
        key = (pr["repository"]["nameWithOwner"].casefold(), pr["baseRefName"], manifests[0])
        for change in _updates(pr):
            index[key, change].append(pr)
    found = {}
    for (_, change), matches in index.items():
        for pr in matches:
            others = [p for p in matches if p["id"] != pr["id"]]
            if others:
                other = min(others, key=lambda p: p["number"])
                found.setdefault(pr["id"], Overlap(other["number"], change, bool(_GROUP.search(other["title"]))))
    return found


def _scope(pr: dict) -> str:
    group = _GROUP.search(pr["title"])
    if group:
        area = "开发依赖" if group[1].lower() in ("dev-dependencies", "devdependencies") else "依赖"
        return f"本次更新 {group[2]} 项{area}。"
    return ""


def dependency_subject(pr: dict) -> str:
    group = _GROUP.search(pr["title"])
    if group:
        return f"{group[2]} 项依赖升级"
    updates = _updates(pr)
    if len(updates) == 1:
        pkg = updates[0][0]
        return "React 类型升级" if pkg == "@types/react" else ("Vite" if pkg == "vite" else pkg[:20]) + " 升级"
    return "依赖升级"


def _package_tip(name: str) -> str:
    name = name.lower()
    if name == "@types/react":
        return "查看类型定义的变化，重点核对组件的 props 和 ref 是否兼容，再确认类型检查结果。"
    if name.startswith("@types/") or name == "typescript":
        return "查看类型检查结果，核对受影响的接口签名和调用处。"
    if name in {"vite", "webpack", "rollup", "esbuild", "@vitejs/plugin-react"}:
        return "核对构建配置与插件是否兼容，再确认生产构建和开发预览都能启动。"
    if "eslint" in name or name == "prettier":
        return "核对规则和插件是否兼容，再检查是否引入新的格式或静态检查错误。"
    return "对照版本说明和依赖清单，检查是否需要改调用方式，再核对测试结果。"


def _review(pr: dict, overlap: Overlap | None) -> tuple[str, str, str, int | None]:
    files = _files(pr)
    paths = [f["path"] for f in files]
    if overlap:
        number, (pkg, old, new) = overlap.number, overlap.change
        subject = "Vite" if pkg == "vite" else pkg
        detail = f"{_scope(pr)}两条 PR 都将 {subject} 从 {old} 升至 {new}。"
        what = "package.json 和锁文件" if any(p.endswith("package-lock.json") for p in paths) else "依赖清单"
        first, second = sorted((pr["number"], number))
        if bool(_GROUP.search(pr["title"])) != overlap.other_group:
            first, second = (number, pr["number"]) if overlap.other_group else (pr["number"], number)
        step = f"对比 {what}。若 #{first} 已覆盖 #{second} 的全部改动，合入 #{first} 后就无需再合入 #{second}。"
        return f"核对 {subject} 升级是否与 #{number} 重复", detail, step, number
    updates = _updates(pr)
    if updates or (is_dependency_update(pr) and any(PurePosixPath(p).name in _MANIFESTS for p in paths)):
        if len(updates) == 1:
            name, old, new = updates[0]
            focus = "核对 React 类型兼容性" if name == "@types/react" else f"检查 {name} 升级是否兼容"
            return focus, f"{name}  {old} → {new}", _package_tip(name), None
        if updates:
            major = [u for u in updates if u[1].lstrip("v").split(".")[0] != u[2].lstrip("v").split(".")[0]]
            name, old, new = (major or updates)[0]
            focus = f"先看 {name} 的主版本变化" if major else f"核对这 {len(updates)} 项依赖升级"
            return focus, f"{name}  {old} → {new} 等。", _package_tip(name), None
        return "核对依赖版本和兼容性", pr["title"][:100], _package_tip(""), None
    if not files:
        return "核对改动范围和测试结果", pr["title"][:100], "先看文件差异，检查改动是否符合 PR 描述，再确认关键行为有测试覆盖。", None

    def priority(f: dict) -> tuple[bool, int]:
        path = f["path"].lower()
        code = not path.endswith((".md", ".lock", "-lock.json")) and "test" not in path
        return code, (f.get("additions") or 0) + (f.get("deletions") or 0)

    target = max(files, key=priority)["path"]
    name = PurePosixPath(target).name
    if target.startswith(".github/workflows/"):
        step = "核对触发条件、任务权限和执行步骤，再看一次实际运行结果。"
    elif target.lower().endswith((".md", ".rst")):
        step = "逐项核对示例和链接是否仍然可用，再确认说明与当前实现一致。"
    elif "test" in target.lower():
        step = "检查断言能否覆盖这次改动的边界条件，并核对测试结果。"
    else:
        step = "对照 PR 目标看这处改动，确认正常路径和异常情况都有对应的测试。"
    return f"先看 {name} 的改动", f"{target} · {pr['title'][:90]}", step, None


def guidance(pr: dict, kind: str, detail: str, *, overlap: Overlap | None = None, path="", actor="") -> dict:
    failures, checks = check_status(pr)
    count = pr.get("changedFiles")
    if count:
        checks = f"{count} 个文件 · {checks}"
    related = None
    target = "conversation"
    if kind == "ci" or (kind == "review" and failures):
        name = failures[0] if failures and not failures[0].startswith("请打开") else "CI"
        action = f"先排查 {name} 失败原因" if kind == "ci" else f"先看 {name} 为什么失败"
        reason = "失败项 · " + "、".join(failures) if failures else detail
        step = ("打开失败日志，定位第一个报错。若与本次改动有关，修复后重新跑检查。" if kind == "ci" else
                "查看失败日志，确认与本次修改的关系。若由这次改动引起，请作者修复后再评审。")
        target = "checks"
    elif kind == "review":
        action, reason, step, related = _review(pr, overlap)
        target = "files"
    elif kind == "changes":
        action = f"按评审意见修改 {PurePosixPath(path).name}" if path else "处理评审要求的修改"
        reason = detail.splitlines()[0]
        step = ("修改后复跑失败的检查，再回复评审人。" if failures else
                "按意见修改并补测，推送后在原讨论中说明改了什么，再请求复审。")
        if path:
            target = "files"
    elif kind == "mention":
        action = f"查看并回复 @{actor}" if actor else "查看提及你的消息并回复"
        reason = detail.removeprefix("提到了你 · ")
        step = "在原讨论中回应对方的问题。若只需知悉，右键标为已处理即可。"
    elif pr.get("isDraft"):
        action, reason, step = "准备好后再请求评审", pr["title"], "这是草稿。确认改动和测试齐全后，再把它转为可评审状态。"
    elif pr.get("reviewDecision") == "APPROVED":
        action, reason, step = "确认合并条件", pr["title"], "评审已通过。核对必需检查和分支限制，确认是否还需维护者合并。"
    elif "待复核" in detail:
        action, reason, step = "确认上轮意见是否已回复", detail, "新提交不代表意见已解决。对照评审逐条核对，尚未请求复审时再提醒评审人。"
    else:
        action, reason, step = "等待评审，暂时不用操作", pr["title"], "如果还没指定评审人，可以在原 PR 中发出评审请求。"
    def line(text: str, limit: int) -> str:
        return " ".join("".join(c if c.isprintable() else " " for c in text).split())[:limit]

    return dict(action=line(action, 100), reason=line(reason, 240), step=step, checks=checks,
                target=target, related=related)
