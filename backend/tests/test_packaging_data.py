"""The packaged bundle carries every builtin extension data file.

The registry validates each builtin ``manifest.json`` at registration and
fails closed, so a frozen build that omits them cannot start. PyInstaller
does not collect sibling data files, so the spec adds them through
``packaging/bundle_data.py``; this test pins that projection.
"""

from __future__ import annotations

import importlib.util
import re
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
PACKAGING = REPO_ROOT / "packaging"
BUILTIN = REPO_ROOT / "backend" / "app" / "extensions" / "builtin"
SPEC = PACKAGING / "career-assistant.spec"
APP = REPO_ROOT / "backend" / "app"
MIGRATIONS = REPO_ROOT / "backend" / "alembic" / "versions"
_MIGRATION_APP_IMPORT = re.compile(
    r"^\s*(?:from\s+(app(?:\.[A-Za-z0-9_]+)+)\s+import|import\s+(app(?:\.[A-Za-z0-9_]+)+))",
    re.MULTILINE,
)


def _bundle_data():
    spec = importlib.util.spec_from_file_location(
        "career_packaging_bundle_data", PACKAGING / "bundle_data.py"
    )
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_every_builtin_manifest_and_doc_tree_is_packaged():
    entries = _bundle_data().builtin_data_entries(REPO_ROOT)
    included = {Path(source).resolve() for source, _ in entries}
    expected = {
        path.resolve()
        for path in BUILTIN.rglob("*")
        if path.is_file() and path.suffix in {".json", ".md"} and "__pycache__" not in path.parts
    }
    missing = sorted(str(path.relative_to(REPO_ROOT)) for path in expected - included)
    assert not missing, f"builtin data files missing from the frozen bundle: {missing}"


def test_bundle_entries_land_under_the_extension_package():
    entries = _bundle_data().builtin_data_entries(REPO_ROOT)
    assert entries
    for source, destination in entries:
        assert destination == "app/extensions/builtin" or destination.startswith(
            "app/extensions/builtin/"
        ), (source, destination)
        assert "__pycache__" not in source
        assert not source.endswith(".pyc")


def test_the_spec_uses_the_shared_projection():
    text = SPEC.read_text(encoding="utf-8")
    assert "from bundle_data import builtin_data_entries" in text
    assert "builtin_data_entries(Path(ROOT))" in text


def test_auth_kit_route_class_contract_data_is_collected_and_shipped():
    """auth-kit's route-class loader reads its vendored JSON at import time."""
    text = SPEC.read_text(encoding="utf-8")
    assert 'collect_data_files("nx_auth", includes=["contracts/*.json"])' in text

    from PyInstaller.utils.hooks import collect_data_files

    spec = importlib.util.find_spec("nx_auth")
    assert spec and spec.submodule_search_locations
    package_root = Path(next(iter(spec.submodule_search_locations))).resolve()
    contract = (package_root / "contracts" / "api-route-classes.json").resolve()
    assert contract.is_file()
    # Every JSON data file auth-kit ships is matched by the spec's include.
    json_files = sorted(p.resolve() for p in package_root.rglob("*.json"))
    assert contract in json_files
    assert all(path.is_relative_to(package_root / "contracts") for path in json_files), json_files

    collected = {
        (Path(source).resolve(), str(destination).replace("\\", "/"))
        for source, destination in collect_data_files("nx_auth", includes=["contracts/*.json"])
    }
    assert (contract, "nx_auth/contracts") in collected
    assert all(any(source == path for source, _ in collected) for path in json_files)


SEED_DATA = _bundle_data().seed_pack_root(REPO_ROOT)


def test_official_index_snapshot_ships_under_the_packaged_data_dir():
    assert (SEED_DATA / "official" / "index.json").is_file()
    assert not (SEED_DATA / "bundled").exists()
    text = SPEC.read_text(encoding="utf-8")
    assert 'os.path.join(ROOT, "backend", "app", "data"), "app/data"' in text


def _migration_only_app_modules() -> dict[str, list[str]]:
    runtime = "\n".join(
        path.read_text(encoding="utf-8", errors="ignore") for path in APP.rglob("*.py")
    )
    found: dict[str, list[str]] = {}
    for path in sorted(MIGRATIONS.glob("*.py")):
        for match in _MIGRATION_APP_IMPORT.finditer(path.read_text(encoding="utf-8")):
            module = match.group(1) or match.group(2)
            if module not in runtime:
                found.setdefault(module, []).append(path.name)
    return found


def test_every_migration_only_app_module_is_a_hidden_import():
    """Migrations ship as data, so PyInstaller cannot follow their imports.

    A frozen upgrade imports each migration module by path; an app module
    that only a migration imports never enters the import graph and crashes
    the bundled `upgrade head` with ModuleNotFoundError. Every such module
    must be named in the spec's ``hiddenimports``.
    """
    spec_text = SPEC.read_text(encoding="utf-8")
    missing = [
        f"{module} (imported by {', '.join(files)})"
        for module, files in _migration_only_app_modules().items()
        if f'"{module}"' not in spec_text
    ]
    assert not missing, (
        "app modules imported only by an Alembic migration are outside PyInstaller's "
        f"import graph and must be listed in the spec's hiddenimports: {missing}"
    )


def test_cv_fonts_and_sqlite_vec_native_library_are_shipped():
    text = SPEC.read_text(encoding="utf-8")
    assert 'os.path.join(ROOT, "backend", "app", "services", "cv", "cv_fonts")' in text
    assert 'os.path.join("app", "services", "cv", "cv_fonts")' in text
    fonts = APP / "services" / "cv" / "cv_fonts"
    for name in (
        "inter-latin.woff2",
        "inter-greek.woff2",
        "inter-latin-ext.woff2",
        "sourceserif-latin.woff2",
        "sourceserif-greek.woff2",
        "sourceserif-latin-ext.woff2",
        "OFL.txt",
    ):
        assert (fonts / name).is_file(), f"missing embedded CV font {name}"
    assert "import sqlite_vec" in text
    assert '("vec0.so", "vec0.dll", "vec0.dylib")' in text
    assert 'datas.append((os.path.join(_sqlite_vec_dir, _sqlite_vec_lib), "sqlite_vec"))' in text


def test_contract_readers_resolve_under_the_frozen_bundle(monkeypatch, tmp_path):
    import sys

    from app.api.v1 import ai_admin
    from app.extensions import market_data

    contracts = tmp_path / "contracts"
    contracts.mkdir()
    (contracts / "search-providers.json").write_text("{}", encoding="utf-8")
    (contracts / "extension-manifest.schema.json").write_text("{}", encoding="utf-8")
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "_MEIPASS", str(tmp_path), raising=False)

    assert ai_admin._provider_catalog_path() == contracts / "search-providers.json"
    assert market_data._manifest_schema_path() == contracts / "extension-manifest.schema.json"
