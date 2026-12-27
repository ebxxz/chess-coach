import { h, put, icon, toast, plural, num, cap, fmtDate, loading, errorBox, segmented } from '../ui.js';
import { api, sleep, isAbort } from '../api.js';
import { badge } from '../study.js';
import { CLASSES } from '../chess.js';

const PAGE = 50;
const RESULT = { win: 'Won', loss: 'Lost', draw: 'Drew' };

export async function view(root, { signal }) {
  let games = [], total = 0, jobs = { running: null, queued: 0, progress: 0 }, polling = false;
  const settings = await api('/settings', { signal }).catch((e) => { if (isAbort(e)) throw e; return {}; });
  const list = h('div.game-list'), bar = h('div.jobs', { 'aria-live': 'polite' }), more = h('div.more');
  const importer = h('section.panel.import', { 'aria-label': 'Import games' });
  const headline = h('h1', null, 'Your games');
  const body = h('div', null, loading('Loading your games…'));
  put(root, body);
  const rows = new Map();

  // ---- import form
  function importForm(first) {
    let source = settings.lichess_user && !settings.chesscom_user ? 'lichess' : 'chesscom';
    const status = h('p.form-status', { role: 'status' });
    const fields = h('div.fields');
    const go = h('button.btn.primary', { onclick: null }, 'Import games');
    go.type = 'submit';
    const draw = () => {
      if (source === 'pgn') {
        const text = h('textarea', { id: 'pgn', rows: 6, required: true, spellcheck: 'false', placeholder: '[Event "…"]\n1. e4 e5 2. Nf3 …' });
        put(fields, h('label.wide', { for: 'pgn' }, 'PGN text, one or more games'), text,
          h('label', null, 'Or open a .pgn file', h('input', { type: 'file', id: 'pgnfile', accept: '.pgn,.txt', onchange: async (e) => { const f = e.target.files[0]; if (f) text.value = await f.text(); } })),
          h('label', null, 'Your name in these games', h('input', { id: 'user', type: 'text', autocomplete: 'off', placeholder: 'So I know which side is yours' })));
      } else if (source === 'chesscom_link') {
        put(fields, h('label.wide', null, 'Link to the game', h('input', { id: 'url', type: 'text', inputmode: 'url', required: true, autocomplete: 'off', autocapitalize: 'none', spellcheck: 'false', placeholder: 'https://www.chess.com/game/…' })),
          h('label', null, 'Your chess.com username', h('input', { id: 'user', type: 'text', autocomplete: 'username', autocapitalize: 'none', spellcheck: 'false', placeholder: 'So I know which side is yours', value: settings.chesscom_user || '' })));
      } else {
        put(fields, h('label', null, `${source === 'lichess' ? 'Lichess' : 'Chess.com'} username`, h('input', { id: 'user', type: 'text', required: true, autocomplete: 'username', autocapitalize: 'none', spellcheck: 'false', value: settings[source + '_user'] || '' })),
          h('label.short', null, 'Latest games', h('input', { id: 'max', type: 'number', min: 1, max: 500, required: true, value: 20 })));
      }
    };
    const form = h('form', { onsubmit: async (e) => {
      e.preventDefault();
      const user = form.querySelector('#user').value.trim();
      const req = source === 'pgn' ? { source, pgn: form.querySelector('#pgn').value, username: user || null }
        : source === 'chesscom_link' ? { source, url: form.querySelector('#url').value, username: user || null }
        : { source, username: user, max: +form.querySelector('#max').value };
      go.disabled = true;
      put(status, h('span.spinner'), source === 'pgn' ? 'Reading the games…' : 'Fetching games. This can take a few seconds…');
      try {
        const r = await api('/import', { body: req, signal });
        const said = r.imported ? `Imported ${plural(r.imported, 'game')}` + (r.duplicates ? `, ${r.duplicates} were already here.` : '.')
          : r.duplicates && source === 'chesscom_link' ? 'You already have this game.'
          : r.duplicates ? 'No new games. You already have all of these.' : 'No games found.';
        if (source === 'chesscom_link') { if (user) settings.chesscom_user = user; } else if (source !== 'pgn') settings[source + '_user'] = user;
        await refresh();
        if (first && r.imported) toast(said); else put(status, said);
      } catch (err) { if (!isAbort(err)) put(status, h('span.err', { role: 'alert' }, err.message)); }
      go.disabled = false;
    } }, segmented('source', 'Where from', [['chesscom', 'Chess.com'], ['chesscom_link', 'Chess.com link'], ['lichess', 'Lichess'], ['pgn', 'Paste PGN']], source, (v) => { source = v; draw(); put(status); }), fields, h('div.row', null, go, status));
    draw();
    return form;
  }

  // ---- list
  function statusEl(g) {
    if (g.status === 'analyzing') {
      const p = Math.round((g.progress || 0) * 100);
      return h('div.status', null, h('div.progress', { role: 'progressbar', 'aria-valuenow': p, 'aria-valuemin': 0, 'aria-valuemax': 100, 'aria-label': 'Analysis' }, h('i', { vars: { '--p': p + '%' } })), h('span.dim', null, `Analysing ${p}%`));
    }
    if (g.status === 'queued') return h('div.status.dim', null, 'Waiting for its turn');
    if (g.status === 'done' && g.summary) {
      const c = ['blunder', 'mistake', 'miss', 'inaccuracy'].filter((k) => g.summary[k]);
      return h('div.status.counts', null, c.length ? c.map((k) => h('span.count', { title: plural(g.summary[k], CLASSES[k].label.toLowerCase(), { missed: '' }[k] || CLASSES[k].label.toLowerCase() + 's') }, badge(k), h('span', null, g.summary[k]), h('span.vh', null, ` ${CLASSES[k].label}`))) : h('span.dim', null, 'No mistakes found'));
    }
    if (g.status === 'done') return h('div.status.dim', null, 'Analysed');
    return h('div.status', null, g.status === 'error' && h('span.err', { title: g.error }, 'Analysis failed'),
      h('button.btn.small', { onclick: (e) => { e.target.disabled = true; analyse({ ids: [g.id] }); } }, g.status === 'error' ? 'Try again' : 'Analyse'));
  }

  function row(g) {
    const me = g.user_color, foe = me === 'white' ? 'black' : 'white';
    const del = h('button.icon-btn.del', { 'aria-label': `Delete game ${g.white} against ${g.black}`, title: 'Delete', onclick: () => {
      if (del.classList.contains('sure')) return remove(g);
      del.classList.add('sure'); put(del, 'Delete?');
      setTimeout(() => { if (del.isConnected) { del.classList.remove('sure'); put(del, icon('bin')); } }, 3000);
    } }, icon('bin'));
    return h('article.game-row', null,
      h('span.result.' + (g.user_result || 'none'), null, RESULT[g.user_result] || (g.result === '*' ? 'Open' : g.result.replace('1/2-1/2', '½–½').replace('-', '–'))),
      h('div.who', null, h('a', { href: `#/game/${g.id}` }, me ? [h('span.disc.' + me, { 'aria-hidden': 'true' }), `${me === 'white' ? 'White' : 'Black'} against ${g[foe]}`] : `${g.white} – ${g.black}`),
        h('span.dim', null, [me && g[foe + '_elo'], g.time_class && cap(g.time_class), fmtDate(g.date)].filter(Boolean).join(', '))),
      h('div.op', null, g.opening || 'Unknown opening', g.eco && h('span.dim', null, ' ' + g.eco)),
      h('div.acc', null, g.summary && g.summary.accuracy !== null ? [h('b', null, num(g.summary.accuracy)), h('span.dim', null, '% accuracy')] : ''),
      statusEl(g), del);
  }

  function draw() {
    if (!total) {
      put(body, h('div.first', null, h('div', null, h('h1', null, 'Start with games you have played'),
        h('p.lede', null, 'Bring in some recent games. Each one is checked on this computer, and every mistake gets a plain explanation: what went wrong, what the better move does, and how to carry on from there.'),
        h('p.dim', null, 'Nothing leaves your machine except the request to Chess.com or Lichess for your public games.')),
        put(importer, importForm(true))));
      return;
    }
    if (!list.isConnected) {
      put(body, h('div.head', null, headline, h('p.dim.total')), h('details.panel.import-more', null, h('summary', null, 'Import more games'), importForm(false)), bar, list, more);
    }
    body.querySelector('.total').textContent = plural(total, 'game');
    const keep = new Set();
    games.forEach((g, i) => {
      const sig = JSON.stringify(g);
      let r = rows.get(g.id);
      if (!r || r.sig !== sig) {
        const el = row(g);
        if (r) r.el.replaceWith(el);
        rows.set(g.id, r = { sig, el });
      }
      if (list.children[i] !== r.el) list.insertBefore(r.el, list.children[i] || null);
      keep.add(g.id);
    });
    for (const [id, r] of rows) if (!keep.has(id)) { r.el.remove(); rows.delete(id); }
    put(more, games.length < total && h('button.btn', { onclick: (e) => { e.target.disabled = true; page(); } }, `Show more (${total - games.length} left)`));
    drawJobs();
  }

  function drawJobs() {
    const busy = jobs.running !== null || jobs.queued > 0, fresh = games.filter((g) => g.status === 'new').length;
    put(bar, busy ? h('p', null, h('span.spinner'), jobs.queued ? `Analysing, ${plural(jobs.queued, 'more game')} waiting. You can already open finished games.` : 'Analysing your last game in the queue.')
      : fresh ? h('div.row', null, h('p', null, `${plural(fresh, 'game')}${games.length < total ? ' on this page' : ''} not analysed yet.`), h('button.btn.primary', { onclick: (e) => { e.target.disabled = true; analyse({ all: true }); } }, 'Analyse all')) : null);
  }

  // ---- data
  const get = (offset, limit) => api(`/games?limit=${limit}&offset=${offset}`, { signal });
  let turn = 0;
  async function refresh() {
    const mine = ++turn;
    const r = await get(0, Math.max(PAGE, games.length));
    if (mine !== turn) return;
    games = r.games; total = r.total;
    jobs = await api('/jobs', { signal });
    if (mine !== turn) return;
    draw();
    poll();
  }
  async function page() {
    const mine = ++turn;
    try {
      const r = await get(games.length, PAGE);
      if (mine === turn) { const have = new Set(games.map((g) => g.id)); games = games.concat(r.games.filter((g) => !have.has(g.id))); total = r.total; }
    } catch (e) { if (!isAbort(e)) toast(e.message, true); }
    if (!signal.aborted) draw();
  }
  async function poll() {
    if (polling) return;
    polling = true;
    let was = jobs.running, fails = 0;
    try {
      while ((jobs.running !== null || jobs.queued) && fails < 10) {
        await sleep(900 * (1 + fails), signal);
        try { jobs = await api('/jobs', { signal }); fails = 0; } catch (e) { if (isAbort(e)) throw e; fails++; continue; }
        const g = games.find((x) => x.id === jobs.running);
        if (jobs.running !== was || !g) { was = jobs.running; const mine = ++turn; const r = await get(0, Math.max(PAGE, games.length)); if (mine === turn) { games = r.games; total = r.total; } }
        else { g.status = 'analyzing'; g.progress = jobs.progress; }
        draw();
      }
      if (fails) put(bar, h('p.err', null, 'Lost contact with the chess coach program.'));
    } catch (e) { if (!isAbort(e)) toast(e.message, true); }
    polling = false;
  }
  async function analyse(body) {
    try { await api('/analyze', { body, signal }); await refresh(); } catch (e) { if (!isAbort(e)) { toast(e.message, true); rows.clear(); put(list); draw(); } }
  }
  async function remove(g) {
    try { await api(`/games/${g.id}`, { method: 'DELETE', signal }); await refresh(); } catch (e) { if (!isAbort(e)) toast(e.message, true); }
  }

  try { await refresh(); } catch (e) { if (isAbort(e)) throw e; put(body, errorBox(e, () => view(root, { signal }))); }
}
