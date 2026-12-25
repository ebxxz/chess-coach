import { h, put, loading, errorBox, segmented, plural } from '../ui.js';
import { api, explain, themes, sleep, isAbort } from '../api.js';
import { Stage } from '../stage.js';
import { Study } from '../study.js';
import { playUrl } from './play.js';
import { isMistake, numbered, parseFen } from '../chess.js';

/** as: the side the user is learning, kept from one opening to the next. */
const link = (base, id, mode, as) => `#/${base}/${encodeURIComponent(id)}${mode ? '/' + mode : ''}${as ? '?as=' + as : ''}`;
const url = (id, mode, as) => link('openings', id, mode, as);
const position = (fen) => fen.split(' ').slice(0, 4).join(' ');
let carry = null; // {id, from}: the line just left, so that the next one goes on from there
export const sanLine = (san) => sanText(san);
export const view = (root, ctx) => (ctx.args[0] ? detail(root, ctx) : browse(root, ctx));

function sanText(san) { return san.map((m, i) => (i % 2 ? m : `${i / 2 + 1}. ${m}`)).join(' '); }

// ---- browse
async function browse(root, ctx) {
  const { signal, query } = ctx;
  let q = query.get('q') || '', color = query.get('color') || '', turn = 0;
  const list = h('div.op-list'), mine = h('section');
  const input = h('input', { type: 'search', id: 'q', value: q, placeholder: 'Name, code or moves, such as Caro-Kann or C50', oninput: () => { q = input.value; load(250); } });
  put(root, h('div.head', null, h('h1', null, 'Openings')),
    h('div.row.search', { role: 'search' }, h('label.grow', { for: 'q' }, h('span.vh', null, 'Search openings'), input),
      segmented('color', 'Side', [['', 'Both sides'], ['white', 'For White'], ['black', 'For Black']], color, (v) => { color = v; load(0); })), list, mine);
  async function load(wait) {
    const t = ++turn;
    try {
      if (wait) await sleep(wait, signal);
      if (t !== turn) return;
      const p = new URLSearchParams();
      if (q.trim()) p.set('q', q.trim());
      if (color) p.set('color', color);
      ctx.address('#/openings' + (p.size ? '?' + p : ''));
      list.classList.add('stale');
      const r = await api('/openings' + (p.size ? '?' + p : ''), { signal });
      if (t !== turn) return;
      list.classList.remove('stale');
      put(list, r.openings.length ? r.openings.map((o) => h('a.op-item', { href: url(o.id, '', color) }, h('b', null, o.name), h('span.san', null, sanText(o.san)), h('span.dim', null, [o.eco, o.played ? `played ${plural(o.played, 'time')}` : null].filter(Boolean).join(', '))))
        : h('p.empty', null, `No opening matches “${q}”.`));
    } catch (e) { if (!isAbort(e) && t === turn) { list.classList.remove('stale'); put(list, errorBox(e, () => load(0))); } }
  }
  put(list, loading());
  load(0);
  const st = await api('/stats', { signal }).catch((e) => { if (isAbort(e)) throw e; return null; });
  if (!st?.openings?.length) return;
  put(mine, h('h2', null, 'How yours are going'), h('div.my-ops', null, st.openings.map((o) => h('article', null,
    h('div', null, h('b', null, o.name), h('span.dim', null, ` as ${o.color === 'white' ? 'White' : 'Black'}, ${plural(o.games, 'game')}`)),
    h('div.wdl', { role: 'img', 'aria-label': `${o.win} won, ${o.draw} drawn, ${o.loss} lost`, title: `${o.win} won, ${o.draw} drawn, ${o.loss} lost` }, ['win', 'draw', 'loss'].map((k) => o[k] > 0 && h('i.' + k, { vars: { '--n': o[k] } }, `${o[k]} ${{ win: 'won', draw: 'drawn', loss: 'lost' }[k]}`))),
    h('p', null, o.first_mistake ? ['You usually go wrong at ', h('a', { href: `#/game/${o.first_mistake.game_id}?ply=${o.first_mistake.ply}&m=1` }, numbered(o.first_mistake.fen, o.first_mistake.san)), `. Better is ${o.first_mistake.best_san}`, o.first_mistake.count > 1 ? ` (${plural(o.first_mistake.count, 'time')}).` : '.'] : 'No repeated mistake in the opening moves.'),
    h('a.btn.small', { href: `#/openings?q=${encodeURIComponent(o.name)}` }, 'Find it to study')))));
}

// ---- one opening or trap: learn and drill; traps add 'avoid'
export async function detail(root, ctx, base = 'openings') {
  const { signal, args } = ctx, id = args[0];
  put(root, loading());
  const [op, themeMap] = await Promise.all([api(`/${base}/${encodeURIComponent(id)}`, { signal }), themes().catch(() => ({}))]);
  ctx.title(op.name);
  const trap = op.trap || null;
  let order = trap ? Math.min(trap.orders.length - 1, Math.max(0, Number(ctx.query.get('order')) || 0)) : 0;
  let line = trap ? trap.orders[order].moves : op.moves;
  const N = line.length, what = trap ? 'trap' : 'opening';
  const url = (oid, m) => link(base, oid, m, trap ? '' : side);
  const fenAt = (i) => (i ? line[i - 1].fen : op.start_fen);
  let mode = args[1] === 'drill' || (trap && args[1] === 'avoid') ? args[1] : 'learn', side = !trap && ['white', 'black'].includes(ctx.query.get('as')) ? ctx.query.get('as') : op.color === 'black' ? 'black' : 'white';
  let at = 0, tries = null, hint = 0, wrong = [], run = 0, said = '';
  const stage = new Stage({ orientation: side, on: { move: onMove, step } });
  const study = new Study(stage, { base: () => draw(), themes: themeMap, backLabel: `Back to the ${what}`, movable: null });
  const panel = h('div.coach-body'), record = h('p.dim');
  const tabs = h('div.row');
  put(root, h('div.head', null, h('p', null, h('a', { href: `#/${base}` }, `All ${base}`)), h('h1', null, op.name), record), tabs, h('div.study-grid', null, stage.el, h('section.coach', { 'aria-label': 'Coach' }, panel)));
  if (trap) put(record, [op.eco, op.alias && `also called ${op.alias}`].filter(Boolean).join(', '), '. ', trap.risk);
  else api(`/openings/${encodeURIComponent(id)}/stats`, { signal }).then((s) => { put(record, `${op.eco}. `, s.games ? `You have played it ${plural(s.games, 'time')}: ${s.win} won, ${s.draw} drawn, ${s.loss} lost.` : 'Not in your own games yet.'); }).catch(() => put(record, op.eco));

  const turnAt = (i) => parseFen(fenAt(i)).turn;
  function setMode(m) {
    mode = m; ctx.address(url(id, m) + (order ? `?order=${order}` : '')); tries = null; study.reset(); at = 0; run++;
    put(tabs, segmented('mode', 'Mode', trap ? [['learn', 'Learn'], ['drill', 'Set the trap'], ['avoid', 'Avoid the trap']] : [['learn', 'Learn'], ['drill', 'Drill from memory']], mode, setMode), !trap && segmented('side', 'Your side', [['white', 'I play White'], ['black', 'I play Black']], side, (v) => { side = v; stage.orientation = v; ctx.address(url(id, mode)); if (mode === 'drill') start(); else if (tries) clearTry(); else draw(); }));
    if (trap?.orders.length > 1 && mode !== 'avoid') tabs.append(segmented('order', 'Move order', trap.orders.map((o, i) => [String(i), o.name]), String(order), (v) => { order = Number(v); line = trap.orders[order].moves; setMode(mode); }));
    if (mode === 'drill') { stage.orientation = side; start(); } else if (mode === 'avoid') { stage.orientation = side === 'white' ? 'black' : 'white'; at = trap.bait - 1; draw(); } else { stage.orientation = side; draw(); }
  }
  function start() { at = 0; hint = 0; wrong = []; tries = null; said = ''; study.reset(); run++; draw(); reply(); }
  async function reply() {
    const r = run;
    try {
      while (mode === 'drill' && at < N && turnAt(at) !== side) {
        await sleep(550, signal);
        if (r !== run || tries) return;
        at++; draw();
      }
    } catch (e) { if (!isAbort(e)) throw e; }
  }
  function step(d) {
    if (study.step(d)) return;
    if (tries) { clearTry(); return; }
    if (mode !== 'learn') return;
    at = d === 'first' ? 0 : d === 'last' ? N : Math.max(0, Math.min(N, at + d));
    draw();
  }
  function clearTry() { tries = null; study.reset(); draw(); }

  function onMove(m, fen) {
    if (mode === 'avoid') { tries = { ...m, before: fen, asked: false }; if (m.uci === line[at].uci) draw(); else why(); return; }
    if (at < N && !tries && m.uci === line[at].uci) { said = 'Right.'; at++; hint = 0; draw(); if (mode === 'drill') reply(); return; }
    const cont = mode === 'learn' && at === N && !tries && (op.continuations || []).find((c) => c.san === m.san);
    if (cont) { carry = { id: cont.id, from: position(fenAt(N)) }; location.hash = url(cont.id); return; }
    if (mode === 'drill') { if (!wrong.includes(at)) wrong.push(at); said = ''; }
    tries = { ...m, before: fen, asked: false };
    if (mode === 'learn') why(); else draw();
  }
  async function why() {
    const t = tries;
    t.asked = true; t.error = null; draw();
    try { t.move = await explain(t.before, t.uci, mode === 'avoid' ? '' : side); } catch (e) { t.error = e; }
    if (!signal.aborted && tries === t) draw();
  }

  function draw() {
    study.active ? study.draw() : board();
    study.views = [];
    put(panel, tries ? tryPanel() : mode === 'learn' ? learn() : mode === 'avoid' ? avoid() : drill());
  }
  function board() {
    if (tries) return stage.show({ fen: tries.fen, lastMove: tries.uci, tone: tries.move ? '' : 'bad', eval: tries.move?.eval_after, caption: h('p', null, `You tried ${numbered(tries.before, tries.san)}`) });
    const mine = mode !== 'drill' || (at < N && turnAt(at) === side);
    const next = at < N ? line[at] : null;
    stage.show({ fen: fenAt(at), lastMove: at ? line[at - 1].uci : null, movable: mine ? 'turn' : null,
      arrows: mode === 'drill' && hint > 1 && next ? [{ uci: next.uci, kind: 'better' }] : [], marks: mode === 'drill' && hint === 1 && next ? { good: [next.uci.slice(0, 2)] } : {},
      caption: h('p', null, at ? [h('b.san', null, numbered(fenAt(at - 1), line[at - 1].san)), line[at - 1].name && ` ${line[at - 1].name}`] : 'Starting position') });
  }

  const conts = () => op.continuations?.length > 0 && h('section', null, h('h3', null, turnAt(N) === side ? 'Your ways to go on' : `What ${side === 'white' ? 'Black' : 'White'} may play next`), h('div.conts', null, op.continuations.map((c) => h('a.cont', { href: url(c.id, mode === 'drill' ? 'drill' : ''), onclick: () => { carry = { id: c.id, from: position(fenAt(N)) }; } }, h('b', null, numbered(fenAt(N), c.san)), h('span', null, c.name)))));
  const playOn = (more = '') => h('a.btn', { href: playUrl([...line.slice(0, at).map((x) => x.san), more].join(' ').trim(), side) }, 'Play on from here');
  const chipRow = () => h('div.chips', null, line.map((m, i) => h('button.chip', { 'aria-current': at === i + 1 && 'step', onclick: () => { at = i + 1; draw(); } }, i === 0 || turnAt(i) === 'white' ? numbered(fenAt(i), m.san) : m.san)));

  function learn() {
    const m = at ? line[at - 1] : null;
    return h('article.note', null, chipRow(),
      m ? [h('h2', null, numbered(fenAt(at - 1), m.san)), m.name && h('p.dim' + (trap ? '.trap-flag' : ''), null, m.name), h('p.lede', null, m.idea)]
        : [h('h2', null, 'The idea'), h('p.lede', null, op.about)],
      at < N ? h('div.row', null, h('button.btn.primary', { onclick: () => step(1) }, at ? 'Next move' : 'Start with the first move'))
        : h('div.row', null, h('button.btn.primary', { onclick: () => setMode('drill') }, trap ? 'Set it from memory' : 'Drill it from memory'), trap && h('button.btn', { onclick: () => setMode('avoid') }, 'Practise avoiding it'), playOn(), h('button.btn', { onclick: () => step('first') }, 'From the start')),
      at === N && m && h('section', null, h('h3', null, `The idea of the ${what}`), h('p', null, op.about)),
      trap && (at === 0 || at === N) && h('section', null, h('h3', null, 'How to avoid it'), h('p', null, trap.avoid)),
      trap && others(),
      trap && at === 0 && seen(),
      at === N && conts(), h('p.dim', null, 'Wondering about another move? Play it on the board, or ', h('a', { href: `#/test?m=${encodeURIComponent(line.slice(0, at).map((x) => x.san).join(' '))}&side=${side}` }, 'open this position on the test board'), '.'));
  }

  const SEEN = { sprung: 'you set it and it worked', missed: 'your opponent fell for it, but you missed the punishment', declined: 'you set it, your opponent avoided it', fell: 'you fell for it', avoided: 'you avoided it' };
  const seen = () => trap.games.length > 0 && h('section', null, h('h3', null, 'In your games'), h('ul', null, trap.games.slice(0, 8).map((g) => h('li', null, h('a', { href: `#/game/${g.game_id}?ply=${g.ply}` }, `Game ${g.game_id}`), `: ${SEEN[g.what]}.`))));
  /** What the opponent may play instead: all of it on the first page, otherwise what applies to this position. */
  function others() {
    const list = trap.orders[order].branches.filter((b) => (at === 0 ? true : b.at === at));
    return list.length > 0 && h('section', null, h('h3', null, at === 0 ? "If they don't go along" : 'If they play something else here'),
      h('ul.others', null, list.map((b) => h('li', null, h('button.chip', { title: 'Show this position', onclick: () => { tries = null; study.reset(); at = b.at; draw(); } }, numbered(b.fen, b.san)),
        ' Answer ', h('b.san', null, numbered(b.fen_after, b.answer)), '. ', b.text))));
  }
  function avoid() {
    const last = line[at - 1];
    return h('article.note', null, h('h2', null, 'Your opponent is setting a trap'), last && h('p', null, `They just played ${numbered(fenAt(at - 1), last.san)}.`),
      h('p.lede', null, 'Find a safe move. What happens if you play the first move that comes to mind?'),
      h('div.row', null, h('button.btn', { onclick: () => setMode('learn') }, 'Show me the trap')));
  }

  function drill() {
    if (at >= N) {
      const mineN = line.filter((_, i) => turnAt(i) === side).length;
      return h('article.note', null, h('p.headline', { role: 'status' }, wrong.length ? `Done. ${mineN - wrong.length} of ${mineN} moves right first time.` : `Done. All ${mineN} moves from memory.`),
        wrong.length > 0 && h('section', null, h('h3', null, 'Look at these again'), h('ul.again', null, wrong.map((i) => h('li', null, h('b', null, numbered(fenAt(i), line[i].san)), ' ', line[i].idea)))),
        h('div.row', null, h('button.btn.primary', { onclick: start }, 'Again'), playOn(), h('button.btn', { onclick: () => setMode('learn') }, 'Back to learning')), conts());
    }
    const last = at ? line[at - 1] : null, yours = turnAt(at) === side;
    const prev = said && at > 1 && yours ? line[at - 2] : null;
    return h('article.note', null, h('p.headline', { role: 'status' }, yours ? (said ? 'Right. What next?' : 'Your move') : 'The other side is thinking…'),
      prev && h('p', null, h('b.san', null, numbered(fenAt(at - 2), prev.san)), ' ', prev.idea),
      yours && last && h('p', null, `They played ${numbered(fenAt(at - 1), last.san)}. `, last.idea),
      yours && h('div.row', null, h('button.btn', { onclick: () => { hint = Math.min(2, hint + 1); if (!wrong.includes(at)) wrong.push(at); draw(); } }, hint === 0 ? 'Hint' : hint === 1 ? 'Show the move' : 'It is the green arrow')),
      h('p.dim', null, `Move ${Math.min(N, at + 1)} of ${N}`));
  }
  function tryPanel() {
    const book = at < N ? line[at] : null;
    if (mode === 'avoid' && !tries.asked) {
      return h('article.note', null, h('p.headline', { role: 'status' }, `${tries.san} is the mistake the trap is waiting for.`), h('p', null, line[at].idea), h('p', null, trap.avoid),
        h('div.row', null, h('button.btn.primary', { onclick: clearTry }, 'Try again'), h('button.btn', { onclick: () => { const i = at + 1; setMode('learn'); at = i; draw(); } }, 'See what happens next')));
    }
    if (tries.asked) {
      if (tries.error) return [errorBox(tries.error, why), h('button.btn', { onclick: clearTry }, `Back to the ${what}`)];
      if (!tries.move) return loading(`Looking at ${tries.san}…`);
      const fine = !isMistake(tries.move.class);
      if (mode === 'avoid') {
        const ok = fine || trap.safe.includes(tries.san);
        return study.card(tries.move, { title: tries.san, lead: h('div.verdict' + (ok ? '' : '.no'), null, h('p', { role: 'status' }, ok ? `${tries.san} is safe. You avoided the trap.` : `${tries.san} avoids this trap, but there is something better.`), ok && h('p', null, trap.avoid), h('div.row', null, h('button.btn.primary', { onclick: clearTry }, 'Back to the trap'))) });
      }
      return study.card(tries.move, { title: `Why not ${tries.san}?`, lead: h('div.verdict' + (fine ? '' : '.no'), null, h('p', null, fine ? `${tries.san} is playable, it is just not this ${what}${book ? `. The line goes ${book.san}` : ''}.` : book ? `The line goes ${book.san} here.` : 'This is where the line ends.'), h('div.row', null, h('button.btn.primary', { onclick: clearTry }, `Back to the ${what}`), fine && playOn(tries.san))) });
    }
    return h('article.note', null, h('p.headline', { role: 'status' }, `${tries.san} is not the move here.`), h('p', null, 'It may still be a decent move, but it leaves this ' + what + '.'),
      h('div.row', null, h('button.btn.primary', { onclick: clearTry }, 'Try again'), h('button.btn', { onclick: () => { hint = Math.max(1, hint); clearTry(); } }, 'Give me a hint'), h('button.btn', { onclick: why }, `Why not ${tries.san}?`)));
  }

  ctx.keys((k) => {
    if (k === 'ArrowLeft') step(-1); else if (k === 'ArrowRight') step(1);
    else if (k === 'f') stage.flip(); else if (k === 'Escape') { if (study.active) study.close(); else if (tries) clearTry(); } else return false;
    return true;
  });
  const from = carry?.id === id && carry.from;
  carry = null;
  setMode(mode);
  if (from && mode === 'learn') {
    for (let i = 0; i < N; i++) if (position(fenAt(i)) === from) at = i + 1;
    draw();
  }
}
