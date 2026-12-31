"""Builds DiskAtlas-Setup.exe: DiskAtlas.exe with everything it needs (PyInstaller) in a normal Windows installer
(Inno Setup).

    python installer/build_setup.py            -> dist/DiskAtlas-Setup.exe
    python installer/build_setup.py --test     -> dist/DiskAtlas-Test-Setup.exe (installs as "DiskAtlas Test")

Needs Inno Setup 6 (winget install JRSoftware.InnoSetup). The build uses its own Python environment in the temp
folder, so your own Python isn't touched."""
import argparse
import getpass
import hashlib
import os
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
HERE = ROOT / "installer"
WORK = pathlib.Path(tempfile.gettempdir()) / "diskatlas-build"


def find_iscc():
    places = [os.environ.get("LOCALAPPDATA", "") + r"\Programs", os.environ.get("ProgramFiles(x86)", ""), os.environ.get("ProgramFiles", "")]
    for base in places:
        exe = pathlib.Path(base) / "Inno Setup 6" / "ISCC.exe"
        if exe.exists():
            return exe
    sys.exit("Inno Setup 6 isn't installed. Get it with:  winget install JRSoftware.InnoSetup")


def run(*cmd):
    print(">", " ".join(str(c) for c in cmd), flush=True)
    subprocess.run([str(c) for c in cmd], check=True)


def check_private(folder: pathlib.Path):
    """The build must not contain the name of the Windows account it was made with."""
    name = getpass.getuser()
    needles = [name.lower().encode(), name.lower().encode("utf-16-le")]
    hits = [p for p in folder.rglob("*") if p.is_file() and any(n in p.read_bytes().lower() for n in needles)]
    if hits:
        sys.exit("Found your account name in: " + ", ".join(str(p.relative_to(folder)) for p in hits))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--test", action="store_true", help="build an installer that installs under another name")
    args = ap.parse_args()
    v = re.search(r'^VERSION = "(\d+\.\d+\.\d+)"', (ROOT / "diskatlas" / "server.py").read_text(encoding="utf-8"), re.M).group(1)
    iscc = find_iscc()

    py = WORK / "env" / "Scripts" / "python.exe"
    if py.exists() and subprocess.run([str(py), "-m", "pip", "--version"], capture_output=True).returncode:
        shutil.rmtree(WORK / "env", ignore_errors=True)  # Windows cleans the temp folder now and then
    if not py.exists():
        run(sys.executable, "-m", "venv", WORK / "env")
    run(py, "-m", "pip", "install", "-q", "--disable-pip-version-check", "-r", ROOT / "requirements.txt", "pyinstaller")

    nums = ", ".join(v.split(".") + ["0"])
    info = HERE / "version_info.txt"
    info.write_text(f"""VSVersionInfo(
  ffi=FixedFileInfo(filevers=({nums}), prodvers=({nums})),
  kids=[StringFileInfo([StringTable('040904B0', [
    StringStruct('CompanyName', 'hypnix'), StringStruct('FileDescription', 'DiskAtlas'),
    StringStruct('FileVersion', '{v}'), StringStruct('ProductName', 'DiskAtlas'), StringStruct('ProductVersion', '{v}'),
    StringStruct('LegalCopyright', 'MIT License'), StringStruct('OriginalFilename', 'DiskAtlas.exe')])]),
    VarFileInfo([VarStruct('Translation', [1033, 1200])])])
""", encoding="utf-8")
    try:
        run(py, "-m", "PyInstaller", "--noconfirm", "--clean", "--log-level", "WARN", "--distpath", WORK / "dist",
            "--workpath", WORK / "work", HERE / "diskatlas.spec")
    finally:
        info.unlink(missing_ok=True)
    built = WORK / "dist" / "DiskAtlas"
    check_private(built)

    out = ROOT / "dist"
    out.mkdir(exist_ok=True)
    run(iscc, "/Q", f"/DAppVersion={v}", f"/DDistDir={built}", f"/DOutDir={out}", *(["/DTestBuild=1"] if args.test else []),
        HERE / "diskatlas.iss")
    setup = out / ("DiskAtlas-Test-Setup.exe" if args.test else "DiskAtlas-Setup.exe")
    print(f"\nBuilt {setup.name} {v}, {setup.stat().st_size / 1e6:.1f} MB\nSHA-256 {hashlib.sha256(setup.read_bytes()).hexdigest()}")


if __name__ == "__main__":
    main()
