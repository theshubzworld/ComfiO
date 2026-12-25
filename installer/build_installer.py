"""Build the legacy browser launcher, portable ZIP and Inno Setup installer.

Never includes user_data/, node_modules/, .git/, or .wrangler/ in staged payloads.
"""

import hashlib
import json
import os
import shutil
import subprocess
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DIST_DIR = os.path.join(ROOT, "dist")
STAGING_DIR = os.path.join(DIST_DIR, "staging", "ComfiO")
with open(os.path.join(ROOT, "package.json"), encoding="utf-8") as package:
    VERSION = json.load(package)["version"]
CSC = r"C:\Windows\Microsoft.NET\Framework64\v4.0.30319\csc.exe"
ICON_PATH = os.path.join(ROOT, "desktop", "ui", "public", "icon.ico")
ISS_PATH = os.path.join(ROOT, "installer", "ComfiO.iss")


def find_iscc() -> str:
    candidates = [
        os.path.join(os.environ.get("LOCALAPPDATA", ""), "Programs", "Inno Setup 6", "ISCC.exe"),
        r"C:\Program Files (x86)\Inno Setup 6\ISCC.exe",
        r"C:\Program Files\Inno Setup 6\ISCC.exe",
    ]
    for p in candidates:
        if p and os.path.isfile(p):
            return p
    found = shutil.which("ISCC") or shutil.which("iscc")
    if found:
        return found
    raise FileNotFoundError("Inno Setup 6 (ISCC.exe) is required to build the Windows Setup executable.")


def sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def compile_launcher(cs_file: str, out_exe: str):
    args = [
        CSC,
        "/nologo",
        "/target:winexe",
        f"/out:{out_exe}",
        "/r:System.Windows.Forms.dll",
        "/r:System.Drawing.dll",
    ]
    if os.path.isfile(ICON_PATH):
        args.append(f"/win32icon:{ICON_PATH}")
    args.append(cs_file)
    subprocess.run(args, check=True)


def stage_clean_app(launcher_exe: str):
    if os.path.isdir(STAGING_DIR):
        shutil.rmtree(STAGING_DIR)
    os.makedirs(STAGING_DIR, exist_ok=True)
    shutil.copy2(launcher_exe, os.path.join(STAGING_DIR, "ComfiO.exe"))
    if os.path.isfile(ICON_PATH):
        pub_dst = os.path.join(STAGING_DIR, "desktop", "ui", "public")
        os.makedirs(pub_dst, exist_ok=True)
        shutil.copy2(ICON_PATH, os.path.join(pub_dst, "icon.ico"))
    readme = os.path.join(ROOT, "README.md")
    if os.path.isfile(readme):
        shutil.copy2(readme, os.path.join(STAGING_DIR, "README.md"))

    os.makedirs(os.path.join(STAGING_DIR, "cloud"), exist_ok=True)
    shutil.copy2(os.path.join(ROOT, "cloud", "schema.sql"), os.path.join(STAGING_DIR, "cloud"))
    shutil.copy2(os.path.join(ROOT, "LICENSE"), STAGING_DIR)
    for rel_dir in ("desktop/core", "desktop/ui/dist", "custom_nodes"):
        src_dir = os.path.join(ROOT, rel_dir.replace("/", os.sep))
        for r, dirs, files in os.walk(src_dir):
            dirs[:] = [d for d in dirs if d not in ("__pycache__", "node_modules", "user_data", ".git")]
            rel_sub = os.path.relpath(r, src_dir)
            out_dir = os.path.join(STAGING_DIR, rel_dir.replace("/", os.sep)) if rel_sub == "." else os.path.join(STAGING_DIR, rel_dir.replace("/", os.sep), rel_sub)
            os.makedirs(out_dir, exist_ok=True)
            for fn in files:
                if (rel_dir != "desktop/ui/dist" and not fn.endswith(".py")) or fn.startswith("."):
                    continue
                shutil.copy2(os.path.join(r, fn), os.path.join(out_dir, fn))


def zip_staging(out_zip: str):
    with zipfile.ZipFile(out_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for r, _, files in os.walk(STAGING_DIR):
            for fn in files:
                fp = os.path.join(r, fn)
                rel = os.path.relpath(fp, STAGING_DIR).replace("\\", "/")
                zf.write(fp, arcname=rel)


def main():
    if not os.path.isfile(CSC):
        raise FileNotFoundError(f"csc.exe not found at {CSC}")
    dist_idx = os.path.join(ROOT, "desktop", "ui", "dist", "index.html")
    if not os.path.isfile(dist_idx):
        raise FileNotFoundError("Build desktop/ui first with `npm run build`.")
    iscc = find_iscc()

    os.makedirs(DIST_DIR, exist_ok=True)
    launcher_exe = os.path.join(DIST_DIR, "ComfiO.exe")
    compile_launcher(os.path.join(ROOT, "installer", "ComfiOLauncher.cs"), launcher_exe)

    stage_clean_app(launcher_exe)

    portable_zip = os.path.join(DIST_DIR, f"ComfiO-v{VERSION}.zip")
    zip_staging(portable_zip)

    subprocess.run([iscc, ISS_PATH], check=True)
    shutil.rmtree(os.path.join(DIST_DIR, "staging"), ignore_errors=True)
    setup_exe = os.path.join(DIST_DIR, f"ComfiO-Inno-Setup-{VERSION}.exe")
    if not os.path.isfile(setup_exe):
        raise FileNotFoundError(f"Expected Inno Setup output missing: {setup_exe}")

    sums_path = os.path.join(DIST_DIR, "SHA256SUMS.txt")
    lines = [f"{sha256_file(p)}  {os.path.basename(p)}" for p in (launcher_exe, portable_zip, setup_exe)]
    with open(sums_path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")

    print("\n".join(lines))


if __name__ == "__main__":
    main()
