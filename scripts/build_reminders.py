"""Bundle the local PR Reader bridge beside DFACM Reminders. No downloads."""
import argparse
import json
import shutil
import sys
import zipfile
from pathlib import Path


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path, help="Output folder for this machine")
    dest = parser.parse_args().directory.resolve()
    if sys.version_info < (3, 11) or not shutil.which("gh"):
        parser.error("Python 3.11+ and GitHub CLI are required")
    src = Path(__file__).resolve().parents[1] / "pr_reader"
    dest.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(dest / "pr-reader.pyz.tmp", mode="w", compression=zipfile.ZIP_DEFLATED) as z:
        z.writestr("__main__.py", "from pr_reader.cli import main\nraise SystemExit(main())\n")
        for file in sorted(src.glob("*.py")):
            z.write(file, "pr_reader/" + file.name)
    (dest / "pr-reader.pyz.tmp").replace(dest / "pr-reader.pyz")
    settings = {"python": str(Path(sys.executable).resolve()), "gh": shutil.which("gh"),
                "codex": shutil.which("codex")}
    (dest / "pr-reader.runtime.tmp").write_text(json.dumps(settings), encoding="utf-8")
    (dest / "pr-reader.runtime.tmp").replace(dest / "pr-reader.runtime.json")


if __name__ == "__main__":
    main()
