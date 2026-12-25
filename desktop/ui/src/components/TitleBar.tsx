import React, { useEffect, useState } from 'react';
import { FolderGit2, Minus, Palette, Settings, Square, Copy, X } from 'lucide-react';
import { ComfyInstance } from '../api/client';

interface Props {
  activeInstance: ComfyInstance | null;
  comfyRunning: boolean;
  starting: boolean;
  themeLabel: string;
  onCycleTheme: () => void;
  onOpenBuilds: () => void;
  onOpenLaunchpad: () => void;
  onOpenSettings: () => void;
}

export const TitleBar: React.FC<Props> = ({
  activeInstance,
  comfyRunning,
  starting,
  themeLabel,
  onCycleTheme,
  onOpenBuilds,
  onOpenLaunchpad,
  onOpenSettings,
}) => {
  const isElectron = Boolean(window.comfio?.isElectron);
  const [maximized, setMaximized] = useState(true);

  useEffect(() => {
    if (!isElectron) return;
    window.comfio?.isMaximized?.().then(setMaximized).catch(() => {});
    return window.comfio?.onMaximizedChanged?.(setMaximized);
  }, [isElectron]);

  return (
    <header className="titlebar">
      <div className="titlebar-left">
        <div className="brand-row"><img src="/logo.png" alt=""/><strong>ComfiO</strong><span>v0.2.8</span></div>
        <button className={`chip-pill ${activeInstance ? '' : 'vip'}`} onClick={onOpenBuilds}>
          <FolderGit2 size={12} />
          <span className="build-label">{activeInstance ? activeInstance.name : 'Select build'}</span>
        </button>
        {activeInstance && (
          <button className={`chip-pill ${comfyRunning ? 'ok' : ''}`} onClick={onOpenLaunchpad}>
            <span style={{ width: 6, height: 6, borderRadius: '50%', background: comfyRunning ? 'var(--emerald)' : 'var(--text-dim)' }} />
            {comfyRunning ? 'Engine online' : starting ? 'Starting…' : 'Engine idle'}
          </button>
        )}
      </div>

      <div className="titlebar-right">
        <button className="chip-pill" onClick={onCycleTheme} title="Switch Studio Theme">
          <Palette size={15} /> {themeLabel}
        </button>
        <button className="chip-pill" onClick={onOpenSettings} title="Settings & Cloud Vault">
          <Settings size={15} />
        </button>

        {isElectron && (
          <div style={{ display: 'flex', alignItems: 'center', marginLeft: 4 }}>
            <button className="win-ctrl" onClick={() => window.comfio?.minimize()} title="Minimize"><Minus size={14} /></button>
            <button className="win-ctrl" onClick={() => window.comfio?.maximizeToggle()} title={maximized ? 'Restore' : 'Maximize'}>
              {maximized ? <Copy size={12} /> : <Square size={12} />}
            </button>
            <button className="win-ctrl close" onClick={() => window.comfio?.close()} title="Close"><X size={14} /></button>
          </div>
        )}
      </div>
    </header>
  );
};
