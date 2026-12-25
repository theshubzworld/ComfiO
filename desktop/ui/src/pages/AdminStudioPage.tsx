import React, { useEffect, useState } from 'react';
import { UploadCloud, Users, KeyRound, Megaphone, Copy, Sparkles, Check } from 'lucide-react';
import { api, WorkflowItem } from '../api/client';

interface Props {
  workflows: WorkflowItem[];
  onRefresh: () => Promise<void>;
}

const CATEGORIES = [
  { id: 'image-generation', name: 'Image Generation' },
  { id: 'video-generation', name: 'Video Generation' },
  { id: 'character-consistency', name: 'Character Consistency' },
  { id: 'editing-relit', name: 'Editing & Relighting' },
  { id: 'upscale-detail', name: 'Upscale & Detail' },
  { id: 'audio-lipsync', name: 'Audio & LipSync' },
];

const MODEL_FAMILIES = ['Flux', 'Wan', 'Qwen', 'Z-Image', 'LTX', 'SDXL', 'SD1.5', 'Hunyuan', 'Kling / Utility', 'Other'];

function bumpVersion(ver: string): string {
  const m = /^v?(\d+)\.(\d+)$/.exec((ver || 'v1.0').trim());
  if (!m) return 'v1.1';
  return `v${m[1]}.${Number(m[2]) + 1}`;
}

async function fileToWebpDataUrl(file: File): Promise<string> {
  const rawUrl = URL.createObjectURL(file);
  try {
    const img = await new Promise<HTMLImageElement>((resolve, reject) => {
      const el = new Image();
      el.onload = () => resolve(el);
      el.onerror = reject;
      el.src = rawUrl;
    });
    const canvas = document.createElement('canvas');
    canvas.width = img.naturalWidth || 1280;
    canvas.height = img.naturalHeight || 720;
    const ctx = canvas.getContext('2d');
    if (!ctx) throw new Error('Canvas unavailable');
    ctx.drawImage(img, 0, 0, canvas.width, canvas.height);
    return canvas.toDataURL('image/webp', 0.9);
  } finally {
    URL.revokeObjectURL(rawUrl);
  }
}

export const AdminStudioPage: React.FC<Props> = ({ workflows, onRefresh }) => {
  const [fileRevision, setFileRevision] = useState(0);
  const [tab, setTab] = useState<'publish' | 'users' | 'keys' | 'announce'>('publish');
  const [overview, setOverview] = useState<any>({});
  const [users, setUsers] = useState<any[]>([]);
  const [keys, setKeys] = useState<any[]>([]);
  const [anns, setAnns] = useState<any[]>([]);
  const [notice, setNotice] = useState('');

  // Publish state
  const [wfSearch, setWfSearch] = useState('');
  const [id, setId] = useState('');
  const [name, setName] = useState('');
  const [catId, setCatId] = useState('image-generation');
  const [modelFamily, setModelFamily] = useState('Flux');
  const [modelSubfamily, setModelSubfamily] = useState('');
  const [tier, setTier] = useState<'free' | 'vip' | 'xxx'>('free');
  const [minVram, setMinVram] = useState(8);
  const [version, setVersion] = useState('v1.0');
  const [changelog, setChangelog] = useState('Initial ComfiO release');
  const [description, setDescription] = useState('');
  const [samplePrompt, setSamplePrompt] = useState('');
  const [recSettings, setRecSettings] = useState('');
  const [guideMd, setGuideMd] = useState('');
  const [jsonContent, setJsonContent] = useState('');
  const [coverB64, setCoverB64] = useState('');
  const [busy, setBusy] = useState(false);

  // Keys generator
  const [keyCount, setKeyCount] = useState(5);
  const [keyDays, setKeyDays] = useState(365);
  const [keyAdult, setKeyAdult] = useState(false);
  const [copiedCode, setCopiedCode] = useState('');

  // Announcement state
  const [annBadge, setAnnBadge] = useState('NEW');
  const [annTitle, setAnnTitle] = useState('');
  const [annBody, setAnnBody] = useState('');
  const [annCtaLabel, setAnnCtaLabel] = useState('');
  const [annCtaUrl, setAnnCtaUrl] = useState('');

  const loadAdmin = async () => {
    const [ov, us, ks, mf] = await Promise.all([api.adminOverview(), api.adminUsers(), api.adminKeys(), api.manifest()]);
    if (ov.success) setOverview(ov);
    if (us.success) setUsers(us.users || []);
    if (ks.success) setKeys(ks.keys || []);
    if (mf.success) setAnns(mf.announcements || []);
  };

  useEffect(() => {
    loadAdmin();
  }, []);

  const pickExisting = (w: WorkflowItem) => {
    setFileRevision(v => v + 1);
    setJsonContent('');
    setId(w.id);
    setName(w.name);
    setCatId(w.category_id || 'image-generation');
    setModelFamily(w.model_family || 'Other');
    setModelSubfamily(w.model_subfamily || '');
    setTier((w.tier as any) || 'free');
    setMinVram(w.min_vram_gb || 8);
    setVersion(bumpVersion(w.current_version));
    setDescription(w.description || '');
    setSamplePrompt(w.sample_prompt || '');
    setRecSettings(w.recommended_settings || '');
    setGuideMd(w.latest_guide_md || '');
    setChangelog('Updated workflow nodes & model compatibility');
    setCoverB64('');
    setNotice(`Loaded "${w.name}" (${w.current_version} -> ${bumpVersion(w.current_version)}). Drop updated .json below.`);
  };

  const handleJsonFile = async (file: File) => {
    const text = await file.text();
    setJsonContent('');
    const stem = file.name.replace(/\.json$/i, '');
    if (!id) setId(stem.toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, ''));
    if (!name) setName(stem);
    const scanned = await api.scanJson(name || stem, text);
    if (scanned.success && scanned.model_family) {
      setJsonContent(text);
      setModelFamily(scanned.model_family);
      setModelSubfamily(scanned.model_subfamily || '');
      setNotice(`Scanned ${scanned.meta?.node_count || 0} nodes · Detected ${scanned.model_family} (${scanned.meta?.models?.length || 0} models).`);
    } else setNotice(scanned.error || 'Invalid file.');
  };

  const handleCoverFile = async (file: File) => {
    setCoverB64('');
    try {
      setCoverB64(await fileToWebpDataUrl(file));
      setNotice('WebP cover ready to publish.');
    } catch { setNotice('Could not read this image. Choose another cover.'); }
  };

  const publish = async () => {
    if (!id.trim() || !jsonContent.trim()) {
      setNotice('Workflow ID and .json file content are required.');
      return;
    }
    setBusy(true);
    setNotice('');
    try {
      const cat = CATEGORIES.find((c) => c.id === catId) || CATEGORIES[0];
      const res = await api.adminPublish({
        id: id.trim().toLowerCase(),
        name: name.trim() || id.trim(),
        category_id: cat.id,
        category_name: cat.name,
        model_family: modelFamily,
        model_subfamily: modelSubfamily,
        tier,
        min_vram_gb: Number(minVram) || 8,
        version: version.trim() || 'v1.0',
        changelog,
        description,
        sample_prompt: samplePrompt,
        recommended_settings: recSettings,
        guide_md: guideMd,
        json_content: jsonContent,
        cover_webp_base64: coverB64 || undefined,
      });
      if (res.success) {
        setNotice(`Published ${res.id} (${res.version}) privately to Vault!`);
        await Promise.all([loadAdmin(), onRefresh()]);
      } else {
        setNotice(res.error || 'Publish failed.');
      }
    } finally {
      setBusy(false);
    }
  };

  const filteredExisting = workflows.filter((w) => !wfSearch.trim() || w.name.toLowerCase().includes(wfSearch.toLowerCase()) || w.id.includes(wfSearch.toLowerCase())).slice(0, 12);

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
      <div className="card">
        <div className="card-hdr">
          <div>
            <h2>Vault management</h2>
            <div className="muted">Publish workflows and manage members, keys and announcements.</div>
          </div>
          <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
            <span className="chip-pill">Users: <b className="mono">{overview.users_total ?? '—'}</b></span>
            <span className="chip-pill vip">VIP: <b className="mono">{overview.users_vip ?? '—'}</b></span>
            <span className="chip-pill ok">Workflows: <b className="mono">{overview.workflows_total ?? workflows.length}</b></span>
            <span className="chip-pill">Unused Keys: <b className="mono">{overview.unused_keys ?? '—'}</b></span>
          </div>
        </div>

        <div className="pills-row">
          <button className={`cat-pill ${tab === 'publish' ? 'active' : ''}`} onClick={() => setTab('publish')}><UploadCloud size={12} style={{ verticalAlign: -2, marginRight: 5 }} />Publish Workflow</button>
          <button className={`cat-pill ${tab === 'users' ? 'active' : ''}`} onClick={() => setTab('users')}><Users size={12} style={{ verticalAlign: -2, marginRight: 5 }} />Users & Tiers ({users.length})</button>
          <button className={`cat-pill ${tab === 'keys' ? 'active' : ''}`} onClick={() => setTab('keys')}><KeyRound size={12} style={{ verticalAlign: -2, marginRight: 5 }} />VIP Keys ({keys.length})</button>
          <button className={`cat-pill ${tab === 'announce' ? 'active' : ''}`} onClick={() => setTab('announce')}><Megaphone size={12} style={{ verticalAlign: -2, marginRight: 5 }} />Announcements</button>
        </div>
        {notice && <div style={{ marginTop: 10, padding: '8px 12px', borderRadius: 8, background: 'var(--accent-soft)', color: 'var(--accent-bright)', fontSize: 12 }}>{notice}</div>}
      </div>

      {tab === 'publish' && (
        <div className="publish-grid">
          <div className="card" style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
            <div style={{ fontWeight: 700, fontSize: 13 }}>Update Existing or Create New</div>
            <input className="input" placeholder="Filter workflows..." value={wfSearch} onChange={(e) => setWfSearch(e.target.value)} />
            <button className="btn btn-sm" onClick={() => { setFileRevision(v => v + 1); setId(''); setName(''); setVersion('v1.0');
              setCatId('image-generation'); setModelFamily('Flux'); setModelSubfamily(''); setTier('free');
              setMinVram(8); setChangelog('Initial ComfiO release'); setDescription(''); setSamplePrompt(''); setRecSettings(''); setGuideMd(''); setJsonContent(''); setCoverB64(''); setNotice('Ready to publish a brand new workflow.'); }}>
              <Sparkles size={13} /> New workflow
            </button>
            <div style={{ display: 'grid', gap: 6, maxHeight: 440, overflowY: 'auto' }}>
              {filteredExisting.map((w) => (
                <button
                  key={w.id}
                  onClick={() => pickExisting(w)}
                  style={{
                    textAlign: 'left',
                    padding: '8px 10px',
                    borderRadius: 9,
                    border: `1px solid ${id === w.id ? 'var(--accent)' : 'var(--border)'}`,
                    background: id === w.id ? 'var(--accent-soft)' : 'var(--bg-recessed)',
                    color: 'var(--text-main)',
                    cursor: 'pointer',
                  }}
                >
                  <div style={{ fontSize: 12.5, fontWeight: 700, whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }}>{w.name}</div>
                  <div className="muted mono" style={{ fontSize: 10.5 }}>{w.current_version} · {w.tier.toUpperCase()} · {w.model_family}</div>
                </button>
              ))}
            </div>
          </div>

          <div className="card" style={{ display: 'grid', gap: 10 }}>
            <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr 110px', gap: 10 }}>
              <div>
                <div className="muted" style={{ marginBottom: 4 }}>Workflow Slug ID</div>
                <input className="input mono" value={id} onChange={(e) => setId(e.target.value)} placeholder="flux-portrait-pro" />
              </div>
              <div>
                <div className="muted" style={{ marginBottom: 4 }}>Display Title</div>
                <input className="input" value={name} onChange={(e) => setName(e.target.value)} placeholder="Flux Portrait Pro" />
              </div>
              <div>
                <div className="muted" style={{ marginBottom: 4 }}>Version</div>
                <input className="input mono" value={version} onChange={(e) => setVersion(e.target.value)} />
              </div>
            </div>

            <div className="form-grid">
              <div>
                <div className="muted" style={{ marginBottom: 4 }}>Category</div>
                <select className="input" value={catId} onChange={(e) => setCatId(e.target.value)}>
                  {CATEGORIES.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
                </select>
              </div>
              <div>
                <div className="muted" style={{ marginBottom: 4 }}>Model Family (auto-detected)</div>
                <select className="input" value={modelFamily} onChange={(e) => setModelFamily(e.target.value)}>
                  {!MODEL_FAMILIES.includes(modelFamily) && <option>{modelFamily}</option>}
                  {MODEL_FAMILIES.map((m) => <option key={m} value={m}>{m}</option>)}
                </select>
              </div>
              <div>
                <div className="muted" style={{ marginBottom: 4 }}>Access Tier</div>
                <select className="input" value={tier} onChange={(e) => setTier(e.target.value as any)}>
                  <option value="free">FREE</option>
                  <option value="vip">VIP</option>
                  <option value="xxx">VIP 18+</option>
                </select>
              </div>
              <div>
                <div className="muted" style={{ marginBottom: 4 }}>VRAM (GB)</div>
                <input className="input mono" type="number" value={minVram} onChange={(e) => setMinVram(Number(e.target.value))} />
              </div>
            </div>

            <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 10 }}>
              <label style={{ padding: 12, borderRadius: 10, border: '1px dashed var(--border-strong)', background: 'var(--bg-recessed)', cursor: 'pointer', fontSize: 12 }}>
                <div style={{ fontWeight: 700, marginBottom: 4 }}>Workflow .json Payload {jsonContent ? `(${jsonContent.length} bytes ready)` : ''}</div>
                <input key={fileRevision} type="file" accept=".json,application/json" onChange={(e) => e.target.files?.[0] && handleJsonFile(e.target.files[0])} />
              </label>
              <label style={{ padding: 12, borderRadius: 10, border: '1px dashed var(--border-strong)', background: 'var(--bg-recessed)', cursor: 'pointer', fontSize: 12 }}>
                <div style={{ fontWeight: 700, marginBottom: 4 }}>16:9 Cover Image (WebP/PNG/JPG) {coverB64 ? '— encoded' : ''}</div>
                <input key={fileRevision} type="file" accept="image/*" onChange={(e) => e.target.files?.[0] && handleCoverFile(e.target.files[0])} />
              </label>
            </div>

            <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 10 }}>
              <div>
                <div className="muted" style={{ marginBottom: 4 }}>Changelog (shown in Whats New)</div>
                <input className="input" value={changelog} onChange={(e) => setChangelog(e.target.value)} />
              </div>
              <div>
                <div className="muted" style={{ marginBottom: 4 }}>Recommended Settings</div>
                <input className="input" value={recSettings} onChange={(e) => setRecSettings(e.target.value)} placeholder="20 steps · euler · cfg 1.0" />
              </div>
            </div>

            <div>
              <div className="muted" style={{ marginBottom: 4 }}>Showcase Description</div>
              <textarea className="input" rows={2} value={description} onChange={(e) => setDescription(e.target.value)} />
            </div>

            <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 10 }}>
              <div>
                <div className="muted" style={{ marginBottom: 4 }}>Sample Prompt</div>
                <textarea className="input" rows={3} value={samplePrompt} onChange={(e) => setSamplePrompt(e.target.value)} />
              </div>
              <div>
                <div className="muted" style={{ marginBottom: 4 }}>Usage Guide Markdown</div>
                <textarea className="input" rows={3} value={guideMd} onChange={(e) => setGuideMd(e.target.value)} />
              </div>
            </div>

            <div style={{ display: 'flex', justifyContent: 'flex-end' }}>
              <button className="btn btn-primary" onClick={publish} disabled={busy}>
                <UploadCloud size={15} /> {busy ? 'Publishing...' : 'Publish Private Version to Vault'}
              </button>
            </div>
          </div>
        </div>
      )}

      {tab === 'users' && (
        <div className="card" style={{ display: 'grid', gap: 8 }}>
          {users.map((u) => (
            <div key={u.id} style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 10, padding: '10px 12px', borderRadius: 10, background: 'var(--bg-recessed)', border: '1px solid var(--border)' }}>
              <div>
                <div style={{ fontSize: 13, fontWeight: 700 }}>{u.display_name} <span className="muted mono">({u.email})</span></div>
                <div className="muted mono" style={{ fontSize: 11 }}>role={u.role} · tier={u.tier} · 18+={String(u.adult_opt_in)}</div>
              </div>
              <div style={{ display: 'flex', gap: 6 }}>
                <button
                  className={`btn btn-sm ${u.tier === 'vip' ? 'btn-emerald' : ''}`}
                  onClick={async () => {
                    const result = await api.adminSetTier({ user_id: u.id, tier: u.tier === 'vip' ? 'free' : 'vip', adult_opt_in: u.adult_opt_in, role: u.role });
                    if (!result.success) return setNotice(result.error || "Could not change access.");
                    onRefresh();
                    loadAdmin();
                  }}
                >
                  {u.tier === 'vip' ? 'VIP Active (Downgrade)' : 'Grant VIP'}
                </button>
                <button
                  className="btn btn-sm"
                  onClick={async () => {
                    const result = await api.adminSetTier({ user_id: u.id, tier: u.tier, adult_opt_in: !u.adult_opt_in, role: u.role });
                    if (!result.success) return setNotice(result.error || "Could not change access.");
                    onRefresh();
                    loadAdmin();
                  }}
                >
                  {u.adult_opt_in ? 'Disable 18+' : 'Enable 18+'}
                </button>
              </div>
            </div>
          ))}
        </div>
      )}

      {tab === 'keys' && (
        <div className="card" style={{ display: 'grid', gap: 12 }}>
          <div style={{ display: 'flex', gap: 10, alignItems: 'center', flexWrap: 'wrap' }}>
            <label className="muted">Count <input className="input mono" type="number" style={{ width: 70, display: 'inline-block', marginLeft: 4 }} value={keyCount} onChange={(e) => setKeyCount(Number(e.target.value))} /></label>
            <label className="muted">Days (0=lifetime) <input className="input mono" type="number" style={{ width: 85, display: 'inline-block', marginLeft: 4 }} value={keyDays} onChange={(e) => setKeyDays(Number(e.target.value))} /></label>
            <label className="muted" style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}>
              <input type="checkbox" checked={keyAdult} onChange={(e) => setKeyAdult(e.target.checked)} /> Include 18+ Vault
            </label>
            <button
              className="btn btn-primary"
              onClick={async () => {
                if (!Number.isInteger(keyCount) || keyCount < 1 || keyCount > 25 || !Number.isInteger(keyDays) || keyDays < 0)
                  return setNotice('Choose 1–25 keys and a non-negative number of days.');
                const res = await api.adminGenKeys(keyCount, keyDays, keyAdult);
                if (!res.success) return setNotice(res.error || 'Could not create keys.');
                if (res.success) {
                  setNotice(`Generated ${res.keys?.length || 0} VIP keys!`);
                  loadAdmin();
                }
              }}
            >
              <KeyRound size={14} /> Mint VIP Keys
            </button>
          </div>

          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(260px, 1fr))', gap: 8 }}>
            {keys.map((k) => (
              <div key={k.code} style={{ padding: '9px 11px', borderRadius: 9, background: 'var(--bg-recessed)', border: '1px solid var(--border)', display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                <div>
                  <div className="mono" style={{ fontSize: 12, fontWeight: 700 }}>{k.code}</div>
                  <div className="muted" style={{ fontSize: 11 }}>{k.days ? `${k.days}d` : 'Lifetime'} {k.adult_enabled ? '· 18+' : ''} {k.redeemed_by ? '· REDEEMED' : '· Unused'}</div>
                </div>
                <button
                  className="btn btn-sm"
                  onClick={() => {
                    navigator.clipboard.writeText(k.code);
                    setCopiedCode(k.code);
                    setTimeout(() => setCopiedCode(''), 1200);
                  }}
                >
                  {copiedCode === k.code ? <Check size={12} /> : <Copy size={12} />}
                </button>
              </div>
            ))}
          </div>
        </div>
      )}

      {tab === 'announce' && (
        <div className="card" style={{ display: 'grid', gap: 10 }}>
          <div style={{ display: 'grid', gridTemplateColumns: '110px 1fr', gap: 10 }}>
            <input className="input mono" value={annBadge} onChange={(e) => setAnnBadge(e.target.value)} placeholder="NEW" />
            <input className="input" value={annTitle} onChange={(e) => setAnnTitle(e.target.value)} placeholder="Announcement headline..." />
          </div>
          <textarea className="input" rows={2} value={annBody} onChange={(e) => setAnnBody(e.target.value)} placeholder="Short update note visible to all signed-in ComfiO studios..." />
          <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr auto', gap: 10 }}>
            <input className="input" value={annCtaLabel} onChange={(e) => setAnnCtaLabel(e.target.value)} placeholder="Optional button label" />
            <input className="input" value={annCtaUrl} onChange={(e) => setAnnCtaUrl(e.target.value)} placeholder="Optional https://..." />
            <button
              className="btn btn-primary"
              onClick={async () => {
                if (!annTitle.trim()) return;
                const result = await api.adminAnnounce({ badge: annBadge, title: annTitle, body: annBody, cta_label: annCtaLabel, cta_url: annCtaUrl });
                if (!result.success) return setNotice(result.error || 'Could not send announcement.');
                onRefresh();
                setAnnTitle('');
                setAnnBody('');
                setNotice('Announcement pushed live.');
                loadAdmin();
              }}
            >
              Broadcast Banner
            </button>
          </div>
          <div style={{ display: 'grid', gap: 6, marginTop: 6 }}>
            {anns.map((a) => (
              <div key={a.id} style={{ padding: '8px 12px', borderRadius: 9, background: 'var(--bg-recessed)', border: '1px solid var(--border)', fontSize: 12 }}>
                <span className="badge badge-vip" style={{ marginRight: 8 }}>{a.badge}</span>
                <b>{a.title}</b> — <span className="muted">{a.body}</span>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
};
