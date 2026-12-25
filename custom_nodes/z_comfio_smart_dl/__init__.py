"""
ComfiO SmartDownloader Companion Hook (z_comfio_smart_dl).
Looks up models across configured drives for callers of find_existing_model_anywhere.
"""

import json
import os
import folder_paths

NODE_CLASS_MAPPINGS = {}
NODE_DISPLAY_NAME_MAPPINGS = {}


def _find_comfio_root():
    base = os.path.abspath(getattr(folder_paths, "base_path", os.path.dirname(folder_paths.models_dir)))
    cur = base
    for _ in range(5):
        for cand in (os.path.join(cur, "ComfiO"), cur):
            if os.path.isdir(os.path.join(cand, "desktop", "core")) or os.path.isdir(os.path.join(cand, "user_data")):
                return cand
        parent = os.path.dirname(cur)
        if parent == cur:
            break
        cur = parent
    return None


def find_existing_model_anywhere(folder: str, filename: str):
    user_data = os.environ.get("COMFIO_USER_DATA_DIR")
    if not user_data:
        root = _find_comfio_root()
        if not root:
            return None
        user_data = os.path.join(root, "user_data")
    loc_file = os.path.join(user_data, "locations.json")
    if not os.path.isfile(loc_file):
        return None
    try:
        with open(loc_file, encoding="utf-8") as f:
            locs = json.load(f).get("locations", [])
    except Exception:
        return None

    low = filename.lower()
    for loc in locs:
        if not loc.get("scan_enabled", True):
            continue
        base = loc.get("path", "")
        if not base or not os.path.isdir(base):
            continue
        sub = os.path.join(base, folder, filename)
        if os.path.isfile(sub) and os.path.getsize(sub) > 1024:
            return sub, loc.get("name", "Shared Drive")
        for r, _d, files in os.walk(base):
            for f in files:
                if f.lower() == low:
                    fp = os.path.join(r, f)
                    if os.path.getsize(fp) > 1024:
                        return fp, loc.get("name", "Shared Drive")
    return None
