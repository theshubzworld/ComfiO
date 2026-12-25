import { Modal } from '../components/Modal';
import React, { useState } from 'react';
import { KeyRound, LogOut, ShieldCheck, X } from 'lucide-react';
import { api, UserProfile } from '../api/client';

interface Props {
  open: boolean;
  user: UserProfile | null;
  cloudUrl: string;
  onClose: () => void;
  onAuthChanged: () => void;
}

export const AuthModal: React.FC<Props> = ({ open, user, cloudUrl, onClose, onAuthChanged }) => {
  const [oauthPending, setOauthPending] = useState(false);
  React.useEffect(() => {
    if (!oauthPending || user) return;
    const timer = window.setInterval(async () => {
      if ((await api.session()).logged_in) {
        setOauthPending(false);
        onAuthChanged();
        onClose();
      }
    }, 2500);
    return () => clearInterval(timer);
  }, [oauthPending, user, onAuthChanged, onClose]);

  const [mode, setMode] = useState<'login' | 'signup'>('login');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [displayName, setDisplayName] = useState('');
  const [vipCode, setVipCode] = useState('');
  const [msg, setMsg] = useState('');
  const [busy, setBusy] = useState(false);

  if (!open) return null;

  const isRemote = cloudUrl.startsWith('http');

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setMsg('');
    try {
      const res = mode === 'login' ? await api.login(email, password) : await api.signup(email, password, displayName);
      if (res.success) {
        onAuthChanged();
        if (!vipCode.trim()) onClose();
      } else {
        setMsg(res.error || 'Authentication failed.');
      }
    } finally {
      setBusy(false);
    }
  };

  const handleRedeem = async () => {
    if (!vipCode.trim()) return;
    setBusy(true);
    setMsg('');
    try {
      const res = await api.redeemKey(vipCode.trim());
      if (res.success) {
        setMsg('VIP unlocked! Reloading catalog...');
        setVipCode('');
        onAuthChanged();
      } else {
        setMsg(res.error || 'Invalid VIP key.');
      }
    } finally {
      setBusy(false);
    }
  };

  const openOAuth = (provider: 'discord' | 'google') => {
    setOauthPending(true);
    const cb = `${window.location.origin}/api/auth/callback`;
    window.open(`${cloudUrl.replace(/\/$/, '')}/api/auth/oauth/${provider}/start?redirect_uri=${encodeURIComponent(cb)}`, '_blank');
  };

  return (
    <Modal label="Account" onClose={onClose}>
      <div className="modal-card">
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
          <h3 style={{ margin: 0 }}>{user ? 'ComfiO Account & Tier' : mode === 'login' ? 'Sign In to ComfiO' : 'Create ComfiO Account'}</h3>
          <button className="btn btn-sm" aria-label="Close" onClick={onClose}><X size={14} /></button>
        </div>

        {user ? (
          <>
            <div className="card" style={{ background: 'var(--panel-subtle)', boxShadow: 'none' }}>
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                <div>
                  <strong>{user.display_name}</strong>
                  <div className="muted">{user.email}</div>
                </div>
                <span className={`chip-pill ${user.tier === 'vip' || user.role === 'admin' ? 'vip' : ''}`}>
                  <ShieldCheck size={13} />
                  {user.role === 'admin' ? 'ADMIN' : user.tier.toUpperCase()}
                </span>
              </div>
            </div>

            <div>
              <label className="muted">Redeem VIP Key (COMFIO-XXXX-XXXX)</label>
              <div style={{ display: 'flex', gap: 8, marginTop: 6 }}>
                <input className="input mono" value={vipCode} onChange={(e) => setVipCode(e.target.value)} placeholder="COMFIO-XXXX-XXXX" />
                <button className="btn btn-primary" onClick={handleRedeem} disabled={busy}><KeyRound size={14} /> Redeem</button>
              </div>
            </div>

            {msg && <div className="muted" style={{ color: msg.startsWith('VIP unlocked') ? 'var(--emerald)' : 'var(--danger)' }}>{msg}</div>}

            <div style={{ display: 'flex', justifyContent: 'flex-end', gap: 8 }}>
              <button className="btn" disabled={busy} onClick={async () => {
                const result = await api.logout();
                if (!result.success) return setMsg(result.error);
                onAuthChanged();
                onClose();
              }}>
                <LogOut size={14} /> Sign Out
              </button>
            </div>
          </>
        ) : (
          <form onSubmit={handleSubmit} style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
            <div className="pills-row">
              <button type="button" className={`cat-pill ${mode === 'login' ? 'active' : ''}`} onClick={() => setMode('login')}>Sign In</button>
              <button type="button" className={`cat-pill ${mode === 'signup' ? 'active' : ''}`} onClick={() => setMode('signup')}>Create Account</button>
            </div>
            {mode === 'signup' && (
              <input className="input" placeholder="Display Name (e.g. Shubz)" value={displayName} onChange={(e) => setDisplayName(e.target.value)} />
            )}
            <input className="input" type="email" placeholder="Email address" value={email} onChange={(e) => setEmail(e.target.value)} required />
            <input className="input" type="password" placeholder="Password (6+ chars)" value={password} onChange={(e) => setPassword(e.target.value)} required />
            {msg && <div className="muted" style={{ color: 'var(--danger)' }}>{msg}</div>}
            <button type="submit" className="btn btn-primary" disabled={busy}>
              {busy ? 'Authenticating...' : mode === 'login' ? 'Sign In' : 'Create Account'}
            </button>
            {isRemote && (
              <div style={{ display: 'flex', gap: 8, marginTop: 4 }}>
                <button type="button" className="btn" style={{ flex: 1 }} onClick={() => openOAuth('discord')}>Discord Login</button>
                <button type="button" className="btn" style={{ flex: 1 }} onClick={() => openOAuth('google')}>Google Login</button>
              </div>
            )}
            {!isRemote && <div className="muted">The first account on this local Vault becomes its administrator.</div>}
            {oauthPending && <div role="status">Complete sign-in in your browser.</div>}
          </form>
        )}
      </div>
    </Modal>
  );
};
