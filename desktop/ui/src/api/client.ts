declare global {
  interface Window {
    comfio?: {
      isElectron: boolean;
      minimize: () => Promise<void>;
      maximizeToggle: () => Promise<boolean>;
      close: () => Promise<void>;
      isMaximized: () => Promise<boolean>;
      onMaximizedChanged: (cb: (max: boolean) => void) => () => void;
      pickFolder: (title?: string) => Promise<{ canceled: boolean; path: string }>;
      openExternal: (url: string) => Promise<void>;
      appVersion: () => Promise<string>;
    };
  }
}

export interface ExternalEngine {
  engine_id: string;
  pid: number;
  folder: string;
}

export interface ComfyInstance {
  id: string;
  name: string;
  root_path: string;
  comfy_dir: string;
  layout: string;
  python_exe: string;
  active: boolean;
  valid?: boolean;
  hook_installed?: boolean;
}

export interface UserProfile {
  id: string;
  email: string;
  display_name: string;
  role: 'user' | 'admin';
  tier: 'free' | 'vip';
  adult_opt_in: boolean;
  vip_expires_at: number;
}

export interface WorkflowItem {
  id: string;
  name: string;
  category_id: string;
  category_name: string;
  subcategory_id: string;
  subcategory_name: string;
  model_family: string;
  model_subfamily: string;
  tier: 'free' | 'vip' | 'xxx' | string;
  locked: boolean;
  min_vram_gb: number;
  current_version: string;
  installed_version?: string;
  install_status?: 'new' | 'update' | 'installed';
  description: string;
  sample_prompt: string;
  recommended_settings: string;
  has_cover: boolean;
  latest_changelog: string;
  latest_guide_md: string;
  latest_models: string[];
  versions: Array<{ version: string; released_at: string; changelog: string; node_count?: number }>;
}

type Failure = { success?: boolean; error?: string };

async function req<T = any>(url: string, opts?: RequestInit): Promise<T & Failure> {
  try {
    const res = await fetch(url, {
      ...opts,
      headers: { 'Content-Type': 'application/json', ...opts?.headers },
      cache: 'no-store',
      signal: AbortSignal.timeout(url.includes('pick-folder') || url.includes('instances/scan') ? 150000 : 45000),
    });
    const data = await res.json().catch(() => null);
    if (res.ok && data && typeof data === 'object') return data;
    const detail = typeof data?.detail === 'string' ? data.detail : data?.detail?.[0]?.msg;
    return { success: false, error: data?.error || detail || 'Request failed (HTTP ' + res.status + ').' } as T & Failure;
  } catch (err) {
    const timeout = err instanceof Error && err.name === 'TimeoutError';
    return { success: false, error: timeout ? 'The request timed out. Try again.' : 'Cannot reach the local ComfiO service.' } as T & Failure;
  }
}

export const api = {
  session: () => req<{ user: UserProfile | null; logged_in: boolean; cloud_url: string }>('/api/auth/session'),
  login: (email: string, password: string) => req('/api/auth/login', { method: 'POST', body: JSON.stringify({ email, password }) }),
  signup: (email: string, password: string, display_name: string) => req('/api/auth/signup', { method: 'POST', body: JSON.stringify({ email, password, display_name }) }),
  logout: () => req('/api/auth/logout', { method: 'POST' }),
  redeemKey: (code: string) => req('/api/auth/redeem', { method: 'POST', body: JSON.stringify({ code }) }),
  adultToggle: (adult_opt_in: boolean) => req('/api/auth/adult-toggle', { method: 'POST', body: JSON.stringify({ adult_opt_in }) }),

  runtimeStatus: () => req('/api/runtime/status'),
  runtimeStart: (sage: boolean) => req(`/api/runtime/start?sage=${sage}`, { method: 'POST' }),
  runtimeStop: () => req('/api/runtime/stop', { method: 'POST' }),
  externalEngine: () => req<ExternalEngine>('/api/runtime/external'),
  stopExternal: (engine_id: string) => req('/api/runtime/stop-external', {
    method: 'POST', body: JSON.stringify({ engine_id }),
  }),
  runtimeRestart: (sage?: boolean) => req(`/api/runtime/restart${sage === undefined ? '' : `?sage=${sage}`}`, { method: 'POST' }),
  doctor: () => req('/api/runtime/doctor'),

  instances: () => req<{ configured: boolean; active: ComfyInstance | null; instances: ComfyInstance[] }>('/api/instances'),
  scanInstances: () => req<{ found: any[] }>('/api/instances/scan'),
  pickComfyFolder: async (title?: string): Promise<{ cancelled: boolean; path: string; valid?: boolean; info?: any; error?: string }> => {
    if (window.comfio?.pickFolder) {
      const picked = await window.comfio.pickFolder(title || 'Select ComfyUI Folder').catch(() => null);
      if (!picked) return { cancelled: true, path: '', error: 'Folder picker unavailable. Enter the path manually.' };
      return { cancelled: picked.canceled, path: picked.path };
    }
    return req<{ cancelled: boolean; path: string; valid: boolean; info?: any }>('/api/instances/pick-folder', { method: 'POST' });
  },
  addInstance: (path: string, name: string, set_active = true, install_hook = true) =>
    req('/api/instances/add', { method: 'POST', body: JSON.stringify({ path, name, set_active, install_hook }) }),
  activateInstance: (id: string) => req('/api/instances/activate', { method: 'POST', body: JSON.stringify({ id }) }),
  removeInstance: (id: string) => req('/api/instances/remove', { method: 'POST', body: JSON.stringify({ id }) }),

  drives: () => req('/api/drives'),
  addDrive: (path: string, name: string, is_primary: boolean) => req('/api/drives/add', { method: 'POST', body: JSON.stringify({ path, name, is_primary }) }),
  setPrimaryDrive: (loc_id: string) => req(`/api/drives/primary?loc_id=${encodeURIComponent(loc_id)}`, { method: 'POST' }),
  removeDrive: (loc_id: string) => req(`/api/drives/remove?loc_id=${encodeURIComponent(loc_id)}`, { method: 'POST' }),

  manifest: () => req('/api/store/manifest'),
  catalog: () => req<{ success: boolean; workflows: WorkflowItem[]; user: UserProfile | null; error?: string }>('/api/store/catalog'),
  inspectModels: (workflow: WorkflowItem) => req('/api/store/inspect-models', { method: 'POST', body: JSON.stringify({ workflow }) }),
  installWorkflow: (workflow: WorkflowItem) => req('/api/store/install', { method: 'POST', body: JSON.stringify({ workflow }) }),

  gallery: (source: 'output' | 'input', limit = 240) => req(`/api/gallery?limit=${limit}&source=${source}`),
  dlQueue: () => req('/api/models/queue'),
  hfSearch: (q: string, folder: string) => req(`/api/models/hf-search?q=${encodeURIComponent(q)}&folder=${encodeURIComponent(folder)}`),
  downloadModel: (url: string, folder: string, filename = '') => req('/api/models/download', { method: 'POST', body: JSON.stringify({ url, folder, filename }) }),
  scanJson: (name: string, json_text: string) => req('/api/models/scan-json', { method: 'POST', body: JSON.stringify({ name, json_text }) }),

  getSettings: () => req('/api/settings'),
  saveSettings: (payload: any) => req('/api/settings', { method: 'POST', body: JSON.stringify(payload) }),

  adminOverview: () => req('/api/admin/overview'),
  adminPublish: (payload: any) => req('/api/admin/workflows/publish', { method: 'POST', body: JSON.stringify(payload) }),
  adminUsers: () => req('/api/admin/users'),
  adminSetTier: (payload: any) => req('/api/admin/users/tier', { method: 'POST', body: JSON.stringify(payload) }),
  adminKeys: () => req('/api/admin/keys'),
  adminGenKeys: (count: number, days: number, adult_enabled: boolean) => req('/api/admin/keys/generate', { method: 'POST', body: JSON.stringify({ count, days, adult_enabled }) }),
  adminAnnounce: (payload: any) => req('/api/admin/announcements', { method: 'POST', body: JSON.stringify(payload) }),
};
