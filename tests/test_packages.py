"""Checks for every package in this repository. Run with `pytest` where the tool is installed."""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import build  # noqa: E402

PACKAGES = sorted((ROOT / "packages").glob("*/package.json"))


@pytest.mark.parametrize("mf", PACKAGES, ids=lambda p: p.parent.name)
def test_manifest_is_valid(mf):
    core = pytest.importorskip("tgagent.packages")
    assert core.validate(json.loads(mf.read_text(encoding="utf-8"))) == []


@pytest.mark.parametrize("mf", PACKAGES, ids=lambda p: p.parent.name)
def test_entries_and_samples_exist(mf):
    m = json.loads(mf.read_text(encoding="utf-8"))
    for part in m.get("connectors", []) + m.get("agents", []):
        assert (mf.parent / part["entry"]).is_file(), part["entry"]
    for folder in (m.get("sample") or {}).get("folders", {}).values():
        assert (mf.parent / folder).is_dir(), folder


def test_ids_are_unique_across_packages():
    seen = {}
    for mf in PACKAGES:
        m = json.loads(mf.read_text(encoding="utf-8"))
        for x in [m["id"]] + [p["id"] for p in m.get("connectors", []) + m.get("agents", [])]:
            assert x not in seen, f"{x} is used by {seen[x]} and {m['id']}"
            seen[x] = m["id"]


def test_zips_are_reproducible(tmp_path):
    folder = PACKAGES[0].parent
    a = build.build_zip(folder, tmp_path / "a.zip")
    b = build.build_zip(folder, tmp_path / "b.zip")
    assert a == b == hashlib.sha256((tmp_path / "a.zip").read_bytes()).hexdigest()


def test_package_installs_from_its_zip(tmp_path, monkeypatch):
    """The zip a person downloads must install in the tool exactly as the folder does."""
    pytest.importorskip("tgagent")
    monkeypatch.setenv("TGAGENT_HOME", str(tmp_path / "home"))
    import importlib
    from tgagent import paths
    importlib.reload(paths)
    from tgagent import packages
    importlib.reload(packages)
    for mf in PACKAGES:
        z = tmp_path / (mf.parent.name + ".zip")
        build.build_zip(mf.parent, z)
        preview = packages.inspect(z)
        assert [p["id"] for p in preview["packages"]] == [mf.parent.name]
        assert not preview["packages"][0]["errors"]
        packages.install_staged(preview["token"], [mf.parent.name], skip_requirements=True)
    for aid in packages.agents_meta():
        assert packages.load_agent(aid).needs
