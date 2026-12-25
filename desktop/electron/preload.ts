import { contextBridge, ipcRenderer } from 'electron';

contextBridge.exposeInMainWorld('comfio', {
  isElectron: true,
  minimize: () => ipcRenderer.invoke('window:minimize'),
  maximizeToggle: () => ipcRenderer.invoke('window:maximizeToggle'),
  close: () => ipcRenderer.invoke('window:close'),
  isMaximized: () => ipcRenderer.invoke('window:isMaximized'),
  onMaximizedChanged: (cb: (max: boolean) => void) => {
    const listener = (_e: unknown, val: boolean) => cb(Boolean(val));
    ipcRenderer.on('window:maximized', listener);
    return () => ipcRenderer.removeListener('window:maximized', listener);
  },
  pickFolder: (title?: string) => ipcRenderer.invoke('dialog:pickFolder', title),
  openExternal: (url: string) => ipcRenderer.invoke('shell:openExternal', url),
  appVersion: () => ipcRenderer.invoke('app:version'),
});
