# PyInstaller spec — one-folder build.
# Build on Windows:  pyinstaller proofreader.spec --noconfirm
# Output: dist/Proofreader/Proofreader.exe
#
# The pyspellchecker dictionary data files MUST be bundled or spelling
# checks fail in the packaged app; collect_data_files handles that, and
# CI smoke-tests it via `Proofreader.exe --self-test`.

from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files

ROOT = Path(SPECPATH)

datas = [(str(ROOT / "assets" / "icon.png"), "assets")]
datas += collect_data_files("spellchecker")

a = Analysis(
    [str(ROOT / "run.py")],
    pathex=[str(ROOT / "src")],
    binaries=[],
    datas=datas,
    hiddenimports=["spellchecker", "pypdf"],
    hookspath=[],
    runtime_hooks=[],
    excludes=["matplotlib", "scipy", "numpy", "pandas"],
    noarchive=False,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="Proofreader",
    debug=False,
    strip=False,
    upx=False,
    console=False,
    icon=str(ROOT / "assets" / "icon.ico"),
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name="Proofreader",
)
