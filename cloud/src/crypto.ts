export interface UserClaims {
  sub: string;
  email: string;
  display_name: string;
  role: 'user' | 'admin';
  tier: 'free' | 'vip';
  adult_opt_in: boolean;
  vip_expires_at: number; // 0 = lifetime/none
  exp: number;
}

const te = new TextEncoder();
const td = new TextDecoder();

function toB64Url(bytes: Uint8Array): string {
  let bin = '';
  for (let i = 0; i < bytes.length; i++) bin += String.fromCharCode(bytes[i]);
  return btoa(bin).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/g, '');
}

function fromB64Url(str: string): Uint8Array {
  const pad = '='.repeat((4 - (str.length % 4)) % 4);
  const b64 = (str + pad).replace(/-/g, '+').replace(/_/g, '/');
  const bin = atob(b64);
  const out = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) out[i] = bin.charCodeAt(i);
  return out;
}

export function randomHex(byteLen = 16): string {
  const buf = new Uint8Array(byteLen);
  crypto.getRandomValues(buf);
  return Array.from(buf, (b) => b.toString(16).padStart(2, '0')).join('');
}

export async function hashPassword(password: string, existingSalt?: string): Promise<{ hash: string; salt: string }> {
  const salt = existingSalt || randomHex(16);
  const key = await crypto.subtle.importKey('raw', te.encode(password), 'PBKDF2', false, ['deriveBits']);
  const bits = await crypto.subtle.deriveBits(
    { name: 'PBKDF2', salt: te.encode(salt), iterations: 100000, hash: 'SHA-256' },
    key,
    256,
  );
  return { hash: toB64Url(new Uint8Array(bits)), salt };
}

export async function verifyPassword(password: string, expectedHash: string, salt: string): Promise<boolean> {
  if (!expectedHash || !salt) return false;
  const { hash } = await hashPassword(password, salt);
  if (hash.length !== expectedHash.length) return false;
  let diff = 0;
  for (let i = 0; i < hash.length; i++) diff |= hash.charCodeAt(i) ^ expectedHash.charCodeAt(i);
  return diff === 0;
}

export async function signJwt(claims: UserClaims, secret: string): Promise<string> {
  const header = toB64Url(te.encode(JSON.stringify({ alg: 'HS256', typ: 'JWT' })));
  const payload = toB64Url(te.encode(JSON.stringify(claims)));
  const signingInput = `${header}.${payload}`;
  const key = await crypto.subtle.importKey('raw', te.encode(secret), { name: 'HMAC', hash: 'SHA-256' }, false, ['sign']);
  const sig = new Uint8Array(await crypto.subtle.sign('HMAC', key, te.encode(signingInput)));
  return `${signingInput}.${toB64Url(sig)}`;
}

export async function verifyJwt(token: string, secret: string): Promise<UserClaims | null> {
  try {
    const parts = (token || '').split('.');
    if (parts.length !== 3) return null;
    const [header, payload, sig] = parts;
    const key = await crypto.subtle.importKey('raw', te.encode(secret), { name: 'HMAC', hash: 'SHA-256' }, false, ['verify']);
    const valid = await crypto.subtle.verify('HMAC', key, fromB64Url(sig), te.encode(`${header}.${payload}`));
    if (!valid) return null;
    const claims = JSON.parse(td.decode(fromB64Url(payload))) as UserClaims;
    if (!claims.exp || Date.now() > claims.exp) return null;
    return claims;
  } catch {
    return null;
  }
}

export function isVipActive(user: { role?: string; tier?: string; vip_expires_at?: number } | null): boolean {
  if (!user) return false;
  if (user.role === 'admin') return true;
  if (user.tier !== 'vip') return false;
  const exp = Number(user.vip_expires_at || 0);
  return exp === 0 || exp > Date.now();
}

export function canAccessWorkflow(
  user: { role?: string; tier?: string; adult_opt_in?: boolean | number; vip_expires_at?: number } | null,
  wfTier: string,
): boolean {
  const norm = (wfTier || 'free').toLowerCase();
  if (norm === 'free' || norm === 'standard') return true;
  if (!isVipActive(user)) return false;
  if (norm === 'vip') return true;
  if (norm === 'xxx') return Boolean(user?.role === 'admin' || user?.adult_opt_in);
  return false;
}
