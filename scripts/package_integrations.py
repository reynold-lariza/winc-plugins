"""Create deterministic, source-only installable integration ZIPs without executing helpers."""

from __future__ import annotations

import argparse
import hashlib
import json
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def package(directory):
    directory.mkdir(parents=True, exist_ok=True)
    checksums = []
    for name in ("gitea", "chatgpt"):
        source = ROOT / "plugins" / name
        manifest = json.loads((source / "plugin.json").read_text(encoding="utf-8"))
        destination = directory / (manifest["id"] + "-" + manifest["version"] + ".zip")
        files = [source / item for item in ("plugin.json", "README.md", "LICENSE", "CHANGELOG.md", name + ".py")]
        files.extend(path for folder in ("icons", "locales") for path in (source / folder).rglob("*") if path.is_file())
        if name == "gitea":
            files.append(source / "api.json")
        with zipfile.ZipFile(destination, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
            for path in sorted(files):
                if path.is_symlink() or not path.is_file():
                    raise ValueError("Invalid package input: " + str(path))
                entry = zipfile.ZipInfo(path.relative_to(source).as_posix(), (2026, 12, 21, 0, 0, 0))
                entry.compress_type = zipfile.ZIP_DEFLATED
                entry.external_attr = 0o100644 << 16
                archive.writestr(entry, path.read_bytes())
        checksums.append(hashlib.sha256(destination.read_bytes()).hexdigest() + "  " + destination.name)
    (directory / "SHA256SUMS").write_text("\n".join(checksums) + "\n", encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "dist")
    package(parser.parse_args().output)
