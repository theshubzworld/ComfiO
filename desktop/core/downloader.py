"""
Workflow JSON model-dependency extractor, remote+local model catalog builder,
Hugging Face fallback search, and concurrent model downloader.
"""

import hashlib
import json
import os
import re
import threading
import tempfile
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Dict, List, Optional, Tuple

import drives
import state

MODEL_EXT_RE = re.compile(r'([A-Za-z0-9_.\-/\\ ]+\.(?:safetensors|gguf|pth|pt|bin|ckpt|onnx|sft))\b', re.IGNORECASE)
BASE_NODE_TYPES = {
    "unetloader", "unetloadergguf", "checkpointloadersimple", "checkpointloader",
    "wanvideomodelloader", "downloadandloadwanvideomodel", "loaddiffusionmodel",
    "dualloaddiffusionmodel", "ltxvmodelloader",
}


def extract_workflow_metadata(json_text: str) -> Dict[str, Any]:
    data = json.loads(json_text)
    if not isinstance(data, dict) or not (isinstance(data.get("nodes"), list) or
            any(isinstance(v, dict) and v.get("class_type") for v in data.values())):
        raise ValueError("Choose a ComfyUI workflow or API prompt JSON file.")
    models: set = set()
    folders = {}
    loader_folders = {
        "unetloader": "diffusion_models", "unetloadergguf": "unet",
        "loraloader": "loras", "loraloadermodelonly": "loras",
        "vaeloader": "vae", "cliploader": "text_encoders", "dualcliploader": "text_encoders",
        "triplecliploader": "text_encoders", "clipvisionloader": "clip_vision",
        "controlnetloader": "controlnet", "upscalemodelloader": "upscale_models",
    }
    base_models: set = set()
    nodes_count = 0

    def _scan_vals(vals: Any, ntype: str):
        if isinstance(vals, (list, dict)):
            for v in vals.values() if isinstance(vals, dict) else vals:
                _scan_vals(v, ntype)
        elif isinstance(vals, str):
            for m in MODEL_EXT_RE.findall(vals):
                bn = os.path.basename(m.replace("\\", "/").strip())
                models.add(bn)
                if ntype in loader_folders:
                    folders[bn] = loader_folders[ntype]
                if ntype in BASE_NODE_TYPES:
                    base_models.add(bn)

    if isinstance(data, dict) and isinstance(data.get("nodes"), list):
        nodes = data["nodes"]
        nodes_count = len(nodes)
        for n in nodes:
            if not isinstance(n, dict):
                continue
            nt = str(n.get("type") or "").lower()
            _scan_vals(n.get("widgets_values"), nt)
    elif isinstance(data, dict):
        nodes_count = len(data)
        for v in data.values():
            if isinstance(v, dict):
                nt = str(v.get("class_type") or "").lower()
                _scan_vals(v.get("inputs"), nt)

    # Canonical hash strips viewport camera state so pan/zoom doesn't fake a version bump
    canon = json.dumps(data, sort_keys=True) if not isinstance(data, dict) else json.dumps(
        {k: v for k, v in data.items() if k != "extra"}, sort_keys=True
    )
    chash = hashlib.sha256(canon.encode("utf-8", errors="replace")).hexdigest()[:16]
    return {
        "folders": folders,
        "models": sorted(models, key=str.lower),
        "base_models": sorted(base_models, key=str.lower),
        "node_count": nodes_count,
        "content_hash": chash,
    }


def classify_workflow_family(name: str, base_models: List[str], models: List[str]) -> Tuple[str, str]:
    primary = base_models or [m for m in models if not any(e in m.lower() for e in ("t5", "clip_l", "qwen3vl", "umt5", "ae.", "vae"))]
    text = f"{name} {' '.join(primary)}".lower()
    if any(k in text for k in ("wan", "vace", "scail")):
        return "Wan 2.2", "Wan Video"
    if "ltx" in text:
        return "LTX Video", "LTX 2.x"
    if "qwen" in text:
        return "Qwen", "Qwen Image"
    if any(k in text for k in ("flux", "krea", "kontext")):
        return "FLUX", "FLUX"
    if any(k in text for k in ("z-image", "zimage", "hidream")):
        return "Z-Image & HiDream", "Z-Image"
    if any(k in text for k in ("sdxl", "realvis", "pony", "juggernaut")):
        return "SDXL / SD3.5", "SDXL"
    if "minimax" in text:
        return "MiniMax", "MiniMax"
    return "Other", "General"


def scan_workflow_models(wf_models: List[str], catalog_models: List[Dict[str, Any]], loc_mgr: drives.LocationsManager, folders: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
    cat_map = {m["filename"].lower(): m for m in catalog_models}
    ready, in_catalog, unknown = [], [], []
    for fname in wf_models:
        cm = cat_map.get(fname.lower())
        folder = cm["folder"] if cm else (folders or {}).get(fname, "checkpoints")
        exp = cm.get("size_bytes", 0) if cm else 0
        scan = loc_mgr.scan_model(folder, fname, exp)
        if scan.get("is_skipped"):
            ready.append({"filename": fname, "folder": folder, "location_name": scan["location_name"]})
        elif cm:
            in_catalog.append({"filename": fname, "folder": folder, "key": cm["key"], "size_gb": round(cm.get("size_bytes", 0) / (1024 ** 3), 2)})
        else:
            unknown.append({"filename": fname, "folder": folder})
    return {"ready": ready, "in_catalog": in_catalog, "unknown": unknown}


def search_huggingface(query: str, folder: str = "checkpoints") -> List[Dict[str, Any]]:
    q = (query or "").strip()
    if not q:
        return []
    stem = os.path.splitext(q)[0] if q.lower().endswith(drives.MODEL_EXTENSIONS) else q
    url = "https://huggingface.co/api/models?" + urllib.parse.urlencode({"search": stem, "limit": 12, "full": "true"})
    with urllib.request.urlopen(url, timeout=12) as response:
        items = json.load(response)
    results = []
    for item in items:
        repo = item.get("id")
        if not repo:
            continue
        for file in item.get("siblings") or []:
            path = file.get("rfilename", "")
            if not path.lower().endswith(drives.MODEL_EXTENSIONS):
                continue
            name = os.path.basename(path)
            if q.lower().endswith(drives.MODEL_EXTENSIONS) and name.lower() != q.lower():
                continue
            results.append({"repo": repo, "filename": name, "path": path, "downloads": item.get("downloads", 0),
                            "url": f"https://huggingface.co/{repo}/resolve/main/{urllib.parse.quote(path)}", "folder": folder})
    return results[:60]


class DownloadQueue:
    def __init__(self, target_dir: str, max_workers: int = 3, hf_token: str = "", use_mirror: bool = False):
        self.target_dir = target_dir
        self.max_workers = max_workers
        self.hf_token = hf_token
        self.use_mirror = use_mirror
        self.lock = threading.Condition()
        self.tasks: Dict[str, Dict[str, Any]] = {}
        self.active = 0
        self.executor = ThreadPoolExecutor(max_workers=8)

    def update_config(self, target_dir=None, hf_token=None, use_mirror=None, max_workers=None):
        with self.lock:
            if target_dir:
                self.target_dir = target_dir
            if hf_token is not None:
                self.hf_token = hf_token
            if use_mirror is not None:
                self.use_mirror = use_mirror
            if max_workers is not None:
                self.max_workers = max(1, min(8, max_workers))
                self.lock.notify_all()

    def enqueue(self, model: Dict[str, Any], loc_mgr: drives.LocationsManager) -> str:
        folder = model.get("folder", "checkpoints")
        fn = model.get("filename") or ""
        url = (model.get("url") or "").strip()
        parsed = urllib.parse.urlsplit(url)
        if parsed.scheme != "https" or not parsed.hostname or parsed.username:
            raise ValueError("Enter a direct HTTPS model URL.")
        if folder not in drives.STANDARD_MODEL_SUBFOLDERS or not fn.lower().endswith(drives.MODEL_EXTENSIONS) or re.search(r'[<>:"/\\|?*\x00-\x1f]', fn):
            raise ValueError("Choose a model folder and a supported filename, such as model.safetensors.")
        if parsed.hostname == "huggingface.co":
            url = parsed._replace(netloc="hf-mirror.com" if self.use_mirror else parsed.netloc,
                                  path=parsed.path.replace("/blob/", "/resolve/", 1)).geturl()
        primary = loc_mgr.get_primary()
        if not os.path.isdir(primary["path"]):
            raise ValueError("Primary model drive is offline. Select an available drive in Setup & Drives.")
        dest = os.path.join(primary["path"], folder, fn)
        key = os.path.normcase(dest)
        expected = model.get("size_bytes", 0)
        with self.lock:
            if self.tasks.get(key, {}).get("status") in ("queued", "downloading"):
                return key
            scan = loc_mgr.scan_model(folder, fn, expected)
            if scan.get("is_skipped"):
                self.tasks[key] = {"key": key, "filename": fn, "status": "skipped", "progress": 100, "detail": f"Present at {scan['location_name']}"}
                return key
            self.tasks[key] = {"key": key, "filename": fn, "status": "queued", "progress": 0,
                               "downloaded_bytes": 0, "total_bytes": expected, "detail": primary["name"]}
            self.executor.submit(self._run_download, key, dest, url, loc_mgr, primary["id"])
        return key

    def _run_download(self, key, dest, url, loc_mgr, location_id):
        with self.lock:
            self.lock.wait_for(lambda: self.active < self.max_workers)
            self.active += 1
            task = self.tasks[key]
            task["status"] = "downloading"
        tmp = None
        try:
            os.makedirs(os.path.dirname(dest), exist_ok=True)
            req = urllib.request.Request(url, headers={"User-Agent": "ComfiO"})
            if self.hf_token and urllib.parse.urlsplit(url).hostname == "huggingface.co":
                req.add_unredirected_header("Authorization", f"Bearer {self.hf_token}")
            with urllib.request.urlopen(req, timeout=30) as resp:
                if resp.status != 200 or "text/html" in resp.headers.get("Content-Type", ""):
                    raise ValueError("Expected a model file. Check the direct link and access permissions.")
                expected = task["total_bytes"]
                total = int(resp.headers.get("Content-Length") or expected or 0)
                done = 0
                with tempfile.NamedTemporaryFile(dir=os.path.dirname(dest), suffix=".part", delete=False) as out:
                    tmp = out.name
                    while chunk := resp.read(262144):
                        out.write(chunk)
                        done += len(chunk)
                        with self.lock:
                            task.update(downloaded_bytes=done, total_bytes=total,
                                        progress=min(99, round(done * 100 / total, 1)) if total else 0)
            if not done or (total and done != total) or (expected and done != expected):
                raise ValueError("Incomplete download. Check your connection and retry.")
            os.replace(tmp, dest)
            tmp = None
            loc_mgr.build_location_index(location_id)
            with self.lock:
                task.update(status="completed", progress=100)
        except Exception as exc:
            with self.lock:
                task.update(status="error", detail=str(exc))
        finally:
            with self.lock:
                self.active -= 1
                self.lock.notify_all()
            if tmp:
                try:
                    os.remove(tmp)
                except OSError:
                    pass

    def summary(self) -> List[Dict[str, Any]]:
        with self.lock:
            return [dict(task) for task in self.tasks.values()]
