from __future__ import annotations

import argparse
import json
import tempfile
from contextlib import contextmanager
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

from pr_reader.server import start_inbox_server_thread
from pr_reader.state import default_state, save_state, upsert_report


@contextmanager
def inbox(root: Path):
    thread = start_inbox_server_thread(port=0, root=root)
    try:
        yield f"http://127.0.0.1:{thread.server.server_address[1]}"
    finally:
        thread.server.shutdown()
        thread.server.server_close()
        thread.join(timeout=5)


def seed_reports(root: Path) -> None:
    state = default_state()
    fixtures = [
        ("demo/project", 1, "open", "测试 <img src=x onerror=window.injected=true>", "离线同步示例"),
        ("demo/project", 2, "merged", "测试：修复缓存", "缓存更新示例"),
        ("demo/other", 3, "closed", "测试：移除旧入口", "关闭记录示例"),
    ]
    for repository, number, status, title, summary in fixtures:
        path = root / "reports" / repository / f"{number}.md"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("浏览器测试数据\n<script>window.injected = true</script>\n" + summary, encoding="utf-8")
        upsert_report(
            state, repository=repository, number=number, status=status, title=title,
            author="test-user", summary=summary, report_path=path.relative_to(root).as_posix(),
            head_sha="a" * 40,
        )
    save_state(root, state)


def assert_no_overflow(page) -> None:
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--browser-executable")
    parser.add_argument("--output", default="docs/qa")
    parser.add_argument("--live-root")
    args = parser.parse_args()
    output = Path(args.output).resolve()
    output.mkdir(parents=True, exist_ok=True)
    checks = []
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=args.browser_executable, headless=True)
        try:
            with tempfile.TemporaryDirectory(prefix="pr-reader-browser-") as directory:
                root = Path(directory)
                with inbox(root) as url:
                    page = browser.new_page(viewport={"width": 1280, "height": 960}, device_scale_factor=1)
                    errors = []
                    page.on("pageerror", lambda error: errors.append(str(error)))
                    page.goto(url)
                    expect(page.locator("#empty-title")).to_have_text("你的第一份 PR 报告，从这里开始。")
                    checks.append("empty inbox")
                    seed_reports(root)
                    page.locator("#refresh").click()
                    expect(page.locator(".report-card")).to_have_count(3)
                    assert page.locator("img").count() == 0
                    assert page.evaluate("window.injected === undefined")
                    checks.append("untrusted titles rendered as text")

                    page.locator("#search").fill("缓存")
                    expect(page.locator(".report-card")).to_have_count(1)
                    page.locator("#search").fill("no matching report")
                    expect(page.locator("#empty-title")).to_have_text("没有匹配的报告")
                    page.locator("#search").fill("")
                    page.locator("#repository").select_option("demo/project")
                    expect(page.locator(".report-card")).to_have_count(2)
                    page.locator(".filter-button").filter(has_text="已合并").click()
                    expect(page.locator(".report-card")).to_have_count(1)
                    expect(page.locator('.filter-button[aria-pressed="true"]')).to_be_focused()
                    checks.append("search, repository and status filters, keyboard focus")

                    page.locator("#repository").select_option("")
                    page.locator(".filter-button").filter(has_text="全部").click()
                    card = page.locator(".report-card").filter(has_text="onerror=window.injected")
                    card.focus()
                    page.keyboard.press("Enter")
                    expect(page.locator("#detail-view")).to_be_visible()
                    expect(page.locator("#detail-title")).to_be_focused()
                    assert page.evaluate("window.injected === undefined")
                    assert "<script>" in page.locator("#report-text").inner_text()
                    with page.expect_download() as downloaded:
                        page.locator("#download").click()
                    assert downloaded.value.suggested_filename == "demo-project-1.md"
                    expect(page.locator("#source")).to_have_attribute("href", "https://github.com/demo/project/pull/1")
                    checks.append("keyboard open, plain-text report, source URL, download")
                    page.locator("#back").click()
                    expect(page.locator("#search")).to_be_focused()

                    page.route("**/api/prs", lambda route: route.fulfill(status=500, content_type="application/json", body='{"ok":false,"error":"test failure"}'))
                    page.locator("#refresh").click()
                    expect(page.locator("#notice")).to_be_visible()
                    page.unroute("**/api/prs")
                    page.locator("#refresh").click()
                    expect(page.locator("#notice")).to_be_hidden()
                    checks.append("failure and retry")

                    assert_no_overflow(page)
                    page.screenshot(path=str(output / "inbox-desktop.png"), full_page=True)
                    page.emulate_media(color_scheme="dark")
                    page.screenshot(path=str(output / "inbox-dark.png"), full_page=True)
                    page.set_viewport_size({"width": 390, "height": 844})
                    assert_no_overflow(page)
                    page.screenshot(path=str(output / "inbox-mobile.png"), full_page=True)
                    page.locator(".report-card").first.click()
                    expect(page.locator("#detail-view")).to_be_visible()
                    assert_no_overflow(page)
                    page.screenshot(path=str(output / "inbox-mobile-report.png"), full_page=True)
                    page.set_viewport_size({"width": 320, "height": 740})
                    assert_no_overflow(page)
                    checks.append("desktop, dark mode, mobile list/report, 320px overflow")
                    assert errors == [], errors
                    page.close()

            if args.live_root:
                with inbox(Path(args.live_root).resolve()) as url:
                    page = browser.new_page(viewport={"width": 1280, "height": 900})
                    page.goto(url)
                    expect(page.locator(".report-card").first).to_be_visible()
                    page.screenshot(path=str(output / "live-inbox.png"), full_page=True)
                    page.locator(".report-card").first.click()
                    expect(page.locator("#detail-view")).to_be_visible()
                    page.screenshot(path=str(output / "live-report.png"), full_page=True)
                    page.close()
        finally:
            browser.close()
    result = {"checks": checks, "ok": True, "screenshots": [path.name for path in output.glob("*.png")]}
    (output / "browser-results.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
