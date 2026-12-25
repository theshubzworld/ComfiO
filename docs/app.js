const STORAGE_KEY = 'comfio-site-theme';
const VALID_THEMES = ['paper', 'matcha', 'dark', 'espresso'];
const REPO = 'theshubzworld/ComfiO';
const FALLBACK = {
  version: '0.2.8',
  setupUrl: 'https://github.com/theshubzworld/ComfiO/releases/download/v0.2.8/ComfiO-Setup-0.2.8.exe',
  setupSize: 83086597,
  setupSha: '08C65189F77B74FBF99C5F06E29A8E95A01E419F134291320CD1410BD77EFCF2',
  portableUrl: 'https://github.com/theshubzworld/ComfiO/releases/download/v0.2.8/ComfiO-Portable-0.2.8.exe',
  portableSize: 82633492,
  portableSha: 'CED730F077D0B82E551BD79CC4E50255150C31184CB55177A31ECD3B33E01580',
};

function applyTheme(name) {
  const normalized = name === 'light' ? 'paper' : name;
  const theme = VALID_THEMES.includes(normalized) ? normalized : 'paper';
  document.documentElement.dataset.theme = theme;
  try {
    localStorage.setItem(STORAGE_KEY, theme);
  } catch { /* ignore storage errors */ }

  document.querySelectorAll('[data-set-theme]').forEach((el) => {
    el.classList.toggle('active', el.getAttribute('data-set-theme') === theme);
  });
  document.querySelectorAll('[data-swatch-theme]').forEach((el) => {
    el.classList.toggle('active', el.getAttribute('data-swatch-theme') === theme);
  });
}

function initThemes() {
  let initial = document.documentElement.dataset.theme || 'paper';
  try {
    const saved = localStorage.getItem(STORAGE_KEY);
    if (saved) initial = saved;
  } catch { /* ignore */ }
  applyTheme(initial);

  document.querySelectorAll('[data-set-theme]').forEach((btn) => {
    btn.addEventListener('click', () => applyTheme(btn.getAttribute('data-set-theme')));
  });
  document.querySelectorAll('[data-swatch-theme]').forEach((btn) => {
    btn.addEventListener('click', () => applyTheme(btn.getAttribute('data-swatch-theme')));
  });
}

function initMobileMenu() {
  const toggle = document.querySelector('.menu-toggle');
  const nav = document.getElementById('site-nav');
  if (!toggle || !nav) return;
  toggle.addEventListener('click', () => {
    const open = nav.classList.toggle('open');
    toggle.setAttribute('aria-expanded', String(open));
  });
  nav.querySelectorAll('a').forEach((link) => {
    link.addEventListener('click', () => {
      nav.classList.remove('open');
      toggle.setAttribute('aria-expanded', 'false');
    });
  });
}

function initMonitorDock() {
  const tabs = document.querySelectorAll('.dock-tab');
  const panels = document.querySelectorAll('.stage-panel');
  tabs.forEach((tab) => {
    tab.addEventListener('click', () => {
      const target = tab.getAttribute('data-stage');
      tabs.forEach((t) => {
        t.classList.toggle('active', t === tab);
        t.setAttribute('aria-selected', String(t === tab));
      });
      panels.forEach((p) => {
        p.classList.toggle('active', p.getAttribute('data-panel') === target);
      });
    });
  });
}

function initRefTabs() {
  const tabs = document.querySelectorAll('.panel-tab');
  const panes = document.querySelectorAll('.tab-pane');
  tabs.forEach((tab) => {
    tab.addEventListener('click', () => {
      const target = tab.getAttribute('data-tab');
      tabs.forEach((t) => t.classList.toggle('active', t === tab));
      panes.forEach((p) => p.classList.toggle('active', p.getAttribute('data-pane') === target));
    });
  });
}

function fmtMB(bytes) {
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

function applyRelease(data) {
  document.querySelectorAll('[data-version-label]').forEach((el) => {
    el.textContent = `v${data.version}`;
  });
  document.querySelectorAll('[data-version-raw]').forEach((el) => {
    el.textContent = data.version;
  });
  document.querySelectorAll('[data-download-setup]').forEach((el) => {
    el.setAttribute('href', data.setupUrl);
  });
  document.querySelectorAll('[data-download-portable]').forEach((el) => {
    el.setAttribute('href', data.portableUrl);
  });
  const setupMeta = document.getElementById('setup-size');
  const portableMeta = document.getElementById('portable-size');
  const setupSha = document.getElementById('setup-sha');
  const portableSha = document.getElementById('portable-sha');
  if (setupMeta && data.setupSize) setupMeta.textContent = fmtMB(data.setupSize);
  if (portableMeta && data.portableSize) portableMeta.textContent = fmtMB(data.portableSize);
  if (setupSha && data.setupSha) setupSha.textContent = data.setupSha;
  if (portableSha && data.portableSha) portableSha.textContent = data.portableSha;
}

async function hydrateRelease() {
  applyRelease(FALLBACK);
  try {
    const [relRes, repoRes] = await Promise.all([
      fetch(`https://api.github.com/repos/${REPO}/releases/latest`),
      fetch(`https://api.github.com/repos/${REPO}`),
    ]);
    if (relRes.ok) {
      const rel = await relRes.json();
      const assets = Array.isArray(rel.assets) ? rel.assets : [];
      const setup = assets.find((a) => /ComfiO-Setup-.*\.exe$/i.test(a.name));
      const portable = assets.find((a) => /ComfiO-Portable-.*\.exe$/i.test(a.name));
      const tagVersion = String(rel.tag_name || '').replace(/^v/i, '') || FALLBACK.version;
      applyRelease({
        version: tagVersion,
        setupUrl: setup ? setup.browser_download_url : FALLBACK.setupUrl,
        setupSize: setup ? setup.size : FALLBACK.setupSize,
        setupSha: setup && setup.digest ? setup.digest.replace(/^sha256:/i, '').toUpperCase() : FALLBACK.setupSha,
        portableUrl: portable ? portable.browser_download_url : FALLBACK.portableUrl,
        portableSize: portable ? portable.size : FALLBACK.portableSize,
        portableSha: portable && portable.digest ? portable.digest.replace(/^sha256:/i, '').toUpperCase() : FALLBACK.portableSha,
      });
      const totalDl = assets.reduce((sum, a) => sum + (a.download_count || 0), 0);
      const dlEl = document.getElementById('release-downloads');
      if (dlEl) dlEl.textContent = `${totalDl.toLocaleString()} downloads`;
    }
    if (repoRes.ok) {
      const repo = await repoRes.json();
      const starsEl = document.getElementById('repo-stars');
      if (starsEl && typeof repo.stargazers_count === 'number') {
        starsEl.textContent = `${repo.stargazers_count.toLocaleString()} stars`;
      }
    }
  } catch { /* fallback data already rendered */ }
}

initThemes();
initMobileMenu();
initMonitorDock();
initRefTabs();
hydrateRelease();
