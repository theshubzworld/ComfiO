import { Modal } from '../components/Modal';
import React, { useEffect, useState } from 'react';
import { X } from 'lucide-react';
import { api } from '../api/client';

interface Props {
  open: boolean;
  onClose: () => void;
  onSaved: () => void;
  onGatewayChanged: () => void;
}

export const SettingsModal: React.FC<Props> = ({ open, onClose, onSaved, onGatewayChanged }) => {
  const [original, setOriginal] = useState('');
  const [busy, setBusy] = useState(false);
  const [cloudUrl, setCloudUrl] = useState('local');
  const [workers, setWorkers] = useState(3);
  const [useMirror, setUseMirror] = useState(false);
  const [hfToken, setHfToken] = useState('');
  const [hasToken, setHasToken] = useState(false);
  const [msg, setMsg] = useState('');

  useEffect(() => {
    if (open) {
      setMsg('');
      api.getSettings().then((s) => {
        if (s.error) return setMsg(s.error);
        setOriginal(s.cloud_url || 'local');
        setCloudUrl(s.cloud_url || 'local');
        setWorkers(s.max_workers || 3);
        setUseMirror(Boolean(s.use_mirror));
        setHasToken(Boolean(s.has_hf_token));
      });
    }
  }, [open]);

  if (!open) return null;

  const save = async () => {
    setBusy(true);
    const res = await api.saveSettings({
      cloud_url: cloudUrl,
      max_workers: workers,
      use_mirror: useMirror,
      ...(hfToken.trim() ? { hf_token: hfToken.trim() } : {}),
    });
    setBusy(false);
    if (res.success) {
      if (original !== res.cloud_url) onGatewayChanged();
      else onSaved();
      onClose();
    } else setMsg(res.error || 'Could not save settings.');
  };

  return (
    <Modal label="Settings" onClose={onClose}>
      <div className="modal-card">
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
          <h3 style={{ margin: 0 }}>ComfiO Settings</h3>
          <button className="btn btn-sm" aria-label="Close" onClick={onClose}><X size={14} /></button>
        </div>

        <div>
          <label htmlFor="gateway" className="muted">Cloud Gateway URL ("local" or Cloudflare Worker URL)</label>
          <input className="input mono" style={{ marginTop: 4 }} id="gateway" value={cloudUrl} onChange={(e) => setCloudUrl(e.target.value)} placeholder="local or https://comfio-cloud.yourname.workers.dev" />
        </div>

        <div>
          <label htmlFor="workers" className="muted">Simultaneous downloads ({workers})</label>
          <input id="workers" type="range" min={1} max={8} value={workers} onChange={(e) => setWorkers(Number(e.target.value))} style={{ width: '100%' }} />
        </div>

        <div>
          <label htmlFor="token" className="muted">Hugging Face Token {hasToken ? '(Configured)' : '(Optional)'}</label>
          <input className="input mono" id="token" type="password" style={{ marginTop: 4 }} value={hfToken} onChange={(e) => setHfToken(e.target.value)} placeholder="hf_xxxxxxxx (leave blank to keep existing)" />
        </div>

        <label style={{ display: 'flex', alignItems: 'center', gap: 8, fontSize: 12.5 }}>
          <input type="checkbox" checked={useMirror} onChange={(e) => setUseMirror(e.target.checked)} />
          <span>Use HF Fast Mirror (hf-mirror.com)</span>
        </label>

        {original && original !== cloudUrl.trim() && <div className="muted">Changing the Vault signs you out of the current account.</div>}
        {msg && <div className="error-box" role="alert">{msg}</div>}

        <div style={{ display: 'flex', justifyContent: 'flex-end', gap: 8 }}>
          <button className="btn" onClick={onClose}>Cancel</button>
          <button className="btn btn-primary" onClick={save} disabled={!original || busy}>Save Settings</button>
        </div>
      </div>
    </Modal>
  );
};
