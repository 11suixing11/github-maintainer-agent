"""Desktop bundles contain portable public code, with no machine configuration."""
import os
from pathlib import Path
import subprocess
import sys
import zipfile

import pytest


@pytest.mark.parametrize("filename", ["patchlyra.pyz", "pr-reader.pyz"])
def test_portable_bridge_needs_no_github_install_and_runs_without_app_extras(tmp_path, filename):
    script = Path(__file__).resolve().parents[1] / "scripts" / "build_reminders.py"
    env = dict(os.environ, PATH="")
    subprocess.run([sys.executable, str(script), str(tmp_path), "--portable"], env=env, check=True)
    bundle = tmp_path / filename
    assert bundle.is_file()
    assert (tmp_path / "patchlyra.pyz").read_bytes() == (tmp_path / "pr-reader.pyz").read_bytes()
    assert not (tmp_path / "patchlyra.runtime.json").exists()
    assert not (tmp_path / "pr-reader.runtime.json").exists()
    with zipfile.ZipFile(bundle) as archive:
        names = archive.namelist()
        assert "pr_reader/rereview.py" in names
        assert "patchlyra/__main__.py" in names
        assert "pr_reader/static/index.html" in names
        assert all(
            name == "__main__.py"
            or name.startswith(("pr_reader/", "patchlyra/")) and name.endswith(".py")
            or name.startswith("pr_reader/static/") and name.endswith((".html", ".css", ".js"))
            for name in names
        )
    result = subprocess.run([sys.executable, "-I", str(bundle), "rereview", "--help"], env=env,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=True)
    assert b"--mark-reviewed" in result.stdout
    assert b"patchlyra rereview" in result.stdout


def test_portable_rebuild_removes_previous_machine_paths(tmp_path):
    script = Path(__file__).resolve().parents[1] / "scripts" / "build_reminders.py"
    for name in ("patchlyra", "pr-reader"):
        (tmp_path / f"{name}.runtime.json").write_text('{"python":"C:/old-machine/python.exe"}', encoding="utf8")
    subprocess.run([sys.executable, str(script), str(tmp_path), "--portable"], check=True)
    assert not (tmp_path / "pr-reader.runtime.json").exists()
    assert not (tmp_path / "patchlyra.runtime.json").exists()
