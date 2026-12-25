"""
Multi-drive Model Folder manager, subfolder-aware O(1) index, duplicate detector,
chained extra_model_paths.yaml discovery, and guarded YAML synchronization.
"""

import contextlib
import ctypes
import json
import os
import re
import shutil
import string
import threading
import uuid
from typing import Any, Dict, List, Optional, Tuple

import comfy_runtime
import state

MODEL_EXTENSIONS = (".safetensors", ".bin", ".pth", ".pt", ".onnx", ".sft", ".engine", ".ckpt", ".gguf")
GENERIC_PATH_PARTS = {"models", "comfyui", "app", "comfyui_windows_portable"}
EXTRA_YAML_START = "# --- BEGIN COMFIO AUTO-MANAGED PATHS ---"
EXTRA_YAML_END = "# --- END COMFIO AUTO-MANAGED PATHS ---"
STANDARD_MODEL_SUBFOLDERS = [
    "checkpoints", "diffusion_models", "unet", "vae", "loras", "clip",
    "text_encoders", "clip_vision", "controlnet", "upscale_models",
    "embeddings", "style_models", "ipadapter", "pulid", "instantid",
    "ultralytics", "sams", "LLM", "MMAudio",
]
NON_MODEL_DIR_NAMES = {"custom_nodes", "__pycache__", "user", "output", "input", "temp"}


def get_drive_space(path: str) -> Dict[str, Any]:
    try:
        drive = os.path.splitdrive(os.path.abspath(path))[0] or "C:"
        total, used, free = shutil.disk_usage(drive + "\\")
        return {"drive": drive, "total_gb": round(total / (1024 ** 3), 1), "used_gb": round(used / (1024 ** 3), 1), "free_gb": round(free / (1024 ** 3), 1)}
    except Exception:
        return {"drive": "?", "total_gb": 0, "used_gb": 0, "free_gb": 0}


def list_mounted_drives() -> List[str]:
    try:
        if os.name == "nt":
            bitmask = ctypes.windll.kernel32.GetLogicalDrives()
            drives = [f"{ch}:\\" for idx, ch in enumerate(string.ascii_uppercase) if bitmask & (1 << idx)]
            if drives:
                return drives
    except Exception:
        pass
    return [d for d in ("C:\\", "D:\\", "E:\\", "/") if os.path.exists(d)]


def smart_location_name(path: str) -> str:
    parts = [p for p in os.path.abspath(path).replace("\\", "/").split("/") if p and not p.endswith(":")]
    for part in reversed(parts):
        if part.lower() not in GENERIC_PATH_PARTS:
            return part
    return parts[-1] if parts else "Custom Models"


def resolve_models_dir(raw_path: str) -> str:
    p = os.path.abspath(raw_path)
    if os.path.basename(p).lower() == "models":
        return p
    for cand in (os.path.join(p, "models"), os.path.join(p, "App", "ComfyUI", "models"), os.path.join(p, "ComfyUI", "models")):
        if os.path.isdir(cand):
            return os.path.abspath(cand)
    return p


class LocationsManager:
    def __init__(self, default_path: str, async_index: bool = False):
        self.default_path = os.path.abspath(default_path)
        self.locations: List[Dict[str, Any]] = []
        self.search_all_locations = True
        self._lock = threading.RLock()
        self._indexes: Dict[str, Dict[str, List[Tuple[str, str, int]]]] = {}
        self._stats: Dict[str, Dict[str, Any]] = {}
        self.load()
        if async_index:
            threading.Thread(target=self.rebuild_all_indexes, daemon=True).start()
        else:
            self.rebuild_all_indexes()

    def _get_lock(self):
        return getattr(self, "_lock", None) or contextlib.nullcontext()

    def _locations_file(self) -> str:
        return state.user_file("locations.json")

    def load(self):
        lf = self._locations_file()
        if os.path.isfile(lf):
            try:
                with open(lf, "r", encoding="utf-8") as f:
                    data = json.load(f)
                self.locations = data.get("locations", [])
                self.search_all_locations = data.get("search_all_locations", True)
            except Exception:
                self.locations = []

        fallback_models = os.path.normcase(os.path.abspath(state.user_file("models")))
        real_default = os.path.normcase(os.path.abspath(self.default_path)) != fallback_models

        default_loc = next((l for l in self.locations if l.get("id") == "loc-default"), None)
        if default_loc is None:
            default_loc = {"id": "loc-default", "name": "ComfyUI Models", "path": self.default_path, "is_primary": True, "scan_enabled": True}
            self.locations.insert(0, default_loc)
        else:
            if os.path.normcase(default_loc.get("path", "")) != os.path.normcase(self.default_path):
                default_loc["name"] = "ComfyUI Models" if real_default else "Local models"
            default_loc["path"] = self.default_path

        # Remove duplicate or leftover AppData fallback entries once a real ComfyUI build is bound
        seen_paths: set = set()
        cleaned: List[Dict[str, Any]] = []
        for l in self.locations:
            p = os.path.abspath(l.get("path", ""))
            norm = os.path.normcase(p)
            if l.get("id") != "loc-default":
                if not l.get("path"):
                    continue
                if real_default and norm == fallback_models:
                    continue
                if norm in seen_paths:
                    continue
            seen_paths.add(norm)
            cleaned.append(l)
        self.locations = cleaned

        primary = next((loc for loc in self.locations if loc.get("is_primary")), default_loc)
        for loc in self.locations:
            loc["is_primary"] = loc is primary
        self.save()

    def rebind_default(self, new_default_path: str, label: str = ""):
        """Update loc-default cleanly when switching ComfyUI builds without leaving AppData fallbacks behind."""
        norm_new = resolve_models_dir(new_default_path)
        with self._lock:
            self._indexes.clear()
            self.default_path = norm_new
        fallback_models = os.path.normcase(os.path.abspath(state.user_file("models")))
        default_loc = next((l for l in self.locations if l.get("id") == "loc-default"), None)
        if default_loc:
            default_loc["path"] = norm_new
            if label:
                default_loc["name"] = label
        # Drop any duplicate secondary pointing to the exact same path or empty fallback
        norm_target = os.path.normcase(norm_new)
        self.locations = [
            l for l in self.locations
            if l.get("id") == "loc-default"
            or (
                os.path.normcase(os.path.abspath(l.get("path", ""))) not in (norm_target, fallback_models)
                and l.get("path")
            )
        ]
        if not any(l.get("is_primary") for l in self.locations) and self.locations:
            self.locations[0]["is_primary"] = True
        self.save()
        threading.Thread(target=self.rebuild_all_indexes, daemon=True).start()

    def save(self):
        state.atomic_write_json(state.user_file("locations.json", create_dir=True), {"search_all_locations": self.search_all_locations, "locations": self.locations})

    def build_location_index(self, loc_id: str) -> Dict[str, List[Tuple[str, str, int]]]:
        loc = next((l for l in self.locations if l.get("id") == loc_id), None)
        if not loc or not os.path.exists(loc.get("path", "")):
            with self._get_lock():
                self._indexes[loc_id] = {}
            return {}
        base = loc["path"]
        models_sub = os.path.join(base, "models")
        scan_root = models_sub if os.path.isdir(models_sub) else base
        idx: Dict[str, List[Tuple[str, str, int]]] = {}
        try:
            for root, _dirs, files in os.walk(scan_root):
                rel = os.path.relpath(root, scan_root).replace("\\", "/").lower()
                rel = "" if rel == "." else rel
                for fn in files:
                    low = fn.lower()
                    if low.endswith(MODEL_EXTENSIONS):
                        fp = os.path.join(root, fn)
                        try:
                            idx.setdefault(low, []).append((rel, fp, os.path.getsize(fp)))
                        except OSError:
                            pass
        except Exception:
            pass
        with self._get_lock():
            if any(l["id"] == loc_id and l["path"] == base for l in self.locations):
                self._indexes[loc_id] = idx
        return idx

    def rebuild_all_indexes(self):
        for loc in list(self.locations):
            self.build_location_index(loc["id"])

    @staticmethod
    def _pick_match(entries: Optional[List[Tuple[str, str, int]]], folder: str) -> Optional[Tuple[str, int]]:
        if not entries:
            return None
        fld = (folder or "").strip().replace("\\", "/").strip("/").lower()
        if fld:
            for rel, fp, sz in entries:
                if rel == fld or rel.startswith(fld + "/") or ("/" + fld + "/") in ("/" + rel + "/"):
                    return fp, sz
        return entries[0][1], entries[0][2]

    def get_locations(self) -> List[Dict[str, Any]]:
        out = []
        for l in self.locations:
            lid = l["id"]
            with self._get_lock():
                indexed_cnt = len(self._indexes.get(lid, {}))
            st = self._stats.get(lid, {"models_found": 0, "gb_found": 0.0})
            out.append({
                **l,
                "exists": os.path.exists(l["path"]),
                "disk": get_drive_space(l["path"]),
                "total_files_indexed": indexed_cnt,
                "models_found": st.get("models_found", 0),
                "gb_found": st.get("gb_found", 0.0),
            })
        return out

    def get_primary(self) -> Dict[str, Any]:
        for l in self.locations:
            if l.get("is_primary"):
                return l
        return self.locations[0] if self.locations else {"id": "loc-default", "name": "Primary", "path": self.default_path, "is_primary": True, "scan_enabled": True}

    def set_primary(self, lid_or_path: str) -> bool:
        target = next((l for l in self.locations
                       if l["id"] == lid_or_path or os.path.normcase(l["path"]) == os.path.normcase(lid_or_path)), None)
        if not target or not os.path.isdir(target["path"]):
            return False
        for loc in self.locations:
            loc["is_primary"] = loc is target
        self.save()
        return True

    def toggle_scan(self, lid: str, enabled: bool) -> bool:
        for l in self.locations:
            if l["id"] == lid:
                l["scan_enabled"] = bool(enabled)
                self.save()
                return True
        return False

    def add_location(self, path: str, name: Optional[str] = None, is_primary: bool = False, async_index: bool = False) -> Dict[str, Any]:
        norm = resolve_models_dir(path.strip())
        for l in self.locations:
            if os.path.normcase(os.path.normpath(l["path"])) == os.path.normcase(os.path.normpath(norm)):
                if name:
                    l["name"] = name.strip()
                if is_primary:
                    self.set_primary(l["id"])
                else:
                    self.save()
                if async_index:
                    threading.Thread(target=self.build_location_index, args=(l["id"],), daemon=True).start()
                else:
                    self.build_location_index(l["id"])
                return l
        lid = f"loc-{uuid.uuid4().hex}"
        loc = {"id": lid, "name": (name or "").strip() or smart_location_name(norm), "path": norm, "is_primary": bool(is_primary), "scan_enabled": True}
        if is_primary:
            for l in self.locations:
                l["is_primary"] = False
        self.locations.append(loc)
        self.save()
        if async_index:
            threading.Thread(target=self.build_location_index, args=(lid,), daemon=True).start()
        else:
            self.build_location_index(lid)
        return loc

    def remove_location(self, lid: str) -> bool:
        if lid == "loc-default" or len(self.locations) <= 1:
            return False
        before = len(self.locations)
        self.locations = [l for l in self.locations if l["id"] != lid]
        if len(self.locations) < before:
            if not any(l.get("is_primary") for l in self.locations):
                self.locations[0]["is_primary"] = True
            self.save()
            with self._get_lock():
                self._indexes.pop(lid, None)
            return True
        return False

    def scan_model(self, folder: str, filename: str, expected_size: int = 0) -> Dict[str, Any]:
        prim = self.get_primary()
        pid = prim["id"]
        prim_p = os.path.join(prim["path"], folder, filename)
        if os.path.isfile(prim_p):
            sz = os.path.getsize(prim_p)
            if sz > 0 and (not expected_size or sz == expected_size):
                return {"status": "downloaded", "bytes": sz, "location_name": prim["name"], "location_id": pid, "is_skipped": True, "path": prim_p}

        low = filename.lower()
        with self._get_lock():
            phit = self._pick_match(self._indexes.get(pid, {}).get(low), folder)
        if phit and phit[1] > 0 and (not expected_size or phit[1] == expected_size) and os.path.isfile(phit[0]):
            return {"status": "downloaded", "bytes": phit[1], "location_name": prim["name"], "location_id": pid, "is_skipped": True, "path": phit[0]}

        if self.search_all_locations:
            for loc in self.locations:
                if loc.get("is_primary") or not loc.get("scan_enabled", True):
                    continue
                lid = loc["id"]
                with self._get_lock():
                    shit = self._pick_match(self._indexes.get(lid, {}).get(low), folder)
                if shit and shit[1] > 0 and (not expected_size or shit[1] == expected_size) and os.path.isfile(shit[0]):
                    return {"status": "found_secondary", "bytes": shit[1], "location_name": loc["name"], "location_id": lid, "is_skipped": True, "path": shit[0]}

        return {"status": "missing", "bytes": 0, "location_name": "", "location_id": "", "is_skipped": False, "path": prim_p}

    def update_location_stats(self, models: List[Dict[str, Any]]):
        stats = {l["id"]: {"models_found": 0, "bytes_found": 0} for l in self.locations}
        for m in models:
            res = self.scan_model(m.get("folder", ""), m.get("filename", ""), m.get("size_bytes", 0))
            lid = res.get("location_id")
            if lid in stats and res.get("is_skipped"):
                stats[lid]["models_found"] += 1
                stats[lid]["bytes_found"] += res.get("bytes", 0)
        for st in stats.values():
            st["gb_found"] = round(st["bytes_found"] / (1024 ** 3), 1)
        self._stats = stats

    def find_suggested_locations(self) -> List[Dict[str, Any]]:
        existing = {os.path.normcase(os.path.normpath(l["path"])) for l in self.locations}
        suggestions: List[Dict[str, Any]] = []
        cands: set = set()
        for d in list_mounted_drives():
            try:
                for entry in os.listdir(d):
                    if any(k in entry.lower() for k in ("comfy", "ai", "lab", "stable")):
                        cands.add(os.path.join(d, entry))
            except Exception:
                pass
        for cand in sorted(cands):
            for t in (os.path.join(cand, "App", "ComfyUI", "models"), os.path.join(cand, "ComfyUI", "models"), os.path.join(cand, "models")):
                if os.path.isdir(t):
                    nt = os.path.normcase(os.path.abspath(t))
                    if nt not in existing and any(os.path.isdir(os.path.join(t, s)) for s in ("checkpoints", "vae", "loras", "unet")):
                        suggestions.append({"name": smart_location_name(t), "path": os.path.abspath(t), "drive": os.path.splitdrive(t)[0]})
                        existing.add(nt)
                        break
        return suggestions[:8]

    def find_duplicates(self) -> List[Dict[str, Any]]:
        seen: Dict[Tuple[str, int], List[Dict[str, Any]]] = {}
        for l in self.locations:
            with self._get_lock():
                idx = dict(self._indexes.get(l["id"], {}))
            for fn, entries in idx.items():
                for _rel, fp, sz in entries:
                    if sz < 1024 * 1024:
                        continue
                    seen.setdefault((fn, sz), []).append({"location": l["name"], "path": fp, "size_gb": round(sz / (1024 ** 3), 2)})
        dups = [{"filename": k[0], "size_gb": round(k[1] / (1024 ** 3), 2), "copies": v} for k, v in seen.items() if len(v) > 1]
        return sorted(dups, key=lambda x: x["size_gb"], reverse=True)


def sync_extra_model_paths(lab_root: str, locations: List[Dict[str, Any]]) -> Dict[str, Any]:
    comfy_dir = comfy_runtime.find_comfy_dir(lab_root)
    if not os.path.isdir(comfy_dir):
        return {"success": False, "yaml_path": "", "linked_count": 0}
    yaml_path = os.path.join(comfy_dir, "extra_model_paths.yaml")
    default_models = os.path.normcase(os.path.abspath(os.path.join(comfy_dir, "models")))

    external = []
    seen = set()
    for loc in locations:
        p = loc.get("path", "")
        if not p or not os.path.isdir(p):
            continue
        resolved = resolve_models_dir(p)
        norm = os.path.normcase(resolved)
        if norm == default_models or norm in seen or not loc.get("scan_enabled", True):
            continue
        seen.add(norm)
        external.append({**loc, "path": resolved})

    existing = ""
    if os.path.isfile(yaml_path):
        with open(yaml_path, "r", encoding="utf-8", errors="replace") as f:
            existing = f.read()

    pattern = re.compile(re.escape(EXTRA_YAML_START) + r".*?" + re.escape(EXTRA_YAML_END) + r"\n?", re.DOTALL)
    user_part = pattern.sub("", existing)
    if not external and user_part == existing:
        return {"success": True, "yaml_path": yaml_path, "linked_count": 0, "changed": False}
    user_part = user_part.rstrip("\n")

    lines: List[str] = []
    if external:
        lines.append(EXTRA_YAML_START)
        for idx, loc in enumerate(external, start=1):
            mdir = loc["path"]
            if os.path.basename(mdir).lower() == "models":
                base_dir = os.path.dirname(mdir).replace("\\", "/").rstrip("/") + "/"
                prefix = "models/"
            else:
                base_dir = mdir.replace("\\", "/").rstrip("/") + "/"
                prefix = ""
            sec = f"comfio_ext_{idx}_" + (re.sub(r"[^a-zA-Z0-9_]+", "_", loc.get("name", "")).strip("_").lower() or str(idx))
            subs = set(STANDARD_MODEL_SUBFOLDERS)
            try:
                for entry in os.scandir(mdir):
                    if entry.is_dir() and not entry.name.startswith(".") and entry.name.lower() not in NON_MODEL_DIR_NAMES:
                        subs.add(entry.name)
            except Exception:
                pass
            lines.append(f"{sec}:")
            lines.append(f"    base_path: {json.dumps(base_dir, ensure_ascii=False)}")
            for sf in sorted(subs, key=str.lower):
                if sf not in ("base_path", "is_default", "unet_gguf", "clip_gguf"):
                    lines.append(f"    {json.dumps(sf, ensure_ascii=False)}: {json.dumps(prefix + sf + '/', ensure_ascii=False)}")
            lines.append(f"    unet_gguf: {prefix}unet/")
            lines.append(f"    clip_gguf: {prefix}clip/")
        lines.append(EXTRA_YAML_END)

    parts = [p for p in (user_part, "\n".join(lines).strip()) if p]
    changed = False
    if parts:
        out = "\n\n".join(parts) + "\n"
        if out != existing:
            state.atomic_write_text(yaml_path, out)
            changed = True
    elif os.path.isfile(yaml_path) and not user_part:
        os.remove(yaml_path)
        changed = True

    if changed:
        comfy_runtime.comfy_runtime.mark_yaml_dirty()
    return {"success": True, "yaml_path": yaml_path, "linked_count": len(external), "changed": changed}
