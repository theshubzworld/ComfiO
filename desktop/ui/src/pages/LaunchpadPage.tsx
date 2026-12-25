import React, { useEffect, useRef, useState } from 'react';
import { Play, RotateCcw, Square, ExternalLink, FolderGit2, AlertTriangle, Copy, Check } from 'lucide-react';
import { api, ComfyInstance, ExternalEngine } from '../api/client';
import { Modal } from '../components/Modal';

interface Props {
  runtime: any;
  activeInstance: ComfyInstance | null;
  onRefresh: () => void;
  onOpenSetup: () => void;
}

export const LaunchpadPage: React.FC<Props> = ({ runtime, activeInstance, onRefresh, onOpenSetup }) => {
  const [busy, setBusy] = useState(false);
  const [target, setTarget] = useState<ExternalEngine | null>(null);
  const [err, setErr] = useState('');
  const [copied, setCopied] = useState(false);
  const termRef = useRef<HTMLDivElement>(null);

  const comfy = runtime?.comfy || {};
  const gpu = runtime?.gpu || {};
  const disk = runtime?.disk || {};
  const logs: string[] = comfy.logs || [];

  useEffect(() => {
    if (termRef.current) {
      termRef.current.scrollTop = termRef.current.scrollHeight;
    }
  }, [logs.length, logs.at(-1)]);

  const runAction = async (fn: () => Promise<any>) => {
    setBusy(true);
    setErr('');
    try {
      const res = await fn();
      if (res && res.success === false) {
        setErr(res.error || 'Action failed.');
      }
      await onRefresh();
    } catch (e: any) {
      setErr(String(e?.message || 'Request failed'));
    } finally {
      setBusy(false);
    }
  };

  const openWebUi = () => {
    const url = 'http://127.0.0.1:8188';
    if (window.comfio?.openExternal) {
      window.comfio.openExternal(url);
    } else {
      window.open(url, '_blank', 'noreferrer');
    }
  };

  const stopEngine = () => runAction(async () => {
    if (!comfy.external) return api.runtimeStop();
    const engine = await api.externalEngine();
    if (engine.success) setTarget(engine);
    return engine;
  });

  if (!activeInstance && !comfy.running && !target) {
    return (
      <div className="card" style={{ textAlign: 'center', padding: 48, display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 12 }}>
        <AlertTriangle size={28} style={{ color: 'var(--amber)' }} />
        <h2 style={{ margin: 0 }}>No ComfyUI Build Connected</h2>
        <div className="muted" style={{ maxWidth: 460 }}>
          Choose the ComfyUI folder and Python runtime in Setup & Drives.
        </div>
        <button className="btn btn-primary" onClick={onOpenSetup}>
          <FolderGit2 size={14} /> Open Setup & Drives
        </button>
      </div>
    );
  }

  return (
    <div className="fill-page">
      <div className="card" style={{ flexShrink: 0, padding: '14px 16px' }}>
        <div className="card-hdr" style={{ marginBottom: 10 }}>
          <div>
            <h2>{activeInstance?.name ?? 'ComfyUI'} Launchpad</h2>
            {activeInstance && <div className="muted">Selected build: <span className="mono">{activeInstance.root_path}</span></div>}
          </div>
          <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
            {!comfy.running && activeInstance && <>
              <button className="btn btn-primary" disabled={busy || !runtime} onClick={() => runAction(() => api.runtimeStart(true))}>
                <Play size={14} /> {busy ? 'Working...' : 'Start with SageAttention'}
              </button>
              <button className="btn" disabled={busy || !runtime} onClick={() => runAction(() => api.runtimeStart(false))}>Start standard</button>
            </>}
            {comfy.managed && <button className="btn" disabled={busy} onClick={() => runAction(() => api.runtimeRestart())}><RotateCcw size={14} /> Restart</button>}
            {comfy.running && <button className="btn btn-stop" disabled={busy} onClick={stopEngine}>
              <Square size={14} /> {busy ? 'Working…' : comfy.external ? 'Stop external engine' : 'Stop'}
            </button>}
            <button className="btn btn-emerald" disabled={!comfy.port_online} onClick={openWebUi}>
              <ExternalLink size={14} /> Open ComfyUI
            </button>
          </div>
        </div>

        {err && (
          <div className="error-box" role="alert">
            {err}
          </div>
        )}

        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(3, minmax(0, 1fr))', gap: 10 }}>
          <div className="card" style={{ background: 'var(--panel-subtle)', boxShadow: 'none', padding: '10px 14px' }}>
            <div className="muted">GPU</div>
            <strong style={{ fontSize: 13 }}>{gpu.name || 'Checking...'}</strong>
            <div className="muted mono">{gpu.vram_gb || 0} GB VRAM</div>
          </div>
          <div className="card" style={{ background: 'var(--panel-subtle)', boxShadow: 'none', padding: '10px 14px' }}>
            <div className="muted">Primary Model Drive</div>
            <strong style={{ fontSize: 13 }}>{runtime?.primary?.name || 'ComfyUI Models'}</strong>
            <div className="muted mono">{disk.drive} · {disk.free_gb || 0} GB free</div>
          </div>
          <div className="card" style={{ background: 'var(--panel-subtle)', boxShadow: 'none', padding: '10px 14px' }}>
            <div className="muted">Engine Status</div>
            <strong style={{ fontSize: 13, color: comfy.running ? 'var(--emerald)' : 'var(--text-main)' }}>
              {!runtime ? 'Unavailable' : comfy.managed && !comfy.port_online ? 'Starting…' : comfy.running ? `Running (${comfy.mode})` : 'Stopped'}
            </strong>
            <div className="muted mono">{comfy.yaml_dirty ? 'Restart needed for YAML sync' : comfy.external ? 'Managed outside ComfiO' : comfy.port_online ? 'Port 8188 online' : 'Port 8188 standby'}</div>
          </div>
        </div>
      </div>

      {/* Console card stretches cleanly to bottom of viewport with internal scroll only */}
      <div className="card terminal-card">
        <div className="card-hdr" style={{ marginBottom: 10, flexShrink: 0 }}>
          <h2>Live Console</h2>
          <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
            <span className="muted mono">{logs.length} lines</span>
            <button
              className="btn btn-sm"
              disabled={logs.length === 0}
              onClick={async () => {
                try { await navigator.clipboard.writeText(logs.join('\n')); } catch { setErr('Could not copy logs.'); return; }
                setCopied(true);
                setTimeout(() => setCopied(false), 1200);
              }}
            >
              {copied ? <Check size={12} /> : <Copy size={12} />} {copied ? 'Copied' : 'Copy'}
            </button>
          </div>
        </div>
        <div ref={termRef} className="terminal-fill">
          {comfy.external ? '[ComfiO] External ComfyUI is running on port 8188. Live logs are available in its original terminal.'
            : logs.length ? logs.join('\n') : `[ComfiO] "${activeInstance?.name ?? 'ComfyUI'}" ready. Click Start above to launch ComfyUI and stream logs here.`}
        </div>
      </div>
      {target && <Modal label="Stop external engine" onClose={() => setTarget(null)}>
        <div className="modal-card">
          <h2 style={{ margin: 0 }}>Stop external ComfyUI?</h2>
          <div className="muted">Port 8188 · PID {target.pid}</div>
          <div className="mono">{target.folder}</div>
          <div>This will end the ComfyUI process, interrupt active renders and clear its queue. Save your workflow first.</div>
          <div className="action-row" style={{ justifyContent: 'flex-end' }}>
            <button className="btn" onClick={() => setTarget(null)}>Cancel</button>
            <button className="btn btn-stop" disabled={busy} onClick={() => {
              setTarget(null);
              runAction(() => api.stopExternal(target.engine_id));
            }}><Square size={14} /> Stop engine</button>
          </div>
        </div>
      </Modal>}
    </div>
  );
};
