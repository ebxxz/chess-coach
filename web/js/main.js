import { h, put, icon, errorBox } from './ui.js';
import { isAbort } from './api.js';

const load = {
  games: () => import('./views/games.js'), game: () => import('./views/review.js'),
  mistakes: () => import('./views/mistakes.js'), practice: () => import('./views/practice.js'),
  play: () => import('./views/play.js'),
  openings: () => import('./views/openings.js'), traps: () => import('./views/traps.js'), test: () => import('./views/test.js'), settings: () => import('./views/settings.js'),
};
const main = document.getElementById('main');
let current = null, onKey = null;

export function parseHash() {
  const [path, q] = location.hash.replace(/^#\/?/, '').split('?');
  const [name, ...args] = path.split('/').map((p) => { try { return decodeURIComponent(p); } catch { return p; } });
  return { name: load[name] ? name : 'games', args: args.filter(Boolean), query: new URLSearchParams(q) };
}

async function route() {
  current?.abort();
  const ctl = current = new AbortController(), { signal } = ctl;
  const { name, args, query } = parseHash();
  onKey = null;
  const active = name === 'game' ? 'games' : name;
  for (const a of document.querySelectorAll('[data-nav]')) {
    if (a.dataset.nav === active) { a.setAttribute('aria-current', 'page'); a.scrollIntoView({ block: 'nearest', inline: 'center' }); } else a.removeAttribute('aria-current');
  }
  const root = h('div.view.' + name);
  put(main, root);
  main.dataset.view = name;
  scrollTo(0, 0);
  const title = (t) => { document.title = t ? `${t} · Chess coach` : 'Chess coach'; };
  title(name === 'game' ? 'Review' : document.querySelector(`[data-nav="${active}"]`).textContent);
  try {
    const { view } = await load[name]();
    if (signal.aborted) return;
    await view(root, {
      args, query, signal, title,
      keys: (fn) => { if (!signal.aborted) onKey = fn; },
      /** Update the address without re-routing. */
      address: (hash) => { if (!signal.aborted) history.replaceState(null, '', hash); },
    });
  } catch (e) {
    if (isAbort(e) || signal.aborted) return;
    console.error(e);
    put(root, errorBox(e, route));
  }
}

addEventListener('hashchange', route);
addEventListener('keydown', (e) => {
  if (!onKey || e.ctrlKey || e.metaKey || e.altKey || e.defaultPrevented) return;
  const t = e.target;
  if (t.closest('textarea, select, [role="dialog"]') || (t.matches('input') && !t.matches('[type="checkbox"]'))) return;
  if (onKey(e.key, t) === true) e.preventDefault();
});
document.getElementById('skip').addEventListener('click', (e) => { e.preventDefault(); main.focus(); });

// ---- theme
const btn = document.getElementById('theme'), dark = matchMedia('(prefers-color-scheme: dark)');
const isDark = () => (document.documentElement.dataset.theme || (dark.matches ? 'dark' : 'light')) === 'dark';
function paintTheme() {
  put(btn, icon(isDark() ? 'sun' : 'moon'));
  btn.setAttribute('aria-label', isDark() ? 'Use light colours' : 'Use dark colours');
  btn.title = btn.getAttribute('aria-label');
}
btn.addEventListener('click', () => {
  const next = isDark() ? 'light' : 'dark';
  document.documentElement.dataset.theme = next;
  try { localStorage.setItem('coach.theme', next); } catch { /* fine */ }
  paintTheme();
});
dark.addEventListener('change', paintTheme);
paintTheme();
route();
