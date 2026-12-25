"""Build the offline Windows app from the current production UI and Python core."""
import json
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "release" / "Windows"
WORK = ROOT / "release" / "windows-build"
VERSION = json.loads((ROOT / "package.json").read_text())["version"]


def build():
    WORK.mkdir(parents=True, exist_ok=True)
    os.environ["PYINSTALLER_CONFIG_DIR"] = str(WORK / "cache")
    subprocess.run(["npm.cmd", "--prefix", "desktop/ui", "run", "build"], cwd=ROOT, check=True)
    cmd = [sys.executable, "-m", "PyInstaller", "--noconfirm", "--onefile", "--windowed", "--noupx",
           "--log-level", "WARN", "--paths", str(ROOT / "desktop/core"),
           "--icon", str(ROOT / "desktop/ui/public/icon.ico"),
           "--name", "ComfiO-" + VERSION, "--distpath", str(OUT), "--workpath", str(WORK),
           "--specpath", str(WORK), "--hidden-import", "uvicorn.loops.asyncio",
           "--hidden-import", "uvicorn.protocols.http.h11_impl", "--hidden-import", "uvicorn.lifespan.on"]
    for package in ("numpy", "pandas", "scipy", "matplotlib", "torch", "tensorflow", "PySide6",
                    "PyQt5", "IPython", "tkinter", "pytest", "websockets", "httptools", "uvloop",
                    "watchfiles", "multipart", "setuptools", "jupyter", "cv2", "trio", "sqlalchemy"):
        cmd.extend(["--exclude-module", package])
    for source, dest in (("desktop/ui/dist", "desktop/ui/dist"), ("cloud/schema.sql", "cloud"),
                         ("custom_nodes/z_comfio_smart_dl/__init__.py", "custom_nodes/z_comfio_smart_dl")):
        cmd.extend(["--add-data", str(ROOT / source) + os.pathsep + dest])
    cmd.append(str(ROOT / "installer/windows_app.py"))
    subprocess.run(cmd, cwd=ROOT, check=True)
    exe = OUT / ("ComfiO-" + VERSION + ".exe")
    subprocess.run([str(exe), "--check-only"], cwd=OUT, check=True, timeout=90)
    print("Verified", exe)


if __name__ == "__main__":
    build()
