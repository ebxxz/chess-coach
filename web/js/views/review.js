import { h, put, icon, plural, num, store, loading, errorBox, segmented, toast, cap, fmtDate } from '../ui.js';
import { api, explain, themes, sleep, isAbort } from '../api.js';
import { Stage } from '../stage.js';
import { Study, badge, moment, legend } from '../study.js';
import { winGraph } from '../charts.js';
import { CLASSES, MISTAKES, isMistake, numbered, other } from '../chess.js';

const clock = (t) => (t === null || t === undefined ? null : t >= 60 ? `${Math.floor(t / 60)}:${String(Math.floor(t % 60)).padStart(2, '0')}` : `${t.toFixed(t < 10 ? 1 : 0)}s`);

export async function view(root, ctx) {
  const { args, query, signal } = ctx, id = args[0];
  put(root, loading('Opening the game…'));
  const [data, themeMap] = await Promise.all([api(`/games/${encodeURIComponent(id)}`, { signal }), themes().catch(() => ({}))]);
  const { game, start_fen } = data;
  let { analysis, moves } = data;
  const N = moves.length;
  let side = game.user_color || store.get('side.' + id, null);
  let ply = 0, before = false, tryFirst = store.get('tryFirst', false), attempt = null;
  let trail = []; // moves the user tried from here: {fen, uci, san, after, move?, error?}
  const revealed = new Set();
  const fenAt = (p) => (p ? moves[p - 1].fen : start_fen);
  const played = (p) => analysis?.moves[p - 1];
  const mistakes = () => (analysis ? analysis.moves.filter((m) => m.color === side && isMistake(m.class) && m.explanation) : []);
  const names = { white: { name: game.white, elo: game.white_elo }, black: { name: game.black, elo: game.black_elo } };
  ctx.title(`${game.white} – ${game.black}`);

  const stage = new Stage({ orientation: side || 'white', on: { move: onMove, step } });
  const study = new Study(stage, { base: drawBoard, themes: themeMap });
  const nav = h('div.walk'), panel = h('div.coach-body', { 'aria-live': 'off' }), list = h('div.moves', { role: 'group', 'aria-label': 'Moves' }), graphBox = h('div.graph');
  let graph = null, cells = [];
  put(root,
    h('div.head.compact', null, h('h1', null, `${game.white} – ${game.black}`), h('p.dim', null, [game.result.replace('1/2-1/2', '½–½').replace('1-0', '1–0').replace('0-1', '0–1'), game.opening, fmtDate(game.date)].filter(Boolean).join(', '),
      /^https?:\/\//.test(game.url || '') && [' ', h('a', { href: game.url, target: '_blank', rel: 'noreferrer noopener' }, 'Original game')])),
    h('div.review-grid', null, h('div.board-col', null, stage.el, graphBox), h('section.coach', { 'aria-label': 'Coach' }, nav, panel), h('section.moves-col', { 'aria-label': 'Move list' }, list)));

  // ---- where are we
  function goto(p, view = 'after', keepAddress) {
    ply = Math.max(0, Math.min(N, p));
    before = view === 'before' && !!played(ply)?.explanation;
    trail = []; attempt = null; study.reset();
    if (!keepAddress) ctx.address(`#/game/${encodeURIComponent(id)}` + (ply ? `?ply=${ply}${before ? '&m=1' : ''}` : ''));
    draw();
  }
  function step(d) {
    if (study.step(d)) return;
    if (trail.length) { if (d === -1) { trail.pop(); attempt = null; study.reset(); draw(); } else if (d === 'first') goto(ply, before ? 'before' : 'after'); return; }
    if (d === 'first') goto(0); else if (d === 'last') goto(N);
    else if (before) goto(d > 0 ? ply : ply - 1); else goto(ply + d);
  }
  function walk(d) {
    const all = mistakes().map((m) => m.ply);
    if (!all.length) return;
    const at = all.indexOf(ply);
    const next = at >= 0 && (before || trail.length) ? all[at + d] : at >= 0 && d > 0 && !before ? all[at + 1] : d > 0 ? all.find((p) => p > ply) ?? (ply ? undefined : all[0]) : all.filter((p) => p < ply).pop();
    if (next) goto(next, 'before');
  }
  const hiding = () => tryFirst && !trail.length && isMistake(played(ply)?.class) && played(ply).color === side && !!played(ply).explanation && !revealed.has(ply);

  // ---- user moves on the board
  function onMove(m, fen) {
    const game0 = !study.active && !trail.length;
    if (game0 && before && hiding()) return tryMove(m, fen);
    if (game0 && before && m.uci === played(ply).uci) return goto(ply);
    if (game0 && !before && ply < N && moves[ply].uci === m.uci) return goto(ply + 1);
    ask(m, fen);
  }
  /** Put a move on the board and fetch its explanation. Null when the user has moved on meanwhile. */
  async function lookAt(m, fen) {
    const t = { fen, uci: m.uci, san: m.san, after: m.fen };
    trail.push(t);
    study.reset();
    draw();
    try { t.move = await explain(fen, m.uci); } catch (e) { t.error = e; }
    return signal.aborted || trail[trail.length - 1] !== t ? null : t;
  }
  async function ask(m, fen) { attempt = null; if (await lookAt(m, fen)) draw(); }
  async function tryMove(m, fen) {
    const goal = played(ply);
    if (m.uci === goal.best?.uci) { revealed.add(ply); attempt = { ok: `Yes. ${goal.best.san} is the best move.` }; draw(); return; }
    attempt = { busy: true };
    const t = await lookAt(m, fen);
    if (!t) return;
    if (t.move && t.move.win_loss <= 3) attempt = { ok: `${m.san} works too: it is about as good. The engine’s first choice was ${goal.best.san}.` };
    else if (t.move) attempt = { no: m.uci === goal.uci ? 'That is the move from the game.' : isMistake(t.move.class) ? `${m.san} is not it yet.` : `${m.san} is playable, but there is something better.` };
    draw();
  }

  // ---- drawing
  function draw() { drawBoard(); drawNav(); drawPanel(); drawMoves(); }

  function drawBoard() {
    if (study.active) return study.draw();
    const last = trail[trail.length - 1], mv = played(ply), clocks = {};
    for (const c of ['white', 'black']) for (let p = before ? ply - 1 : ply; p > 0; p--) if (played(p)?.color === c) { clocks[c] = clock(played(p).clock); break; }
    if (last) {
      const c = last.move?.class;
      return stage.show({ fen: last.after, lastMove: last.uci, movable: 'turn', names, eval: last.move?.eval_after,
        tone: c ? (isMistake(c) ? 'bad' : 'good') : '', badge: c && CLASSES[c].glyph && { sq: last.uci.slice(2, 4), cls: c, glyph: CLASSES[c].glyph },
        captionTone: 'aside', caption: h('div.cap-head', null, h('strong', null, `Your idea: ${numbered(last.fen, last.san)}`),
          h('button.btn.small', { onclick: () => goto(ply, before ? 'before' : 'after') }, 'Back to the game')) });
    }
    if (before) {
      const hide = hiding();
      return stage.show({ ...moment(mv, { hideBest: hide }), movable: 'turn', names, clocks,
        caption: hide ? h('p', null, `${cap(side)} to move. Find something better than ${mv.san}.`)
          : [h('p', null, `Before ${numbered(mv.fen_before, mv.san)}`), legend(`Played: ${mv.san}`, `Better: ${mv.best.san}`)] });
    }
    const cls = mv?.class, ex = !hiding() && isMistake(cls);
    stage.show({ fen: fenAt(ply), lastMove: ply ? moves[ply - 1].uci : null, movable: 'turn', names, clocks, eval: analysis?.evals[ply],
      tone: ex ? 'bad' : '', badge: ex && { sq: moves[ply - 1].uci.slice(2, 4), cls, glyph: CLASSES[cls].glyph },
      caption: h('p', null, ply ? [h('b.san', null, numbered(fenAt(ply - 1), moves[ply - 1].san)), ply === N ? ' End of the game.' : ''] : 'Starting position',
        ply < N && h('span.dim.hint', null, ' Play any move on the board to ask about it.')) });
  }

  function drawNav() {
    const all = mistakes(), at = all.findIndex((m) => m.ply === ply);
    if (!analysis || !side || !all.length) { put(nav); nav.hidden = true; return; }
    nav.hidden = false;
    const had = nav.contains(document.activeElement) ? document.activeElement.dataset.k : null;
    put(nav, h('div.walk-main', null,
      h('button.icon-btn', { 'aria-label': 'Previous mistake', title: 'Previous mistake (up arrow)', 'data-k': 'p', 'aria-disabled': !all.some((m) => m.ply < ply) && 'true', onclick: () => walk(-1) }, icon('prev')),
      h('strong', { 'aria-live': 'polite' }, at >= 0 ? `Mistake ${at + 1} of ${all.length}` : plural(all.length, 'mistake')),
      h('button.icon-btn', { 'aria-label': 'Next mistake', title: 'Next mistake (down arrow)', 'data-k': 'n', 'aria-disabled': !(all.some((m) => m.ply > ply) || (at >= 0 && !before)) && 'true', onclick: () => walk(1) }, icon('next'))),
    h('label.check', null, h('input', { type: 'checkbox', checked: tryFirst, 'data-k': 't', onchange: (e) => { tryFirst = e.target.checked; store.set('tryFirst', tryFirst); if (tryFirst) revealed.delete(ply); attempt = null; if (hiding() && !before) goto(ply, 'before'); else { study.reset(); draw(); } } }), 'Try it yourself first'),
    h('div.pips', { 'aria-hidden': 'true' }, all.map((m, i) => h('i' + (i === at ? '.on' : ''), null))));
    if (had) nav.querySelector(`[data-k="${had}"]`)?.focus();
  }

  function drawPanel() {
    study.views = [];
    const last = trail[trail.length - 1], mv = played(ply);
    const out = [];
    if (last) {
      if (last.error) out.push(errorBox(last.error, () => { trail.pop(); ask({ uci: last.uci, san: last.san, fen: last.after }, last.fen); }));
      else if (!last.move) out.push(loading(`Looking at ${last.san}…`));
      else {
        const no = attempt?.no;
        const lead = attempt && (attempt.no || attempt.ok) && h('div.verdict.' + (no ? 'no' : 'yes'), null, h('p', null, attempt.ok || no),
          h('div.row', null, no && h('button.btn', { onclick: () => goto(ply, 'before') }, 'Try again'),
            h('button.btn', { onclick: () => { revealed.add(ply); goto(ply, 'before'); } }, no ? 'Show the answer' : 'Show the game’s explanation')));
        out.push(study.card(last.move, { lead, hideBest: !!no, onTry: (fen, a) => tryAlt(fen, a),
          title: attempt ? undefined : isMistake(last.move.class) ? `Why not ${last.san}?` : `${numbered(last.fen, last.san)}` }));
      }
    } else if (!analysis) out.push(waiting());
    else if (!side) out.push(chooseSide());
    else if (!ply) out.push(intro());
    else if (hiding()) {
      out.push(h('article.note', null, h('header', null, badge(mv.class), h('div', null, h('h2', null, numbered(mv.fen_before, mv.san)), h('p.dim', null, `${CLASSES[mv.class].label}. Winning chances fell by ${Math.round(mv.win_loss)} points`))),
        h('p.headline', null, 'What would you play instead?'),
        h('p', null, before ? 'Make your move on the board. Take your time: look at checks, captures and threats first.' : 'Go back one move and find something better.'),
        h('div.row', null, !before && h('button.btn.primary', { onclick: () => goto(ply, 'before') }, 'Try it'),
          h('button.btn', { onclick: () => { revealed.add(ply); goto(ply, 'before'); } }, 'Show the answer'))));
    } else {
      const lead = [attempt?.ok && h('div.verdict.yes', null, h('p', null, attempt.ok)), mv.color !== side && isMistake(mv.class) && h('p.whose', null, 'Your opponent’s move')];
      const card = study.card(mv, { lead, onTry: tryAlt });
      if (mv.explanation) card.querySelector('header').append(h('button.btn.small', { onclick: () => goto(ply, before ? 'after' : 'before') }, before ? 'See it played' : 'Show arrows'));
      out.push(card);
    }
    put(panel, out);
    if (panel.scrollTop) panel.scrollTop = 0;
  }
  async function tryAlt(fen, a) {
    try {
      const { moves: legalNow } = await api('/legal', { body: { fen }, signal });
      const m = legalNow.find((x) => x.uci === a.uci);
      if (m) { trail = []; ask(m, fen); }
    } catch (e) { if (!isAbort(e)) toast(e.message, true); }
  }

  function chooseSide() {
    return h('article.note', null, h('h2', null, 'Whose mistakes do you want to look at?'), h('div.choices', null, ['white', 'black'].map((c) =>
      h('button.btn', { onclick: () => { side = c; store.set('side.' + id, c); stage.flip(c); drawGraph(); draw(); } }, h('span.disc.' + c), game[c]))));
  }

  function intro() {
    const all = mistakes(), c = analysis.counts[side] || {}, foe = other(side);
    const worst = [...all].sort((a, b) => b.win_loss - a.win_loss)[0];
    return h('article.note', null,
      h('p.headline', null, all.length ? `There ${all.length === 1 ? 'is one moment' : `are ${all.length} moments`} worth going back to.` : 'A clean game. No real mistakes on your side.'),
      h('div.big-stats', null, h('div', null, h('b', null, num(analysis.accuracy[side])), h('span', null, '% accuracy')), h('div', null, h('b', null, num(analysis.accuracy[foe])), h('span', null, `% for ${game[foe]}`))),
      h('ul.tally', null, MISTAKES.filter((k) => c[k]).map((k) => h('li', null, badge(k), ` ${c[k]} ${c[k] === 1 ? CLASSES[k].label.toLowerCase() : { inaccuracy: 'inaccuracies', miss: 'missed chances' }[k] || k + 's'}`))),
      worst && h('p', null, `The costliest was ${numbered(worst.fen_before, worst.san)}.`),
      h('div.row', null, all.length ? h('button.btn.primary', { onclick: () => goto(all[0].ply, 'before') }, 'Walk through my mistakes') : null),
      !game.user_color && segmented('side', 'Whose mistakes', [['white', game.white], ['black', game.black]], side, (v) => { side = v; store.set('side.' + id, v); stage.flip(v); draw(); }),
      h('p.dim.keys', null, h('kbd', null, '←'), ' ', h('kbd', null, '→'), ' step   ', h('kbd', null, '↑'), ' ', h('kbd', null, '↓'), ' mistakes   ', h('kbd', null, 'f'), ' flip'));
  }

  function waiting() {
    if (game.status === 'queued' || game.status === 'analyzing') return h('article.note', null, loading(game.status === 'queued' ? 'Waiting for its turn to be analysed…' : `Analysing, ${Math.round((game.progress || 0) * 100)}% done…`), h('p.dim', null, 'You can step through the game in the meantime.'));
    return h('article.note', null, h('p.headline', null, 'This game has not been analysed yet.'), game.error && h('p.err', null, game.error), h('p', null, 'The analysis runs on this computer and takes a minute or so.'),
      h('button.btn.primary', { onclick: async (e) => { e.target.disabled = true; try { await api('/analyze', { body: { ids: [game.id] }, signal }); game.status = 'queued'; game.error = null; drawPanel(); follow(); } catch (err) { if (!isAbort(err)) { toast(err.message, true); drawPanel(); } } } }, 'Analyse this game'));
  }
  async function follow() {
    let fails = 0;
    try {
      while (game.status === 'queued' || game.status === 'analyzing') {
        await sleep(1000, signal);
        try {
          const jobs = await api('/jobs', { signal });
          fails = 0;
          if (jobs.running === game.id) { game.status = 'analyzing'; game.progress = jobs.progress; } else {
            const d = await api(`/games/${encodeURIComponent(id)}`, { signal });
            Object.assign(game, d.game);
            if (d.analysis) { analysis = d.analysis; buildMoves(); drawGraph(); draw(); return; }
          }
        } catch (e) { if (isAbort(e)) throw e; if (++fails > 8) { game.status = 'error'; game.error = e.message; } }
        if (!trail.length && !study.active) drawPanel();
      }
    } catch (e) { if (!isAbort(e)) toast(e.message, true); }
  }

  function buildMoves() {
    cells = [];
    const kids = [];
    let fen = start_fen;
    moves.forEach((m, i) => {
      const [, turn, , , , full] = fen.split(' '), a = played(i + 1);
      if (turn === 'w' || !i) kids.push(h('span.move-no', null, full + '.'));
      if (turn === 'b' && !i) kids.push(h('span.gap', null, '…'));
      const show = a && isMistake(a.class);
      const b = h('button.mv' + (show ? '.' + a.class : ''), { onclick: () => goto(i + 1), 'aria-label': `${m.san}${a ? ', ' + CLASSES[a.class].label : ''}`, title: a && CLASSES[a.class].label }, h('span', null, m.san), show && badge(a.class));
      cells.push(b); kids.push(b);
      fen = m.fen;
    });
    put(list, kids);
  }
  function drawMoves() {
    cells.forEach((c, i) => { if (i === ply - 1) c.setAttribute('aria-current', 'true'); else c.removeAttribute('aria-current'); });
    const c = cells[ply - 1];
    if (!c) list.scrollTop = 0;
    else if (c.offsetTop < list.scrollTop + 30 || c.offsetTop > list.scrollTop + list.clientHeight - 60) list.scrollTop = c.offsetTop - list.clientHeight / 2;
    graph?.cursor(ply);
  }
  function drawGraph() {
    graph?.stop();
    if (!analysis) { put(graphBox); return; }
    graph = winGraph({ win: analysis.win, marks: mistakes().map((m) => ({ ply: m.ply, cls: m.class })), label: (p) => (p ? numbered(fenAt(p - 1), moves[p - 1].san) : 'Start'), pick: (p) => goto(p, mistakes().some((m) => m.ply === p) ? 'before' : 'after') });
    put(graphBox, graph.el);
  }

  signal.addEventListener('abort', () => graph?.stop());
  ctx.keys((k) => {
    if (k === 'ArrowLeft') step(-1); else if (k === 'ArrowRight') step(1);
    else if (k === 'ArrowUp') walk(-1); else if (k === 'ArrowDown') walk(1);
    else if (k === 'Home') step('first'); else if (k === 'End') step('last');
    else if (k === 'f' || k === 'F') stage.flip();
    else if (k === 'Escape') { if (study.active) study.close(); else if (trail.length) goto(ply, before ? 'before' : 'after'); } else return false;
    return true;
  });
  buildMoves(); drawGraph();
  const want = parseInt(query.get('ply'), 10);
  goto(want >= 0 ? want : 0, query.get('m') ? 'before' : 'after', true);
  if (!analysis) follow();
}
