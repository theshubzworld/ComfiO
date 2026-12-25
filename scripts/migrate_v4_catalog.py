"""Migrate ComfyUI-Lab-Workflows catalog (workflows + 2K WebP covers) into ComfiO's Private Vault.

Usage:
  python scripts/migrate_v4_catalog.py --mode local
  python scripts/migrate_v4_catalog.py --mode cloud --cloud-url https://comfio.workers.dev --email admin@example.com
"""

import argparse
import getpass
import base64
import json
import os
import shutil
import sys
import urllib.request

DEFAULT_SOURCE = os.environ.get("COMFIO_CATALOG_DIR", "ComfyUI-Lab-Workflows")
COMFIO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(COMFIO_ROOT, "desktop", "core"))

from dev_cloud import LocalDevCloud  # noqa: E402
import state  # noqa: E402


def map_tier(v4_tier: str) -> str:
    t = (v4_tier or "standard").strip().lower()
    if t == "xxx":
        return "xxx"
    if t == "vip":
        return "vip"
    return "free"


def migrate_local(source_dir: str, vault_dir: str) -> int:
    cat_path = os.path.join(source_dir, "workflows_catalog.json")
    if not os.path.isfile(cat_path):
        raise FileNotFoundError(f"Catalog not found: {cat_path}")
    with open(cat_path, "r", encoding="utf-8") as f:
        catalog = json.load(f)

    os.makedirs(vault_dir, exist_ok=True)
    dev = LocalDevCloud(vault_dir)
    count = 0
    for wf in catalog.get("workflows", []):
        wid = str(wf["id"]).strip().lower()
        existing_cover_key = ""
        cov_rel = wf.get("cover_image") or ""
        if cov_rel:
            src_cov = os.path.join(source_dir, cov_rel.replace("/", os.sep))
            if os.path.isfile(src_cov):
                existing_cover_key = f"covers/{wid}.webp"
                dst_cov = os.path.join(dev.vault_dir, "covers", f"{wid}.webp")
                os.makedirs(os.path.dirname(dst_cov), exist_ok=True)
                shutil.copy2(src_cov, dst_cov)

        versions = wf.get("versions") or []
        if not versions:
            continue
        for v in versions:
            wf_rel = v.get("file") or ""
            src_wf = os.path.join(source_dir, wf_rel.replace("/", os.sep))
            if not os.path.isfile(src_wf):
                continue
            with open(src_wf, "r", encoding="utf-8") as f:
                jtext = f.read()
            payload = {
                "id": wid,
                "name": wf.get("name") or wid,
                "category_id": wf.get("category_id") or "image-generation",
                "category_name": wf.get("category_name") or "Image Generation",
                "subcategory_id": wf.get("subcategory_id") or "",
                "subcategory_name": wf.get("subcategory_name") or "",
                "model_family": wf.get("model_family") or "Other",
                "model_subfamily": wf.get("model_subfamily") or "",
                "tier": map_tier(wf.get("tier", "standard")),
                "min_vram_gb": int(wf.get("min_vram_gb") or 8),
                "version": v.get("version") or wf.get("current_version") or "v1.0",
                "changelog": v.get("changelog") or "",
                "description": wf.get("description") or "",
                "sample_prompt": wf.get("sample_prompt") or "",
                "recommended_settings": wf.get("recommended_settings") or "",
                "guide_md": v.get("guide_md") or "",
                "models": v.get("models") or [],
                "node_count": int(v.get("node_count") or 0),
                "content_hash": v.get("content_hash") or wf.get("content_hash") or "",
                "tags": wf.get("tags") or [],
                "json_content": jtext,
                "existing_cover_key": existing_cover_key,
            }
            dev.admin_publish_workflow("", payload, bypass_admin=True)
        count += 1
    return count


def _http_json(url: str, body: dict, token: str = "") -> dict:
    headers = {"Content-Type": "application/json", "User-Agent": f"ComfiO-Migrator/{state.APP_VERSION}"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(url, data=json.dumps(body).encode("utf-8"), headers=headers, method="POST")
    with urllib.request.urlopen(req, timeout=45) as resp:
        return json.loads(resp.read().decode("utf-8"))


def migrate_cloud(source_dir: str, cloud_url: str, email: str, password: str) -> int:
    cat_path = os.path.join(source_dir, "workflows_catalog.json")
    with open(cat_path, "r", encoding="utf-8") as f:
        catalog = json.load(f)

    base = cloud_url.rstrip("/")
    login_res = _http_json(f"{base}/api/auth/login", {"email": email, "password": password})
    token = login_res.get("token")
    if not token or login_res.get("user", {}).get("role") != "admin":
        raise RuntimeError(f"Admin login failed against {base}")

    count = 0
    for wf in catalog.get("workflows", []):
        wid = str(wf["id"]).strip().lower()
        cov_b64 = ""
        cov_rel = wf.get("cover_image") or ""
        if cov_rel:
            src_cov = os.path.join(source_dir, cov_rel.replace("/", os.sep))
            if os.path.isfile(src_cov):
                cov_b64 = base64.b64encode(open(src_cov, "rb").read()).decode("ascii")
        for idx, v in enumerate(wf.get("versions") or []):
            src_wf = os.path.join(source_dir, (v.get("file") or "").replace("/", os.sep))
            if not os.path.isfile(src_wf):
                continue
            payload = {
                "id": wid,
                "name": wf.get("name") or wid,
                "category_id": wf.get("category_id") or "image-generation",
                "category_name": wf.get("category_name") or "Image Generation",
                "subcategory_id": wf.get("subcategory_id") or "",
                "subcategory_name": wf.get("subcategory_name") or "",
                "model_family": wf.get("model_family") or "Other",
                "model_subfamily": wf.get("model_subfamily") or "",
                "tier": map_tier(wf.get("tier", "standard")),
                "min_vram_gb": int(wf.get("min_vram_gb") or 8),
                "version": v.get("version") or "v1.0",
                "changelog": v.get("changelog") or "",
                "description": wf.get("description") or "",
                "sample_prompt": wf.get("sample_prompt") or "",
                "recommended_settings": wf.get("recommended_settings") or "",
                "guide_md": v.get("guide_md") or "",
                "models": v.get("models") or [],
                "node_count": int(v.get("node_count") or 0),
                "content_hash": v.get("content_hash") or "",
                "tags": wf.get("tags") or [],
                "json_content": open(src_wf, "r", encoding="utf-8").read(),
                "cover_webp_base64": cov_b64 if idx == 0 and cov_b64 else None,
            }
            _http_json(f"{base}/api/admin/workflows/publish", payload, token=token)
        count += 1
        print(f"Uploaded [{count}] {wid}")
    return count


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--mode", choices=["local", "cloud"], default="local")
    p.add_argument("--source", default=DEFAULT_SOURCE)
    p.add_argument("--vault-dir", default=os.path.join(state.USER_DATA_DIR, "dev_cloud"))
    p.add_argument("--cloud-url", default="")
    p.add_argument("--email", default="")
    p.add_argument("--password", default="")
    args = p.parse_args()

    if not os.path.isfile(os.path.join(args.source, "workflows_catalog.json")):
        p.error("Set --source or COMFIO_CATALOG_DIR to the folder containing workflows_catalog.json")

    if args.mode == "local":
        n = migrate_local(args.source, args.vault_dir)
        print(f"[ComfiO] Migrated {n} workflows + covers into local private vault: {args.vault_dir}")
    else:
        if not (args.cloud_url and args.email):
            p.error("--cloud-url and --email are required in cloud mode")
        if not args.password:
            args.password = getpass.getpass("Vault password: ")
        n = migrate_cloud(args.source, args.cloud_url, args.email, args.password)
        print(f"[ComfiO] Uploaded {n} workflows + covers to {args.cloud_url}")
