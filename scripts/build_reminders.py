"""Bundle Patchlyra with a legacy PR Reader alias. No downloads or private data."""
import argparse
import json
import shutil
import sys
import zipfile
from pathlib import Path


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path, help="Output folder for this machine")
    parser.add_argument("--portable", action="store_true", help="Bundle code only; discover tools on the destination machine")
    args = parser.parse_args()
    dest = args.directory.resolve()
    if sys.version_info < (3, 11) or (not args.portable and not shutil.which("gh")):
        parser.error("Python 3.11+ and GitHub CLI are required")
    root = Path(__file__).resolve().parents[1]
    dest.mkdir(parents=True, exist_ok=True)
    bundle = dest / "patchlyra.pyz"
    temporary = dest / "patchlyra.pyz.tmp"
    with zipfile.ZipFile(temporary, mode="w", compression=zipfile.ZIP_DEFLATED) as z:
        z.writestr("__main__.py", "from pr_reader.cli import main\nraise SystemExit(main())\n")
        for package in ("patchlyra", "pr_reader"):
            for file in sorted((root / package).glob("*.py")):
                z.write(file, package + "/" + file.name)
        for file in sorted((root / "pr_reader" / "static").iterdir()):
            if file.suffix in (".html", ".css", ".js"):
                z.write(file, "pr_reader/static/" + file.name)
    temporary.replace(bundle)
    # Existing desktop shells only know this filename. Both launch the same code.
    legacy = dest / "pr-reader.pyz"
    shutil.copyfile(bundle, legacy.with_suffix(".pyz.tmp"))
    legacy.with_suffix(".pyz.tmp").replace(legacy)
    if args.portable:
        for name in ("patchlyra", "pr-reader"):
            (dest / f"{name}.runtime.json").unlink(missing_ok=True)
        return
    settings = {"python": str(Path(sys.executable).resolve()), "gh": shutil.which("gh"),
                "codex": shutil.which("codex")}
    for name in ("patchlyra", "pr-reader"):
        temporary = dest / f"{name}.runtime.tmp"
        temporary.write_text(json.dumps(settings), encoding="utf-8")
        temporary.replace(dest / f"{name}.runtime.json")


if __name__ == "__main__":
    main()
