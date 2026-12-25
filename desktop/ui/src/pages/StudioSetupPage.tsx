import React, { useCallback, useEffect, useState } from 'react';
import {
  CheckCircle2,
  AlertTriangle,
  XCircle,
  FolderGit2,
  FolderOpen,
  FolderPlus,
  HardDrive,
  Search,
  Plus,
  Unlink,
  Rocket,
  Stethoscope,
  RefreshCw,
  Download,
  Cpu,
  Layers,
} from 'lucide-react';
import { api, ComfyInstance } from '../api/client';

interface Props {
  instances: ComfyInstance[];
  revision: number;
  active: ComfyInstance | null;
  onRefresh: () => Promise<void>;
  onOpenLaunchpad: () => void;
  onOpenVault: () => void;
}

export const StudioSetupPage: React.FC<Props> = ({
  instances,
  revision,
  active,
  onRefresh,
  onOpenLaunchpad,
  onOpenVault,
}) => {
  const [buildPath, setBuildPath] = useState('');
  const [buildName, setBuildName] = useState('');
  const [installHook, setInstallHook] = useState(true);
  const [showAddBuild, setShowAddBuild] = useState(instances.length === 0);
  const [detectedBuilds, setDetectedBuilds] = useState<any[]>([]);
  const [scanningBuilds, setScanningBuilds] = useState(false);

  const [drivesData, setDrivesData] = useState<any>({ locations: [], suggested: [], duplicates: [] });
  const [drivePath, setDrivePath] = useState('');
  const [driveName, setDriveName] = useState('');

  const [doctor, setDoctor] = useState<any>(null);
  const [doctorBusy, setDoctorBusy] = useState(false);
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState<{ text: string; err?: boolean } | null>(null);

  const loadSetupData = useCallback(async () => {
    const [dRes, docRes] = await Promise.allSettled([api.drives(), api.doctor()]);
    if (dRes.status === 'fulfilled' && dRes.value.locations) setDrivesData(dRes.value);
    else setNotice({ err: true, text: 'Could not load model drives. Try Re-Check.' });
    if (docRes.status === 'fulfilled' && docRes.value.checks) setDoctor(docRes.value);
    else { setDoctor(null); setNotice({ err: true, text: 'Diagnostics unavailable. Try Re-Check.' }); }
  }, []);

  useEffect(() => {
    loadSetupData();
  }, [loadSetupData, active?.id, revision]);

  useEffect(() => {
    if (instances.length === 0) setShowAddBuild(true);
  }, [instances.length]);

  const browseBuild = async () => {
    const res = await api.pickComfyFolder('Select ComfyUI Portable Folder');
    if ("error" in res && res.error) return setNotice({ text: String(res.error), err: true });
    if (res.cancelled || !res.path) return;
    setBuildPath(res.path);
    if (!buildName.trim()) {
      setBuildName(res.info?.default_name || res.path.replace(/[\\/]+$/, '').split(/[\\/]/).pop() || 'ComfyUI');
    }
    setNotice({ text: `Selected build path: ${res.path}. Click Connect to save.` });
  };

  const scanBuilds = async () => {
    setScanningBuilds(true);
    try {
      const res = await api.scanInstances();
      if (res.error) return setNotice({ text: res.error, err: true });
      const found = (res.found || []).filter(
        (d: any) => !instances.some((i) => i.comfy_dir.toLowerCase() === String(d.comfy_dir).toLowerCase())
      );
      setDetectedBuilds(found);
      if (!found.length) setNotice({ text: 'No additional unlinked ComfyUI folders found. Use Browse... for custom paths.' });
    } finally {
      setScanningBuilds(false);
    }
  };

  const connectBuild = async (targetPath: string, customName: string) => {
    if (!targetPath.trim()) {
      setNotice({ text: 'Choose a ComfyUI folder first.', err: true });
      return;
    }
    setBusy(true);
    try {
      const res = await api.addInstance(targetPath.trim(), customName.trim(), true, installHook);
      if (!res.success) {
        setNotice({ text: res.error || 'Could not validate ComfyUI folder.', err: true });
      } else {
        setBuildPath('');
        setBuildName('');
        setShowAddBuild(false);
        setDetectedBuilds((prev) => prev.filter((d) => d.root_path !== targetPath.trim()));
        setNotice({ text: `Connected "${res.instance?.name}" and synced Model Drives.` });
        await onRefresh();
      }
    } finally {
      setBusy(false);
    }
  };

  const browseDrive = async () => {
    const res = await api.pickComfyFolder('Select Extra Model Drive or ComfyUI models Folder');
    if ("error" in res && res.error) return setNotice({ text: String(res.error), err: true });
    if (res.cancelled || !res.path) return;
    setDrivePath(res.path);
    if (!driveName.trim()) {
      setDriveName(res.path.replace(/[\\/]+$/, '').split(/[\\/]/).pop() || 'Extra Models');
    }
  };

  const addDrive = async (targetPath: string, customName: string) => {
    if (!targetPath.trim()) {
      setNotice({ text: 'Select a model drive folder first.', err: true });
      return;
    }
    setBusy(true);
    try {
      const res = await api.addDrive(targetPath.trim(), customName.trim(), false);
      if (res.success) {
        setDrivePath('');
        setDriveName('');
        setNotice({ text: active ? 'Linked model drive to ComfyUI.' : 'Saved model drive. Connect a build to sync its paths.' });
        await onRefresh();
      } else {
        setNotice({ text: res.error || 'Folder does not exist.', err: true });
      }
    } finally {
      setBusy(false);
    }
  };

  const change = async (action: () => Promise<any>, message: string) => {
    setBusy(true);
    try {
      const result = await action();
      if (!result.success) return setNotice({ err: true, text: result.error || 'Could not apply this change.' });
      setNotice({ text: message });
      await onRefresh();
    } finally {
      setBusy(false);
    }
  };

  const checks: any[] = doctor?.checks || [];
  const hasBuild = Boolean(active);
  const hasModels = drivesData.locations.some((l: any) => l.exists && l.is_primary);
  const criticalFails = checks.filter((c) => c.status === 'fail').length;
  const allReady = hasBuild && hasModels && checks.length > 0 && criticalFails === 0;

  return (
    <div className="fill-page setup-page">
      {/* Compact Step-by-Step Studio Guide Banner */}
      <div className="card" style={{ padding: '12px 16px', flexShrink: 0 }}>
        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 12, flexWrap: 'wrap' }}>
          <div>
            <h1 style={{ margin: 0, fontFamily: 'var(--font-display)', fontSize: 19, fontWeight: 700, letterSpacing: '-0.02em' }}>
              Build configuration
            </h1>
            <div className="muted">
              Select a build, link model folders and check your system.
            </div>
          </div>

          <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
            <span className={`chip-pill ${hasBuild ? 'ok' : 'vip'}`}>
              {hasBuild ? <CheckCircle2 size={12} /> : <AlertTriangle size={12} />}
              1. Build: {active ? active.name : 'Pending'}
            </span>
            <span className={`chip-pill ${hasModels ? 'ok' : ''}`}>
              <HardDrive size={12} />
              2. Drives: {(drivesData.locations || []).length}
            </span>
            <span className={`chip-pill ${allReady ? 'ok' : ''}`}>
              <Stethoscope size={12} />
              3. Checks: {!checks.length ? 'Pending' : criticalFails === 0 ? 'Ready' : `${criticalFails} issue`}
            </span>
            <button className="btn btn-sm" onClick={onOpenVault}>
              <Layers size={13} /> Vault
            </button>
            <button className="btn btn-sm btn-emerald" disabled={!hasBuild} onClick={onOpenLaunchpad}>
              <Rocket size={13} /> Open Launchpad
            </button>
          </div>
        </div>

        {notice && (
          <div
            style={{
              marginTop: 10,
              padding: '7px 11px',
              borderRadius: 8,
              fontSize: 12,
              background: notice.err ? 'var(--danger-soft)' : 'var(--accent-soft)',
              color: notice.err ? 'var(--danger)' : 'var(--accent-bright)',
              border: `1px solid ${notice.err ? 'rgba(248,113,113,0.3)' : 'var(--accent-border)'}`,
            }}
          >
            {notice.text}
          </div>
        )}
      </div>

      {/* Zero-Outer-Scroll Two-Column Workspace */}
      <div className="setup-split">
        {/* LEFT COLUMN: Step 1 (ComfyUI Builds) + Step 3 (System Health) */}
        <div className="setup-col">
          {/* Step 1: ComfyUI Build Selection */}
          <div className="card setup-pane-grow" style={{ display: 'flex', flexDirection: 'column', minHeight: 0 }}>
            <div className="card-hdr" style={{ marginBottom: 10, flexShrink: 0 }}>
              <div>
                <h2 style={{ fontSize: 14.5 }}>1. ComfyUI Installation</h2>
                <div className="muted">Unlinking a build keeps its files on disk.</div>
              </div>
              <div style={{ display: 'flex', gap: 6 }}>
                <button className="btn btn-sm" onClick={scanBuilds} disabled={scanningBuilds}>
                  <Search size={12} /> {scanningBuilds ? 'Scanning...' : 'Scan PC'}
                </button>
                <button className="btn btn-sm btn-primary" onClick={() => setShowAddBuild((s) => !s)}>
                  <Plus size={12} />{showAddBuild ? 'Hide form' : 'Add build'}
                </button>
              </div>
            </div>

            {showAddBuild && (
              <div style={{ padding: 10, borderRadius: 10, background: 'var(--panel-subtle)', border: '1px solid var(--accent-border)', display: 'grid', gap: 7, marginBottom: 10, flexShrink: 0 }}>
                <div style={{ display: 'grid', gridTemplateColumns: '1fr auto', gap: 6 }}>
                  <input className="input mono" placeholder="ComfyUI folder (e.g. D:\AI\ComfyUI_windows_portable)" value={buildPath} onChange={(e) => setBuildPath(e.target.value)} />
                  <button className="btn btn-sm" onClick={browseBuild}><FolderOpen size={13} /> Browse...</button>
                </div>
                <div style={{ display: 'grid', gridTemplateColumns: '1fr auto', gap: 6, alignItems: 'center' }}>
                  <input className="input" placeholder="Nickname (e.g. V366 Main)" value={buildName} onChange={(e) => setBuildName(e.target.value)} />
                  <button className="btn btn-sm btn-primary" disabled={busy} onClick={() => connectBuild(buildPath, buildName)}>Connect</button>
                </div>
                <label className="muted" style={{ display: 'inline-flex', alignItems: 'center', gap: 6, fontSize: 11 }}>
                  <input type="checkbox" checked={installHook} onChange={(e) => setInstallHook(e.target.checked)} />
                  Auto-install Smart Model Hook into custom_nodes
                </label>
              </div>
            )}

            <div className="pane-scroll">
              {instances.length === 0 ? (
                <div className="muted" style={{ padding: '14px 4px' }}>
                  No ComfyUI build connected yet. Click Scan PC or Browse... above to pick your ComfyUI folder.
                </div>
              ) : (
                instances.map((inst) => {
                  const isAct = active?.id === inst.id;
                  return (
                    <div
                      key={inst.id}
                      style={{
                        display: 'flex',
                        alignItems: 'center',
                        justifyContent: 'space-between',
                        gap: 10,
                        padding: '9px 11px',
                        borderRadius: 10,
                        background: isAct ? 'var(--accent-soft)' : 'var(--panel-subtle)',
                        border: `1px solid ${isAct ? 'var(--accent-border)' : 'var(--border)'}`,
                      }}
                    >
                      <div style={{ minWidth: 0 }}>
                        <div style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
                          <FolderGit2 size={14} style={{ color: isAct ? 'var(--accent-bright)' : 'var(--text-dim)', flexShrink: 0 }} />
                          <strong style={{ fontSize: 13 }}>{inst.name}</strong>
                          <span className="badge">{inst.layout}</span>
                          {inst.hook_installed && <span className="badge badge-inst">Hook OK</span>}
                        </div>
                        <div className="mono muted" style={{ fontSize: 11, whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }}>
                          {inst.root_path}
                        </div>
                      </div>
                      <div style={{ display: 'flex', gap: 5, flexShrink: 0 }}>
                        {isAct ? (
                          <span className="chip-pill ok" style={{ cursor: 'default' }}>Active</span>
                        ) : (
                          <button className="btn btn-sm btn-primary" disabled={busy} onClick={() => change(() => api.activateInstance(inst.id), "Active build updated.")}>
                            Use
                          </button>
                        )}
                        <button
                          className="btn btn-sm"
                          title="Unlink from ComfiO (never deletes your ComfyUI folder or files on disk)"
                          disabled={busy} onClick={() => change(() => api.removeInstance(inst.id), "Build unlinked. Your files are still on disk.")}
                        >
                          <Unlink size={12} /> Unlink
                        </button>
                      </div>
                    </div>
                  );
                })
              )}

              {detectedBuilds.map((d) => (
                <div
                  key={d.comfy_dir}
                  style={{
                    display: 'flex',
                    alignItems: 'center',
                    justifyContent: 'space-between',
                    gap: 8,
                    padding: '8px 11px',
                    borderRadius: 10,
                    background: 'var(--panel-subtle)',
                    border: '1px dashed var(--border-strong)',
                  }}
                >
                  <div style={{ minWidth: 0 }}>
                    <div style={{ fontSize: 12.5, fontWeight: 700 }}>{d.default_name} <span className="badge">{d.layout}</span></div>
                    <div className="mono muted" style={{ fontSize: 10.5, whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }}>{d.root_path}</div>
                  </div>
                  <button className="btn btn-sm btn-primary" disabled={busy} onClick={() => connectBuild(d.root_path, d.default_name)}>
                    Connect
                  </button>
                </div>
              ))}
            </div>
          </div>

          {/* Step 3: Runtime Diagnostics */}
          <div className="card" style={{ flexShrink: 0 }}>
            <div className="card-hdr" style={{ marginBottom: 8 }}>
              <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                <Cpu size={15} style={{ color: 'var(--accent-bright)' }} />
                <h2 style={{ fontSize: 14.5 }}>3. System health</h2>
              </div>
              <div style={{ display: 'flex', gap: 6 }}>
                <button
                  className="btn btn-sm"
                  disabled={doctorBusy}
                  onClick={async () => {
                    setDoctorBusy(true);
                    await loadSetupData();
                    setDoctorBusy(false);
                  }}
                >
                  <RefreshCw size={12} /> Re-Check
                </button>
                <a className="btn btn-sm" href="/api/runtime/support-bundle" download="ComfiO-Support-Bundle.zip" style={{ textDecoration: 'none' }}>
                  <Download size={12} /> Export diagnostics
                </a>
              </div>
            </div>

            <div className="health-list">
              {checks.map((c) => (
                <div
                  key={c.name}
                  style={{
                    display: 'flex',
                    alignItems: 'center',
                    justifyContent: 'space-between',
                    gap: 8,
                    padding: '6px 10px',
                    borderRadius: 8,
                    background: 'var(--panel-subtle)',
                    border: '1px solid var(--border)',
                    fontSize: 12,
                  }}
                >
                  <div style={{ display: 'flex', alignItems: 'center', gap: 8, minWidth: 0 }}>
                    {c.status === 'pass' ? (
                      <CheckCircle2 size={14} style={{ color: 'var(--emerald)', flexShrink: 0 }} />
                    ) : c.status === 'warn' ? (
                      <AlertTriangle size={14} style={{ color: 'var(--amber)', flexShrink: 0 }} />
                    ) : (
                      <XCircle size={14} style={{ color: 'var(--danger)', flexShrink: 0 }} />
                    )}
                    <strong style={{ whiteSpace: 'nowrap' }}>{c.name}</strong>
                    <span title={c.detail} className="mono muted" style={{ fontSize: 11, whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }}>
                      {c.detail}
                    </span>
                  </div>
                  <span
                    className="badge"
                    style={{
                      background: c.status === 'pass' ? 'var(--emerald-soft)' : c.status === 'warn' ? 'var(--amber-soft)' : 'var(--danger-soft)',
                      color: c.status === 'pass' ? 'var(--emerald)' : c.status === 'warn' ? 'var(--amber)' : 'var(--danger)',
                    }}
                  >
                    {String(c.status).toUpperCase()}
                  </span>
                </div>
              ))}
            </div>
          </div>
        </div>

        {/* RIGHT COLUMN: Step 2 (Primary & Extra Separate Model Drives) */}
        <div className="card setup-col" style={{ minHeight: 0 }}>
          <div className="card-hdr" style={{ marginBottom: 8, flexShrink: 0 }}>
            <div>
              <h2 style={{ fontSize: 14.5 }}>2. Primary & Extra Model Drives</h2>
              <div className="muted">
                New downloads go to the primary folder. Unlinking keeps your files on disk.
              </div>
            </div>
          </div>

          <div style={{ display: 'grid', gridTemplateColumns: '1fr auto', gap: 6, marginBottom: 6, flexShrink: 0 }}>
            <input className="input mono" placeholder="Separate models drive or folder (e.g. E:\AI_Models)" value={drivePath} onChange={(e) => setDrivePath(e.target.value)} />
            <button className="btn btn-sm" onClick={browseDrive}><FolderOpen size={13} /> Browse...</button>
          </div>
          <div style={{ display: 'grid', gridTemplateColumns: '1fr auto', gap: 6, marginBottom: 10, flexShrink: 0 }}>
            <input className="input" placeholder="Drive label (optional, e.g. 2TB Models SSD)" value={driveName} onChange={(e) => setDriveName(e.target.value)} />
            <button className="btn btn-sm btn-primary" disabled={busy} onClick={() => addDrive(drivePath, driveName)}>
              <FolderPlus size={13} /> Add Model Drive
            </button>
          </div>

          <div className="pane-scroll">
            {(drivesData.locations || []).map((l: any) => (
              <div
                key={l.id}
                style={{
                  display: 'flex',
                  justifyContent: 'space-between',
                  alignItems: 'center',
                  gap: 10,
                  padding: '9px 11px',
                  borderRadius: 10,
                  background: l.is_primary ? 'var(--emerald-soft)' : 'var(--panel-subtle)',
                  border: `1px solid ${l.is_primary ? 'rgba(74,222,128,0.32)' : 'var(--border)'}`,
                }}
              >
                <div style={{ minWidth: 0 }}>
                  <div style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
                    <HardDrive size={14} style={{ color: l.is_primary ? 'var(--emerald)' : 'var(--text-dim)', flexShrink: 0 }} />
                    <strong style={{ fontSize: 13 }}>{l.name}</strong>
                    {!l.exists && <span className="badge">Offline</span>}
                    {l.is_primary && <span className="badge badge-inst">PRIMARY TARGET</span>}
                  </div>
                  <div className="mono muted" style={{ fontSize: 11, whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }}>
                    {l.path} · {l.total_files_indexed} models · {l.disk?.free_gb ?? '—'} GB free
                  </div>
                </div>
                <div style={{ display: 'flex', gap: 5, flexShrink: 0 }}>
                  {!l.is_primary && (
                    <button
                      className="btn btn-sm"
                      disabled={busy || !l.exists} onClick={() => change(() => api.setPrimaryDrive(l.id), "New downloads will use the selected drive.")}
                    >
                      Make Primary
                    </button>
                  )}
                  {l.id !== 'loc-default' && (
                    <button
                      className="btn btn-sm"
                      title="Unlink drive from ComfiO (never deletes files on disk)"
                      disabled={busy} onClick={() => change(() => api.removeDrive(l.id), "Drive unlinked. Your models are still on disk.")}
                    >
                      <Unlink size={12} /> Unlink
                    </button>
                  )}
                </div>
              </div>
            ))}

            {drivesData.suggested?.length > 0 && (
              <div style={{ marginTop: 6 }}>
                <div className="nav-sec-lbl" style={{ paddingLeft: 2 }}>Detected Model Libraries</div>
                <div style={{ display: 'grid', gap: 6 }}>
                  {drivesData.suggested.map((s: any) => (
                    <div key={s.path} style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 8, padding: '8px 10px', borderRadius: 9, background: 'var(--panel-subtle)', border: '1px dashed var(--border-strong)', fontSize: 12 }}>
                      <div style={{ minWidth: 0 }}>
                        <strong>{s.name}</strong>
                        <div className="mono muted" style={{ fontSize: 10.5, whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }}>{s.path}</div>
                      </div>
                      <button className="btn btn-sm btn-primary" disabled={busy} onClick={() => addDrive(s.path, s.name)}>Connect</button>
                    </div>
                  ))}
                </div>
              </div>
            )}

            {drivesData.duplicates?.length > 0 && (
              <div style={{ marginTop: 6 }}>
                <div className="nav-sec-lbl" style={{ paddingLeft: 2 }}>Possible duplicates ({drivesData.duplicates.length})</div>
                <div style={{ display: 'grid', gap: 5 }}>
                  {drivesData.duplicates.slice(0, 8).map((d: any) => (
                    <div key={d.copies[0].path} style={{ padding: '6px 10px', borderRadius: 8, background: 'var(--amber-soft)', fontSize: 11.5 }}>
                      <strong className="mono">{d.filename}</strong> ({d.size_gb} GB × {d.copies.length} copies)
                    </div>
                  ))}
                </div>
              </div>
            )}
          </div>
        </div>
      </div>
    </div>
  );
};
