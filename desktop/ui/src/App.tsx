import React, { useCallback, useEffect, useRef, useState } from 'react';
import {
  Home,
  Rocket,
  Layers,
  Image as ImageIcon,
  Cpu,
  Shield,
  UserRound,
  RefreshCw,
  LogIn,
  Megaphone,
  SlidersHorizontal,
} from 'lucide-react';
import { api, ComfyInstance, UserProfile, WorkflowItem } from './api/client';
import { TitleBar } from './components/TitleBar';
import { WelcomePage } from './pages/WelcomePage';
import { StudioSetupPage } from './pages/StudioSetupPage';
import { VaultStorePage } from './pages/VaultStorePage';
import { LaunchpadPage } from './pages/LaunchpadPage';
import { GalleryPage } from './pages/GalleryPage';
import { ModelsPage } from './pages/ModelsPage';
import { AdminStudioPage } from './pages/AdminStudioPage';
import { AuthModal } from './components/AuthModal';
import { SettingsModal } from './components/SettingsModal';

type NavTab = 'welcome' | 'setup' | 'launchpad' | 'vault' | 'models' | 'gallery' | 'admin';
type ThemeId = 'dark' | 'alabaster' | 'espresso' | 'matcha';

const THEMES: Array<{ id: ThemeId; label: string }> = [
  { id: 'dark', label: 'Obsidian' },
  { id: 'alabaster', label: 'Alabaster' },
  { id: 'espresso', label: 'Espresso' },
  { id: 'matcha', label: 'Matcha' },
];

export const App: React.FC = () => {
  const [revision, setRevision] = useState(0);
  const [featured, setFeatured] = useState<string>();
  const [syncError, setSyncError] = useState('');
  const [runtimeError, setRuntimeError] = useState('');
  const [loading, setLoading] = useState(true);
  const refreshId = useRef(0);
  const runtimeId = useRef(0);
  const main = useRef<HTMLElement>(null);
  const [tab, setTab] = useState<NavTab>('welcome');
  const [theme, setTheme] = useState<ThemeId>(() => {
    const s = localStorage.getItem('comfio_theme') as ThemeId;
    return THEMES.some((t) => t.id === s) ? s : 'dark';
  });
  const [user, setUser] = useState<UserProfile | null>(null);
  const [cloudUrl, setCloudUrl] = useState('local');
  const [runtime, setRuntime] = useState<any>(null);
  const [workflows, setWorkflows] = useState<WorkflowItem[]>([]);
  const [announcements, setAnnouncements] = useState<any[]>([]);
  const [authOpen, setAuthOpen] = useState(false);
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [instances, setInstances] = useState<ComfyInstance[]>([]);
  const [activeInstance, setActiveInstance] = useState<ComfyInstance | null>(null);

  useEffect(() => {
    document.documentElement.setAttribute('data-theme', theme);
    localStorage.setItem('comfio_theme', theme);
  }, [theme]);

  const refreshRuntime = useCallback(async () => {
    const id = ++runtimeId.current;
    const rt = await api.runtimeStatus();
    if (id !== runtimeId.current) return;
    setRuntime(rt.comfy ? rt : null);
    setRuntimeError(rt.comfy ? '' : rt.error || 'Runtime unavailable.');
  }, []);

  const refreshAll = useCallback(async () => {
    const id = ++refreshId.current;
    setLoading(true);
    const rt = refreshRuntime();
    const vault = Promise.all([api.catalog(), api.manifest()]);
    const [session, builds] = await Promise.all([api.session(), api.instances()]);
    if (id !== refreshId.current) return;
    if (session.error || !session.logged_in) setUser(null);
    setCloudUrl(session.cloud_url || 'local');
    setInstances(builds.instances || []);
    setActiveInstance(builds.active || null);
    setRevision(r => r + 1);
    const [catalog, manifest] = await vault;
    if (id !== refreshId.current) return;
    setUser(catalog.success ? catalog.user || null : session.user || null);
    setWorkflows(catalog.success ? catalog.workflows : []);
    setAnnouncements(manifest.success ? manifest.announcements || [] : []);
    setSyncError(session.error || builds.error || catalog.error || manifest.error || '');
    await rt;
    if (id === refreshId.current) setLoading(false);
  }, [refreshRuntime]);

  useEffect(() => {
    refreshAll();
    let stopped = false;
    let timer: number;
    const poll = async () => {
      if (!document.hidden) await refreshRuntime();
      if (!stopped) timer = window.setTimeout(poll, 4000);
    };
    timer = window.setTimeout(poll, 4000);
    return () => { stopped = true; clearTimeout(timer); };
  }, [refreshAll, refreshRuntime]);

  useEffect(() => {
    main.current?.scrollTo(0, 0);
    if (tab !== 'vault') setFeatured(undefined);
  }, [tab]);

  const refreshIdentity = useCallback(() => {
    setWorkflows([]);
    setAnnouncements([]);
    setUser(null);
    return refreshAll();
  }, [refreshAll]);

  useEffect(() => {
    if (tab === 'admin' && user?.role !== 'admin') setTab('welcome');
  }, [tab, user]);

  const titles = { welcome: 'Overview', setup: 'Setup & Drives', launchpad: 'Launchpad', vault: 'Workflow Vault',
    models: 'Models & Downloads', gallery: 'Render Gallery', admin: 'Admin Studio' };
  const visibleWorkflows = user?.adult_opt_in ? workflows : workflows.filter(w => w.tier !== 'xxx');
  const topAnnouncement = announcements[0];
  const cycleTheme = () => {
    const idx = THEMES.findIndex((t) => t.id === theme);
    setTheme(THEMES[(idx + 1) % THEMES.length].id);
  };

  const navBtn = (
    id: NavTab,
    title: string,
    sub: string,
    IconComp: React.FC<{ size?: number; style?: React.CSSProperties }>,
    pill?: string | number
  ) => (
    <button aria-label={title} aria-current={tab === id ? "page" : undefined} title={sub} className={`nav-btn ${tab === id ? 'active' : ''}`} onClick={() => setTab(id)}>
      <IconComp size={18} />
      <span className="nav-txt">
        <span className="nav-title">{title}</span>

      </span>
      {pill !== undefined && <span className="pill-cnt">{pill}</span>}
    </button>
  );

  return (
    <div className="studio-frame">
      <TitleBar
        activeInstance={activeInstance}
        comfyRunning={Boolean(runtime?.comfy?.port_online)}
        starting={Boolean(runtime?.comfy?.managed && !runtime.comfy.port_online)}
        themeLabel={THEMES.find((t) => t.id === theme)?.label || 'Obsidian'}
        onCycleTheme={cycleTheme}
        onOpenBuilds={() => setTab('setup')}
        onOpenLaunchpad={() => setTab('launchpad')}
        onOpenSettings={() => setSettingsOpen(true)}
      />

      <div className="app-shell">
        <aside className="sidebar">
          <div className="nav-sec-lbl">Workspace</div>
          {navBtn('welcome', 'Overview', 'Studio overview', Home)}
          {navBtn('setup', 'Setup & Drives', 'Builds, storage and diagnostics', SlidersHorizontal)}
          {navBtn('launchpad', 'Launchpad', 'Engine and logs', Rocket)}

          <div className="nav-sec-lbl">Library</div>
          {navBtn('vault', 'Workflow Vault', 'Browse workflows', Layers, visibleWorkflows.length || undefined)}
          {navBtn('models', 'Models', 'Model scanner and downloads', Cpu)}
          {navBtn('gallery', 'Render Gallery', 'Browse renders and inputs', ImageIcon)}

          {user?.role === 'admin' && (
            <>
              <div className="nav-sec-lbl">Owner</div>
              {navBtn('admin', 'Admin Studio', 'Publish, VIP keys & users', Shield)}
            </>
          )}

          <button aria-label="Account and VIP keys" className="sidebar-account" onClick={() => setAuthOpen(true)} title="Account and VIP keys">
            <span className="avatar"><UserRound size={18}/></span>
            <span className="account-text"><strong>{user?.display_name || 'Guest'}</strong>
              <small>{user ? (user.role === 'admin' ? 'Administrator' : user.tier.toUpperCase()) : 'Sign in / VIP'}</small>
            </span>
            <LogIn size={16}/>
          </button>
        </aside>

        <div className="main-col">
          <main className="main-scroll" ref={main}>
            <div className="page-heading">
              <h1>{titles[tab]}</h1>
              <div className="action-row">
                <span className="muted">{cloudUrl === 'local' ? 'Local Vault' : 'Cloud Vault'}</span>
                <button className="icon-button" title="Refresh studio" aria-label="Refresh studio" onClick={refreshAll} disabled={loading}>
                  <RefreshCw size={15} className={loading ? 'spinning' : ''}/>
                </button>
              </div>
            </div>
            {(syncError || runtimeError) && <div className="error-box" role="alert">
              {runtimeError || syncError} <button className="text-link" disabled={loading} onClick={refreshAll}>Retry</button>
            </div>}
            {topAnnouncement && (
              <div
                style={{
                  display: 'flex',
                  alignItems: 'center',
                  justifyContent: 'space-between',
                  gap: 12,
                  padding: '9px 14px',
                  borderRadius: 11,
                  background: 'var(--accent-soft)',
                  border: '1px solid var(--accent-border)',
                  marginBottom: 12,
                  fontSize: 12.5,
                  flexShrink: 0,
                }}
              >
                <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                  <Megaphone size={14} style={{ color: 'var(--accent-bright)' }} />
                  <span className="badge badge-vip">{topAnnouncement.badge || 'NEW'}</span>
                  <b>{topAnnouncement.title}</b>
                  <span className="muted">{topAnnouncement.body}</span>
                </div>
                {/^https?:\/\//i.test(topAnnouncement.cta_url || "") && (
                  <a className="btn btn-sm btn-primary" href={topAnnouncement.cta_url} target="_blank" rel="noreferrer" style={{ textDecoration: 'none' }}>
                    {topAnnouncement.cta_label || 'Open'}
                  </a>
                )}
              </div>
            )}

            {tab === 'welcome' && (
              <WelcomePage
                revision={revision}
                active={activeInstance}
                runtime={runtime}
                workflows={visibleWorkflows}
                onNavigate={(next, id) => { setFeatured(id); setTab(next); }}
              />
            )}
            {tab === 'setup' && (
              <StudioSetupPage
                revision={revision}
                instances={instances}
                active={activeInstance}
                onRefresh={refreshAll}
                onOpenLaunchpad={() => setTab('launchpad')}
                onOpenVault={() => setTab('vault')}
              />
            )}
            {tab === 'launchpad' && (
              <LaunchpadPage
                runtime={runtime}
                activeInstance={activeInstance}
                onRefresh={refreshRuntime}
                onOpenSetup={() => setTab('setup')}
              />
            )}
            {tab === 'vault' && (
              <VaultStorePage
                initialId={featured}
                loading={loading}
                configured={!!activeInstance}
                onSetup={() => setTab('setup')}
                workflows={visibleWorkflows}
                user={user}
                onRefresh={refreshAll}
                onOpenAuth={() => setAuthOpen(true)}
                onNavigateModels={() => setTab('models')}
              />
            )}
            {tab === 'models' && <ModelsPage />}
            {tab === 'gallery' && <GalleryPage key={activeInstance?.id} configured={!!activeInstance} onSetup={() => setTab('setup')} />}
            {tab === 'admin' && user?.role === 'admin' && <AdminStudioPage workflows={workflows} onRefresh={refreshAll} />}
          </main>
        </div>
      </div>

      {authOpen && <AuthModal open={authOpen} user={user} cloudUrl={cloudUrl} onClose={() => setAuthOpen(false)} onAuthChanged={refreshIdentity} />}
      {settingsOpen && <SettingsModal open={settingsOpen} onClose={() => setSettingsOpen(false)} onSaved={refreshAll} onGatewayChanged={refreshIdentity} />}
    </div>
  );
};
export default App;
