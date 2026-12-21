"""Build dist\\K26K-ActivityWatch-Categorizer.exe with PyInstaller.

    python build.py          (or double-click build.bat)

Creates a separate virtual environment in .build-venv\\ (your normal Python stays untouched),
installs requirements-build.txt there and builds a single-file Windows .exe without console window.
"""

import hashlib
import os
import re
import subprocess
import sys
import venv
from pathlib import Path

ROOT = Path(__file__).resolve().parent
VENV = ROOT / ".build-venv"
BUILD = ROOT / "build"
DIST = ROOT / "dist"
NAME = "K26K-ActivityWatch-Categorizer"


def version() -> str:
    text = (ROOT / "awcategorizer" / "__init__.py").read_text(encoding="utf-8")
    return re.search(r'__version__\s*=\s*"([^"]+)"', text).group(1)


def run(*cmd):
    print(">", " ".join(str(c) for c in cmd))
    subprocess.run([str(c) for c in cmd], check=True, cwd=ROOT)


def version_file(ver: str) -> Path:
    """Windows file properties (Details tab) for the .exe."""
    nums = [int(x) for x in re.findall(r"\d+", ver)][:4]
    nums += [0] * (4 - len(nums))
    tup = ", ".join(str(n) for n in nums)
    content = f"""VSVersionInfo(
  ffi=FixedFileInfo(filevers=({tup}), prodvers=({tup}), mask=0x3f, flags=0x0, OS=0x40004,
                    fileType=0x1, subtype=0x0, date=(0, 0)),
  kids=[
    StringFileInfo([StringTable('040904B0', [
      StringStruct('CompanyName', 'K26K'),
      StringStruct('FileDescription', 'K26K ActivityWatch Categorizer'),
      StringStruct('FileVersion', '{ver}'),
      StringStruct('InternalName', '{NAME}'),
      StringStruct('LegalCopyright', 'GPL-3.0'),
      StringStruct('OriginalFilename', '{NAME}.exe'),
      StringStruct('ProductName', 'K26K ActivityWatch Categorizer'),
      StringStruct('ProductVersion', '{ver}')])]),
    VarFileInfo([VarStruct('Translation', [1033, 1200])])
  ]
)
"""
    BUILD.mkdir(exist_ok=True)
    path = BUILD / "version_info.txt"
    path.write_text(content, encoding="utf-8")
    return path


def main():
    if sys.platform != "win32":
        sys.exit("The .exe can only be built on Windows.")
    ver = version()
    py = VENV / "Scripts" / "python.exe"
    if not py.exists():
        print(f"Creating build environment in {VENV} ...")
        venv.EnvBuilder(with_pip=True).create(VENV)
    run(py, "-m", "pip", "install", "--disable-pip-version-check", "-q", "-r", ROOT / "requirements-build.txt")

    run(py, "-m", "PyInstaller",
        "--noconfirm", "--clean", "--onefile", "--windowed",
        "--name", NAME,
        "--version-file", version_file(ver),
        "--icon", ROOT / "assets" / "icon.ico",                               # icon of the .exe file
        "--add-data", f"{ROOT / 'assets' / 'icon.ico'}{os.pathsep}assets",   # icon of the window
        "--add-data", f"{ROOT / 'assets' / 'icon.png'}{os.pathsep}assets",   # logo in the header
        "--specpath", BUILD, "--workpath", BUILD / "work", "--distpath", DIST,
        ROOT / "categorizer.py")

    exe = DIST / f"{NAME}.exe"
    digest = hashlib.sha256(exe.read_bytes()).hexdigest()
    # LF line ending, so "sha256sum -c" also works on Linux / Git Bash
    (DIST / f"{NAME}.exe.sha256").write_bytes(f"{digest}  {exe.name}\n".encode("ascii"))
    size = exe.stat().st_size / 1024 / 1024
    print(f"\nBuilt {exe} ({size:.1f} MB), version {ver}\nSHA-256: {digest}")


if __name__ == "__main__":
    os.chdir(ROOT)
    main()
