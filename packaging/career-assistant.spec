# -*- mode: python ; coding: utf-8 -*-
# PyInstaller >= 6 spec. Build from repo root:
#   (cd frontend && npm ci && npm run build)
#   backend/venv/bin/pyinstaller --clean --noconfirm packaging/career-assistant.spec
#
# Env overrides:
#   CA_ONEFILE=1|0  single-file exe (default: 1 on Windows/macOS, 0 on Linux)
#   CA_CONSOLE=1    keep a console attached (debugging)
import glob
import os
import platform
import re
import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files, collect_submodules, copy_metadata

SPEC_DIR = SPECPATH
ROOT = os.path.dirname(SPEC_DIR)

IS_LINUX = platform.system() == "Linux"
IS_WINDOWS = platform.system() == "Windows"
IS_MACOS = platform.system() == "Darwin"
ONEFILE = os.environ.get("CA_ONEFILE", "1" if (IS_WINDOWS or IS_MACOS) else "0") == "1"
CONSOLE = os.environ.get("CA_CONSOLE", "0") == "1"

with open(os.path.join(ROOT, "backend", "app", "__init__.py"), encoding="utf-8") as fh:
    APP_VERSION = re.search(r'__version__\s*=\s*"([^"]+)"', fh.read()).group(1)

FRONTEND_DIST = os.path.join(ROOT, "frontend", "dist")
if not os.path.isfile(os.path.join(FRONTEND_DIST, "index.html")):
    raise SystemExit("frontend/dist/index.html missing — build the frontend first")

ENTRY = os.path.join(ROOT, "backend", "careerassistant", "__main__.py")
RUNTIME_HOOK = os.path.join(SPEC_DIR, "runtime_hook.py")

hiddenimports = [
    "aiosqlite",
    # Alembic migration modules ship as DATA and are loaded at runtime, so
    # PyInstaller never walks their imports. An app module imported only by
    # a migration is therefore invisible to the import graph and must be
    # named here, or the frozen upgrade dies with ModuleNotFoundError.
    # Guarded by tests/test_packaging_data.py.
    "app.services.cv.cv_restore_fold",
]
GI_REPOSITORIES = ["GLib", "GObject", "Gio", "Gdk", "Gtk", "Pango", "cairo", "WebKit2"]
if IS_LINUX:
    hiddenimports += [
        "webview.platforms.gtk",
        *[f"gi.repository.{ns}" for ns in GI_REPOSITORIES],
        *collect_submodules("gi.overrides"),
    ]
elif IS_WINDOWS:
    hiddenimports += [
        "webview.platforms.winforms",
        "webview.platforms.edgechromium",
        "webview.platforms.win32",
    ]
elif IS_MACOS:
    hiddenimports += ["webview.platforms.cocoa"]

sys.path.insert(0, SPEC_DIR)
from bundle_data import builtin_data_entries  # noqa: E402

datas = [
    (FRONTEND_DIST, "frontend/dist"),
    (os.path.join(ROOT, "backend", "alembic"), "alembic"),
    (os.path.join(ROOT, "backend", "alembic.ini"), "."),
    # Builtin extension bundles (manifests + per-bundle docs trees): the
    # registry validates every manifest at registration and fails closed,
    # and the admin docs surface serves the markdown. PyInstaller does not
    # collect sibling data files, so they ship explicitly.
    *builtin_data_entries(Path(ROOT)),
    # Family language catalog (ADR-0024) — cv_languages.py json-loads it at
    # import time, so the frozen bundle must carry it at app/data/catalogs.
    (os.path.join(ROOT, "backend", "app", "data"), "app/data"),
    # Embedded CV WOFF2 subsets + OFL license read beside cv_fonts.py at render.
    (
        os.path.join(ROOT, "backend", "app", "services", "cv", "cv_fonts"),
        os.path.join("app", "services", "cv", "cv_fonts"),
    ),
    # Vendored family extension-contract set (ADR-0040 / plan 32): the
    # registry validates manifests against the envelope schema at
    # registration — frozen builds read it from the bundle's contracts/.
    (os.path.join(ROOT, "contracts"), "contracts"),
    # T2 sandbox child bootstrap (plan 32 Phase 5 follow-up): spawned as
    # `<interpreter> -I -B child.py`, so it must ship as a REAL FILE, not
    # a compiled module — the frozen layout is
    # `sys._MEIPASS/app/extensions/runtime/sandbox/child.py` (the
    # capability check in app/extensions/runtime/sandbox/runtime.py
    # probes exactly this path and self-disables T2 with the remedy when
    # the interpreter half is missing — frozen builds bundle none).
    (
        os.path.join(ROOT, "backend", "app", "extensions", "runtime", "sandbox", "child.py"),
        os.path.join("app", "extensions", "runtime", "sandbox"),
    ),
]
datas += collect_data_files("webview")
# Family auth-kit loads its vendored route-class contract JSON at import
# time; PyInstaller only collects Python modules unless package data is
# requested explicitly. Keep this at nx_auth/contracts/.
datas += collect_data_files("nx_auth", includes=["contracts/*.json"])

# PDF engine (plan 76): the playwright package carries its node driver as
# package data — without it the frozen app cannot launch any browser. The
# browsers themselves are NOT bundled here: Linux packages copy a
# `ms-playwright` tree next to the executable after PyInstaller (see
# build-linux.sh); Windows relies on the system Edge/Chrome channels.
try:
    datas += collect_data_files("playwright")
    hiddenimports += ["playwright", "playwright.async_api", "playwright.sync_api"]
    hiddenimports += collect_submodules("playwright")
except Exception:
    pass

# fastmcp reads its own distribution metadata at import time (it probes the
# `fastmcp-slim` dist first, then falls back to `fastmcp`); PyInstaller does
# not ship dist-info unless asked. `fastmcp-slim` is optional — CI installs
# only `fastmcp`.
datas += copy_metadata("fastmcp")
try:
    datas += copy_metadata("fastmcp-slim")
except Exception:
    pass

# sqlite-vec loads its native vec0 extension from beside its package at runtime;
# collect_data_files skips shared libraries, so include the wheel's binary.
import sqlite_vec  # noqa: E402

_sqlite_vec_dir = os.path.dirname(sqlite_vec.__file__)
_sqlite_vec_libs = [
    name
    for name in ("vec0.so", "vec0.dll", "vec0.dylib")
    if os.path.isfile(os.path.join(_sqlite_vec_dir, name))
]
if not _sqlite_vec_libs:
    raise SystemExit("sqlite_vec native extension is missing from the build environment")
for _sqlite_vec_lib in _sqlite_vec_libs:
    datas.append((os.path.join(_sqlite_vec_dir, _sqlite_vec_lib), "sqlite_vec"))

if IS_LINUX:
    typelib_dirs = [
        d for d in os.environ.get("GI_TYPELIB_PATH", "").split(":") if d and os.path.isdir(d)
    ]
    for pattern in (
        "/usr/lib/*/girepository-1.0",
        "/usr/lib64/girepository-1.0",
        "/usr/lib/girepository-1.0",
    ):
        typelib_dirs += [d for d in glob.glob(pattern) if os.path.isdir(d)]
    seen = set()
    for d in typelib_dirs:
        for name in sorted(os.listdir(d)):
            if name.endswith(".typelib") and name not in seen:
                seen.add(name)
                datas.append((os.path.join(d, name), "gi_typelibs"))
    schema_dir = "/usr/share/glib-2.0/schemas"
    if os.path.isdir(schema_dir):
        for name in sorted(os.listdir(schema_dir)):
            if name.endswith(".compiled"):
                datas.append((os.path.join(schema_dir, name), "share/glib-2.0/schemas"))

a = Analysis(
    [ENTRY],
    pathex=[os.path.join(ROOT, "backend")],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[os.path.join(SPEC_DIR, "hooks")],
    runtime_hooks=[RUNTIME_HOOK],
    excludes=["tkinter", "test", "pytest", "IPython", "matplotlib", "pandas", "numpy"],
    noarchive=False,
)
pyz = PYZ(a.pure)

exe_kwargs = dict(
    name="CareerAssistant" if (IS_WINDOWS or IS_MACOS) else "careerassistant",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=CONSOLE,
    disable_windowed_traceback=False,
)

if ONEFILE:
    exe = EXE(pyz, a.scripts, a.binaries, a.datas, [], **exe_kwargs)
else:
    exe = EXE(pyz, a.scripts, [], exclude_binaries=True, **exe_kwargs)
    coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name="careerassistant")
