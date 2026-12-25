import {
  UserClaims,
  canAccessWorkflow,
  hashPassword,
  isVipActive,
  randomHex,
  signJwt,
  verifyJwt,
  verifyPassword,
} from './crypto';

export interface Env {
  DB: D1Database;
  VAULT: R2Bucket;
  JWT_SECRET: string;
  ADMIN_SECRET: string;
  ADMIN_EMAIL?: string;
  APP_LATEST_VERSION?: string;
  APP_DOWNLOAD_URL?: string;
  DISCORD_CLIENT_ID?: string;
  DISCORD_CLIENT_SECRET?: string;
  GOOGLE_CLIENT_ID?: string;
  GOOGLE_CLIENT_SECRET?: string;
}

const CORS_HEADERS: Record<string, string> = {
  'Access-Control-Allow-Origin': '*',
  'Access-Control-Allow-Methods': 'GET, POST, PUT, DELETE, OPTIONS',
  'Access-Control-Allow-Headers': 'Content-Type, Authorization, X-Admin-Secret',
};

function jsonResp(data: unknown, status = 200): Response {
  return new Response(JSON.stringify(data), {
    status,
    headers: { 'Content-Type': 'application/json; charset=utf-8', ...CORS_HEADERS },
  });
}

function normalizeUserRow(row: any): Omit<UserClaims, 'sub' | 'exp'> & { id: string } {
  return {
    id: String(row.id),
    email: String(row.email),
    display_name: String(row.display_name || row.email.split('@')[0]),
    role: row.role === 'admin' ? 'admin' : 'user',
    tier: row.tier === 'vip' ? 'vip' : 'free',
    adult_opt_in: Boolean(row.adult_opt_in),
    vip_expires_at: Number(row.vip_expires_at || 0),
  };
}

async function issueSession(userRow: any, env: Env) {
  const u = normalizeUserRow(userRow);
  const claims: UserClaims = {
    sub: u.id,
    email: u.email,
    display_name: u.display_name,
    role: u.role,
    tier: u.tier,
    adult_opt_in: u.adult_opt_in,
    vip_expires_at: u.vip_expires_at,
    exp: Date.now() + 30 * 24 * 60 * 60 * 1000,
  };
  const token = await signJwt(claims, env.JWT_SECRET);
  return { token, user: u };
}

async function authenticate(req: Request, env: Env) {
  const auth = req.headers.get('Authorization') || '';
  if (!auth.startsWith('Bearer ')) return null;
  const claims = await verifyJwt(auth.slice(7).trim(), env.JWT_SECRET);
  if (!claims) return null;
  const row = await env.DB.prepare('SELECT * FROM users WHERE id = ?').bind(claims.sub).first();
  return row ? normalizeUserRow(row) : null;
}

function isAdminAuthorized(req: Request, user: ReturnType<typeof normalizeUserRow> | null, env: Env): boolean {
  const sec = (req.headers.get('X-Admin-Secret') || '').trim();
  if (sec && env.ADMIN_SECRET && sec === env.ADMIN_SECRET) return true;
  return Boolean(user && user.role === 'admin');
}

function base64ToBytes(b64: string): Uint8Array {
  const clean = b64.includes(',') ? b64.split(',').pop() || '' : b64;
  const bin = atob(clean);
  const out = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) out[i] = bin.charCodeAt(i);
  return out;
}

export default {
  async fetch(req: Request, env: Env): Promise<Response> {
    if (req.method === 'OPTIONS') {
      return new Response(null, { status: 204, headers: CORS_HEADERS });
    }

    const url = new URL(req.url);
    const path = url.pathname.replace(/\/+$/, '') || '/';

    try {
      if (path === '/health' && req.method === 'GET') {
        return jsonResp({ ok: true, service: 'comfio-cloud', ts: Date.now() });
      }

      // ==================== AUTH ====================
      if (path === '/api/auth/signup' && req.method === 'POST') {
        const body = (await req.json()) as any;
        const email = String(body.email || '').trim().toLowerCase();
        const password = String(body.password || '');
        const displayName = String(body.display_name || '').trim() || email.split('@')[0];
        if (!email.includes('@') || password.length < 6) {
          return jsonResp({ success: false, error: 'Valid email and password (6+ chars) required.' }, 400);
        }
        const existing = await env.DB.prepare('SELECT id FROM users WHERE email = ?').bind(email).first();
        if (existing) {
          return jsonResp({ success: false, error: 'Account already exists for this email.' }, 409);
        }
        const { hash, salt } = await hashPassword(password);
        const uid = `usr_${randomHex(12)}`;
        if (env.ADMIN_EMAIL && email === env.ADMIN_EMAIL.trim().toLowerCase()) {
          return jsonResp({ success: false, error: 'Use a verified OAuth sign-in for the configured owner email.' }, 403);
        }
        const role = 'user';
        const tier = 'free';
        await env.DB.prepare(
          'INSERT INTO users (id, email, password_hash, password_salt, oauth_provider, display_name, role, tier, adult_opt_in, vip_expires_at, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 0, 0, ?)',
        )
          .bind(uid, email, hash, salt, 'email', displayName, role, tier, new Date().toISOString())
          .run();
        const row = await env.DB.prepare('SELECT * FROM users WHERE id = ?').bind(uid).first();
        const session = await issueSession(row, env);
        return jsonResp({ success: true, ...session });
      }

      if (path === '/api/auth/login' && req.method === 'POST') {
        const body = (await req.json()) as any;
        const email = String(body.email || '').trim().toLowerCase();
        const password = String(body.password || '');
        const row = await env.DB.prepare('SELECT * FROM users WHERE email = ?').bind(email).first();
        if (!row || !(await verifyPassword(password, String(row.password_hash), String(row.password_salt)))) {
          return jsonResp({ success: false, error: 'Invalid email or password.' }, 401);
        }
        const session = await issueSession(row, env);
        return jsonResp({ success: true, ...session });
      }

      if (path === '/api/auth/me' && req.method === 'GET') {
        const user = await authenticate(req, env);
        if (!user) return jsonResp({ success: false, error: 'Unauthorized' }, 401);
        return jsonResp({ success: true, user });
      }

      if (path === '/api/auth/redeem' && req.method === 'POST') {
        const user = await authenticate(req, env);
        if (!user) return jsonResp({ success: false, error: 'Sign in first before redeeming a VIP key.' }, 401);
        const body = (await req.json()) as any;
        const code = String(body.code || '').trim().toUpperCase();
        if (!code) return jsonResp({ success: false, error: 'Enter a VIP key code.' }, 400);

        const krow = await env.DB.prepare('SELECT * FROM vip_keys WHERE code = ?').bind(code).first();
        if (!krow) return jsonResp({ success: false, error: 'Invalid VIP key.' }, 404);
        if (String(krow.redeemed_by || '')) {
          return jsonResp({ success: false, error: 'This key has already been redeemed.' }, 409);
        }

        const days = Number(krow.days || 0);
        const expAt = days > 0 ? Date.now() + days * 24 * 60 * 60 * 1000 : 0;
        const adultFlag = krow.adult_enabled ? 1 : user.adult_opt_in ? 1 : 0;
        const [claim] = await env.DB.batch([
          env.DB.prepare("UPDATE vip_keys SET redeemed_by = ?, redeemed_at = ? WHERE code = ? AND redeemed_by = ''")
            .bind(user.id, new Date().toISOString(), code),
          env.DB.prepare('UPDATE users SET tier = ?, vip_expires_at = ?, adult_opt_in = ? WHERE id = ? AND changes() = 1')
            .bind('vip', expAt, adultFlag, user.id),
        ]);
        if (!claim.meta.changes) return jsonResp({ success: false, error: 'This key has already been redeemed.' }, 409);
        const updated = await env.DB.prepare('SELECT * FROM users WHERE id = ?').bind(user.id).first();
        const session = await issueSession(updated, env);
        return jsonResp({ success: true, ...session });
      }

      if (path === '/api/auth/adult-toggle' && req.method === 'POST') {
        const user = await authenticate(req, env);
        if (!isVipActive(user)) return jsonResp({ success: false, error: 'VIP membership required.' }, 403);
        const body = (await req.json()) as any;
        const val = body.adult_opt_in ? 1 : 0;
        await env.DB.prepare('UPDATE users SET adult_opt_in = ? WHERE id = ?').bind(val, user!.id).run();
        const updated = await env.DB.prepare('SELECT * FROM users WHERE id = ?').bind(user!.id).first();
        const session = await issueSession(updated, env);
        return jsonResp({ success: true, ...session });
      }

      // Desktop Browser OAuth Entry (Discord / Google) -> redirects to localhost callback
      if (path.startsWith('/api/auth/oauth/') && path.endsWith('/start') && req.method === 'GET') {
        const provider = path.split('/')[4];
        const callbackUrl = url.searchParams.get('redirect_uri') || 'http://127.0.0.1:7860/api/auth/callback';
        if (!isDesktopCallback(callbackUrl)) return jsonResp({ success: false, error: 'Invalid desktop callback.' }, 400);
        const state = `${provider}:${toB64State(callbackUrl)}:${randomHex(8)}`;
        const workerCb = `${url.origin}/api/auth/oauth/${provider}/callback`;

        if (provider === 'discord' && env.DISCORD_CLIENT_ID) {
          const authUrl = `https://discord.com/api/oauth2/authorize?client_id=${encodeURIComponent(env.DISCORD_CLIENT_ID)}&redirect_uri=${encodeURIComponent(workerCb)}&response_type=code&scope=identify%20email&state=${encodeURIComponent(state)}`;
          return Response.redirect(authUrl, 302);
        }
        if (provider === 'google' && env.GOOGLE_CLIENT_ID) {
          const authUrl = `https://accounts.google.com/o/oauth2/v2/auth?client_id=${encodeURIComponent(env.GOOGLE_CLIENT_ID)}&redirect_uri=${encodeURIComponent(workerCb)}&response_type=code&scope=openid%20email%20profile&state=${encodeURIComponent(state)}`;
          return Response.redirect(authUrl, 302);
        }
        return jsonResp({ success: false, error: `${provider} OAuth is not configured on this gateway yet.` }, 400);
      }

      if (path.startsWith('/api/auth/oauth/') && path.endsWith('/callback') && req.method === 'GET') {
        const provider = path.split('/')[4];
        const code = url.searchParams.get('code') || '';
        const state = url.searchParams.get('state') || '';
        const localRedirect = decodeB64State(state.split(':')[1] || '') || '';
        if (state.split(':')[0] !== provider || !isDesktopCallback(localRedirect)) {
          return jsonResp({ success: false, error: 'Invalid desktop callback.' }, 400);
        }
        const workerCb = `${url.origin}/api/auth/oauth/${provider}/callback`;
        const profile = await exchangeOAuthProfile(provider, code, workerCb, env);
        if (!profile?.email) {
          return Response.redirect(`${localRedirect}?error=${encodeURIComponent('OAuth login failed')}`, 302);
        }

        const email = profile.email.toLowerCase();
        let row = await env.DB.prepare('SELECT * FROM users WHERE email = ?').bind(email).first();
        if (!row) {
          const uid = `usr_${randomHex(12)}`;
          const isAdmin = Boolean(env.ADMIN_EMAIL && email === env.ADMIN_EMAIL.trim().toLowerCase());
          await env.DB.prepare(
            'INSERT INTO users (id, email, oauth_provider, oauth_sub, display_name, role, tier, adult_opt_in, vip_expires_at, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, 0, 0, ?)',
          )
            .bind(uid, email, provider, profile.sub, profile.name, isAdmin ? 'admin' : 'user', isAdmin ? 'vip' : 'free', new Date().toISOString())
            .run();
          row = await env.DB.prepare('SELECT * FROM users WHERE id = ?').bind(uid).first();
        }
        const session = await issueSession(row, env);
        return Response.redirect(`${localRedirect}?token=${encodeURIComponent(session.token)}`, 302);
      }

      // ==================== MANIFEST & OS CHANNELS ====================
      if (path === '/api/manifest' && req.method === 'GET') {
        const anns = await env.DB.prepare('SELECT * FROM announcements ORDER BY created_at DESC LIMIT 20').all();
        const chRows = await env.DB.prepare('SELECT key, value_json, updated_at FROM os_channels').all();
        const channels: Record<string, unknown> = {};
        for (const r of chRows.results || []) {
          try { channels[String(r.key)] = JSON.parse(String(r.value_json)); } catch {}
        }
        return jsonResp({
          success: true,
          app_latest_version: env.APP_LATEST_VERSION || '0.2.8',
          app_download_url: env.APP_DOWNLOAD_URL || '',
          announcements: anns.results || [],
          channels,
        });
      }

      if (path === '/api/channels/models' && req.method === 'GET') {
        const row = await env.DB.prepare('SELECT value_json FROM os_channels WHERE key = ?').bind('models').first();
        const items = row ? JSON.parse(String(row.value_json)) : [];
        return jsonResp({ success: true, models: items });
      }

      if (path === '/api/channels/nodes' && req.method === 'GET') {
        const row = await env.DB.prepare('SELECT value_json FROM os_channels WHERE key = ?').bind('nodes').first();
        const items = row ? JSON.parse(String(row.value_json)) : [];
        return jsonResp({ success: true, nodes: items });
      }

      // ==================== PRIVATE STORE CATALOG & STREAMING ====================
      if (path === '/api/store/catalog' && req.method === 'GET') {
        const user = await authenticate(req, env);
        const canAdult = isVipActive(user) && Boolean(user?.role === 'admin' || user?.adult_opt_in);
        const wfs = await env.DB.prepare('SELECT * FROM workflows ORDER BY name ASC').all();
        const vers = await env.DB.prepare('SELECT workflow_id, version, changelog, guide_md, models_json, node_count, content_hash, released_at FROM workflow_versions ORDER BY id ASC').all();

        const verByWf = new Map<string, any[]>();
        for (const v of vers.results || []) {
          const wid = String(v.workflow_id);
          if (!verByWf.has(wid)) verByWf.set(wid, []);
          verByWf.get(wid)!.push({
            version: v.version,
            changelog: v.changelog,
            guide_md: v.guide_md,
            models: safeParseJson(v.models_json, []),
            node_count: v.node_count,
            content_hash: v.content_hash,
            released_at: v.released_at,
          });
        }

        const out: any[] = [];
        for (const w of wfs.results || []) {
          const tier = String(w.tier || 'free').toLowerCase();
          if (tier === 'xxx' && !canAdult) continue;
          const unlocked = canAccessWorkflow(user, tier);
          const vlist = verByWf.get(String(w.id)) || [];
          const latest = vlist.find((v) => v.version === w.current_version) || {};
          out.push({
            id: w.id,
            name: w.name,
            category_id: w.category_id,
            category_name: w.category_name,
            subcategory_id: w.subcategory_id,
            subcategory_name: w.subcategory_name,
            model_family: w.model_family,
            model_subfamily: w.model_subfamily,
            tier,
            locked: !unlocked,
            min_vram_gb: w.min_vram_gb,
            current_version: w.current_version,
            description: w.description,
            sample_prompt: unlocked ? w.sample_prompt : '',
            recommended_settings: unlocked ? w.recommended_settings : '',
            has_cover: Boolean(w.cover_key),
            tags: safeParseJson(w.tags_json, []),
            updated_at: w.updated_at,
            latest_changelog: latest.changelog || '',
            latest_guide_md: unlocked ? (latest.guide_md || '') : '',
            latest_models: latest.models || [],
            versions: vlist.map((x) => ({ version: x.version, released_at: x.released_at, changelog: x.changelog, node_count: x.node_count })),
          });
        }

        return jsonResp({
          success: true,
          user: user || null,
          workflows: out,
        });
      }

      if (path.startsWith('/api/store/cover/') && req.method === 'GET') {
        const wid = decodeURIComponent(path.slice('/api/store/cover/'.length));
        const wf = await env.DB.prepare('SELECT tier, cover_key FROM workflows WHERE id = ?').bind(wid).first();
        if (!wf || !wf.cover_key) return new Response('Not found', { status: 404, headers: CORS_HEADERS });
        if (String(wf.tier).toLowerCase() === 'xxx') {
          const user = await authenticate(req, env);
          if (!canAccessWorkflow(user, 'xxx')) return new Response('Forbidden', { status: 403, headers: CORS_HEADERS });
        }
        const obj = await env.VAULT.get(String(wf.cover_key));
        if (!obj) return new Response('Not found', { status: 404, headers: CORS_HEADERS });
        return new Response(obj.body, {
          headers: { 'Content-Type': obj.httpMetadata?.contentType || 'image/webp', 'Cache-Control': 'private, max-age=3600', ...CORS_HEADERS },
        });
      }

      if (path.startsWith('/api/store/download/') && req.method === 'GET') {
        const wid = decodeURIComponent(path.slice('/api/store/download/'.length));
        const verParam = url.searchParams.get('version') || '';
        const wf = await env.DB.prepare('SELECT id, tier, current_version FROM workflows WHERE id = ?').bind(wid).first();
        if (!wf) return jsonResp({ success: false, error: 'Workflow not found.' }, 404);

        const user = await authenticate(req, env);
        if (!canAccessWorkflow(user, String(wf.tier))) {
          return jsonResp({ success: false, error: 'VIP account required to download this workflow.' }, 403);
        }

        const targetVer = verParam || String(wf.current_version);
        const vrow = await env.DB.prepare('SELECT r2_key, version FROM workflow_versions WHERE workflow_id = ? AND version = ?')
          .bind(wid, targetVer)
          .first();
        if (!vrow) return jsonResp({ success: false, error: 'Workflow version not found.' }, 404);

        const obj = await env.VAULT.get(String(vrow.r2_key));
        if (!obj) return jsonResp({ success: false, error: 'Workflow file missing in private vault.' }, 404);
        return new Response(obj.body, {
          headers: { 'Content-Type': 'application/json; charset=utf-8', 'Cache-Control': 'no-store', ...CORS_HEADERS },
        });
      }

      // ==================== UNIFIED ADMIN ROUTES ====================
      if (path.startsWith('/api/admin/')) {
        const user = await authenticate(req, env);
        if (!isAdminAuthorized(req, user, env)) {
          return jsonResp({ success: false, error: 'Admin role required.' }, 403);
        }

        if (path === '/api/admin/overview' && req.method === 'GET') {
          const ucnt = await env.DB.prepare('SELECT COUNT(*) as total, SUM(CASE WHEN tier = "vip" THEN 1 ELSE 0 END) as vip FROM users').first();
          const wcnt = await env.DB.prepare('SELECT COUNT(*) as total FROM workflows').first();
          const kcnt = await env.DB.prepare('SELECT COUNT(*) as unused FROM vip_keys WHERE redeemed_by = ""').first();
          return jsonResp({
            success: true,
            users_total: Number(ucnt?.total || 0),
            users_vip: Number(ucnt?.vip || 0),
            workflows_total: Number(wcnt?.total || 0),
            unused_keys: Number(kcnt?.unused || 0),
          });
        }

        if (path === '/api/admin/workflows/publish' && req.method === 'POST') {
          const body = (await req.json()) as any;
          const id = String(body.id || '').trim().toLowerCase().replace(/[^a-z0-9-]+/g, '-').replace(/^-|-$/g, '');
          const name = String(body.name || id).trim();
          const version = String(body.version || 'v1.0').trim();
          const jsonText = String(body.json_content || '').trim();
          if (!id || !jsonText) return jsonResp({ success: false, error: 'id and json_content required.' }, 400);
          JSON.parse(jsonText); // validate JSON syntax

          const r2Key = `workflows/${id}/${version}.json`;
          await env.VAULT.put(r2Key, jsonText, { httpMetadata: { contentType: 'application/json' } });

          const expectedKey = 'covers/' + id + '.webp';
          let coverKey = body.existing_cover_key === expectedKey ? expectedKey : '';
          if (body.cover_webp_base64) {
            coverKey = `covers/${id}.webp`;
            await env.VAULT.put(coverKey, base64ToBytes(String(body.cover_webp_base64)), {
              httpMetadata: { contentType: 'image/webp' },
            });
          }

          const now = new Date().toISOString();
          await env.DB.batch([
            env.DB.prepare(
              `INSERT INTO workflows (id, name, category_id, category_name, subcategory_id, subcategory_name, model_family, model_subfamily, tier, min_vram_gb, current_version, description, sample_prompt, recommended_settings, cover_key, tags_json, updated_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
               ON CONFLICT(id) DO UPDATE SET
                 name=excluded.name, category_id=excluded.category_id, category_name=excluded.category_name,
                 subcategory_id=excluded.subcategory_id, subcategory_name=excluded.subcategory_name,
                 model_family=excluded.model_family, model_subfamily=excluded.model_subfamily,
                 tier=excluded.tier, min_vram_gb=excluded.min_vram_gb, current_version=excluded.current_version,
                 description=excluded.description, sample_prompt=excluded.sample_prompt,
                 recommended_settings=excluded.recommended_settings,
                 cover_key=CASE WHEN excluded.cover_key != '' THEN excluded.cover_key ELSE workflows.cover_key END,
                 tags_json=excluded.tags_json, updated_at=excluded.updated_at`,
            ).bind(
              id,
              name,
              String(body.category_id || 'image-generation'),
              String(body.category_name || 'Image Generation'),
              String(body.subcategory_id || ''),
              String(body.subcategory_name || ''),
              String(body.model_family || 'Other'),
              String(body.model_subfamily || ''),
              String(body.tier || 'free').toLowerCase(),
              Number(body.min_vram_gb || 8),
              version,
              String(body.description || ''),
              String(body.sample_prompt || ''),
              String(body.recommended_settings || ''),
              coverKey,
              JSON.stringify(body.tags || []),
              now.slice(0, 10),
            ),
            env.DB.prepare(
              `INSERT INTO workflow_versions (workflow_id, version, r2_key, changelog, guide_md, models_json, node_count, content_hash, released_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
               ON CONFLICT(workflow_id, version) DO UPDATE SET
                 r2_key=excluded.r2_key, changelog=excluded.changelog, guide_md=excluded.guide_md,
                 models_json=excluded.models_json, node_count=excluded.node_count, content_hash=excluded.content_hash`,
            ).bind(
              id,
              version,
              r2Key,
              String(body.changelog || ''),
              String(body.guide_md || ''),
              JSON.stringify(body.models || []),
              Number(body.node_count || 0),
              String(body.content_hash || ''),
              now.slice(0, 10),
            ),
          ]);
          return jsonResp({ success: true, id, version, r2_key: r2Key, cover_key: coverKey });
        }

        if (path.startsWith('/api/admin/workflows/') && req.method === 'DELETE') {
          const id = decodeURIComponent(path.slice('/api/admin/workflows/'.length));
          await env.DB.batch([
            env.DB.prepare('DELETE FROM workflow_versions WHERE workflow_id = ?').bind(id),
            env.DB.prepare('DELETE FROM workflows WHERE id = ?').bind(id),
          ]);
          return jsonResp({ success: true, deleted: id });
        }

        if (path === '/api/admin/users' && req.method === 'GET') {
          const rows = await env.DB.prepare('SELECT id, email, display_name, role, tier, adult_opt_in, vip_expires_at, created_at FROM users ORDER BY created_at DESC LIMIT 200').all();
          return jsonResp({ success: true, users: rows.results || [] });
        }

        if (path === '/api/admin/users/tier' && req.method === 'POST') {
          const body = (await req.json()) as any;
          const uid = String(body.user_id || '');
          const tier = body.tier === 'vip' ? 'vip' : 'free';
          const adult = body.adult_opt_in ? 1 : 0;
          const role = body.role === 'admin' ? 'admin' : 'user';
          await env.DB.prepare('UPDATE users SET tier = ?, adult_opt_in = ?, role = ?, vip_expires_at = COALESCE(?, CASE WHEN tier = ? THEN vip_expires_at ELSE 0 END) WHERE id = ?')
            .bind(tier, adult, role, body.vip_expires_at == null ? null : Number(body.vip_expires_at), tier, uid)
            .run();
          return jsonResp({ success: true });
        }

        if (path === '/api/admin/keys' && req.method === 'GET') {
          const rows = await env.DB.prepare('SELECT * FROM vip_keys ORDER BY created_at DESC LIMIT 100').all();
          return jsonResp({ success: true, keys: rows.results || [] });
        }

        if (path === '/api/admin/keys/generate' && req.method === 'POST') {
          const body = (await req.json()) as any;
          const count = Math.max(1, Math.min(25, Number(body.count || 1)));
          const days = Number(body.days ?? 365);
          const adultEnabled = body.adult_enabled ? 1 : 0;
          const now = new Date().toISOString();
          const created: string[] = [];
          const stmts: D1PreparedStatement[] = [];
          for (let i = 0; i < count; i++) {
            const code = `COMFIO-${randomHex(2).toUpperCase()}-${randomHex(2).toUpperCase()}`;
            created.push(code);
            stmts.push(
              env.DB.prepare('INSERT INTO vip_keys (code, tier, days, adult_enabled, created_at) VALUES (?, ?, ?, ?, ?)')
                .bind(code, 'vip', days, adultEnabled, now),
            );
          }
          await env.DB.batch(stmts);
          return jsonResp({ success: true, keys: created });
        }

        if (path === '/api/admin/announcements' && req.method === 'POST') {
          const body = (await req.json()) as any;
          const id = `ann_${randomHex(6)}`;
          await env.DB.prepare('INSERT INTO announcements (id, badge, title, body, cta_label, cta_url, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)')
            .bind(id, String(body.badge || 'NEW'), String(body.title || ''), String(body.body || ''), String(body.cta_label || ''), String(body.cta_url || ''), new Date().toISOString().slice(0, 10))
            .run();
          return jsonResp({ success: true, id });
        }

        if (path.startsWith('/api/admin/announcements/') && req.method === 'DELETE') {
          const id = decodeURIComponent(path.slice('/api/admin/announcements/'.length));
          await env.DB.prepare('DELETE FROM announcements WHERE id = ?').bind(id).run();
          return jsonResp({ success: true });
        }

        if (path.startsWith('/api/admin/channels/') && req.method === 'POST') {
          const ch = decodeURIComponent(path.slice('/api/admin/channels/'.length));
          const body = await req.json();
          await env.DB.prepare(
            'INSERT INTO os_channels (key, value_json, updated_at) VALUES (?, ?, ?) ON CONFLICT(key) DO UPDATE SET value_json=excluded.value_json, updated_at=excluded.updated_at',
          )
            .bind(ch, JSON.stringify(body), new Date().toISOString())
            .run();
          return jsonResp({ success: true, channel: ch });
        }
      }

      return jsonResp({ success: false, error: 'Not found' }, 404);
    } catch (err: any) {
      return jsonResp({ success: false, error: err?.message || 'Internal server error' }, 500);
    }
  },
};

function safeParseJson<T>(raw: unknown, fallback: T): T {
  try {
    return JSON.parse(String(raw || '')) as T;
  } catch {
    return fallback;
  }
}

function toB64State(s: string): string {
  return btoa(s).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/g, '');
}

function decodeB64State(s: string): string {
  try {
    const pad = '='.repeat((4 - (s.length % 4)) % 4);
    return atob((s + pad).replace(/-/g, '+').replace(/_/g, '/'));
  } catch {
    return '';
  }
}

function isDesktopCallback(value: string): boolean {
  return /^http:\/\/(127\.0\.0\.1|localhost):[0-9]{1,5}\/api\/auth\/callback$/.test(value);
}

async function exchangeOAuthProfile(provider: string, code: string, redirectUri: string, env: Env): Promise<{ email: string; name: string; sub: string } | null> {
  if (!code) return null;
  if (provider === 'discord' && env.DISCORD_CLIENT_ID && env.DISCORD_CLIENT_SECRET) {
    const tokRes = await fetch('https://discord.com/api/oauth2/token', {
      method: 'POST',
      headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
      body: new URLSearchParams({
        client_id: env.DISCORD_CLIENT_ID,
        client_secret: env.DISCORD_CLIENT_SECRET,
        grant_type: 'authorization_code',
        code,
        redirect_uri: redirectUri,
      }),
    });
    const tok = (await tokRes.json()) as any;
    if (!tok.access_token) return null;
    const meRes = await fetch('https://discord.com/api/users/@me', { headers: { Authorization: `Bearer ${tok.access_token}` } });
    const me = (await meRes.json()) as any;
    if (!me.email || !me.verified) return null;
    return { email: me.email, name: me.global_name || me.username || 'User', sub: String(me.id) };
  }
  if (provider === 'google' && env.GOOGLE_CLIENT_ID && env.GOOGLE_CLIENT_SECRET) {
    const tokRes = await fetch('https://oauth2.googleapis.com/token', {
      method: 'POST',
      headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
      body: new URLSearchParams({
        client_id: env.GOOGLE_CLIENT_ID,
        client_secret: env.GOOGLE_CLIENT_SECRET,
        grant_type: 'authorization_code',
        code,
        redirect_uri: redirectUri,
      }),
    });
    const tok = (await tokRes.json()) as any;
    if (!tok.access_token) return null;
    const meRes = await fetch('https://www.googleapis.com/oauth2/v3/userinfo', { headers: { Authorization: `Bearer ${tok.access_token}` } });
    const me = (await meRes.json()) as any;
    if (!me.email || !me.email_verified) return null;
    return { email: me.email, name: me.name || 'User', sub: String(me.sub) };
  }
  return null;
}
