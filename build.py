"""Build K26K ActivityWatch Categorizer with PyInstaller, on the system you run it on.

    python build.py          (Windows: or double-click build.bat;  macOS / Linux: python3 build.py)

Creates a separate virtual environment in .build-venv (your normal Python stays untouched), installs
requirements-build.txt there and builds:

    Windows  dist/K26K-ActivityWatch-Categorizer.exe                   single file, no console window
    macOS    dist/K26K-ActivityWatch-Categorizer.app  and  dist/K26K-ActivityWatch-Categorizer-macOS-<arch>.zip
    Linux    dist/K26K-ActivityWatch-Categorizer      and  dist/K26K-ActivityWatch-Categorizer-linux-<arch>.tar.gz

plus a .sha256 file for the download. PyInstaller cannot cross-compile: build each system on that system
(the GitHub workflow .github/workflows/build.yml does macOS and Linux).

The update function finds its download by these file names (asset_name() in awcategorizer/updater.py), and the
released programs in use look for them: do not rename the files.
"""

import hashlib
import os
import platform
import re
import subprocess
import sys
import tarfile
import venv
from pathlib import Path

ROOT = Path(__file__).resolve().parent
VENV = ROOT / ".build-venv"
BUILD = ROOT / "build"
DIST = ROOT / "dist"
NAME = "K26K-ActivityWatch-Categorizer"
WIN = sys.platform == "win32"
MAC = sys.platform == "darwin"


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


def sha256_file(path: Path):
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    # LF line ending, so "sha256sum -c" / "shasum -a 256 -c" work everywhere
    (path.parent / f"{path.name}.sha256").write_bytes(f"{digest}  {path.name}\n".encode("ascii"))
    return digest


def arch() -> str:
    m = platform.machine().lower()
    return {"amd64": "x86_64", "aarch64": "arm64"}.get(m, m)


def main():
    ver = version()
    py = VENV / ("Scripts/python.exe" if WIN else "bin/python")
    if not py.exists():
        print(f"Creating build environment in {VENV} ...")
        venv.EnvBuilder(with_pip=True).create(VENV)
    run(py, "-m", "pip", "install", "--disable-pip-version-check", "-q", "-r", ROOT / "requirements-build.txt")

    assets = ROOT / "assets"
    args = ["--noconfirm", "--clean", "--name", NAME,
            "--add-data", f"{assets / 'icon.ico'}{os.pathsep}assets",   # icon of the window (Windows)
            "--add-data", f"{assets / 'icon.png'}{os.pathsep}assets",   # logo in the header, window icon elsewhere
            "--specpath", BUILD, "--workpath", BUILD / "work", "--distpath", DIST]
    if WIN:
        args += ["--onefile", "--windowed", "--version-file", version_file(ver), "--icon", assets / "icon.ico"]
    elif MAC:  # an .app bundle (onedir: one-file apps are deprecated on macOS); icon.png is turned into .icns
        args += ["--onedir", "--windowed", "--icon", assets / "icon.png",
                 "--osx-bundle-identifier", "io.github.unikum-sol.k26k-activitywatch-categorizer"]
    else:
        args += ["--onefile"]
    run(py, "-m", "PyInstaller", *args, ROOT / "categorizer.py")

    if WIN:
        out = DIST / f"{NAME}.exe"
    elif MAC:
        app = DIST / f"{NAME}.app"
        plist = app / "Contents" / "Info.plist"
        text = plist.read_text(encoding="utf-8")
        text = re.sub(r"(<key>CFBundleShortVersionString</key>\s*<string>)[^<]*", rf"\g<1>{ver}", text)
        plist.write_text(text, encoding="utf-8")
        run("codesign", "--force", "--deep", "--sign", "-", app)  # ad-hoc signature again after the edit
        out = DIST / f"{NAME}-macOS-{arch()}.zip"
        out.unlink(missing_ok=True)
        run("ditto", "-c", "-k", "--sequesterRsrc", "--keepParent", app, out)  # keeps permissions and links
    else:
        binary = DIST / NAME
        out = DIST / f"{NAME}-linux-{arch()}.tar.gz"
        with tarfile.open(out, "w:gz") as tar:
            info = tar.gettarinfo(str(binary), arcname=NAME)
            info.mode = 0o755
            info.uid = info.gid = 0
            info.uname = info.gname = ""
            with open(binary, "rb") as f:
                tar.addfile(info, f)
    digest = sha256_file(out)
    size = out.stat().st_size / 1024 / 1024
    print(f"\nBuilt {out} ({size:.1f} MB), version {ver}\nSHA-256: {digest}")


if __name__ == "__main__":
    os.chdir(ROOT)
    main()
