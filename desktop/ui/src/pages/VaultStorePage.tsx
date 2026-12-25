import React, { useEffect, useMemo, useState } from 'react';
import { ArrowLeft, CheckCircle2, Copy, Lock, Search, Sparkles } from 'lucide-react';
import { api, UserProfile, WorkflowItem } from '../api/client';
import { VaultCover } from '../components/VaultCover';

interface Props {
  workflows: WorkflowItem[];
  initialId?: string;
  configured: boolean;
  loading: boolean;
  onSetup: () => void;
  user: UserProfile | null;
  onRefresh: () => void;
  onOpenAuth: () => void;
  onNavigateModels: () => void;
}

export const VaultStorePage: React.FC<Props> = ({ workflows, user, onRefresh, onOpenAuth, initialId, configured, onSetup, onNavigateModels, loading }) => {
  const [mode, setMode] = useState<'task' | 'model'>('task');
  const [cat, setCat] = useState('ALL');
  const [sub, setSub] = useState('ALL');
  const [tier, setTier] = useState<'ALL' | 'free' | 'vip'>('ALL');
  const [search, setSearch] = useState('');
  const [selectedId, setSelectedId] = useState(initialId);
  const selected = workflows.find(w => w.id === selectedId);
  const [installError, setInstallError] = useState(false);
  const [modelsCheck, setModelsCheck] = useState<any>(null);
  const [installMsg, setInstallMsg] = useState('');
  const [busy, setBusy] = useState(false);

  const canVip = Boolean(user && (user.role === 'admin' ||
    (user.tier === 'vip' && (!user.vip_expires_at || user.vip_expires_at > Date.now()))));
  const [filterError, setFilterError] = useState('');

  const tierFiltered = useMemo(() => {
    return workflows.filter((w) => {
      if (tier === 'free' && w.tier !== 'free' && w.tier !== 'standard') return false;
      if (tier === 'vip' && !['vip', 'xxx'].includes(w.tier)) return false;
      return true;
    });
  }, [workflows, tier]);

  const topBuckets = useMemo(() => {
    const map = new Map<string, number>();
    tierFiltered.forEach((w) => {
      const key = mode === 'task' ? w.category_name : w.model_family || 'Other';
      map.set(key, (map.get(key) || 0) + 1);
    });
    return [...map.entries()].sort((a, b) => b[1] - a[1]);
  }, [tierFiltered, mode]);

  const subBuckets = useMemo(() => {
    if (cat === 'ALL') return [];
    const map = new Map<string, number>();
    tierFiltered.forEach((w) => {
      const parent = mode === 'task' ? w.category_name : w.model_family || 'Other';
      const child = mode === 'task' ? w.subcategory_name : w.model_subfamily;
      if (parent === cat && child) map.set(child, (map.get(child) || 0) + 1);
    });
    return [...map.entries()].sort((a, b) => b[1] - a[1]);
  }, [tierFiltered, mode, cat]);

  const visible = useMemo(() => {
    const q = search.trim().toLowerCase();
    return tierFiltered.filter((w) => {
      const parent = mode === 'task' ? w.category_name : w.model_family || 'Other';
      const child = mode === 'task' ? w.subcategory_name : w.model_subfamily;
      if (cat !== 'ALL' && parent !== cat) return false;
      if (sub !== 'ALL' && child !== sub) return false;
      if (q) {
        const hay = `${w.name} ${w.description} ${w.model_family} ${(w.latest_models || []).join(' ')}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });
  }, [tierFiltered, mode, cat, sub, search]);

  useEffect(() => {
    let current = true;
    setModelsCheck(null);
    if (selected) api.inspectModels(selected).then(result => {
      if (current) setModelsCheck(result);
    });
    return () => { current = false; };
  }, [selected]);

  useEffect(() => {
    setInstallMsg('');
    setInstallError(false);
    document.querySelector('main')?.scrollTo(0, 0);
  }, [selectedId]);

  useEffect(() => { setCat('ALL'); setSub('ALL'); }, [tier]);

  const handleInstall = async () => {
    if (!selected) return;
    if (selected.locked) {
      onOpenAuth();
      return;
    }
    if (!configured) return onSetup();
    setInstallError(false);
    setBusy(true);
    setInstallMsg('Installing workflow…');
    try {
      const res = await api.installWorkflow(selected);
      if (res.success) {
        const bk = res.backed_up?.length ? ` (archived ${res.backed_up.length} old version)` : '';
        setInstallMsg(`Installed ${res.version}${bk}.`);
        onRefresh();
      } else {
        setInstallError(true);
        setInstallMsg(res.error || 'Install failed.');
      }
    } finally {
      setBusy(false);
    }
  };

  if (selected) {
    return (
      <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
        <div className="card" style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 8, padding: '10px 14px' }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
            <button className="btn btn-sm" disabled={busy} onClick={() => setSelectedId(undefined)}><ArrowLeft size={14} /> Back to Vault</button>
            <span className="muted mono">{selected.category_name} · {selected.model_family}</span>
          </div>
          <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
            {installMsg && <span className="muted" style={{ color: installError ? 'var(--danger)' : 'var(--emerald)' }} role="status">{installMsg}</span>}
            <span className="badge">{selected.current_version}</span>
            <button className="btn btn-primary btn-sm" onClick={handleInstall} disabled={busy}>
              {selected.locked ? 'Sign In / Redeem VIP Key' : !configured ? 'Connect ComfyUI' : selected.install_status === 'update' ? `Update -> ${selected.current_version}` : selected.install_status === 'installed' ? `Reinstall ${selected.current_version}` : `Install ${selected.current_version}`}
            </button>
          </div>
        </div>

        <div style={{ display: 'grid', gridTemplateColumns: 'minmax(0, 1.15fr) minmax(300px, 0.85fr)', gap: 12, alignItems: 'start' }}>
          <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
            <div className="card" style={{ padding: 0, overflow: 'hidden' }}>
              <div style={{ position: 'relative', aspectRatio: '16 / 9', maxHeight: 360, background: 'var(--bg-recessed)' }}>
                <VaultCover
                  workflowId={selected.id}
                  name={selected.name}
                  modelFamily={selected.model_family}
                  hasCover={selected.has_cover}
                  lazy={false}
                />
                <div style={{ position: 'absolute', inset: 'auto 0 0 0', padding: '28px 18px 14px', background: 'linear-gradient(transparent, rgba(8,9,11,0.9))' }}>
                  <h2 style={{ margin: 0, color: '#fff' }}>{selected.name}</h2>
                  <div style={{ fontSize: 12, color: 'rgba(255,255,255,0.8)', marginTop: 2 }}>{selected.model_family} · {selected.min_vram_gb}GB+ VRAM</div>
                </div>
              </div>
            </div>

            <div className="card">
              <h4 style={{ margin: '0 0 6px', fontSize: 11, textTransform: 'uppercase', color: 'var(--text-dim)' }}>What's New</h4>
              <p style={{ margin: 0, fontSize: 13, lineHeight: 1.55 }}>{selected.latest_changelog || selected.description || 'Verified ComfiO workflow.'}</p>
              {selected.latest_guide_md && (
                <>
                  <h4 style={{ margin: '14px 0 6px', fontSize: 11, textTransform: 'uppercase', color: 'var(--text-dim)' }}>Publish Guide</h4>
                  <pre style={{ margin: 0, whiteSpace: 'pre-wrap', fontFamily: 'inherit', fontSize: 12.5, background: 'var(--bg-recessed)', padding: 12, borderRadius: 8 }}>{selected.latest_guide_md}</pre>
                </>
              )}
            </div>
          </div>

          <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
            {selected.recommended_settings && <section className="card"><strong>Recommended settings</strong><p>{selected.recommended_settings}</p></section>}
            {selected.sample_prompt && (
              <div className="card">
                <div className="card-hdr" style={{ marginBottom: 6 }}>
                  <span className="muted" style={{ fontWeight: 700 }}>SAMPLE PROMPT</span>
                  <button className="btn btn-sm" onClick={() => navigator.clipboard.writeText(selected.sample_prompt)}><Copy size={12} /> Copy</button>
                </div>
                <pre className="mono" style={{ margin: 0, fontSize: 11.5, whiteSpace: 'pre-wrap', color: 'var(--text-secondary)' }}>{selected.sample_prompt}</pre>
              </div>
            )}

            <div className="card">
              <h4 style={{ margin: '0 0 8px', fontSize: 11, textTransform: 'uppercase', color: 'var(--text-dim)' }}>Required models</h4>
              {modelsCheck?.error ? <div role="alert">{modelsCheck.error}</div> : !modelsCheck ? (
                <div className="muted">Scanning connected drives...</div>
              ) : (
                <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
                  {(modelsCheck.ready || []).map((r: any) => (
                    <div key={r.filename} style={{ display: 'flex', justifyContent: 'space-between', fontSize: 12, padding: '6px 8px', borderRadius: 8, background: 'var(--emerald-soft)' }}>
                      <span className="mono">{r.filename}</span>
                      <span style={{ color: 'var(--emerald)', fontWeight: 700 }}><CheckCircle2 size={12} /> {r.location_name}</span>
                    </div>
                  ))}
                  {[...(modelsCheck.in_catalog || []), ...(modelsCheck.unknown || [])].map((m: any) => (
                    <div key={m.filename} style={{ display: 'flex', justifyContent: 'space-between', fontSize: 12, padding: '6px 8px', borderRadius: 8, background: 'var(--bg-recessed)' }}>
                      <span className="mono">{m.filename}</span>
                      <span className="muted">{m.folder}/ (Missing)</span>
                    </div>
                  ))}
                  {!!modelsCheck.unknown?.length && <button className="btn btn-sm" onClick={onNavigateModels}>Open model downloads</button>}
                  {modelsCheck.ready?.length === 0 && modelsCheck.in_catalog?.length === 0 && modelsCheck.unknown?.length === 0 && (
                    <div className="muted">No external model files listed.</div>
                  )}
                </div>
              )}
            </div>

            {selected.versions?.length > 0 && (
              <div className="card">
                <h4 style={{ margin: '0 0 8px', fontSize: 11, textTransform: 'uppercase', color: 'var(--text-dim)' }}>Version History</h4>
                <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
                  {[...selected.versions].reverse().map((v) => (
                    <div key={v.version} style={{ fontSize: 12, display: 'flex', gap: 8 }}>
                      <span className="badge">{v.version}</span>
                      <span className="muted">{v.released_at}</span>
                      <span>{v.changelog}</span>
                    </div>
                  ))}
                </div>
              </div>
            )}
          </div>
        </div>
      </div>
    );
  }

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
      <div className="card">
        <div className="card-hdr">
          <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
            <div className="pills-row">
              <button className={`cat-pill ${mode === 'task' ? 'active' : ''}`} onClick={() => { setMode('task'); setCat('ALL'); setSub('ALL'); }}>By Task</button>
              <button className={`cat-pill ${mode === 'model' ? 'active' : ''}`} onClick={() => { setMode('model'); setCat('ALL'); setSub('ALL'); }}>By Model</button>
            </div>
            <div className="pills-row">
              <button className={`cat-pill ${tier === 'ALL' ? 'active' : ''}`} onClick={() => setTier('ALL')}>All Tiers</button>
              <button className={`cat-pill ${tier === 'free' ? 'active' : ''}`} onClick={() => setTier('free')}>Free</button>
              <button className={`cat-pill ${tier === 'vip' ? 'active' : ''}`} onClick={() => setTier('vip')}>VIP</button>
              {canVip && (
                <button className={`cat-pill ${user?.adult_opt_in ? 'active' : ''}`} disabled={loading || busy} onClick={async () => {
                  setBusy(true);
                  const res = await api.adultToggle(!user?.adult_opt_in);
                  setFilterError(res.error || '');
                  if (res.success) await onRefresh();
                  setBusy(false);
                }}>
                  18+: {user?.adult_opt_in ? 'On' : 'Off'}
                </button>
              )}
            </div>
          </div>

          <div className="action-row">
            <span className="muted mono">{visible.length} workflows</span>
            <div style={{ position: 'relative', width: 220 }}>
              <Search size={14} style={{ position: 'absolute', left: 9, top: 10, color: 'var(--text-dim)' }} />
              <input className="input" style={{ paddingLeft: 28 }} value={search} onChange={(e) => setSearch(e.target.value)} placeholder="Search workflows..." />
            </div>
            <button className="btn btn-sm" onClick={onRefresh}>Refresh</button>
          </div>
        </div>

        <div className="pills-row">
          <button className={`cat-pill ${cat === 'ALL' ? 'active' : ''}`} onClick={() => { setCat('ALL'); setSub('ALL'); }}>All ({tierFiltered.length})</button>
          {topBuckets.map(([name, count]) => (
            <button key={name} className={`cat-pill ${cat === name ? 'active' : ''}`} onClick={() => { setCat(name); setSub('ALL'); }}>{name} ({count})</button>
          ))}
        </div>

        {subBuckets.length > 0 && (
          <div className="pills-row" style={{ marginTop: 8 }}>
            <button className={`cat-pill ${sub === 'ALL' ? 'active' : ''}`} onClick={() => setSub('ALL')}>All {cat}</button>
            {subBuckets.map(([sname, count]) => (
              <button key={sname} className={`cat-pill ${sub === sname ? 'active' : ''}`} onClick={() => setSub(sname)}>{sname} ({count})</button>
            ))}
          </div>
        )}
      </div>

      {filterError && <div className="error-box" role="alert">{filterError}</div>}
      {workflows.length === 0 ? (
        <div className="card" style={{ textAlign: 'center', padding: 36 }}>
          <Sparkles size={28} style={{ color: 'var(--accent-bright)', marginBottom: 8 }} />
          <h3 style={{ margin: '4px 0' }}>{loading ? 'Loading workflows…' : 'No workflows available'}</h3>
          <p className="muted" style={{ maxWidth: 460, margin: '6px auto 14px' }}>
            {loading ? '' : user?.role === 'admin' ? 'Publish your first workflow from Admin Studio.' : user ? 'No workflows have been published for this account yet.' : 'Sign in to check your library or redeem a VIP key.'}
          </p>
          {!loading && !user && <button className="btn btn-primary" onClick={onOpenAuth}>Sign in</button>}
        </div>
      ) : !visible.length ? (
        <div className="card empty"><h2>No matching workflows</h2>
          <button className="btn" onClick={() => { setSearch(''); setTier('ALL'); setCat('ALL'); setSub('ALL'); }}>Clear filters</button>
        </div>
      ) : (
        <div className="grid-4">
          {visible.map((w) => (
            <button key={w.id} className="wf-card" onClick={() => setSelectedId(w.id)}>
              <div className="wf-thumb">
                <VaultCover
                  workflowId={w.id}
                  name={w.name}
                  modelFamily={w.model_family}
                  hasCover={w.has_cover}
                />
                <div className="wf-thumb-badges">
                  <span className={`badge ${w.install_status === 'installed' ? 'badge-inst' : ''}`}>
                    {w.install_status === 'installed' ? `✓ ${w.installed_version}` : w.current_version}
                  </span>
                  {w.tier === 'vip' && <span className="badge badge-vip">VIP</span>}
                  {w.tier === 'xxx' && <span className="badge badge-xxx">18+</span>}
                </div>
                {w.locked && <div className="wf-lock"><Lock size={13} /> VIP Required</div>}
              </div>
              <div className="wf-body">
                <div className="wf-title" title={w.name}>{w.name}</div>
                <div className="muted">{w.subcategory_name || w.category_name} · {w.model_family}</div>
                <div className="muted" style={{ display: 'flex', justifyContent: 'space-between', marginTop: 2 }}>
                  <span>{w.latest_models?.length || 0} models · {w.min_vram_gb}GB+</span>
                  <span style={{ color: 'var(--accent-bright)', fontWeight: 600 }}>Open →</span>
                </div>
              </div>
            </button>
          ))}
        </div>
      )}
    </div>
  );
};
