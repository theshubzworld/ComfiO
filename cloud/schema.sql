-- ComfiO Cloudflare D1 Schema

CREATE TABLE IF NOT EXISTS users (
  id TEXT PRIMARY KEY,
  email TEXT UNIQUE NOT NULL,
  password_hash TEXT NOT NULL DEFAULT '',
  password_salt TEXT NOT NULL DEFAULT '',
  oauth_provider TEXT NOT NULL DEFAULT 'email',
  oauth_sub TEXT NOT NULL DEFAULT '',
  display_name TEXT NOT NULL DEFAULT '',
  role TEXT NOT NULL DEFAULT 'user',         -- 'user' | 'admin'
  tier TEXT NOT NULL DEFAULT 'free',         -- 'free' | 'vip'
  adult_opt_in INTEGER NOT NULL DEFAULT 0,   -- 0 | 1
  vip_expires_at INTEGER NOT NULL DEFAULT 0, -- Unix ms (0 = lifetime/free)
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS vip_keys (
  code TEXT PRIMARY KEY,
  tier TEXT NOT NULL DEFAULT 'vip',
  days INTEGER NOT NULL DEFAULT 365,         -- 0 = lifetime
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
  tier TEXT NOT NULL DEFAULT 'free',         -- 'free' | 'vip' | 'xxx'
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
