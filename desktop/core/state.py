"""
Centralized state isolation for ComfiO.
All runtime user data, auth sessions, caches, and thumbnails live strictly in user_data/
so app updates and open-source code remain completely clean.
"""

import json
import os
import threading
from typing import Any, Dict

APP_VERSION = "0.2.8"
CORE_DIR = os.path.dirname(os.path.abspath(__file__))
DESKTOP_DIR = os.path.dirname(CORE_DIR)
ROOT_DIR = os.path.dirname(DESKTOP_DIR)

_DEFAULT_UD = (
    os.path.join(ROOT_DIR, "user_data")
    if os.path.isdir(os.path.join(ROOT_DIR, ".git")) or os.path.isfile(os.path.join(ROOT_DIR, ".portable"))
    else os.path.join(os.environ.get("LOCALAPPDATA") or ROOT_DIR, "ComfiO", "user_data")
)
USER_DATA_DIR = os.path.abspath(os.environ.get("COMFIO_USER_DATA_DIR") or _DEFAULT_UD)

DEFAULT_SETTINGS: Dict[str, Any] = {
    "cloud_url": "local",  # "local" (built-in dev vault) or "https://your-worker.workers.dev"
    "max_workers": 3,
    "use_mirror": False,
    "use_hf_engine": True,
}


def get_user_data_dir(create: bool = False) -> str:
    if create:
        os.makedirs(USER_DATA_DIR, exist_ok=True)
    return USER_DATA_DIR


def user_file(name: str, create_dir: bool = False) -> str:
    return os.path.join(get_user_data_dir(create=create_dir), name)


def atomic_write_text(path: str, content: str, encoding: str = "utf-8"):
    parent = os.path.dirname(os.path.abspath(path))
    os.makedirs(parent, exist_ok=True)
    tmp = f"{path}.tmp.{os.getpid()}.{threading.get_ident()}"
    try:
        with open(tmp, "w", encoding=encoding) as f:
            f.write(content)
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            try:
                os.remove(tmp)
            except Exception:
                pass


def atomic_write_json(path: str, data: Any):
    atomic_write_text(path, json.dumps(data, indent=2))


def load_settings() -> Dict[str, Any]:
    s = dict(DEFAULT_SETTINGS)
    p = user_file("settings.json")
    if os.path.isfile(p):
        try:
            with open(p, "r", encoding="utf-8") as f:
                raw = json.load(f)
            if isinstance(raw, dict):
                if isinstance(raw.get("cloud_url"), str):
                    s["cloud_url"] = raw["cloud_url"].strip() or "local"
                if "max_workers" in raw:
                    s["max_workers"] = max(1, min(8, int(raw["max_workers"])))
                if "use_mirror" in raw:
                    s["use_mirror"] = bool(raw["use_mirror"])
                if "use_hf_engine" in raw:
                    s["use_hf_engine"] = bool(raw["use_hf_engine"])
        except Exception:
            pass
    return s


def save_settings(settings: Dict[str, Any]) -> Dict[str, Any]:
    clean = {
        "cloud_url": str(settings.get("cloud_url") or "local").strip() or "local",
        "max_workers": max(1, min(8, int(settings.get("max_workers", 3)))),
        "use_mirror": bool(settings.get("use_mirror", False)),
        "use_hf_engine": bool(settings.get("use_hf_engine", True)),
    }
    atomic_write_json(user_file("settings.json", create_dir=True), clean)
    return clean


def load_hf_token() -> str:
    env_tok = os.environ.get("HF_TOKEN", "").strip()
    if env_tok:
        return env_tok
    p = user_file("hf_token.txt")
    if os.path.isfile(p):
        try:
            with open(p, "r", encoding="utf-8") as f:
                for line in f:
                    s = line.strip()
                    if s and not s.startswith("#"):
                        return s
        except Exception:
            pass
    return ""


def save_hf_token(token: str):
    content = f"# ComfiO Hugging Face Token (never exported in Support Bundles)\n{token.strip()}\n"
    atomic_write_text(user_file("hf_token.txt", create_dir=True), content)


def load_session() -> Dict[str, Any]:
    p = user_file("session.json")
    if os.path.isfile(p):
        try:
            with open(p, "r", encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, dict):
                return data
        except Exception:
            pass
    return {"token": "", "user": None}


def save_session(token: str, user: Any):
    atomic_write_json(user_file("session.json", create_dir=True), {"token": token or "", "user": user})


def clear_session():
    p = user_file("session.json")
    if os.path.isfile(p):
        try:
            os.remove(p)
        except Exception:
            pass
