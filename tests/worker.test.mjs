import test from 'node:test';
import assert from 'node:assert/strict';
import { hashPassword, verifyPassword, signJwt, verifyJwt, canAccessWorkflow } from '../cloud/src/crypto.ts';

test('PBKDF2 password hashing and verification', async () => {
  const { hash, salt } = await hashPassword('ComfiO!2026');
  assert.equal(await verifyPassword('ComfiO!2026', hash, salt), true);
  assert.equal(await verifyPassword('WrongPass', hash, salt), false);
});

test('JWT signing, verification, and expiration', async () => {
  const secret = 'test-secret-key-comfio';
  const token = await signJwt(
    {
      sub: 'usr_123',
      email: 'shubz@comfio.dev',
      display_name: 'Shubz',
      role: 'admin',
      tier: 'vip',
      adult_opt_in: true,
      vip_expires_at: 0,
      exp: Date.now() + 60_000,
    },
    secret,
  );
  const claims = await verifyJwt(token, secret);
  assert.equal(claims?.sub, 'usr_123');
  assert.equal(claims?.role, 'admin');
  assert.equal(await verifyJwt(token, 'wrong-secret'), null);

  const expired = await signJwt(
    {
      sub: 'usr_123',
      email: 'x@y.z',
      display_name: 'X',
      role: 'user',
      tier: 'vip',
      adult_opt_in: false,
      vip_expires_at: 0,
      exp: Date.now() - 1000,
    },
    secret,
  );
  assert.equal(await verifyJwt(expired, secret), null);
});

test('Tier access gates free, vip, expired vip, and xxx strictly', () => {
  const guest = null;
  const freeUser = { role: 'user', tier: 'free', adult_opt_in: false, vip_expires_at: 0 };
  const vipUser = { role: 'user', tier: 'vip', adult_opt_in: false, vip_expires_at: Date.now() + 86400_000 };
  const vipExpired = { role: 'user', tier: 'vip', adult_opt_in: true, vip_expires_at: Date.now() - 5000 };
  const vipAdult = { role: 'user', tier: 'vip', adult_opt_in: true, vip_expires_at: 0 };

  assert.equal(canAccessWorkflow(guest, 'free'), true);
  assert.equal(canAccessWorkflow(guest, 'vip'), false);
  assert.equal(canAccessWorkflow(freeUser, 'vip'), false);
  assert.equal(canAccessWorkflow(vipExpired, 'vip'), false);
  assert.equal(canAccessWorkflow(vipExpired, 'xxx'), false);
  assert.equal(canAccessWorkflow(vipUser, 'vip'), true);
  assert.equal(canAccessWorkflow(vipUser, 'xxx'), false);
  assert.equal(canAccessWorkflow(vipAdult, 'xxx'), true);
});
