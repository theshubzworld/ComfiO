"""
Unified Cloud Gateway client talking either to the configured Cloudflare Worker URL
(https://...) OR the built-in LocalDevCloud emulator ("local"), plus backup-safe workflow install.
"""

import json
import os
import shutil
import re
import threading
import tempfile
from pathlib import Path
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime
from typing import Any, Dict, Optional, Tuple

import comfy_runtime
from dev_cloud import LocalDevCloud
import state


_install_lock = threading.Lock()


def installation_key(lab_root: str, cloud_url: str, wid: str) -> str:
    return json.dumps([os.path.normcase(os.path.abspath(lab_root)), cloud_url.rstrip("/"), wid])


class CloudClient:
    def __init__(self):
        self.dev_cloud = LocalDevCloud()

    @staticmethod
    def _is_remote(cloud_url: str) -> bool:
        return (cloud_url or "").strip().lower().startswith(("http://", "https://"))

    def _http_json(self, method: str, cloud_url: str, path: str, body: Any = None, token: str = "") -> Dict[str, Any]:
        url = cloud_url.rstrip("/") + path
        headers = {"Content-Type": "application/json", "User-Agent": f"ComfiO/{state.APP_VERSION}"}
        if token:
            headers["Authorization"] = f"Bearer {token}"
        data = json.dumps(body).encode("utf-8") if body is not None else None
        req = urllib.request.Request(url, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=15) as r:
                return json.loads(r.read().decode("utf-8", errors="replace"))
        except urllib.error.HTTPError as exc:
            try:
                return json.loads(exc.read().decode("utf-8", errors="replace"))
            except Exception:
                return {"success": False, "error": f"HTTP {exc.code}"}
        except Exception as exc:
            return {"success": False, "error": str(exc)}

    def _http_bytes(self, cloud_url: str, path: str, token: str = "") -> Tuple[Optional[bytes], str]:
        url = cloud_url.rstrip("/") + path
        headers = {"User-Agent": f"ComfiO/{state.APP_VERSION}"}
        if token:
            headers["Authorization"] = f"Bearer {token}"
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=20) as r:
                return r.read(), r.headers.get("Content-Type", "application/octet-stream")
        except Exception as exc:
            return None, str(exc)

    def signup(self, cloud_url: str, email: str, password: str, display_name: str = "") -> Dict[str, Any]:
        res = self._http_json("POST", cloud_url, "/api/auth/signup", {"email": email, "password": password, "display_name": display_name}) if self._is_remote(cloud_url) else self.dev_cloud.signup(email, password, display_name)
        if res.get("success") and res.get("token"):
            state.save_session(res["token"], res.get("user"))
        return res

    def login(self, cloud_url: str, email: str, password: str) -> Dict[str, Any]:
        res = self._http_json("POST", cloud_url, "/api/auth/login", {"email": email, "password": password}) if self._is_remote(cloud_url) else self.dev_cloud.login(email, password)
        if res.get("success") and res.get("token"):
            state.save_session(res["token"], res.get("user"))
        return res

    def set_token_session(self, cloud_url: str, token: str) -> Dict[str, Any]:
        if self._is_remote(cloud_url):
            res = self._http_json("GET", cloud_url, "/api/auth/me", token=token)
            if res.get("success"):
                state.save_session(token, res["user"])
            return res
        user = self.dev_cloud.me(token)
        if not user:
            return {"success": False, "error": "Invalid token"}
        state.save_session(token, user)
        return {"success": True, "user": user}

    def redeem_key(self, cloud_url: str, token: str, code: str) -> Dict[str, Any]:
        res = self._http_json("POST", cloud_url, "/api/auth/redeem", {"code": code}, token=token) if self._is_remote(cloud_url) else self.dev_cloud.redeem_key(token, code)
        if res.get("success") and res.get("token"):
            state.save_session(res["token"], res.get("user"))
        return res

    def adult_toggle(self, cloud_url: str, token: str, enabled: bool) -> Dict[str, Any]:
        res = self._http_json("POST", cloud_url, "/api/auth/adult-toggle", {"adult_opt_in": enabled}, token=token) if self._is_remote(cloud_url) else self.dev_cloud.set_adult_opt_in(token, enabled)
        if res.get("success") and res.get("token"):
            state.save_session(res["token"], res.get("user"))
        return res

    def get_manifest(self, cloud_url: str) -> Dict[str, Any]:
        return self._http_json("GET", cloud_url, "/api/manifest") if self._is_remote(cloud_url) else self.dev_cloud.get_manifest()

    def get_catalog(self, cloud_url: str, token: str = "", lab_root: str = "") -> Dict[str, Any]:
        cat = self._http_json("GET", cloud_url, "/api/store/catalog", token=token) if self._is_remote(cloud_url) else self.dev_cloud.get_catalog(token)
        if cat.get("success"):
            inst_map = load_installed_workflows()
            for w in cat.get("workflows", []):
                inst = inst_map.get(installation_key(lab_root, cloud_url, w["id"]), inst_map.get(w["id"], {}))
                path = os.path.normcase(os.path.abspath(inst.get("path") or "."))
                root = os.path.normcase(os.path.join(comfy_runtime.find_comfy_dir(lab_root), "user", "default", "workflows", "ComfiO"))
                iv = inst.get("version", "") if lab_root and path.startswith(root + os.sep) and os.path.isfile(path) else ""
                w["installed_version"] = iv
                w["install_status"] = "new" if not iv else ("update" if _ver_tuple(w["current_version"]) > _ver_tuple(iv) else "installed")
        return cat

    def get_cover(self, cloud_url: str, wid: str, token: str = "") -> Optional[Tuple[bytes, str]]:
        if self._is_remote(cloud_url):
            raw, ct = self._http_bytes(cloud_url, f"/api/store/cover/{urllib.parse.quote(wid)}", token=token)
            return (raw, ct) if raw else None
        return self.dev_cloud.read_cover(wid, token=token)

    def install_workflow(self, lab_root: str, cloud_url: str, token: str, wf: Dict[str, Any]) -> Dict[str, Any]:
        comfy_dir = comfy_runtime.find_comfy_dir(lab_root) if lab_root else ""
        if not comfy_dir or not os.path.isdir(comfy_dir):
            return {"success": False, "error": "Connect a ComfyUI build first under ComfyUI Builds before installing workflows."}
        wid = str(wf.get("id") or "")
        ver = str(wf.get("current_version", "v1.0"))
        if not all(re.fullmatch(r"[\w-][\w.+-]*", value) for value in (wid, ver)):
            return {"success": False, "error": "Invalid workflow ID or version."}
        if self._is_remote(cloud_url):
            raw, err = self._http_bytes(cloud_url, f"/api/store/download/{urllib.parse.quote(wid)}?version={urllib.parse.quote(ver)}", token=token)
        else:
            raw, err = self.dev_cloud.read_workflow_json(wid, version=ver, token=token)
        if not raw:
            return {"success": False, "error": err or "Download blocked"}

        try:
            if not isinstance(json.loads(raw), dict):
                raise ValueError
        except ValueError:
            return {"success": False, "error": "Vault returned invalid workflow JSON."}
        with _install_lock:
            return self._write_workflow(lab_root, cloud_url, wf, comfy_dir, wid, ver, raw)

    def _write_workflow(self, lab_root, cloud_url, wf, comfy_dir, wid, ver, raw):
        comfy_wf_root = os.path.join(comfy_dir, "user", "default", "workflows")
        safe_cat = "".join(c for c in str(wf.get("category_name") or "General") if c not in '<>:"/\\|?*').strip(" .") or "General"
        safe_name = "".join(c for c in str(wf.get("name") or wid) if c not in '<>:"/\\|?*').strip() or wid
        dest_dir = os.path.join(comfy_wf_root, "ComfiO", safe_cat)
        os.makedirs(dest_dir, exist_ok=True)

        backed_up = []
        bk_dir = os.path.join(comfy_wf_root, "_backups")
        target = os.path.join(dest_dir, f"{safe_name} {ver}.json")
        inst = load_installed_workflows()
        key = installation_key(lab_root, cloud_url, wid)
        previous = inst.get(key, inst.get(wid, {})).get("path")
        candidates = [target]
        if (previous and os.path.normcase(os.path.dirname(previous)) == os.path.normcase(dest_dir)
                and os.path.normcase(previous) != os.path.normcase(target) and previous.lower().endswith(".json")):
            candidates.append(previous)
        with tempfile.NamedTemporaryFile(dir=dest_dir, delete=False) as tmp:
            tmp_name = tmp.name
        try:
            Path(tmp_name).write_bytes(raw)
            for path in candidates:
                if os.path.isfile(path):
                    os.makedirs(bk_dir, exist_ok=True)
                    stamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
                    shutil.copy2(path, os.path.join(bk_dir, f"{stamp}_{os.path.basename(path)}"))
                    backed_up.append(os.path.basename(path))
            os.replace(tmp_name, target)
            if len(candidates) > 1:
                Path(previous).unlink(missing_ok=True)
        finally:
            Path(tmp_name).unlink(missing_ok=True)
        inst[key] = {"version": ver, "path": target, "installed_at": datetime.now().isoformat()}
        save_installed_workflows(inst)
        return {"success": True, "workflow_id": wid, "version": ver, "target_file": target, "backed_up": backed_up}

    # Admin proxy helpers
    def admin_overview(self, cloud_url: str, token: str) -> Dict[str, Any]:
        return self._http_json("GET", cloud_url, "/api/admin/overview", token=token) if self._is_remote(cloud_url) else self.dev_cloud.admin_overview(token)

    def admin_publish_workflow(self, cloud_url: str, token: str, payload: Dict[str, Any]) -> Dict[str, Any]:
        return self._http_json("POST", cloud_url, "/api/admin/workflows/publish", payload, token=token) if self._is_remote(cloud_url) else self.dev_cloud.admin_publish_workflow(token, payload)

    def admin_users(self, cloud_url: str, token: str) -> Dict[str, Any]:
        return self._http_json("GET", cloud_url, "/api/admin/users", token=token) if self._is_remote(cloud_url) else self.dev_cloud.admin_users(token)

    def admin_set_tier(self, cloud_url: str, token: str, user_id: str, tier: str, adult_opt_in: bool, role: str) -> Dict[str, Any]:
        return self._http_json("POST", cloud_url, "/api/admin/users/tier", {"user_id": user_id, "tier": tier, "adult_opt_in": adult_opt_in, "role": role}, token=token) if self._is_remote(cloud_url) else self.dev_cloud.admin_set_user_tier(token, user_id, tier, adult_opt_in, role)

    def admin_keys(self, cloud_url: str, token: str) -> Dict[str, Any]:
        return self._http_json("GET", cloud_url, "/api/admin/keys", token=token) if self._is_remote(cloud_url) else self.dev_cloud.admin_keys(token)

    def admin_generate_keys(self, cloud_url: str, token: str, count: int, days: int, adult_enabled: bool) -> Dict[str, Any]:
        return self._http_json("POST", cloud_url, "/api/admin/keys/generate", {"count": count, "days": days, "adult_enabled": adult_enabled}, token=token) if self._is_remote(cloud_url) else self.dev_cloud.admin_generate_keys(token, count, days, adult_enabled)

    def admin_add_announcement(self, cloud_url: str, token: str, body: Dict[str, Any]) -> Dict[str, Any]:
        return self._http_json("POST", cloud_url, "/api/admin/announcements", body, token=token) if self._is_remote(cloud_url) else self.dev_cloud.admin_add_announcement(token, body.get("badge", "NEW"), body.get("title", ""), body.get("body", ""), body.get("cta_label", ""), body.get("cta_url", ""))


def _ver_tuple(v: str) -> Tuple[int, ...]:
    nums = [int("".join(c for c in p if c.isdigit()) or "0") for p in str(v or "0").lstrip("vV").split(".")]
    return tuple(nums) if nums else (0,)


def load_installed_workflows() -> Dict[str, Any]:
    p = state.user_file("installed_workflows.json")
    if os.path.isfile(p):
        try:
            return json.loads(Path(p).read_text(encoding="utf-8"))
        except Exception:
            pass
    return {}


def save_installed_workflows(data: Dict[str, Any]):
    state.atomic_write_json(state.user_file("installed_workflows.json", create_dir=True), data)
