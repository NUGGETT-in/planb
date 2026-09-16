"""Build a designer handoff from an explicit frontend-only file allowlist."""
from pathlib import Path
import json
import shutil
import subprocess
import zipfile

ROOT = Path(__file__).resolve().parents[1]
DEST = ROOT.parent / "waffled-frontend"


def main():
    DEST.mkdir(exist_ok=True)
    files = []
    for source, target in ((ROOT / "templates", "website/templates"),
                           (ROOT / "extension", "extension")):
        for path in sorted(source.rglob("*")):
            if not path.is_file() or path.suffix not in {".html", ".css", ".js", ".json", ".png", ".svg"}:
                continue
            relative = Path(target) / path.relative_to(source)
            destination = DEST / relative
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(path, destination)
            files.append(relative)
    for source, relative in ((ROOT / "icon/waffled.svg", Path("brand/waffled.svg")),
                             (ROOT / "sample_report.html", Path("examples/sample_report.html"))):
        destination = DEST / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, destination)
        files.append(relative)
    shutil.copyfile(ROOT / "docs/frontend-handoff.md", DEST / "README.md")
    files.append(Path("README.md"))
    metadata = {
        "source_commit": subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip(),
        "includes_uncommitted_changes": bool(subprocess.check_output(["git", "status", "--porcelain"], cwd=ROOT, text=True).strip()),
        "extension_version": json.loads((ROOT / "extension/manifest.json").read_text())["version"],
        "files": [str(p).replace("\\", "/") for p in files],
    }
    (DEST / "SOURCE.json").write_text(json.dumps(metadata, indent=2), encoding="utf-8")
    files.append(Path("SOURCE.json"))
    archive = ROOT.parent / "waffled-frontend.zip"
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as output:
        for relative in files:
            output.write(DEST / relative, Path("waffled-frontend") / relative)
    print(f"Packaged {len(files)} files: {archive}")


if __name__ == "__main__":
    main()
