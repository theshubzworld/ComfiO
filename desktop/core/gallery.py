"""
Fast WebP thumbnail generator and path-traversal-guarded gallery manager
for ComfyUI output and input media folders.
"""

import hashlib
import os
import shutil
import threading
from typing import Any, Dict, List, Optional

import comfy_runtime
import state

IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif"}
VIDEO_EXTS = {".mp4", ".webm", ".mov", ".mkv", ".avi"}


def _gallery_dir(lab_root: str, source: str) -> str:
    comfy_dir = comfy_runtime.find_comfy_dir(lab_root)
    return os.path.abspath(os.path.join(comfy_dir, "input" if source == "input" else "output"))


def resolve_gallery_file(lab_root: str, source: str, rel_path: str) -> Optional[str]:
    if not lab_root or source not in ("input", "output"):
        return None
    base = os.path.realpath(_gallery_dir(lab_root, source))
    clean = (rel_path or "").replace("/", os.sep).lstrip(os.sep)
    if not clean:
        return None
    if os.path.splitext(clean)[1].lower() not in IMAGE_EXTS | VIDEO_EXTS:
        return None
    cand = os.path.realpath(os.path.join(base, clean))
    if not os.path.normcase(cand).startswith(os.path.normcase(base) + os.sep):
        return None
    return cand if os.path.isfile(cand) else None


def list_gallery_media(lab_root: str, source: str = "output", limit: int = 240) -> Dict[str, Any]:
    base = _gallery_dir(lab_root, source)
    if not os.path.isdir(base):
        return {"folder": base, "total": 0, "items": []}
    items: List[Dict[str, Any]] = []
    for root, _dirs, files in os.walk(base):
        for fn in files:
            ext = os.path.splitext(fn)[1].lower()
            if ext not in IMAGE_EXTS and ext not in VIDEO_EXTS:
                continue
            fp = os.path.join(root, fn)
            try:
                st = os.stat(fp)
                items.append({
                    "name": fn,
                    "rel_path": os.path.relpath(fp, base).replace("\\", "/"),
                    "kind": "video" if ext in VIDEO_EXTS else "image",
                    "size_bytes": st.st_size,
                    "mtime": st.st_mtime,
                })
            except OSError:
                pass
    items.sort(key=lambda x: x["mtime"], reverse=True)
    return {"folder": base, "total": len(items), "items": items[:limit]}


def get_or_create_thumb(lab_root: str, source: str, rel_path: str, max_px: int = 360) -> Optional[str]:
    target = resolve_gallery_file(lab_root, source, rel_path)
    if not target or os.path.splitext(target)[1].lower() not in IMAGE_EXTS:
        return None
    st = os.stat(target)
    cache_dir = state.user_file(".thumb_cache", create_dir=True)
    os.makedirs(cache_dir, exist_ok=True)
    key = hashlib.md5(f"{target}|{st.st_mtime_ns}|{st.st_size}|{max_px}".encode()).hexdigest()
    cache_file = os.path.join(cache_dir, f"{key}.webp")
    if os.path.isfile(cache_file):
        return cache_file
    try:
        from PIL import Image, ImageOps
        with Image.open(target) as im:
            im = ImageOps.exif_transpose(im)
            im.thumbnail((max_px, max_px), Image.Resampling.BILINEAR)
            if im.mode not in ("RGB", "RGBA"):
                im = im.convert("RGB")
            tmp = f"{cache_file}.{threading.get_ident()}.tmp"
            im.save(tmp, format="WEBP", quality=80, method=2)
            os.replace(tmp, cache_file)
        return cache_file
    except Exception:
        return target


def copy_output_to_input(lab_root: str, rel_path: str) -> Dict[str, Any]:
    src = resolve_gallery_file(lab_root, "output", rel_path)
    if not src:
        return {"success": False, "error": "Source output file not found"}
    in_dir = _gallery_dir(lab_root, "input")
    os.makedirs(in_dir, exist_ok=True)
    dst = os.path.join(in_dir, os.path.basename(src))
    shutil.copy2(src, dst)
    return {"success": True, "path": dst}


def delete_gallery_file(lab_root: str, source: str, rel_path: str) -> Dict[str, Any]:
    target = resolve_gallery_file(lab_root, source, rel_path)
    if not target:
        return {"success": False, "error": "File not found"}
    os.remove(target)
    return {"success": True}
