# PyInstaller recipe for DiskAtlas.exe (run through installer/build_setup.py, which also makes the Setup.exe).
import pathlib
import sys
from importlib import metadata

from PyInstaller.utils.hooks import collect_submodules

ROOT = pathlib.Path(SPECPATH).parent   # noqa: F821  (SPECPATH is set by PyInstaller)


def license_files():
    """The license texts of everything that is bundled."""
    out = []
    for name in ("pywebview", "pythonnet", "clr_loader", "proxy_tools", "bottle", "typing_extensions", "cffi", "pycparser", "pyinstaller"):
        try:
            files = metadata.files(name) or []
        except metadata.PackageNotFoundError:
            continue
        for f in files:
            if ".dist-info" in str(f) and any(w in f.name.upper() for w in ("LICENSE", "LICENCE", "COPYING", "METADATA", "NOTICE")):
                out.append((str(f.locate()), f"licenses/{name}"))
    python = pathlib.Path(sys.base_prefix) / "LICENSE.txt"
    if python.exists():
        out.append((str(python), "licenses/python"))
    return out


a = Analysis(   # noqa: F821
    [str(ROOT / "DiskAtlas.pyw")],
    pathex=[str(ROOT)],
    datas=[(str(ROOT / "web"), "web"), (str(ROOT / "LICENSE"), "."), *license_files()],
    hiddenimports=collect_submodules("diskatlas"),
    excludes=["tkinter", "test", "unittest", "pydoc_data", "PyQt5", "PyQt6", "PySide2", "PySide6", "gi"],
    noarchive=False,
)
pyz = PYZ(a.pure)   # noqa: F821
exe = EXE(   # noqa: F821
    pyz, a.scripts, [],
    exclude_binaries=True,
    name="DiskAtlas",
    icon=str(ROOT / "web" / "icon.ico"),
    console=False,
    upx=False,
    version=str(pathlib.Path(SPECPATH) / "version_info.txt"),   # noqa: F821  (written by build_setup.py)
)
coll = COLLECT(exe, a.binaries, a.datas, upx=False, name="DiskAtlas")   # noqa: F821
