import React, { useEffect, useRef, useState } from 'react';
import { Download, FileSearch, Search } from 'lucide-react';
import { api } from '../api/client';

export const ModelsPage: React.FC = () => {
  const [query, setQuery] = useState('');
  const [folder, setFolder] = useState('checkpoints');
  const [hfRes, setHfRes] = useState<any[]>([]);
  const [queue, setQueue] = useState<any[]>([]);
  const [customUrl, setCustomUrl] = useState('');
  const [scanResult, setScanResult] = useState<any>(null);

  const [message, setMessage] = useState('');
  const [searching, setSearching] = useState(false);
  const [adding, setAdding] = useState(false);
  const searchId = useRef(0);
  const scanId = useRef(0);

  const search = async (term: string, destination: string) => {
    const id = ++searchId.current;
    setHfRes([]);
    setMessage('');
    if (!term.trim()) { setSearching(false); return; }
    setSearching(true);
    const result = await api.hfSearch(term.trim(), destination);
    if (id !== searchId.current) return;
    setSearching(false);
    setHfRes(result.results || []);
    setMessage(result.error || (result.results?.length ? '' : 'No matching model files. Try a model family or a direct URL.'));
  };

  const enqueue = async (url: string, filename?: string) => {
    setAdding(true);
    const result = await api.downloadModel(url.trim(), folder, filename);
    setAdding(false);
    if (!result.success) return setMessage(result.error || 'Could not queue download.');
    setMessage('Added to download queue.');
    if (!filename) setCustomUrl('');
    loadQueue();
  };

  const loadQueue = () => api.dlQueue().then((r) => setQueue(r.items || []));
  useEffect(() => {
    loadQueue();
    const id = setInterval(loadQueue, 2000);
    return () => clearInterval(id);
  }, []);

  const handleJsonPick = async (file: File | undefined) => {
    if (!file) return;
    const id = ++scanId.current;
    setScanResult(null);
    const txt = await file.text().catch(() => '');
    const res = await api.scanJson(file.name, txt);
    if (id === scanId.current) setScanResult({ name: file.name, ...res });
  };

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
      <div className="card">
        <div className="card-hdr">
          <div>
            <h2>Workflow scanner</h2>
            <div className="muted">Check a ComfyUI JSON file against your connected model drives.</div>
          </div>
          <label className="btn btn-primary" style={{ cursor: 'pointer' }}>
            <FileSearch size={14} /> Choose JSON File
            <input type="file" accept=".json" className="hidden-file" onChange={(e) => { handleJsonPick(e.target.files?.[0]); e.target.value = ''; }} />
          </label>
        </div>

        {scanResult?.error && <div role="alert" className="error-box">{scanResult.error}</div>}
        {scanResult?.success && (
          <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
            <div className="muted">
              File: <strong className="mono">{scanResult.name}</strong> · Detected engine: <strong>{scanResult.model_family}</strong> · {scanResult.meta?.node_count} nodes
            </div>
            {!scanResult.meta?.models?.length && <span>No model references found.</span>}
            {(scanResult.scan?.ready || []).map((r: any) => (
              <div key={r.filename} style={{ fontSize: 12, padding: '7px 10px', borderRadius: 8, background: 'var(--emerald-soft)' }}>
                <span className="mono">{r.filename}</span> — Ready ({r.location_name})
              </div>
            ))}
            {(scanResult.scan?.unknown || []).map((m: any) => (
              <div key={m.filename} style={{ fontSize: 12, padding: '7px 10px', borderRadius: 8, background: 'var(--panel-subtle)', border: '1px solid var(--border)', display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                <span className="mono">{m.filename} ({m.folder}/)</span>
                <button className="btn btn-sm" onClick={async () => { setQuery(m.filename); setFolder(m.folder); search(m.filename, m.folder); }}>Find model</button>
              </div>
            ))}
          </div>
        )}
      </div>

      <div className="card">
        <div className="card-hdr"><h2>Model downloads</h2></div>
        <div style={{ display: 'flex', gap: 8, marginBottom: 10 }}>
          <input className="input mono" placeholder="Direct URL (https://huggingface.co/.../resolve/main/model.safetensors)" aria-label="Direct model URL" onKeyDown={e => e.key === 'Enter' && !adding && customUrl.trim() && enqueue(customUrl)} value={customUrl} onChange={(e) => setCustomUrl(e.target.value)} />
          <select className="input" style={{ width: 170 }} aria-label="Model folder" value={folder} onChange={(e) => setFolder(e.target.value)}>
            {['checkpoints', 'diffusion_models', 'loras', 'vae', 'text_encoders', 'controlnet', 'upscale_models', 'unet', 'clip', 'clip_vision', 'embeddings', 'ipadapter'].map((f) => <option key={f} value={f}>{f}</option>)}
          </select>
          <button className="btn btn-primary" disabled={adding || !customUrl.trim()} onClick={() => enqueue(customUrl)}><Download size={14} /> Queue</button>
        </div>

        <div style={{ display: 'flex', gap: 8 }}>
          <input className="input" placeholder="Search Hugging Face by model or filename" value={query} onKeyDown={e => e.key === 'Enter' && search(query, folder)} onChange={(e) => { searchId.current++; setSearching(false); setQuery(e.target.value); setHfRes([]); setMessage(''); }} />
          <button className="btn" disabled={searching || !query.trim()} onClick={() => search(query, folder)}><Search size={14} /> {searching ? 'Searching…' : 'Search'}</button>
        </div>

        {message && <p role="status">{message}</p>}
        {hfRes.length > 0 && (
          <div style={{ display: 'flex', flexDirection: 'column', gap: 6, marginTop: 10 }}>
            {hfRes.map((r) => (
              <div key={r.url} style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', fontSize: 12, padding: '7px 10px', borderRadius: 8, background: 'var(--panel-subtle)', border: '1px solid var(--border)' }}>
                <span className="mono">{r.repo} / {r.path}</span>
                <button className="btn btn-sm btn-primary" disabled={adding} onClick={() => enqueue(r.url, r.filename)}>Download</button>
              </div>
            ))}
          </div>
        )}
      </div>

      {queue.length > 0 && (
        <div className="card">
          <div className="card-hdr"><h2>Download Queue ({queue.length})</h2></div>
          <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
            {queue.map((q) => (
              <div key={q.key} style={{ fontSize: 12, padding: '9px 12px', borderRadius: 9, background: 'var(--panel-subtle)', border: '1px solid var(--border)' }}>
                <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: 5 }}>
                  <strong className="mono">{q.filename}</strong>
                  <span className="mono">{q.status} ({q.progress}%)</span>
                </div>
                <div style={{ height: 5, borderRadius: 99, background: 'var(--control-bg)', overflow: 'hidden' }}>
                  <div style={{ width: `${Math.min(100, Math.max(0, Number(q.progress) || 0))}%`, height: '100%', background: 'var(--accent)' }} />
                </div>
                {q.detail && <div className="muted" style={{ marginTop: 4 }}>{q.detail}</div>}
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
};
