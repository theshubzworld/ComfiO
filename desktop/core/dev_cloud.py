"""
Local SQLite + Private R2 Emulator implementing the exact same schema and auth/tier API
as cloud/src/index.ts so ComfiO works 100% end-to-end offline/locally before deploying Cloudflare.
"""

import base64
import re
from contextlib import contextmanager
from pathlib import Path
import hashlib
import hmac
import json
import os
import secrets
import sqlite3
import time
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

import state


FALLBACK_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS users (
  id TEXT PRIMARY KEY,
  email TEXT UNIQUE NOT NULL,
  password_hash TEXT NOT NULL DEFAULT '',
  password_salt TEXT NOT NULL DEFAULT '',
  oauth_provider TEXT NOT NULL DEFAULT 'email',
  oauth_sub TEXT NOT NULL DEFAULT '',
  display_name TEXT NOT NULL DEFAULT '',
  role TEXT NOT NULL DEFAULT 'user',
  tier TEXT NOT NULL DEFAULT 'free',
  adult_opt_in INTEGER NOT NULL DEFAULT 0,
  vip_expires_at INTEGER NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS vip_keys (
  code TEXT PRIMARY KEY,
  tier TEXT NOT NULL DEFAULT 'vip',
  days INTEGER NOT NULL DEFAULT 365,
  adult_enabled INTEGER NOT NULL DEFAULT 0,
  redeemed_by TEXT NOT NULL DEFAULT '',
  redeemed_at TEXT NOT NULL DEFAULT '',
  created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS workflows (
  id TEXT PRIMARY KEY,
  name TEXT NOT NULL,
  category_id TEXT NOT NULL,
  category_name TEXT NOT NULL,
  subcategory_id TEXT NOT NULL DEFAULT '',
  subcategory_name TEXT NOT NULL DEFAULT '',
  model_family TEXT NOT NULL DEFAULT 'Other',
  model_subfamily TEXT NOT NULL DEFAULT '',
  tier TEXT NOT NULL DEFAULT 'free',
  min_vram_gb INTEGER NOT NULL DEFAULT 8,
  current_version TEXT NOT NULL DEFAULT 'v1.0',
  description TEXT NOT NULL DEFAULT '',
  sample_prompt TEXT NOT NULL DEFAULT '',
  recommended_settings TEXT NOT NULL DEFAULT '',
  cover_key TEXT NOT NULL DEFAULT '',
  tags_json TEXT NOT NULL DEFAULT '[]',
  updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS workflow_versions (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  workflow_id TEXT NOT NULL,
  version TEXT NOT NULL,
  r2_key TEXT NOT NULL,
  changelog TEXT NOT NULL DEFAULT '',
  guide_md TEXT NOT NULL DEFAULT '',
  models_json TEXT NOT NULL DEFAULT '[]',
  node_count INTEGER NOT NULL DEFAULT 0,
  content_hash TEXT NOT NULL DEFAULT '',
  released_at TEXT NOT NULL,
  UNIQUE(workflow_id, version)
);
CREATE TABLE IF NOT EXISTS announcements (
  id TEXT PRIMARY KEY,
  badge TEXT NOT NULL DEFAULT 'NEW',
  title TEXT NOT NULL,
  body TEXT NOT NULL,
  cta_label TEXT NOT NULL DEFAULT '',
  cta_url TEXT NOT NULL DEFAULT '',
  created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS os_channels (
  key TEXT PRIMARY KEY,
  value_json TEXT NOT NULL,
  updated_at TEXT NOT NULL
);
"""


def _b64u(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def _unb64u(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * ((4 - len(s) % 4) % 4))


class LocalDevCloud:
    def __init__(self, base_dir: Optional[str] = None):
        self.root = base_dir or state.user_file("dev_cloud", create_dir=True)
        os.makedirs(self.root, exist_ok=True)
        self.vault_dir = os.path.join(self.root, "vault")
        os.makedirs(self.vault_dir, exist_ok=True)
        self.db_path = os.path.join(self.root, "comfio.db")
        self.secret_path = os.path.join(self.root, ".jwt_secret")
        self.jwt_secret = self._load_or_make_secret()
        self._init_db()

    def _load_or_make_secret(self) -> str:
        if os.path.isfile(self.secret_path):
            return Path(self.secret_path).read_text(encoding="utf-8").strip()
        sec = secrets.token_hex(32)
        with open(self.secret_path, "w", encoding="utf-8") as f:
            f.write(sec)
        return sec

    @contextmanager
    def _conn(self):
        con = sqlite3.connect(self.db_path)
        con.row_factory = sqlite3.Row
        try:
            with con:
                yield con
        finally:
            con.close()

    def _init_db(self):
        schema_path = os.path.join(state.ROOT_DIR, "cloud", "schema.sql")
        if os.path.isfile(schema_path):
            with open(schema_path, "r", encoding="utf-8") as f:
                sql = f.read()
        else:
            sql = FALLBACK_SCHEMA_SQL
        with self._conn() as con:
            con.executescript(sql)

    @staticmethod
    def _hash_pw(pw: str, salt: Optional[str] = None) -> Tuple[str, str]:
        s = salt or secrets.token_hex(16)
        dk = hashlib.pbkdf2_hmac("sha256", pw.encode("utf-8"), s.encode("utf-8"), 100000)
        return _b64u(dk), s

    def _sign_jwt(self, user: Dict[str, Any]) -> str:
        hdr = _b64u(json.dumps({"alg": "HS256", "typ": "JWT"}).encode())
        claims = {
            "sub": user["id"],
            "email": user["email"],
            "display_name": user["display_name"],
            "role": user["role"],
            "tier": user["tier"],
            "adult_opt_in": bool(user["adult_opt_in"]),
            "vip_expires_at": int(user.get("vip_expires_at") or 0),
            "exp": int(time.time() * 1000) + 30 * 86400 * 1000,
        }
        pld = _b64u(json.dumps(claims).encode())
        msg = f"{hdr}.{pld}".encode("ascii")
        sig = _b64u(hmac.new(self.jwt_secret.encode("utf-8"), msg, hashlib.sha256).digest())
        return f"{hdr}.{pld}.{sig}"

    def _verify_jwt(self, token: str) -> Optional[Dict[str, Any]]:
        try:
            parts = (token or "").split(".")
            if len(parts) != 3:
                return None
            msg = f"{parts[0]}.{parts[1]}".encode("ascii")
            expected = _b64u(hmac.new(self.jwt_secret.encode("utf-8"), msg, hashlib.sha256).digest())
            if not hmac.compare_digest(expected, parts[2]):
                return None
            claims = json.loads(_unb64u(parts[1]).decode("utf-8"))
            if claims.get("exp", 0) < time.time() * 1000:
                return None
            with self._conn() as con:
                row = con.execute("SELECT * FROM users WHERE id = ?", (claims["sub"],)).fetchone()
            return self._norm_user(row) if row else None
        except Exception:
            return None

    @staticmethod
    def _norm_user(row: sqlite3.Row) -> Dict[str, Any]:
        return {
            "id": row["id"],
            "email": row["email"],
            "display_name": row["display_name"] or row["email"].split("@")[0],
            "role": row["role"],
            "tier": row["tier"],
            "adult_opt_in": bool(row["adult_opt_in"]),
            "vip_expires_at": int(row["vip_expires_at"] or 0),
        }

    @staticmethod
    def _is_vip(user: Optional[Dict[str, Any]]) -> bool:
        if not user:
            return False
        if user.get("role") == "admin":
            return True
        if user.get("tier") != "vip":
            return False
        exp = int(user.get("vip_expires_at") or 0)
        return exp == 0 or exp > time.time() * 1000

    @classmethod
    def _can_access(cls, user: Optional[Dict[str, Any]], wf_tier: str) -> bool:
        t = (wf_tier or "free").lower()
        if t in ("free", "standard"):
            return True
        if not cls._is_vip(user):
            return False
        if t == "vip":
            return True
        if t == "xxx":
            return bool(user and (user.get("role") == "admin" or user.get("adult_opt_in")))
        return False

    def signup(self, email: str, password: str, display_name: str = "") -> Dict[str, Any]:
        em = email.strip().lower()
        if "@" not in em or len(password) < 6:
            return {"success": False, "error": "Valid email and password (6+ chars) required."}
        with self._conn() as con:
            con.execute("BEGIN IMMEDIATE")
            if con.execute("SELECT id FROM users WHERE email = ?", (em,)).fetchone():
                return {"success": False, "error": "Account already exists."}
            total_users = con.execute("SELECT COUNT(*) FROM users").fetchone()[0]
            role = "admin" if total_users == 0 else "user"
            tier = "vip" if role == "admin" else "free"
            pw_hash, salt = self._hash_pw(password)
            uid = f"usr_{secrets.token_hex(8)}"
            dname = display_name.strip() or em.split("@")[0]
            con.execute(
                "INSERT INTO users (id, email, password_hash, password_salt, oauth_provider, display_name, role, tier, adult_opt_in, vip_expires_at, created_at) VALUES (?, ?, ?, ?, 'email', ?, ?, ?, 0, 0, ?)",
                (uid, em, pw_hash, salt, dname, role, tier, datetime.now().isoformat()),
            )
            row = con.execute("SELECT * FROM users WHERE id = ?", (uid,)).fetchone()
        u = self._norm_user(row)
        return {"success": True, "token": self._sign_jwt(u), "user": u}

    def login(self, email: str, password: str) -> Dict[str, Any]:
        em = email.strip().lower()
        with self._conn() as con:
            row = con.execute("SELECT * FROM users WHERE email = ?", (em,)).fetchone()
        if not row:
            return {"success": False, "error": "Invalid email or password."}
        calc, _ = self._hash_pw(password, row["password_salt"])
        if not hmac.compare_digest(calc, row["password_hash"]):
            return {"success": False, "error": "Invalid email or password."}
        u = self._norm_user(row)
        return {"success": True, "token": self._sign_jwt(u), "user": u}

    def me(self, token: str) -> Optional[Dict[str, Any]]:
        return self._verify_jwt(token)

    def redeem_key(self, token: str, code: str) -> Dict[str, Any]:
        user = self._verify_jwt(token)
        if not user:
            return {"success": False, "error": "Sign in first to redeem a VIP key."}
        c = code.strip().upper()
        with self._conn() as con:
            con.execute("BEGIN IMMEDIATE")
            krow = con.execute("SELECT * FROM vip_keys WHERE code = ?", (c,)).fetchone()
            if not krow:
                return {"success": False, "error": "Invalid VIP key."}
            if krow["redeemed_by"]:
                return {"success": False, "error": "Key already redeemed."}
            days = int(krow["days"] or 0)
            exp = int(time.time() * 1000) + days * 86400 * 1000 if days > 0 else 0
            adult = 1 if (krow["adult_enabled"] or user.get("adult_opt_in")) else 0
            con.execute("UPDATE vip_keys SET redeemed_by = ?, redeemed_at = ? WHERE code = ?", (user["id"], datetime.now().isoformat(), c))
            con.execute("UPDATE users SET tier = 'vip', vip_expires_at = ?, adult_opt_in = ? WHERE id = ?", (exp, adult, user["id"]))
            row = con.execute("SELECT * FROM users WHERE id = ?", (user["id"],)).fetchone()
        u = self._norm_user(row)
        return {"success": True, "token": self._sign_jwt(u), "user": u}

    def set_adult_opt_in(self, token: str, enabled: bool) -> Dict[str, Any]:
        user = self._verify_jwt(token)
        if not self._is_vip(user):
            return {"success": False, "error": "VIP tier required."}
        with self._conn() as con:
            con.execute("UPDATE users SET adult_opt_in = ? WHERE id = ?", (1 if enabled else 0, user["id"]))
            row = con.execute("SELECT * FROM users WHERE id = ?", (user["id"],)).fetchone()
        u = self._norm_user(row)
        return {"success": True, "token": self._sign_jwt(u), "user": u}

    def get_manifest(self) -> Dict[str, Any]:
        with self._conn() as con:
            anns = [dict(r) for r in con.execute("SELECT * FROM announcements ORDER BY created_at DESC LIMIT 20").fetchall()]
            ch = {}
            for r in con.execute("SELECT key, value_json FROM os_channels").fetchall():
                try:
                    ch[r["key"]] = json.loads(r["value_json"])
                except Exception:
                    pass
        return {"success": True, "app_latest_version": state.APP_VERSION, "announcements": anns, "channels": ch}

    def get_catalog(self, token: str = "") -> Dict[str, Any]:
        user = self._verify_jwt(token) if token else None
        can_adult = self._is_vip(user) and bool(user and (user.get("role") == "admin" or user.get("adult_opt_in")))
        with self._conn() as con:
            wfs = con.execute("SELECT * FROM workflows ORDER BY name ASC").fetchall()
            vers = con.execute("SELECT * FROM workflow_versions ORDER BY id ASC").fetchall()
        vmap: Dict[str, List[Dict[str, Any]]] = {}
        for v in vers:
            vmap.setdefault(v["workflow_id"], []).append({
                "version": v["version"],
                "changelog": v["changelog"],
                "guide_md": v["guide_md"],
                "models": json.loads(v["models_json"] or "[]"),
                "node_count": v["node_count"],
                "released_at": v["released_at"],
            })
        out = []
        for w in wfs:
            tier = str(w["tier"] or "free").lower()
            if tier == "xxx" and not can_adult:
                continue
            unlocked = self._can_access(user, tier)
            vl = vmap.get(w["id"], [])
            latest = next((v for v in vl if v["version"] == w["current_version"]), {})
            out.append({
                "id": w["id"],
                "name": w["name"],
                "category_id": w["category_id"],
                "category_name": w["category_name"],
                "subcategory_id": w["subcategory_id"],
                "subcategory_name": w["subcategory_name"],
                "model_family": w["model_family"],
                "model_subfamily": w["model_subfamily"],
                "tier": tier,
                "locked": not unlocked,
                "min_vram_gb": w["min_vram_gb"],
                "current_version": w["current_version"],
                "description": w["description"],
                "sample_prompt": w["sample_prompt"] if unlocked else "",
                "recommended_settings": w["recommended_settings"] if unlocked else "",
                "has_cover": bool(w["cover_key"]),
                "tags": json.loads(w["tags_json"] or "[]"),
                "updated_at": w["updated_at"],
                "latest_changelog": latest.get("changelog", ""),
                "latest_guide_md": latest.get("guide_md", "") if unlocked else "",
                "latest_models": latest.get("models", []),
                "versions": [{k: v[k] for k in ("version", "released_at", "changelog", "node_count")} for v in vl],
            })
        return {"success": True, "user": user, "workflows": out}

    def read_cover(self, wid: str, token: str = "") -> Optional[Tuple[bytes, str]]:
        with self._conn() as con:
            row = con.execute("SELECT tier, cover_key FROM workflows WHERE id = ?", (wid,)).fetchone()
        if not row or not row["cover_key"]:
            return None
        if str(row["tier"]).lower() == "xxx":
            user = self._verify_jwt(token)
            if not self._can_access(user, "xxx"):
                return None
        fp = os.path.join(self.vault_dir, row["cover_key"].replace("/", os.sep))
        if not os.path.isfile(fp):
            return None
        return Path(fp).read_bytes(), "image/webp"

    def read_workflow_json(self, wid: str, version: str = "", token: str = "") -> Tuple[Optional[bytes], str]:
        with self._conn() as con:
            wf = con.execute("SELECT tier, current_version FROM workflows WHERE id = ?", (wid,)).fetchone()
            if not wf:
                return None, "Workflow not found"
            user = self._verify_jwt(token)
            if not self._can_access(user, wf["tier"]):
                return None, "VIP subscription required for this workflow."
            ver = version or wf["current_version"]
            vr = con.execute("SELECT r2_key FROM workflow_versions WHERE workflow_id = ? AND version = ?", (wid, ver)).fetchone()
        if not vr:
            return None, "Workflow version not found"
        fp = os.path.join(self.vault_dir, vr["r2_key"].replace("/", os.sep))
        if not os.path.isfile(fp):
            return None, "Workflow file missing in private vault"
        return Path(fp).read_bytes(), ""

    # ---- Admin actions (enforcing role='admin') ----
    def _require_admin(self, token: str) -> Optional[Dict[str, Any]]:
        u = self._verify_jwt(token)
        return u if u and u.get("role") == "admin" else None

    def admin_overview(self, token: str) -> Dict[str, Any]:
        if not self._require_admin(token):
            return {"success": False, "error": "Admin role required"}
        with self._conn() as con:
            ut = con.execute("SELECT COUNT(*) FROM users").fetchone()[0]
            uv = con.execute("SELECT COUNT(*) FROM users WHERE tier = 'vip'").fetchone()[0]
            wt = con.execute("SELECT COUNT(*) FROM workflows").fetchone()[0]
            uk = con.execute("SELECT COUNT(*) FROM vip_keys WHERE redeemed_by = ''").fetchone()[0]
        return {"success": True, "users_total": ut, "users_vip": uv, "workflows_total": wt, "unused_keys": uk}

    def admin_publish_workflow(self, token: str, payload: Dict[str, Any], bypass_admin: bool = False) -> Dict[str, Any]:
        if not bypass_admin and not self._require_admin(token):
            return {"success": False, "error": "Admin role required"}
        wid = str(payload.get("id") or "").strip().lower()
        ver = str(payload.get("version") or "v1.0").strip()
        jtext = str(payload.get("json_content") or "").strip()
        if not wid or not jtext:
            return {"success": False, "error": "id and json_content required"}
        if not all(re.fullmatch(r"[\w-][\w.+-]*", value) for value in (wid, ver)):
            return {"success": False, "error": "Use a valid workflow ID and version."}
        try:
            json.loads(jtext)
        except ValueError:
            return {"success": False, "error": "Invalid workflow JSON."}
        r2_key = f"workflows/{wid}/{ver}.json"
        wf_fp = os.path.join(self.vault_dir, r2_key.replace("/", os.sep))
        os.makedirs(os.path.dirname(wf_fp), exist_ok=True)
        state.atomic_write_text(wf_fp, jtext)

        expected_key = f"covers/{wid}.webp"
        cover_key = expected_key if payload.get("existing_cover_key") == expected_key else ""
        if payload.get("cover_webp_base64"):
            raw_b64 = str(payload["cover_webp_base64"]).split(",")[-1]
            cover_key = f"covers/{wid}.webp"
            cfp = os.path.join(self.vault_dir, cover_key.replace("/", os.sep))
            os.makedirs(os.path.dirname(cfp), exist_ok=True)
            Path(cfp).write_bytes(base64.b64decode(raw_b64))

        today = datetime.now().strftime("%Y-%m-%d")
        with self._conn() as con:
            con.execute(
                """INSERT INTO workflows (id, name, category_id, category_name, subcategory_id, subcategory_name, model_family, model_subfamily, tier, min_vram_gb, current_version, description, sample_prompt, recommended_settings, cover_key, tags_json, updated_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                   ON CONFLICT(id) DO UPDATE SET
                     name=excluded.name, category_id=excluded.category_id, category_name=excluded.category_name,
                     subcategory_id=excluded.subcategory_id, subcategory_name=excluded.subcategory_name,
                     model_family=excluded.model_family, model_subfamily=excluded.model_subfamily,
                     tier=excluded.tier, min_vram_gb=excluded.min_vram_gb, current_version=excluded.current_version,
                     description=excluded.description, sample_prompt=excluded.sample_prompt,
                     recommended_settings=excluded.recommended_settings,
                     cover_key=CASE WHEN excluded.cover_key != '' THEN excluded.cover_key ELSE workflows.cover_key END,
                     tags_json=excluded.tags_json, updated_at=excluded.updated_at""",
                (
                    wid,
                    str(payload.get("name") or wid),
                    str(payload.get("category_id") or "image-generation"),
                    str(payload.get("category_name") or "Image Generation"),
                    str(payload.get("subcategory_id") or ""),
                    str(payload.get("subcategory_name") or ""),
                    str(payload.get("model_family") or "Other"),
                    str(payload.get("model_subfamily") or ""),
                    str(payload.get("tier") or "free").lower(),
                    int(payload.get("min_vram_gb") or 8),
                    ver,
                    str(payload.get("description") or ""),
                    str(payload.get("sample_prompt") or ""),
                    str(payload.get("recommended_settings") or ""),
                    cover_key,
                    json.dumps(payload.get("tags") or []),
                    today,
                ),
            )
            con.execute(
                """INSERT INTO workflow_versions (workflow_id, version, r2_key, changelog, guide_md, models_json, node_count, content_hash, released_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                   ON CONFLICT(workflow_id, version) DO UPDATE SET
                     r2_key=excluded.r2_key, changelog=excluded.changelog, guide_md=excluded.guide_md,
                     models_json=excluded.models_json, node_count=excluded.node_count, content_hash=excluded.content_hash""",
                (
                    wid, ver, r2_key,
                    str(payload.get("changelog") or ""),
                    str(payload.get("guide_md") or ""),
                    json.dumps(payload.get("models") or []),
                    int(payload.get("node_count") or 0),
                    str(payload.get("content_hash") or ""),
                    today,
                ),
            )
        return {"success": True, "id": wid, "version": ver}

    def admin_users(self, token: str) -> Dict[str, Any]:
        if not self._require_admin(token):
            return {"success": False, "error": "Admin role required"}
        with self._conn() as con:
            rows = [self._norm_user(r) for r in con.execute("SELECT * FROM users ORDER BY created_at DESC").fetchall()]
        return {"success": True, "users": rows}

    def admin_set_user_tier(self, token: str, user_id: str, tier: str, adult_opt_in: bool, role: str) -> Dict[str, Any]:
        if not self._require_admin(token):
            return {"success": False, "error": "Admin role required"}
        with self._conn() as con:
            con.execute(
                "UPDATE users SET vip_expires_at = CASE WHEN tier = ? THEN vip_expires_at ELSE 0 END, "
                "tier = ?, adult_opt_in = ?, role = ? WHERE id = ?",
                (tier, "vip" if tier == "vip" else "free", 1 if adult_opt_in else 0, "admin" if role == "admin" else "user", user_id),
            )
        return {"success": True}

    def admin_keys(self, token: str) -> Dict[str, Any]:
        if not self._require_admin(token):
            return {"success": False, "error": "Admin role required"}
        with self._conn() as con:
            rows = [dict(r) for r in con.execute("SELECT * FROM vip_keys ORDER BY created_at DESC LIMIT 100").fetchall()]
        return {"success": True, "keys": rows}

    def admin_generate_keys(self, token: str, count: int = 1, days: int = 365, adult_enabled: bool = False) -> Dict[str, Any]:
        if not self._require_admin(token):
            return {"success": False, "error": "Admin role required"}
        created = []
        now = datetime.now().isoformat()
        with self._conn() as con:
            for _ in range(max(1, min(25, count))):
                code = f"COMFIO-{secrets.token_hex(2).upper()}-{secrets.token_hex(2).upper()}"
                con.execute(
                    "INSERT INTO vip_keys (code, tier, days, adult_enabled, created_at) VALUES (?, 'vip', ?, ?, ?)",
                    (code, days, 1 if adult_enabled else 0, now),
                )
                created.append(code)
        return {"success": True, "keys": created}

    def admin_add_announcement(self, token: str, badge: str, title: str, body: str, cta_label: str = "", cta_url: str = "") -> Dict[str, Any]:
        if not self._require_admin(token):
            return {"success": False, "error": "Admin role required"}
        aid = f"ann_{secrets.token_hex(4)}"
        with self._conn() as con:
            con.execute(
                "INSERT INTO announcements (id, badge, title, body, cta_label, cta_url, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (aid, badge or "NEW", title, body, cta_label, cta_url, datetime.now().strftime("%Y-%m-%d")),
            )
        return {"success": True, "id": aid}

    def admin_delete_announcement(self, token: str, aid: str) -> Dict[str, Any]:
        if not self._require_admin(token):
            return {"success": False, "error": "Admin role required"}
        with self._conn() as con:
            con.execute("DELETE FROM announcements WHERE id = ?", (aid,))
        return {"success": True}
