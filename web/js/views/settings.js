import { h, put, loading } from '../ui.js';
import { api, isAbort } from '../api.js';

export async function view(root, { signal }) {
  put(root, loading());
  const s = await api('/settings', { signal });
  const status = h('span', { role: 'status' });
  const depthOut = h('output', { for: 'depth' });
  const say = (d) => { depthOut.textContent = `Depth ${d}. ` + (d < 14 ? 'Fast, but misses deeper ideas.' : d <= 18 ? 'A good balance.' : 'Thorough, and much slower.'); };
  const depth = h('input', { type: 'range', id: 'depth', min: 8, max: 24, step: 1, value: s.depth, oninput: () => say(depth.value) });
  say(s.depth);
  const cc = h('input', { type: 'text', id: 'cc', value: s.chesscom_user || '', autocapitalize: 'none', spellcheck: 'false', autocomplete: 'off' });
  const li = h('input', { type: 'text', id: 'li', value: s.lichess_user || '', autocapitalize: 'none', spellcheck: 'false', autocomplete: 'off' });
  const auto = h('input', { type: 'checkbox', id: 'auto', checked: !!s.auto_analyze });
  const save = h('button.btn.primary', null, 'Save');
  save.type = 'submit';
  put(root, h('div.head', null, h('h1', null, 'Settings')), h('form.panel.settings', { oninput: () => put(status), onsubmit: async (e) => {
    e.preventDefault(); save.disabled = true; put(status, 'Saving…');
    try {
      await api('/settings', { body: { chesscom_user: cc.value.trim(), lichess_user: li.value.trim(), depth: +depth.value, auto_analyze: auto.checked }, signal });
      put(status, 'Saved');
    } catch (err) { if (!isAbort(err)) put(status, h('span.err', { role: 'alert' }, err.message)); }
    save.disabled = false;
  } },
  h('label', null, 'Chess.com username', cc), h('label', null, 'Lichess username', li),
  h('p.dim', null, 'Used to fetch your public games and to know which side was yours.'),
  h('label', { for: 'depth' }, 'How deeply to analyse'), depth, h('p.dim', null, depthOut, ' Applies to games analysed from now on.'),
  h('label.check', null, auto, 'Analyse games as soon as they are imported'),
  h('div.row', null, save, status)));
}
