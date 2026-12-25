"""
Universal ComfyUI installation discovery, lifecycle management, diagnostics,
and sanitized Support Bundle exporter (strictly strips tokens & user sessions).
"""

import ctypes
import io
import json
import os
import re
import shutil
import subprocess
import threading
import time
import urllib.request
import zipfile
from collections import deque
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import state

try:
    import psutil
except ImportError:
    psutil = None


def _external_listener():
    """Resolve the local listener ourselves. Never open a PID supplied by the UI."""
    owners = {
        conn.pid for conn in psutil.net_connections(kind="tcp4")
        if conn.status == psutil.CONN_LISTEN and conn.laddr.port == 8188
        and conn.laddr.ip in ("127.0.0.1", "0.0.0.0")
    }
    if len(owners) != 1 or None in owners:
        return None
    proc = psutil.Process(owners.pop())
    if not re.fullmatch(r"pythonw?[0-9.]*(?:\.exe)?", proc.name(), re.I):
        return None
    return proc


def _external_script(proc) -> Optional[Path]:
    # Match the server's entry point with the actual Python invocation, including
    # portable launches such as python.exe -s ComfyUI\main.py.
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open("http://127.0.0.1:8188/system_stats", timeout=2) as response:
        stats = json.loads(response.read(256 * 1024))
    system = stats.get("system") if isinstance(stats, dict) else None
    if not isinstance(system, dict) or not system.get("comfyui_version"):
        return None
    argv = system.get("argv")
    if not isinstance(argv, list) or not argv or not isinstance(argv[0], str):
        return None
    args = iter(proc.cmdline()[1:])
    for entry in args:
        if entry in ("-c", "-m"):
            return None
        if entry in ("-W", "-X"):
            next(args, None)
        elif not entry.startswith("-"):
            break
    else:
        return None
    if os.path.normcase(entry) != os.path.normcase(argv[0]):
        return None
    script = Path(entry)
    if not script.is_absolute():
        script = Path(proc.cwd()) / script
    script = script.resolve()
    if script.name.lower() != "main.py" or not script.is_file() or not (script.parent / "comfy").is_dir():
        return None
    return script


def find_comfy_root(start_dir: Optional[str] = None) -> str:
    """Walk upward from COMFIO_LAB_ROOT/start_dir/ComfiO root to locate any ComfyUI portable or flat install."""
    env_root = (os.environ.get("COMFIO_LAB_ROOT") or "").strip()
    if env_root and os.path.isdir(env_root):
        return os.path.abspath(env_root)
    candidates = [os.path.abspath(start_dir or state.ROOT_DIR), os.path.abspath(os.getcwd())]
    for base in candidates:
        cur = base
        for _ in range(6):
            for rel in (("App", "ComfyUI", "main.py"), ("ComfyUI", "main.py"), ("ComfyUI_windows_portable", "ComfyUI", "main.py"), ("main.py",)):
                if os.path.isfile(os.path.join(cur, *rel)):
                    return cur
            parent = os.path.dirname(cur)
            if parent == cur:
                break
            cur = parent
    return os.path.abspath(os.path.join(state.ROOT_DIR, ".."))


def find_comfy_dir(lab_root: str) -> str:
    if not (lab_root or "").strip():
        return ""
    for rel in (("App", "ComfyUI"), ("ComfyUI",), ("ComfyUI_windows_portable", "ComfyUI")):
        cand = os.path.join(lab_root, *rel)
        if os.path.isfile(os.path.join(cand, "main.py")):
            return cand
    if os.path.isfile(os.path.join(lab_root, "main.py")):
        return os.path.abspath(lab_root)
    return os.path.join(lab_root, "App", "ComfyUI")


def find_python_exe(lab_root: str) -> Tuple[Optional[str], bool]:
    if not lab_root:
        return None, False
    comfy = os.path.abspath(find_comfy_dir(lab_root))
    app_dir = comfy if os.path.normcase(comfy) == os.path.normcase(os.path.abspath(lab_root)) else os.path.dirname(comfy)
    for p in (
        os.path.join(app_dir, "python_embeded", "python.exe"),
        os.path.join(lab_root, "App", "python_embeded", "python.exe"),
        os.path.join(lab_root, "python_embeded", "python.exe"),
        os.path.join(lab_root, "ComfyUI_windows_portable", "python_embeded", "python.exe"),
    ):
        if os.path.isfile(p):
            return os.path.abspath(p), True

    for p in (
        os.path.join(comfy, ".venv", "Scripts", "python.exe"),
        os.path.join(comfy, "venv", "Scripts", "python.exe"),
        os.path.join(lab_root, ".venv", "Scripts", "python.exe"),
        os.path.join(lab_root, "venv", "Scripts", "python.exe"),
    ):
        if os.path.isfile(p):
            return os.path.abspath(p), False

    sys_py = shutil.which("python") or shutil.which("python3")
    return (sys_py, False) if sys_py else (None, False)


def ensure_smart_downloader_installed(lab_root: str) -> Dict[str, Any]:
    comfy_dir = find_comfy_dir(lab_root)
    if not os.path.isfile(os.path.join(comfy_dir, "main.py")):
        return {"installed": False, "reason": "comfyui_not_present"}
    src_node = os.path.join(state.ROOT_DIR, "custom_nodes", "z_comfio_smart_dl")
    if not os.path.isdir(src_node):
        return {"installed": False, "reason": "source_not_present"}
    dst_node = os.path.join(comfy_dir, "custom_nodes", "z_comfio_smart_dl")
    os.makedirs(dst_node, exist_ok=True)
    updated = 0
    for root, dirs, files in os.walk(src_node):
        dirs[:] = [d for d in dirs if d != "__pycache__"]
        rel = os.path.relpath(root, src_node)
        out_dir = dst_node if rel == "." else os.path.join(dst_node, rel)
        os.makedirs(out_dir, exist_ok=True)
        for fn in files:
            sf, df = os.path.join(root, fn), os.path.join(out_dir, fn)
            if (not os.path.isfile(df)) or os.path.getsize(sf) != os.path.getsize(df) or os.path.getmtime(sf) > os.path.getmtime(df):
                shutil.copy2(sf, df)
                updated += 1
    return {"installed": True, "path": dst_node, "updated_files": updated}


_gpu_lock = threading.Lock()
_gpu_info = {}
_gpu_checked = 0.0


def get_gpu_info() -> Dict[str, Any]:
    global _gpu_info, _gpu_checked
    with _gpu_lock:
        if not _gpu_info or time.monotonic() - _gpu_checked >= 60:
            _gpu_info = _read_gpu_info()
            _gpu_checked = time.monotonic()
        return dict(_gpu_info)


def _read_gpu_info() -> Dict[str, Any]:
    try:
        flags = subprocess.CREATE_NO_WINDOW if hasattr(subprocess, "CREATE_NO_WINDOW") else 0
        out = subprocess.check_output(
            ["nvidia-smi", "--query-gpu=name,memory.total", "--format=csv,noheader,nounits"],
            stderr=subprocess.DEVNULL,
            text=True,
            timeout=3,
            creationflags=flags,
        ).strip()
        if out:
            parts = [p.strip() for p in out.splitlines()[0].split(",")]
            return {"name": parts[0], "vram_gb": round(int(float(parts[1])) / 1024, 1) if len(parts) > 1 else 0}
    except Exception:
        pass
    return {"name": "GPU not detected", "vram_gb": 0}


def get_ram_gb() -> float:
    try:
        class MEMORYSTATUSEX(ctypes.Structure):
            _fields_ = [
                ("dwLength", ctypes.c_ulong),
                ("dwMemoryLoad", ctypes.c_ulong),
                ("ullTotalPhys", ctypes.c_ulonglong),
                ("ullAvailPhys", ctypes.c_ulonglong),
                ("ullTotalPageFile", ctypes.c_ulonglong),
                ("ullAvailPageFile", ctypes.c_ulonglong),
                ("ullTotalVirtual", ctypes.c_ulonglong),
                ("ullAvailVirtual", ctypes.c_ulonglong),
                ("sullAvailExtendedVirtual", ctypes.c_ulonglong),
            ]
        st = MEMORYSTATUSEX()
        st.dwLength = ctypes.sizeof(MEMORYSTATUSEX)
        ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(st))
        return round(st.ullTotalPhys / (1024 ** 3), 1)
    except Exception:
        return 0.0


class ComfyManager:
    def __init__(self):
        self.proc: Optional[subprocess.Popen] = None
        self.mode: str = "idle"
        self.logs: deque = deque(maxlen=400)
        self.lock = threading.Lock()
        self.yaml_dirty = False
        self._last_probe = 0.0
        self._last_online = False

    def mark_yaml_dirty(self):
        self.yaml_dirty = True

    def _probe_8188(self, force: bool = False) -> bool:
        now = time.time()
        if not force and now - self._last_probe < 2.0:
            return self._last_online
        self._last_probe = now
        try:
            with urllib.request.urlopen("http://127.0.0.1:8188/system_stats", timeout=0.6) as r:
                self._last_online = r.status == 200
        except Exception:
            self._last_online = False
        return self._last_online

    def _reader(self, proc: subprocess.Popen):
        try:
            assert proc.stdout is not None
            for line in iter(proc.stdout.readline, ""):
                if not line:
                    break
                with self.lock:
                    self.logs.append(line.rstrip("\r\n"))
        except Exception:
            pass

    def status(self) -> Dict[str, Any]:
        proc = self.proc
        managed_running = proc is not None and proc.poll() is None
        online = self._probe_8188()
        external_running = not managed_running and online
        running = managed_running or external_running
        with self.lock:
            log_lines = list(self.logs)
        return {
            "running": running,
            "managed": managed_running,
            "external": external_running,
            "pid": proc.pid if managed_running else None,
            "mode": self.mode if managed_running else ("external" if external_running else "stopped"),
            "port_online": online,
            "yaml_dirty": self.yaml_dirty and running,
            "logs": log_lines,
        }

    def start(self, lab_root: str, sage: bool = False) -> Dict[str, Any]:
        if self.proc is not None and self.proc.poll() is None:
            return {"success": True, "already_running": True, "pid": self.proc.pid}
        if not lab_root:
            return {"success": False, "error": "Connect a build in Setup & Drives first."}
        if self._probe_8188(force=True):
            return {"success": False, "error": "An external ComfyUI instance is already running on port 8188."}
        py_exe, is_emb = find_python_exe(lab_root)
        comfy_dir = find_comfy_dir(lab_root)
        main_py = os.path.join(comfy_dir, "main.py")
        if not py_exe or not os.path.isfile(main_py):
            return {"success": False, "error": f"ComfyUI runtime not found in {lab_root}"}

        cmd = [py_exe]
        if is_emb:
            cmd.append("-s")
        cmd += ["-u", main_py]
        if is_emb:
            cmd.append("--windows-standalone-build")
        if sage:
            cmd.append("--use-sage-attention")
        cmd += ["--listen", "127.0.0.1", "--port", "8188"]

        flags = subprocess.CREATE_NO_WINDOW if hasattr(subprocess, "CREATE_NO_WINDOW") else 0
        env = dict(os.environ)
        env["COMFIO_USER_DATA_DIR"] = state.get_user_data_dir()
        env["PYTHONUTF8"] = "1"
        env["PYTHONIOENCODING"] = "utf-8"
        app_dir = os.path.dirname(comfy_dir)
        git_bin = os.path.join(app_dir, "git-portable", "bin")
        if os.path.isdir(git_bin):
            env["PATH"] = f"{git_bin};{env.get('PATH', '')}"

        with self.lock:
            self.logs.clear()
            self.logs.append(f"[ComfiO] Starting ComfyUI ({'SageAttention' if sage else 'Standard'})...")
        self.proc = subprocess.Popen(
            cmd,
            cwd=os.path.dirname(py_exe) if is_emb else comfy_dir,
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            creationflags=flags,
        )
        self.mode = "sage" if sage else "standard"
        self.yaml_dirty = False
        threading.Thread(target=self._reader, args=(self.proc,), daemon=True).start()
        return {"success": True, "pid": self.proc.pid, "mode": self.mode}

    def external_engine(self, *, confirmed_id: Optional[str] = None) -> Dict[str, Any]:
        """Preview an external engine or stop the same instance after confirmation."""
        if self.proc is not None and self.proc.poll() is None:
            return {"success": False, "error": "ComfiO now manages the engine. Refresh and use Stop."}
        if psutil is None:
            return {"success": False, "error": "Install psutil in ComfiO’s Python environment or stop ComfyUI in its original terminal."}
        try:
            proc = _external_listener()
            script = _external_script(proc) if proc else None
            if not script:
                return {"success": False, "error": "Could not verify ComfyUI on port 8188. Stop it in its original terminal."}
            engine_id = f"{proc.pid}-{proc.create_time()}"
            if confirmed_id is None:
                return {"success": True, "engine_id": engine_id, "pid": proc.pid, "folder": str(script.parent)}
            if confirmed_id != engine_id or _external_listener() != proc:
                return {"success": False, "error": "The engine changed. Check the running engine and try again."}
            proc.terminate()
            proc.wait(timeout=5)
        except psutil.TimeoutExpired:
            return {"success": False, "error": "ComfyUI did not exit within 5 seconds. Check its original terminal."}
        except (psutil.Error, OSError, ValueError, RuntimeError) as exc:
            return {"success": False, "error": f"Could not access external ComfyUI ({type(exc).__name__}). Check its original terminal."}
        self._last_probe = 0
        with self.lock:
            self.logs.append(f"[ComfiO] Stopped external ComfyUI (PID {proc.pid}).")
        return {"success": True}

    def stop(self) -> Dict[str, Any]:
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=5)
            except Exception:
                self.proc.kill()
            self.proc = None
            self._last_probe = 0
        return {"success": True}

    def restart(self, lab_root: str, sage: Optional[bool] = None) -> Dict[str, Any]:
        use_sage = (self.mode == "sage") if sage is None else sage
        self.stop()
        time.sleep(0.6)
        return self.start(lab_root, sage=use_sage)


comfy_runtime = ComfyManager()


def verify_live_comfyui_models(port: int = 8188) -> Dict[str, Any]:
    counts: Dict[str, int] = {}
    for folder in ("checkpoints", "diffusion_models", "unet", "loras", "vae", "text_encoders", "clip", "controlnet", "upscale_models"):
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/models/{folder}", timeout=1.2) as resp:
                data = json.loads(resp.read().decode("utf-8", errors="replace"))
            if isinstance(data, list):
                counts[folder] = len(data)
        except Exception:
            pass
    return {"online": bool(counts), "counts": counts}


def get_error_logs(lab_root: str, tail: int = 2000) -> Dict[str, Any]:
    comfy_dir = find_comfy_dir(lab_root)
    log_path = os.path.join(comfy_dir, "user", "comfyui.log")
    if not comfy_dir or not os.path.isfile(log_path):
        return {"exists": False, "path": log_path, "content": ""}
    with open(log_path, "r", encoding="utf-8", errors="replace") as f:
        lines = deque(f, maxlen=tail)
    return {"exists": True, "path": log_path, "content": "".join(lines)}


def run_setup_doctor(lab_root: str, locations: List[Dict[str, Any]], has_hf_token: bool) -> Dict[str, Any]:
    py_exe, is_emb = find_python_exe(lab_root)
    comfy_dir = find_comfy_dir(lab_root)
    gpu = get_gpu_info()
    yaml_path = os.path.join(comfy_dir, "extra_model_paths.yaml")
    checks = [
        {"name": "ComfyUI Root", "status": "pass" if comfy_dir and os.path.isfile(os.path.join(comfy_dir, "main.py")) else "fail", "detail": comfy_dir},
        {"name": "Python Runtime", "status": "pass" if py_exe else "fail", "detail": f"{py_exe or 'Not found'} ({'embedded' if is_emb else 'venv/system'})"},
        {"name": "GPU / VRAM", "status": "pass" if gpu["vram_gb"] > 0 else "warn", "detail": f"{gpu['name']} ({gpu['vram_gb']} GB)"},
        {"name": "Model Libraries YAML", "status": "pass" if (len(locations) <= 1 or os.path.isfile(yaml_path)) else "warn", "detail": yaml_path if os.path.isfile(yaml_path) else "Single drive active"},
        {"name": "Hugging Face Token", "status": "pass" if has_hf_token else "warn", "detail": "Configured" if has_hf_token else "Optional (needed for gated repos)"},
    ]
    return {"checks": checks, "gpu": gpu, "ram_gb": get_ram_gb()}


def redact_diagnostics(text: str) -> str:
    for secret in (state.load_hf_token(), state.load_session().get("token")):
        if secret:
            text = text.replace(secret, "[redacted]")
    text = re.sub(r"(?i)\b(bearer\s+|(?:api[_-]?key|token|password|secret)\s*[:=]\s*)[^\s&]+", r"\1[redacted]", text)
    return re.sub(r"\bhf_[A-Za-z0-9_]+", "[redacted]", text)


def build_support_bundle_zip(lab_root: str, locations: List[Dict[str, Any]], has_hf_token: bool) -> bytes:
    """Export sanitized diagnostic zip. NEVER includes session.json, hf_token.txt, or API keys."""
    buf = io.BytesIO()
    comfy_dir = find_comfy_dir(lab_root)
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("setup_doctor.json", json.dumps(run_setup_doctor(lab_root, locations, has_hf_token), indent=2))
        yaml_p = os.path.join(comfy_dir, "extra_model_paths.yaml")
        if comfy_dir and os.path.isfile(yaml_p):
            with open(yaml_p, encoding="utf-8", errors="replace") as f:
                zf.writestr("extra_model_paths.yaml", redact_diagnostics(f.read()))
        logs = get_error_logs(lab_root)
        zf.writestr("comfyui_log_tail.txt", redact_diagnostics(logs.get("content", "")) or "(no log yet)")
        safe_locs = [{"name": l.get("name"), "path": l.get("path"), "is_primary": l.get("is_primary"), "models_found": l.get("models_found")} for l in locations]
        zf.writestr("locations_summary.json", json.dumps(safe_locs, indent=2))
        zf.writestr("meta.json", json.dumps({"app": "ComfiO", "generated_at": datetime.now().isoformat()}))
    return buf.getvalue()
