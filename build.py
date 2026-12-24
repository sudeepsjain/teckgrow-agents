"""Zip each package for release and write catalogue.json.

    python build.py            # writes dist/<id>-<version>.zip and catalogue.json

The zips are built the same way every time (sorted files, fixed timestamps), so the SHA-256
in catalogue.json can be checked by anyone who builds from the same commit. Upload the zips
from dist/ to a GitHub release; people download one and add it in TeckGrow Local Agents.
"""
from __future__ import annotations

import hashlib
import json
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SKIP = {"__pycache__", ".pytest_cache"}
FIELDS = ("id", "name", "version", "description", "category", "author", "min_core", "permissions")


def files(folder: Path) -> list[Path]:
    return sorted(f for f in folder.rglob("*") if f.is_file() and not SKIP & set(f.parts) and f.suffix != ".pyc")


def build_zip(folder: Path, dest: Path) -> str:
    dest.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(dest, "w", zipfile.ZIP_DEFLATED) as zf:
        for f in files(folder):
            info = zipfile.ZipInfo(f.relative_to(folder).as_posix(), date_time=(2026, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            zf.writestr(info, f.read_bytes())
    return hashlib.sha256(dest.read_bytes()).hexdigest()


def validate(m: dict) -> list[str]:
    """Use the core's own manifest check when the tool is installed alongside."""
    try:
        from tgagent.packages import validate as core_validate
    except ImportError:
        return [] if all(k in m for k in FIELDS[:4]) else ["missing id, name, version or description"]
    return core_validate(m)


def main() -> int:
    entries, bad = [], False
    for mf in sorted((ROOT / "packages").glob("*/package.json")):
        m = json.loads(mf.read_text(encoding="utf-8"))
        errs = validate(m)
        if errs:
            print(f"{mf.parent.name}: " + "; ".join(errs))
            bad = True
            continue
        z = ROOT / "dist" / f"{m['id']}-{m['version']}.zip"
        sha = build_zip(mf.parent, z)
        e = {k: m[k] for k in FIELDS if k in m}
        e["agents"] = [{k: a[k] for k in ("id", "name", "needs", "description")} for a in m.get("agents", [])]
        e["connectors"] = [{k: c[k] for k in ("id", "name", "kind", "provides", "description")}
                           | ({"hosts": c["mcp"]["hosts"]} if c.get("kind") == "mcp" else {})
                           for c in m.get("connectors", [])]
        e["file"] = z.name
        e["sha256"] = sha
        e["bytes"] = z.stat().st_size
        entries.append(e)
        print(f"{z.name}  {z.stat().st_size // 1024} KB  sha256 {sha}")
    if bad:
        return 1
    cat = {"schema": 3, "name": "TeckGrow agents", "packages": entries}
    (ROOT / "catalogue.json").write_text(json.dumps(cat, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"catalogue.json: {len(entries)} packages")
    return 0


if __name__ == "__main__":
    sys.exit(main())
