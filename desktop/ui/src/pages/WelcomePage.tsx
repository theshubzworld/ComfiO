import { memo, useEffect, useState } from 'react';
import {
  ArrowRight, ArrowUpRight, CheckCircle2, Circle, CircleAlert, Cpu, FolderOpen,
  HardDrive, Images, Layers, Lock, MemoryStick, Rocket, Search, SlidersHorizontal,
} from 'lucide-react';
import { api, ComfyInstance, WorkflowItem } from '../api/client';
import { VaultCover } from '../components/VaultCover';

interface Props {
  active: ComfyInstance | null;
  runtime: any;
  workflows: WorkflowItem[];
  revision: number;
  onNavigate: (tab: 'setup' | 'launchpad' | 'vault' | 'models' | 'gallery', id?: string) => void;
}

const Signal = memo(function Signal() {
  return <svg className="signal" viewBox="0 0 660 240" preserveAspectRatio="xMidYMid slice" aria-hidden="true">
    <defs>
      <linearGradient id="spectrum" x1="0" y1="0" x2="1" y2="0.2">
        <stop stopColor="#935bff" stopOpacity="0"/><stop offset=".36" stopColor="#b089ff"/>
        <stop offset=".68" stopColor="#9aa5ff"/><stop offset="1" stopColor="#4fe2cf"/>
      </linearGradient>
      <pattern id="dots" width="19" height="19" patternUnits="userSpaceOnUse">
        <circle cx="1" cy="1" r=".8" fill="#e1d6ff" opacity=".28"/>
      </pattern>
      <radialGradient id="spark"><stop stopColor="white"/><stop offset=".18" stopColor="#ecddff"/><stop offset="1" stopColor="#a790ff" stopOpacity="0"/></radialGradient>
    </defs>
    <rect width="660" height="240" fill="url(#dots)"/>
    <g fill="none" stroke="url(#spectrum)" strokeWidth="1">
      {Array.from({length: 50}, (_, i) => {
        const k = i / 49;
        return <path key={i} opacity={.33 + k * .55}
          d={`M -20 ${224 - k*60} C 154 ${325-k*245} 252 ${-130 + k*420} 414 ${138 + k*20} S 596 ${-12 + k*44} 710 ${12 + k*185}`}/>;
      })}
    </g>
    {[[190,110],[414,148],[556,65],[305,58],[582,192],[227,202],[373,32]].map(([x,y],i) =>
      <g key={x} transform={`translate(${x} ${y})`}>
        <circle r={i < 3 ? 16 : 6} fill="url(#spark)"/><circle r={i < 3 ? 3 : 1.6} fill="#fff"/>
      </g>)}
  </svg>;
});

export function WelcomePage({ active, runtime, workflows, revision, onNavigate }: Props) {
  const [checks, setChecks] = useState<{name: string; status: string; detail: string}[]>([]);
  const [error, setError] = useState('');
  useEffect(() => {
    let current = true;
    setChecks([]);
    setError('');
    if (active) api.doctor().then(result => {
      if (!current) return;
      if (result.checks) setChecks(result.checks);
      else setError(result.error || 'Diagnostics unavailable');
    });
    return () => { current = false; };
  }, [active?.id, revision]);

  const { comfy, gpu, disk } = runtime || {};
  const failed = checks.filter(c => c.status === 'fail');
  const ready = !!active && checks.length > 0 && !failed.length;
  const shortcuts = [
    {id: 'vault', icon: Layers, title: 'Workflow Vault', text: 'Browse and install workflows', tone: 'violet'},
    {id: 'models', icon: Search, title: 'Model scanner', text: 'Check a workflow for missing models', tone: 'blue'},
    {id: 'gallery', icon: Images, title: 'Render Gallery', text: 'Review images and videos', tone: 'teal'},
  ] as const;
  const tasks = [
    {label: 'Connect ComfyUI', text: active?.name || 'Choose a portable build or installation folder', done: !!active},
    {label: 'Model storage', text: active ? runtime?.primary?.name || 'Checking storage…' : 'Use the build folder or link another drive', done: !!active && !!disk?.total_gb},
    {label: 'Check system health', text: error || (!active ? 'Runs after you connect a build' : !checks.length ? 'Checking…' : failed.length ? failed.map(c => c.name).join(', ') : checks.filter(c => c.status === 'warn').map(c => c.name === 'Hugging Face Token' ? 'Optional Hugging Face token missing' : c.name).join(', ') || 'All checks passed'), done: ready && !checks.some(c => c.status === 'warn'), warn: !!error || checks.some(c => c.status !== 'pass')},
  ];
  const launching = comfy?.running && !comfy.port_online;
  return <div className="overview">
    <section className="hero">
      <Signal />
      <div className="hero-copy">
        <span className="eyebrow"><span className={comfy?.port_online ? 'live-dot' : 'idle-dot'}/>{!runtime ? 'Checking engine' : comfy.external ? 'External engine' : launching ? 'Engine starting' : comfy.running ? 'Engine online' : active ? 'Engine idle' : 'Setup required'}</span>
        <h1>{active ? active.name : 'Set up your studio'}</h1>
        <p>{!active ? 'Connect ComfyUI to launch your engine, manage models and review renders in one place.' : comfy?.external ? 'An external ComfyUI session is running on port 8188.' : comfy?.running ? 'Follow live logs and manage the engine in Launchpad.' : 'Choose a launch mode and start ComfyUI in Launchpad.'}</p>
        <div className="action-row">
          <button className="btn" onClick={() => onNavigate(active ? 'launchpad' : 'setup')}>
            {active ? <Rocket size={16}/> : <FolderOpen size={16}/>}
            {active ? 'Open Launchpad' : 'Connect ComfyUI'} <ArrowRight size={15}/>
          </button>
          <button className="btn ghost" onClick={() => onNavigate(active ? 'setup' : 'vault')}>
            {active ? <SlidersHorizontal size={15}/> : <Layers size={15}/>}
            {active ? 'Manage build' : 'Browse workflows'}
          </button>
        </div>
      </div>
    </section>

    <section className="metrics card" aria-label="System resources">
      <div><Cpu/><span>Graphics processor<strong title={gpu?.name}>{gpu?.name || 'Checking…'}</strong></span></div>
      <div><MemoryStick/><span>Video memory<strong>{gpu?.vram_gb ? gpu.vram_gb + ' GB' : '—'}</strong></span></div>
      <div><MemoryStick/><span>System memory<strong>{runtime?.ram_gb ? runtime.ram_gb + ' GB' : '—'}</strong></span></div>
      <div><HardDrive/><span>{disk?.total_gb ? disk.drive + ' storage' : 'Storage'}<strong>{disk?.total_gb ? disk.free_gb + ' GB free' : 'Unavailable'}</strong></span></div>
    </section>

    <div className="home-columns">
      <section className="card home-panel">
        <div className="row-title"><h2>Studio setup</h2><button className="text-link" onClick={() => onNavigate('setup')}>Manage <ArrowUpRight size={14}/></button></div>
        {tasks.map(t => <button className="task-row" key={t.label} onClick={() => onNavigate('setup')}>
          {t.warn ? <CircleAlert color="var(--amber)" size={19}/> : t.done ? <CheckCircle2 color="var(--emerald)" size={19}/> : <Circle size={19}/>}
          <span><strong>{t.label}</strong><small title={t.label === "Model storage" ? runtime?.primary?.path : t.text}>{t.text}</small></span>
          <ArrowRight size={15}/>
        </button>)}
      </section>
      <section className="card home-panel">
        <div className="row-title"><h2>Quick access</h2></div>
        {shortcuts.map(({id,icon: Icon,title,text,tone}) =>
          <button key={id} className="task-row" onClick={() => onNavigate(id)}>
            <i className={tone}><Icon size={17}/></i><span><strong>{title}</strong><small>{text}</small></span><ArrowUpRight size={16}/>
          </button>)}
      </section>
    </div>

    {!!workflows.length && <section>
      <div className="row-title"><h2>Featured workflows</h2><button className="text-link" onClick={() => onNavigate('vault')}>View all {workflows.length} <ArrowRight size={14}/></button></div>
      <div className="featured-grid">{workflows.slice(0, 4).map(w =>
        <button key={w.id} className="wf-card" onClick={() => onNavigate('vault', w.id)}>
          <div className="wf-thumb">
            <VaultCover workflowId={w.id} name={w.name} modelFamily={w.model_family} hasCover={w.has_cover}/>
            {w.locked && <div className="wf-lock"><Lock size={14}/> VIP</div>}
          </div>
          <div className="wf-body"><div className="wf-title">{w.name}</div><div className="muted">{w.model_family} · {w.min_vram_gb} GB+</div></div>
        </button>)}</div>
    </section>}
  </div>;
}
