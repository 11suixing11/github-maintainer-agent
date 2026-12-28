"""Bilingual terminal presentation of the same evidence as rereview --format json."""
from __future__ import annotations

import os
import shlex


def _path(path: str) -> str:
    return "".join(c if c.isprintable() else "�" for c in path)


def render_review(report: dict, lang: str, root: str = ".") -> str:
    def tr(zh: str, en: str) -> str:
        return en if lang == "en" else zh

    r = report
    head = r["headSha"]
    lines = [f"{r['repository']} #{r['number']} · {r['state']} · {_path(r['baseRef'])}", r["url"]]

    def show_matches(item: dict) -> None:
        for symbol in item["symbols"]:
            lines.append(f"    {tr('新增行提及', 'Added lines mention')} {symbol['name']}")
            for location in symbol["locations"]:
                kind = tr(" [测试]", " [test]") if location["test"] else ""
                numbers = ", ".join(str(n) for n in location["lines"])
                lines.append(f"      {_path(location['path'])}:{numbers}{kind}")

    if r["marked"]:
        lines.extend((tr("已在本机记录阅读位置，未向 GitHub 提交评审。",
                         "Saved your checkpoint locally. No review was submitted to GitHub."), head))
        return "\n".join(lines)

    source = {"local": tr("本机确认", "local checkpoint"), "explicit": tr("指定提交", "explicit SHA"),
              "my-review": tr("我的 GitHub 评审", "your GitHub review"),
              "last-request": tr("最近一次要求修改", "latest change request")}
    notices = {
        "files": tr("文件列表达到 300 项上限，统计可能不完整。", "300 files returned. Totals may be incomplete."),
        "reviews": tr("仅取最近 100 条评审。", "Only the last 100 reviews were read."),
        "reviewThreads": tr("仅取最近 100 条行内讨论。", "Only the last 100 inline threads were read."),
        "checks": tr("无法核对当前提交的检查状态。", "Checks for this head could not be verified."),
    }
    lines.extend("! " + notices[code] for code in r["warnings"])
    changes = r["changes"]
    if changes is None:
        lines.append(tr("还没有复审起点。请先完整查看 PR，或指定 --since last-request 对照最近一次修改请求。",
                        "No baseline yet. Review the full PR or use --since last-request to compare with a change request."))
    else:
        lines.append(f"{source[r['baselineSource']]} · {r['baselineSha'][:10]} → {head[:10]}")
        if changes["commits"]:
            files = changes["files"]
            n, m, tests = changes["commits"], len(files), sum(f["test"] for f in files)
            total = f"+{sum(f['additions'] for f in files)} −{sum(f['deletions'] for f in files)}"
            lines.append(tr(f"新增 {n} 个提交，涉及 {m} 个文件，{total}，其中 {tests} 个疑似测试文件。",
                            f"New commits: {n} · Files: {m} · {total} · Likely test files: {tests}"))
            lines.append(changes["url"])
        else:
            lines.append(tr("没有新提交。下方仍显示当前讨论和检查状态。",
                            "No new commits. Discussions and checks below reflect the current snapshot."))
    unknown = tr("未知", "unknown")
    lines.append(f"{tr('检查', 'Checks')} {r['checks'] or unknown} · "
                 f"{tr('评审', 'Review')} {r['reviewDecision'] or unknown}")
    labels = {
        "lines_changed": tr("原评审行已改动", "Reviewed lines changed"),
        "file_changed": tr("文件有改动，需核对具体位置", "File changed. Check the original location."),
        "no_file_delta": tr("该路径无净改动", "No net change at this path"),
        "on_head": tr("意见针对当前提交", "Feedback on current head"),
        "unknown": tr("无法判断改动范围", "Change scope unknown"),
    }
    actions = {
        "lines_changed": tr("对照修改后的逻辑与原要求，核对相应测试。", "Check the new behavior and tests against the request."),
        "file_changed": tr("在文件差异中定位对应实现，再核对原意见。", "Locate the relevant edit in the file diff."),
        "no_file_delta": tr("先看讨论回复，确认是否在别处处理或仍需修改。", "Check replies for a fix elsewhere or a pending change."),
        "on_head": tr("检查当前版本，确认是否需要继续修改。", "Review the latest feedback against this head."),
        "unknown": tr("打开原讨论，结合完整 PR 核对。", "Read the original thread alongside the full PR."),
    }
    n = r["unresolved"]
    lines.extend(("", tr(f"行内讨论 · {n} 条未解决", f"Inline discussions · {n} unresolved")))
    if not r["threads"]:
        lines.append(tr("  本次未读到已发布的行内讨论。", "  No published threads were returned."))
    for thread in r["threads"]:
        status = tr("已解决", "Resolved") if thread["resolved"] else tr("待核对", "Open")
        if thread["outdated"]:
            status += tr(" · 位置已过时", " · Outdated position")
        location = _path(thread["path"])
        if thread["line"]:
            imark = str(thread["line"])
            if thread["startLine"] != thread["line"]:
                imark = f"{thread['startLine']}–{imark}"
            location += f":{imark}"
        if thread["changedPath"] and thread["changedPath"] != thread["path"]:
            location += " → " + _path(thread["changedPath"])
        lines.extend((f"  [{status}] {location} · {labels[thread['evidence']]}",
                      f"    @{thread['author']}  {thread['text']}", f"    {thread['url']}"))
        show_matches(thread)
        if not thread["resolved"]:
            lines.append("    " + actions[thread["evidence"]])
    if r["reviews"]:
        lines.extend(("", tr("相关提交上的评审摘录", "Review excerpts for the selected commits")))
        for note in r["reviews"]:
            lines.append(f"  {note['sha'][:10]} · {note['state']} · @{note['author']}  {note['text']}")
            lines.append(f"    {note['url']}")
            show_matches(note)
    if changes and changes["files"]:
        lines.extend(("", tr("文件净改动", "Net file changes")))
        for f in changes["files"]:
            path = _path(f["path"])
            if f["previousPath"]:
                path = _path(f["previousPath"]) + " → " + path
            test = tr(" [测试]", " [test]") if f["test"] else ""
            lines.append(f"  {f['status']}  {path} (+{f['additions']} −{f['deletions']}){test}")
    lines.extend(("", tr("请对照原意见核验实际行为。行号变化或讨论关闭都不能证明问题已修复，本工具未运行测试。",
                         "Verify behavior against the feedback. Edits and resolved threads do not prove a fix. No tests were run.")))
    if r["baselineSource"] != "local" or head != r["baselineSha"]:
        lines.append(tr("确认看过后，可在同一数据目录运行", "After review, run from the same data directory"))
        quoted = "'" + root.replace("'", "''") + "'" if os.name == "nt" else shlex.quote(root)
        extra = "" if root == "." else f" --root {_path(quoted)}"
        lines.append(f"  pr-reader rereview {r['url']} --mark-reviewed {head}{extra}")
    else:
        lines.append(f"HEAD {head}")
    return "\n".join(lines)
