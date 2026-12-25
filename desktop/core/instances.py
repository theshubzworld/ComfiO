"""Multi-ComfyUI Installation Manager.

Discovers, validates, persists, and switches multiple ComfyUI installations
(ComfyUI Portable, App\\ComfyUI, and manual flat installs) inside user_data/comfy_instances.json.
"""

import ctypes
import os
import string
import subprocess
import time
import uuid
from typing import Any, Dict, List, Optional, Tuple

import comfy_runtime
import state

INSTANCES_FILE = "comfy_instances.json"


def _mounted_fixed_drives() -> List[str]:
    try:
        if os.name == "nt":
            bitmask = ctypes.windll.kernel32.GetLogicalDrives()
            out = []
            for idx, ch in enumerate(string.ascii_uppercase):
                if bitmask & (1 << idx):
                    d = f"{ch}:\\"
                    # DriveType 3 = DRIVE_FIXED
                    if ctypes.windll.kernel32.GetDriveTypeW(d) == 3:
                        out.append(d)
            if out:
                return out
    except Exception:
        pass
    return [d for d in ("C:\\", "D:\\", "E:\\") if os.path.isdir(d)]


def inspect_comfy_folder(raw_path: str) -> Optional[Dict[str, Any]]:
    """Resolve any ComfyUI root or App\\ComfyUI folder into normalized layout metadata."""
    p = os.path.abspath((raw_path or "").strip().strip('"'))
    if not p or not os.path.isdir(p):
        return None

    layouts: List[Tuple[str, Tuple[str, ...]]] = [
        ("App Portable", ("App", "ComfyUI")),
        ("Windows Portable", ("ComfyUI_windows_portable", "ComfyUI")),
        ("Portable", ("ComfyUI",)),
        ("Standalone / Flat", ()),
    ]

    for label, rel in layouts:
        comfy_dir = os.path.join(p, *rel) if rel else p
        main_py = os.path.join(comfy_dir, "main.py")
        if os.path.isfile(main_py):
            # Guard against stray non-ComfyUI folders by requiring core ComfyUI modules
            looks_real = (
                os.path.isdir(os.path.join(comfy_dir, "comfy"))
                or os.path.isfile(os.path.join(comfy_dir, "execution.py"))
                or os.path.isfile(os.path.join(comfy_dir, "nodes.py"))
            )
            if not looks_real:
                continue
            # Normalize root when user explicitly picked ...\App\ComfyUI or ...\ComfyUI
            root = p
            if not rel:
                bn = os.path.basename(p).lower()
                parent = os.path.dirname(p)
                if bn == "comfyui":
                    if os.path.basename(parent).lower() == "app":
                        root = os.path.dirname(parent)
                        label = "App Portable"
                    elif os.path.isdir(os.path.join(parent, "python_embeded")):
                        root = parent
                        label = "Portable"
            py_exe, is_emb = comfy_runtime.find_python_exe(root)
            default_name = os.path.basename(root.rstrip("\\/")) or "ComfyUI Studio"
            return {
                "root_path": os.path.abspath(root),
                "comfy_dir": os.path.abspath(comfy_dir),
                "layout": label,
                "python_exe": py_exe or "",
                "python_embedded": bool(is_emb),
                "default_name": default_name,
                "hook_installed": os.path.isfile(os.path.join(comfy_dir, "custom_nodes", "z_comfio_smart_dl", "__init__.py")),
            }
    return None


def scan_pc_for_comfyui(max_depth: int = 5) -> List[Dict[str, Any]]:
    """Scan local drives and user folders quickly for real ComfyUI installations."""
    found: List[Dict[str, Any]] = []
    seen_comfy: set = set()
    skip_dirs = {
        "windows", "program files", "program files (x86)", "programdata",
        "$recycle.bin", "system volume information", "node_modules", ".git",
        "__pycache__", "venv", ".venv", "site-packages", "appdata",
        "models", "output", "input", "temp", "cache", "python_embeded",
        "checkpoints", "loras", "vae", "unet", "custom_nodes", "recovery",
    }

    roots = []
    home = os.path.expanduser("~")
    if os.path.isdir(home):
        roots.append(home)
    for d in _mounted_fixed_drives():
        roots.append(d)

    def _walk(cur: str, depth: int):
        if depth > max_depth or len(found) >= 20:
            return
        info = inspect_comfy_folder(cur)
        if info:
            norm = os.path.normcase(info["comfy_dir"])
            if norm not in seen_comfy:
                seen_comfy.add(norm)
                found.append(info)
            return
        try:
            with os.scandir(cur) as it:
                for entry in it:
                    if not entry.is_dir(follow_symlinks=False):
                        continue
                    low = entry.name.lower()
                    if low.startswith(".") or low.startswith("$") or low in skip_dirs:
                        continue
                    # Avoid descending twice if AppData skipped above except user's own roots
                    _walk(entry.path, depth + 1)
        except OSError:
            pass

    for r in roots:
        _walk(r, 0)
    return found


def open_native_folder_dialog(initial_dir: str = "", title: str = "Select ComfyUI Folder") -> str:
    """Open the modern Windows Explorer folder picker in front of the active window."""
    if os.name != "nt":
        return ""
    safe_init = (initial_dir if initial_dir and os.path.isdir(initial_dir) else "").replace("'", "''")
    safe_title = (title or "Select Folder").replace("'", "''")
    # Use OpenFileDialog with ValidateNames=$false so users get the modern Explorer UI
    # with an editable address bar, owned by a TopMost form so it never opens behind.
    ps_script = (
        "Add-Type -AssemblyName System.Windows.Forms, System.Drawing; "
        "$owner = New-Object System.Windows.Forms.Form; "
        "$owner.TopMost = $true; $owner.StartPosition = 'Manual'; $owner.Size = New-Object System.Drawing.Size(1,1); "
        "$owner.Location = New-Object System.Drawing.Point(-32000,-32000); $owner.ShowInTaskbar = $false; "
        "$d = New-Object System.Windows.Forms.OpenFileDialog; "
        f"$d.Title = '{safe_title}'; "
        "$d.ValidateNames = $false; $d.CheckFileExists = $false; $d.CheckPathExists = $true; "
        "$d.FileName = 'Folder Selection'; "
        + (f"$d.InitialDirectory = '{safe_init}'; " if safe_init else "")
        + "$owner.Show(); $owner.Activate(); "
        + "if ($d.ShowDialog($owner) -eq [System.Windows.Forms.DialogResult]::OK) { "
        + "$p = [System.IO.Path]::GetDirectoryName($d.FileName); Write-Output $p }; "
        + "$owner.Dispose()"
    )
    try:
        res = subprocess.run(
            ["powershell", "-NoProfile", "-STA", "-WindowStyle", "Hidden", "-Command", ps_script],
            capture_output=True,
            text=True,
            timeout=120,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        return (res.stdout or "").strip()
    except Exception:
        return ""


class InstancesManager:
    def __init__(self):
        self.instances: List[Dict[str, Any]] = []
        self.load()

    def _file(self) -> str:
        return state.user_file(INSTANCES_FILE)

    def load(self):
        p = self._file()
        raw: List[Dict[str, Any]] = []
        if os.path.isfile(p):
            try:
                import json
                with open(p, "r", encoding="utf-8") as f:
                    data = json.load(f)
                if isinstance(data, list):
                    raw = [x for x in data if isinstance(x, dict) and x.get("root_path")]
            except Exception:
                raw = []
        self.instances = raw

    def save(self):
        state.atomic_write_json(self._file(), self.instances)

    def list_instances(self) -> List[Dict[str, Any]]:
        out = []
        for item in self.instances:
            info = inspect_comfy_folder(item["root_path"])
            out.append({
                **item,
                "valid": bool(info),
                "comfy_dir": info["comfy_dir"] if info else item.get("comfy_dir", ""),
                "layout": info["layout"] if info else item.get("layout", "Unknown"),
                "python_exe": info["python_exe"] if info else item.get("python_exe", ""),
                "hook_installed": info["hook_installed"] if info else False,
            })
        return out

    def get_active(self) -> Optional[Dict[str, Any]]:
        ordered = sorted(self.instances, key=lambda item: not item.get("active"))
        chosen = next((item for item in ordered if inspect_comfy_folder(item["root_path"])), None)
        if any(bool(item.get("active")) != (item is chosen) for item in self.instances):
            for item in self.instances:
                item["active"] = item is chosen
            self.save()
        return chosen

    def add_or_activate(self, raw_path: str, name: str = "", set_active: bool = True, install_hook: bool = True) -> Dict[str, Any]:
        info = inspect_comfy_folder(raw_path)
        if not info:
            return {"success": False, "error": "Selected folder is not a valid ComfyUI installation (main.py not found)."}

        norm_comfy = os.path.normcase(info["comfy_dir"])
        existing = next((x for x in self.instances if os.path.normcase(x.get("comfy_dir", "")) == norm_comfy), None)
        now = int(time.time())

        if existing:
            if name.strip():
                existing["name"] = name.strip()
            existing["root_path"] = info["root_path"]
            existing["comfy_dir"] = info["comfy_dir"]
            existing["layout"] = info["layout"]
            existing["python_exe"] = info["python_exe"]
            existing["last_used_at"] = now
            target = existing
        else:
            iid = f"comfy-{uuid.uuid4().hex}"
            target = {
                "id": iid,
                "name": name.strip() or info["default_name"],
                "root_path": info["root_path"],
                "comfy_dir": info["comfy_dir"],
                "layout": info["layout"],
                "python_exe": info["python_exe"],
                "added_at": now,
                "last_used_at": now,
                "active": False,
            }
            self.instances.append(target)

        if set_active or len(self.instances) == 1:
            for x in self.instances:
                x["active"] = x["id"] == target["id"]

        if install_hook:
            try:
                comfy_runtime.ensure_smart_downloader_installed(info["root_path"])
            except Exception:
                pass

        self.save()
        return {"success": True, "instance": target, "instances": self.list_instances()}

    def activate(self, iid: str) -> Optional[Dict[str, Any]]:
        found = next((x for x in self.instances if x["id"] == iid), None)
        if not found or not inspect_comfy_folder(found["root_path"]):
            return None
        for x in self.instances:
            x["active"] = x["id"] == iid
        found["last_used_at"] = int(time.time())
        self.save()
        return found

    def rename(self, iid: str, name: str) -> bool:
        found = next((x for x in self.instances if x["id"] == iid), None)
        if not found or not name.strip():
            return False
        found["name"] = name.strip()
        self.save()
        return True

    def remove(self, iid: str) -> bool:
        before = len(self.instances)
        self.instances = [x for x in self.instances if x["id"] != iid]
        if len(self.instances) == before:
            return False
        if self.instances and not any(x.get("active") for x in self.instances):
            self.instances[0]["active"] = True
        self.save()
        return True
