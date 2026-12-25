import { Modal } from '../components/Modal';
import React, { useCallback, useEffect, useRef, useState } from 'react';
import { Film, RefreshCw, X } from 'lucide-react';
import { api } from '../api/client';

export function GalleryPage({ configured, onSetup }: { configured: boolean; onSetup: () => void }) {
  const generation = useRef(0);
  const [query, setQuery] = useState('');
  const [limit, setLimit] = useState(240);
  const [kind, setKind] = useState('all');
  const [source, setSource] = useState<'output' | 'input'>('output');
  const [data, setData] = useState<any>({ items: [], total: 0, folder: '' });
  const [activeItem, setActiveItem] = useState<any>(null);
  const [loading, setLoading] = useState(false);

  const load = useCallback(async () => {
    if (!configured) return;
    const id = ++generation.current;
    setLoading(true);
    try {
      const res = await api.gallery(source, limit);
      if (id === generation.current) setData(res);
    } finally {
      if (id === generation.current) setLoading(false);
    }
  }, [source, configured, limit]);

  useEffect(() => { load(); }, [load]);

  if (!configured) return <div className="card empty"><Film size={30}/><h2>Connect a build to view your media</h2>
    <p>Images and videos come from the active ComfyUI input and output folders.</p>
    <button className="btn btn-primary" onClick={onSetup}>Open Setup & Drives</button></div>;
  const visible = (data.items || []).filter((item: any) =>
    (kind === 'all' || item.kind === kind) && item.rel_path.toLowerCase().includes(query.trim().toLowerCase()));
  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
      <div className="card">
        <div className="card-hdr" style={{ marginBottom: 0 }}>
          <div className="pills-row">
            <button className={`cat-pill ${source === 'output' ? 'active' : ''}`} onClick={() => setSource('output')}>Output Renders</button>
            <button className={`cat-pill ${source === 'input' ? 'active' : ''}`} onClick={() => setSource('input')}>Input Media</button>
          </div>
          <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
            <span className="muted mono">{data.total || 0} items {data.folder ? `· ${data.folder}` : ''}</span>
            <button className="btn btn-sm" onClick={load} disabled={loading}><RefreshCw size={13} /> Refresh</button>
          </div>
        </div>
      </div>

      <div className="action-row">
        <input type="search" className="input grow" placeholder="Filter by filename or folder" aria-label="Filter by filename or folder" value={query} onChange={e => setQuery(e.target.value)}/>
        <select className="input compact" aria-label="Media type" value={kind} onChange={e => setKind(e.target.value)}>
          <option value="all">All media</option><option value="image">Images</option><option value="video">Videos</option>
        </select>
        <span className="muted">{visible.length} of {data.total || 0}</span>
      </div>
      {loading ? <div role="status">Loading media…</div> : data.error ? <div className="error-box">{data.error}</div> :
        data.items?.length && !visible.length ? <div className="card empty">No files match your filters.</div> : !data.items?.length ? (
        <div className="card muted" style={{ textAlign: 'center', padding: 40 }}>No media found in the active ComfyUI {source} folder yet.</div>
      ) : (
        <div className="grid-4">
          {visible.map((it: any) => (
            <button key={it.rel_path} className="wf-card" onClick={() => setActiveItem(it)}>
              <div className="wf-thumb">
                {it.kind === 'video' ? (
                  <div style={{ width: '100%', height: '100%', display: 'flex', flexDirection: 'column', alignItems: 'center', justifyContent: 'center', color: 'var(--accent-bright)', gap: 6 }}>
                    <Film size={24} />
                    <span className="mono" style={{ fontSize: 11 }}>Play Video</span>
                  </div>
                ) : (
                  <img src={`/api/gallery/thumb?source=${source}&path=${encodeURIComponent(it.rel_path)}`} alt={it.name} loading="lazy" />
                )}
              </div>
              <div className="wf-body">
                <div className="wf-title" title={it.name}>{it.name}</div>
                <div className="muted mono" style={{ fontSize: 10.5 }}>{it.kind === 'video' ? 'Video Clip' : 'Image Render'}</div>
              </div>
            </button>
          ))}
        </div>
      )}

      {!!data.items?.length && data.items.length < data.total && <button className="btn" disabled={loading} onClick={() => setLimit(l => l + 240)}>Show more files</button>}
      {activeItem && (
        <Modal label="Media preview" onClose={() => setActiveItem(null)}>
          <div className="modal-card" style={{ maxWidth: 960, maxHeight: '90vh' }} onClick={(e) => e.stopPropagation()}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 12 }}>
              <strong className="mono" style={{ fontSize: 13 }}>{activeItem.rel_path}</strong>
              <button className="btn btn-sm" aria-label="Close preview" onClick={() => setActiveItem(null)}><X size={14} /></button>
            </div>
            <div style={{ display: 'flex', justifyContent: 'center', background: '#07070b', borderRadius: 10, overflow: 'hidden', maxHeight: '76vh' }}>
              {activeItem.kind === 'video' ? (
                <video
                  src={`/api/gallery/file?source=${source}&path=${encodeURIComponent(activeItem.rel_path)}`}
                  controls
                  autoPlay
                  loop
                  style={{ maxWidth: '100%', maxHeight: '75vh' }}
                />
              ) : (
                <img
                  src={`/api/gallery/file?source=${source}&path=${encodeURIComponent(activeItem.rel_path)}`}
                  alt={activeItem.name}
                  style={{ maxWidth: '100%', maxHeight: '75vh', objectFit: 'contain' }}
                />
              )}
            </div>
          </div>
        </Modal>
      )}
    </div>
  );
};
