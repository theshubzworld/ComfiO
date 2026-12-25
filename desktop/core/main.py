"""
ComfiO Local FastAPI Backend Server (Port 17930 default).
Serves the compiled React Studio OS UI cleanly plus local ComfyUI, Drives, Gallery, Auth & Cloud Vault endpoints.
"""

import json
import html
import urllib.parse
from functools import wraps
import os
import socket
import sys
import threading
import webbrowser
from typing import Any, Dict, List, Optional

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

CORE_DIR = os.path.dirname(os.path.abspath(__file__))
if CORE_DIR not in sys.path:
    sys.path.insert(0, CORE_DIR)

import comfy_runtime
import downloader
import drives
import gallery
import instances
import state
from cloud_client import CloudClient

SETTINGS = state.load_settings()
HF_TOKEN = state.load_hf_token()
SESSION = state.load_session()
inst_mgr = instances.InstancesManager()

_env_root = (os.environ.get("COMFIO_LAB_ROOT") or "").strip()
if _env_root and instances.inspect_comfy_folder(_env_root):
    inst_mgr.add_or_activate(_env_root, set_active=True, install_hook=False)

ACTIVE_INSTANCE = inst_mgr.get_active()
LAB_ROOT = ACTIVE_INSTANCE["root_path"] if ACTIVE_INSTANCE else ""

comfy_dir = comfy_runtime.find_comfy_dir(LAB_ROOT) if LAB_ROOT else ""
default_models = os.path.join(comfy_dir, "models") if comfy_dir and os.path.isdir(comfy_dir) else state.user_file("models", create_dir=True)
os.makedirs(default_models, exist_ok=True)

loc_mgr = drives.LocationsManager(default_models, async_index=True)
if LAB_ROOT:
    drives.sync_extra_model_paths(LAB_ROOT, loc_mgr.get_locations())


def _apply_active_instance(inst: Optional[Dict[str, Any]]):
    global ACTIVE_INSTANCE, LAB_ROOT
    ACTIVE_INSTANCE = inst
    LAB_ROOT = inst["root_path"] if inst else ""
    cdir = comfy_runtime.find_comfy_dir(LAB_ROOT) if inst else ""
    mdir = os.path.join(cdir, "models") if cdir else state.user_file("models", create_dir=True)
    os.makedirs(mdir, exist_ok=True)
    loc_mgr.rebind_default(mdir, f"{inst['name']} Models" if inst else "Local models")
    dl_queue.update_config(target_dir=loc_mgr.get_primary()["path"])
    if LAB_ROOT:
        drives.sync_extra_model_paths(LAB_ROOT, loc_mgr.get_locations())


_config_lock = threading.RLock()


def serialized(fn):
    @wraps(fn)
    def run(*args, **kwargs):
        with _config_lock:
            return fn(*args, **kwargs)
    return run


def managed_running():
    proc = comfy_runtime.comfy_runtime.proc
    return proc is not None and proc.poll() is None


STOP_FIRST = {"success": False, "error": "Stop the current engine in Launchpad before switching builds."}


dl_queue = downloader.DownloadQueue(
    target_dir=loc_mgr.get_primary()["path"],
    max_workers=SETTINGS["max_workers"],
    hf_token=HF_TOKEN,
    use_mirror=SETTINGS["use_mirror"],
)
cloud = CloudClient()

app = FastAPI(title="ComfiO Studio OS", version=state.APP_VERSION)
UI_DIST = os.path.abspath(os.environ.get("COMFIO_UI_DIST") or os.path.join(state.DESKTOP_DIR, "ui", "dist"))
if os.path.isdir(os.path.join(UI_DIST, "assets")):
    app.mount("/assets", StaticFiles(directory=os.path.join(UI_DIST, "assets")), name="assets")


@app.get("/logo.png")
def serve_logo():
    for base in (UI_DIST, os.path.join(state.DESKTOP_DIR, "ui", "public")):
        p = os.path.join(base, "logo.png")
        if os.path.isfile(p):
            return FileResponse(p, media_type="image/png")
    return Response(status_code=404)


@app.get("/icon.ico")
def serve_ico():
    for base in (UI_DIST, os.path.join(state.DESKTOP_DIR, "ui", "public")):
        p = os.path.join(base, "icon.ico")
        if os.path.isfile(p):
            return FileResponse(p, media_type="image/x-icon")
    return Response(status_code=404)


@app.get("/api/health")
def api_health():
    return {"app": "ComfiO Studio OS", "version": app.version, "lab_root": LAB_ROOT}


# ==================== AUTH ====================

class AuthReq(BaseModel):
    email: str
    password: str
    display_name: str = ""


class RedeemReq(BaseModel):
    code: str


class AdultReq(BaseModel):
    adult_opt_in: bool


@app.get("/api/auth/session")
@serialized
def api_session():
    global SESSION
    SESSION = state.load_session()
    return {"user": SESSION.get("user"), "logged_in": bool(SESSION.get("token")), "cloud_url": SETTINGS["cloud_url"]}


@app.post("/api/auth/signup")
@serialized
def api_signup(req: AuthReq):
    global SESSION
    res = cloud.signup(SETTINGS["cloud_url"], req.email, req.password, req.display_name)
    if res.get("success"):
        SESSION = state.load_session()
    return res


@app.post("/api/auth/login")
@serialized
def api_login(req: AuthReq):
    global SESSION
    res = cloud.login(SETTINGS["cloud_url"], req.email, req.password)
    if res.get("success"):
        SESSION = state.load_session()
    return res


@app.post("/api/auth/logout")
@serialized
def api_logout():
    global SESSION
    state.clear_session()
    SESSION = {"token": "", "user": None}
    return {"success": True}


@app.get("/api/auth/callback")
@serialized
def api_oauth_callback(token: str = "", error: str = ""):
    global SESSION
    if error:
        return HTMLResponse(f"<h3>Login failed: {html.escape(error)}</h3>", status_code=400)
    res = cloud.set_token_session(SETTINGS["cloud_url"], token)
    if not res.get("success"):
        return HTMLResponse("<h3>Sign-in failed. Return to ComfiO and try again.</h3>", status_code=401)
    SESSION = state.load_session()
    return HTMLResponse("<html><body style='background:#0c0d10;color:#fff;font-family:sans-serif;text-align:center;padding-top:60px'><h2>Signed in to ComfiO!</h2><p>You can close this tab and return to ComfiO.</p><script>window.close();</script></body></html>")


@app.post("/api/auth/redeem")
@serialized
def api_redeem(req: RedeemReq):
    global SESSION
    res = cloud.redeem_key(SETTINGS["cloud_url"], SESSION.get("token", ""), req.code)
    if res.get("success"):
        SESSION = state.load_session()
    return res


@app.post("/api/auth/adult-toggle")
@serialized
def api_adult_toggle(req: AdultReq):
    global SESSION
    res = cloud.adult_toggle(SETTINGS["cloud_url"], SESSION.get("token", ""), req.adult_opt_in)
    if res.get("success"):
        SESSION = state.load_session()
    return res


# ==================== COMFYUI INSTANCES (MULTI-PORTABLE MEMORY) ====================

class AddInstanceReq(BaseModel):
    path: str
    name: str = ""
    set_active: bool = True
    install_hook: bool = True


class InstanceIdReq(BaseModel):
    id: str


class RenameInstanceReq(BaseModel):
    id: str
    name: str


@app.get("/api/instances")
def api_instances():
    return {
        "configured": bool(ACTIVE_INSTANCE),
        "active": ACTIVE_INSTANCE,
        "instances": inst_mgr.list_instances(),
    }


@app.get("/api/instances/scan")
def api_instances_scan():
    return {"found": instances.scan_pc_for_comfyui()}


@app.post("/api/instances/pick-folder")
def api_instances_pick_folder():
    selected = instances.open_native_folder_dialog()
    if not selected:
        return {"cancelled": True, "path": "", "valid": False}
    info = instances.inspect_comfy_folder(selected)
    return {"cancelled": False, "path": selected, "valid": bool(info), "info": info}


@app.post("/api/instances/add")
@serialized
def api_instances_add(req: AddInstanceReq):
    if req.set_active and managed_running():
        return STOP_FIRST
    res = inst_mgr.add_or_activate(req.path, name=req.name, set_active=req.set_active, install_hook=req.install_hook)
    if res.get("success") and res["instance"].get("active"):
        _apply_active_instance(res["instance"])
    return {**res, "active": ACTIVE_INSTANCE}


@app.post("/api/instances/activate")
@serialized
def api_instances_activate(req: InstanceIdReq):
    if managed_running():
        return STOP_FIRST
    inst = inst_mgr.activate(req.id)
    if not inst:
        return {"success": False, "error": "Instance not found or folder missing"}
    _apply_active_instance(inst)
    return {"success": True, "active": ACTIVE_INSTANCE, "instances": inst_mgr.list_instances()}


@app.post("/api/instances/rename")
@serialized
def api_instances_rename(req: RenameInstanceReq):
    ok = inst_mgr.rename(req.id, req.name)
    return {"success": ok, "active": inst_mgr.get_active(), "instances": inst_mgr.list_instances()}


@app.post("/api/instances/remove")
@serialized
def api_instances_remove(req: InstanceIdReq):
    if ACTIVE_INSTANCE and req.id == ACTIVE_INSTANCE["id"] and managed_running():
        return STOP_FIRST
    ok = inst_mgr.remove(req.id)
    if ok:
        _apply_active_instance(inst_mgr.get_active())
    return {"success": ok, "active": ACTIVE_INSTANCE, "instances": inst_mgr.list_instances()}


# ==================== RUNTIME & DRIVES ====================

@app.get("/api/runtime/status")
def api_runtime_status():
    return {
        "lab_root": LAB_ROOT,
        "active_instance": ACTIVE_INSTANCE,
        "comfy": comfy_runtime.comfy_runtime.status(),
        "gpu": comfy_runtime.get_gpu_info(),
        "ram_gb": comfy_runtime.get_ram_gb(),
        "primary": loc_mgr.get_primary(),
        "disk": drives.get_drive_space(loc_mgr.get_primary()["path"]),
    }


@app.post("/api/runtime/start")
@serialized
def api_runtime_start(sage: bool = False):
    return comfy_runtime.comfy_runtime.start(LAB_ROOT, sage=sage)


@app.post("/api/runtime/stop")
@serialized
def api_runtime_stop():
    return comfy_runtime.comfy_runtime.stop()


class ExternalStopReq(BaseModel):
    engine_id: str


@app.get("/api/runtime/external")
@serialized
def api_external_engine():
    return comfy_runtime.comfy_runtime.external_engine()


@app.post("/api/runtime/stop-external")
@serialized
def api_stop_external(req: ExternalStopReq):
    return comfy_runtime.comfy_runtime.external_engine(confirmed_id=req.engine_id)


@app.post("/api/runtime/restart")
@serialized
def api_runtime_restart(sage: Optional[bool] = None):
    return comfy_runtime.comfy_runtime.restart(LAB_ROOT, sage=sage)


@app.get("/api/runtime/doctor")
def api_doctor():
    return comfy_runtime.run_setup_doctor(LAB_ROOT, loc_mgr.get_locations(), bool(HF_TOKEN))


@app.get("/api/runtime/support-bundle")
def api_support_bundle():
    raw = comfy_runtime.build_support_bundle_zip(LAB_ROOT, loc_mgr.get_locations(), bool(HF_TOKEN))
    return Response(content=raw, media_type="application/zip", headers={"Content-Disposition": 'attachment; filename="ComfiO-Support-Bundle.zip"'})


@app.get("/api/drives")
def api_drives():
    return {"locations": loc_mgr.get_locations(), "suggested": loc_mgr.find_suggested_locations(), "duplicates": loc_mgr.find_duplicates()}


class AddDriveReq(BaseModel):
    path: str
    name: str = ""
    is_primary: bool = False


@app.post("/api/drives/add")
@serialized
def api_drives_add(req: AddDriveReq):
    raw = req.path.strip().strip('"')
    if not raw or not os.path.isdir(raw):
        return {"success": False, "error": "Selected drive or folder does not exist on disk."}
    loc = loc_mgr.add_location(raw, req.name, req.is_primary, async_index=True)
    if LAB_ROOT:
        drives.sync_extra_model_paths(LAB_ROOT, loc_mgr.get_locations())
    dl_queue.update_config(target_dir=loc_mgr.get_primary()["path"])
    return {"success": True, "location": loc, "locations": loc_mgr.get_locations()}


@app.post("/api/drives/primary")
@serialized
def api_drives_primary(loc_id: str):
    ok = loc_mgr.set_primary(loc_id)
    dl_queue.update_config(target_dir=loc_mgr.get_primary()["path"])
    return {"success": ok, "locations": loc_mgr.get_locations()}


@app.post("/api/drives/remove")
@serialized
def api_drives_remove(loc_id: str):
    ok = loc_mgr.remove_location(loc_id)
    if ok:
        dl_queue.update_config(target_dir=loc_mgr.get_primary()["path"])
        if LAB_ROOT:
            drives.sync_extra_model_paths(LAB_ROOT, loc_mgr.get_locations())
    return {"success": ok, "locations": loc_mgr.get_locations()}


# ==================== VAULT STORE & SHOWCASE ====================

@app.get("/api/store/manifest")
def api_manifest():
    return cloud.get_manifest(SETTINGS["cloud_url"])


@app.get("/api/store/catalog")
def api_store_catalog():
    return cloud.get_catalog(SETTINGS["cloud_url"], token=SESSION.get("token", ""), lab_root=LAB_ROOT)


@app.get("/api/store/cover/{wid}")
def api_store_cover(wid: str):
    res = cloud.get_cover(SETTINGS["cloud_url"], wid, token=SESSION.get("token", ""))
    if not res:
        return Response(status_code=404)
    return Response(content=res[0], media_type=res[1], headers={"Cache-Control": "private, no-store"})


class InstallWfReq(BaseModel):
    workflow: dict


@app.post("/api/store/inspect-models")
def api_store_inspect(req: InstallWfReq):
    mods = req.workflow.get("latest_models", [])
    return downloader.scan_workflow_models(mods, [], loc_mgr)


@app.post("/api/store/install")
def api_store_install(req: InstallWfReq):
    return cloud.install_workflow(LAB_ROOT, SETTINGS["cloud_url"], SESSION.get("token", ""), req.workflow)


# ==================== GALLERY & DOWNLOADS ====================

@app.get("/api/gallery")
def api_gallery(source: str = "output", limit: int = 240):
    if not LAB_ROOT:
        return {"folder": "", "total": 0, "items": []}
    return gallery.list_gallery_media(LAB_ROOT, source=source, limit=limit)


@app.get("/api/gallery/thumb")
def api_gallery_thumb(source: str = "output", path: str = ""):
    p = gallery.get_or_create_thumb(LAB_ROOT, source, path)
    return FileResponse(p) if p else Response(status_code=404)


@app.get("/api/gallery/file")
def api_gallery_file(source: str = "output", path: str = ""):
    p = gallery.resolve_gallery_file(LAB_ROOT, source, path)
    return FileResponse(p) if p else Response(status_code=404)


@app.get("/api/models/queue")
def api_dl_queue():
    return {"items": dl_queue.summary()}


@app.get("/api/models/hf-search")
def api_hf_search(q: str, folder: str = "checkpoints"):
    try:
        return {"results": downloader.search_huggingface(q, folder)}
    except (OSError, ValueError):
        return {"success": False, "error": "Hugging Face search failed. Check your connection and retry."}


class EnqueueReq(BaseModel):
    url: str
    folder: str = "checkpoints"
    filename: str = ""


@app.post("/api/models/download")
@serialized
def api_model_dl(req: EnqueueReq):
    try:
        fn = req.filename.strip() or urllib.parse.unquote(os.path.basename(urllib.parse.urlsplit(req.url).path))
        key = dl_queue.enqueue({"folder": req.folder, "filename": fn, "url": req.url}, loc_mgr)
    except ValueError as exc:
        return {"success": False, "error": str(exc)}
    return {"success": True, "key": key}


@app.post("/api/models/scan-json")
def api_scan_json(payload: dict):
    try:
        meta = downloader.extract_workflow_metadata(payload.get("json_text", ""))
    except (ValueError, TypeError, RecursionError):
        return {"success": False, "error": "Choose a valid ComfyUI workflow or API prompt JSON file."}
    scan = downloader.scan_workflow_models(meta["models"], [], loc_mgr, meta["folders"])
    fam, sub = downloader.classify_workflow_family(payload.get("name", "Workflow"), meta["base_models"], meta["models"])
    return {"success": True, "meta": meta, "model_family": fam, "model_subfamily": sub, "scan": scan}


# ==================== SETTINGS & UNIFIED ADMIN ====================

class SettingsReq(BaseModel):
    cloud_url: Optional[str] = None
    max_workers: Optional[int] = None
    use_mirror: Optional[bool] = None
    hf_token: Optional[str] = None


@app.get("/api/settings")
def api_get_settings():
    return {**SETTINGS, "has_hf_token": bool(HF_TOKEN)}


@app.post("/api/settings")
@serialized
def api_save_settings(req: SettingsReq):
    global SETTINGS, HF_TOKEN, SESSION
    merged = dict(SETTINGS)
    if req.cloud_url is not None:
        url = req.cloud_url.strip().rstrip("/") or "local"
        if url != "local":
            try:
                parsed = urllib.parse.urlsplit(url)
                if (not parsed.hostname or parsed.username or parsed.query or parsed.fragment or
                        any(c.isspace() for c in url) or (parsed.scheme != "https" and
                        not (parsed.scheme == "http" and parsed.hostname in ("localhost", "127.0.0.1")))):
                    raise ValueError
                _ = parsed.port
            except ValueError:
                return {"success": False, "error": "Use local or an HTTPS Vault URL."}
        merged["cloud_url"] = url
    if req.max_workers is not None:
        merged["max_workers"] = req.max_workers
    if req.use_mirror is not None:
        merged["use_mirror"] = req.use_mirror
    if merged["cloud_url"] != SETTINGS["cloud_url"]:
        state.save_session("", None)
        SESSION = state.load_session()
    SETTINGS = state.save_settings(merged)
    if req.hf_token is not None:
        HF_TOKEN = req.hf_token.strip()
        state.save_hf_token(HF_TOKEN)
    dl_queue.update_config(max_workers=SETTINGS["max_workers"], hf_token=HF_TOKEN, use_mirror=SETTINGS["use_mirror"])
    return {"success": True, **SETTINGS, "has_hf_token": bool(HF_TOKEN)}


@app.get("/api/admin/overview")
def api_adm_overview():
    return cloud.admin_overview(SETTINGS["cloud_url"], SESSION.get("token", ""))


@app.post("/api/admin/workflows/publish")
def api_adm_publish(payload: dict):
    if payload.get("json_content") and not payload.get("models"):
        try:
            meta = downloader.extract_workflow_metadata(payload["json_content"])
        except (ValueError, TypeError, RecursionError):
            return {"success": False, "error": "Choose a valid ComfyUI workflow JSON file."}
        fam, sub = downloader.classify_workflow_family(payload.get("name", ""), meta["base_models"], meta["models"])
        payload["models"] = meta["models"]
        payload["node_count"] = meta["node_count"]
        payload["content_hash"] = meta["content_hash"]
        payload.setdefault("model_family", fam)
        payload.setdefault("model_subfamily", sub)
    return cloud.admin_publish_workflow(SETTINGS["cloud_url"], SESSION.get("token", ""), payload)


@app.get("/api/admin/users")
def api_adm_users():
    return cloud.admin_users(SETTINGS["cloud_url"], SESSION.get("token", ""))


@app.post("/api/admin/users/tier")
def api_adm_tier(payload: dict):
    return cloud.admin_set_tier(SETTINGS["cloud_url"], SESSION.get("token", ""), payload["user_id"], payload["tier"], bool(payload.get("adult_opt_in")), payload.get("role", "user"))


@app.get("/api/admin/keys")
def api_adm_keys():
    return cloud.admin_keys(SETTINGS["cloud_url"], SESSION.get("token", ""))


@app.post("/api/admin/keys/generate")
def api_adm_gen_keys(payload: dict):
    return cloud.admin_generate_keys(SETTINGS["cloud_url"], SESSION.get("token", ""), int(payload.get("count", 1)), int(payload.get("days", 365)), bool(payload.get("adult_enabled")))


@app.post("/api/admin/announcements")
def api_adm_ann(payload: dict):
    return cloud.admin_add_announcement(SETTINGS["cloud_url"], SESSION.get("token", ""), payload)


@app.get("/{full_path:path}")
def serve_spa(full_path: str):
    if full_path.startswith("api/"):
        return JSONResponse({"error": "Not found"}, status_code=404)
    idx = os.path.join(UI_DIST, "index.html")
    if os.path.isfile(idx):
        return FileResponse(idx)
    return HTMLResponse("<h2>ComfiO UI not built yet. Run <code>npm run build</code> inside <code>desktop/ui</code>.</h2>", status_code=503)


def find_free_port(start: int = 17930) -> int:
    for p in range(start, start + 25):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            try:
                s.bind(("127.0.0.1", p))
                return p
            except OSError:
                continue
    raise RuntimeError("No available local ComfiO port. Close an unused instance and retry.")


if __name__ == "__main__":
    import argparse
    import uvicorn

    parser = argparse.ArgumentParser(description="ComfiO Studio OS Local Core")
    parser.add_argument("--no-browser", action="store_true", help="Do not open default browser automatically")
    parser.add_argument("--port", type=int, default=0, help="Explicit HTTP port (defaults to auto free port >= 17930)")
    args, _ = parser.parse_known_args()

    port = args.port if args.port > 0 else find_free_port(17930)
    url = f"http://127.0.0.1:{port}"
    print(f"[ComfiO] Starting Studio OS on {url} (Root: {LAB_ROOT})")
    if not args.no_browser:
        threading.Timer(1.0, lambda: webbrowser.open(url)).start()
    uvicorn.run(app, host="127.0.0.1", port=port, log_level="info", access_log=False)
