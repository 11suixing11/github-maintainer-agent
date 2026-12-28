"""Desktop bundles contain portable public code, with no machine configuration."""
import os
from pathlib import Path
import subprocess
import sys
import zipfile


def test_portable_bridge_needs_no_github_install_and_runs_without_app_extras(tmp_path):
    script = Path(__file__).resolve().parents[1] / "scripts" / "build_reminders.py"
    env = dict(os.environ, PATH="")
    subprocess.run([sys.executable, str(script), str(tmp_path), "--portable"], env=env, check=True)
    bundle = tmp_path / "pr-reader.pyz"
    assert bundle.is_file()
    assert not (tmp_path / "pr-reader.runtime.json").exists()
    with zipfile.ZipFile(bundle) as archive:
        names = archive.namelist()
        assert "pr_reader/rereview.py" in names
        assert all(name == "__main__.py" or name.startswith("pr_reader/") and name.endswith(".py") for name in names)
    result = subprocess.run([sys.executable, "-I", str(bundle), "rereview", "--help"], env=env,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=True)
    assert b"--mark-reviewed" in result.stdout


def test_portable_rebuild_removes_previous_machine_paths(tmp_path):
    script = Path(__file__).resolve().parents[1] / "scripts" / "build_reminders.py"
    (tmp_path / "pr-reader.runtime.json").write_text('{"python":"C:/old-machine/python.exe"}', encoding="utf8")
    subprocess.run([sys.executable, str(script), str(tmp_path), "--portable"], check=True)
    assert not (tmp_path / "pr-reader.runtime.json").exists()
