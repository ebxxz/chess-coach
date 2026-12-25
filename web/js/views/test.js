// Test board: play or type any moves for both sides and see the best move with its reasons.
import { h, put, loading, errorBox, segmented } from '../ui.js';
import { api, legal, themes, sleep, isAbort } from '../api.js';
import { Stage } from '../stage.js';
import { Study } from '../study.js';
import { playUrl } from './play.js';
import { numbered, parseFen, evalText, evalWords, other } from '../chess.js';

const START = 'rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1';
const cap = (c) => (c === 'white' ? 'White' : 'Black');

export async function view(root, ctx) {
  const { signal, query } = ctx;
  let moves = [], at = 0, side = query.get('side') === 'black' ? 'black' : 'white';
  let show = true, asked = false, turn = 0, typing = 0, unfolded = false, info = null, best = null, over = null, error = null, typedError = '', last = null;
  const cache = new Map();
  const ask = (path, body) => {
    const k = path + JSON.stringify(body);
    if (!cache.has(k)) { const p = api(path, { body }); cache.set(k, p); p.catch(() => cache.delete(k)); }
    return cache.get(k);
  };
  const themeMap = await themes().catch(() => ({}));
  const stage = new Stage({ orientation: side, on: { move: (m) => play(m), step } });
  stage.flip = () => setSide(other(side));
  const study = new Study(stage, { base: () => draw(), themes: themeMap, backLabel: 'Back to my position' });
  const fenAt = (i) => (i ? moves[i - 1].fen : START), text = (n = at) => moves.slice(0, n).map((m) => m.san).join(' ');

  const input = h('input', { id: 'moves', type: 'text', autocomplete: 'off', spellcheck: 'false', placeholder: 'Nf3 e5 Nxe5 Nc6' });
  const typed = h('form.typed', { onsubmit: (e) => { e.preventDefault(); load(input.value); } },
    h('label', { for: 'moves' }, 'Type moves, or play them on the board', input), h('button.btn', { type: 'submit' }, 'Go'));
  const sides = h('div'), note = h('div', { role: 'status' }), line = h('div.chips'), known = h('div'), panel = h('div');
  put(root, h('div.head', null, h('h1', null, 'Test board')), h('p', null, 'Play any moves for both sides. The coach shows the best next move and why.'),
    h('div.study-grid', null, stage.el, h('section.coach', { 'aria-label': 'Coach' }, h('div.coach-body', null, sides, typed, note, line, known, panel))));

  function setSide(v) {
    side = v; stage.orientation = v;
    put(sides, segmented('side', 'I play', [['white', 'I play White'], ['black', 'I play Black']], side, setSide));
    refresh();
  }
  /** Replace everything by typed moves; keep what was readable. */
  async function load(t) {
    const mine = ++typing; // separate from `turn`: switching sides meanwhile must not drop the typed moves
    try {
      const r = await ask('/line', { text: t });
      if (signal.aborted || mine !== typing) return;
      moves = r.moves; at = moves.length; typedError = r.error || '';
    } catch (e) { if (isAbort(e) || signal.aborted) return; typedError = e.message; }
    refresh();
  }
  function play(m) {
    typing++;
    // A move played while a line is open continues from that line's position.
    const a = study.active;
    if (a) {
      const before = moves.slice(0, last ? at - 1 : at);
      if (a.kind === 'refutation') before.push({ uci: a.move.uci, san: a.move.san, fen: a.move.fen_after });
      moves = [...before, ...study.lineInfo(a.move, a.kind).line.moves.slice(0, a.idx), m];
      at = moves.length;
    } else if (at < moves.length && moves[at].uci === m.uci) at++;
    else { moves = [...moves.slice(0, at), m]; at = moves.length; }
    typedError = '';
    refresh();
  }
  function goto(i) { at = Math.max(0, Math.min(moves.length, i)); refresh(); }
  function step(d) { if (!study.step(d)) goto(d === 'first' ? 0 : d === 'last' ? moves.length : at + d); }

  async function refresh() {
    const mine = ++turn, fen = fenAt(at), ok = () => mine === turn && !signal.aborted;
    study.reset(); best = null; over = null; error = null; info = null; last = null; asked = false;
    ctx.address(`#/test${at || side === 'black' ? '?' + new URLSearchParams({ ...(at && { m: text() }), side }) : ''}`);
    draw();
    try {
      const [i, l] = await Promise.all([ask('/line', { text: text() }), legal(fen)]);
      if (!ok()) return;
      info = i; over = l.over; draw();
      if (over) return;
      await sleep(250, signal); // stepping quickly should not queue up searches
      if (!ok()) return;
      const b = await ask('/best', { fen, side });
      // the runners-up get their own list, so leave them out of the explanation card
      if (ok()) { best = { ...b, move: { ...b.move, explanation: { ...b.move.explanation, alternatives: [], why_bad: '' } } }; draw(); }
    } catch (e) { if (ok() && !isAbort(e)) { error = e; draw(); } }
  }
  async function wasItGood() {
    const mine = turn, m = moves[at - 1];
    last = { m }; study.reset(); draw();
    try { last.move = await ask('/explain', { fen: fenAt(at - 1), uci: m.uci, side }); } catch (e) { last.error = e; }
    if (mine === turn && !signal.aborted) draw();
  }

  function draw() {
    if (study.active) study.draw(); else board();
    study.views = [];
    put(note, typedError && h('p.verdict.no', null, typedError));
    put(line, moves.map((m, i) => h('button.chip', { 'aria-current': at === i + 1 && 'step', onclick: () => goto(i + 1) }, i % 2 ? m.san : numbered(fenAt(i), m.san))),
      moves.length > 0 && h('button.btn.small', { onclick: () => { typing++; moves = []; typedError = ''; input.value = ''; goto(0); } }, 'Start over'));
    const traps = info?.traps || [];
    put(known, info?.opening && h('p', null, h('a', { href: `#/openings/${info.opening.id}` }, info.opening.name)),
      at > 0 && traps.length > 0 && h('details', { open: unfolded || traps.some((t) => t.bait_next) }, h('summary', { onclick: (e) => { unfolded = !e.currentTarget.parentNode.open; } }, `Traps that can come up from here (${traps.length})`),
        h('ul', null, [...traps].sort((a, b) => (b.side === side) - (a.side === side)).map((t) => h('li', null, h('a', { href: `#/traps/${t.id}` }, t.name),
          t.side === side ? ` for you, next ${numbered(fenAt(at), t.next)}` : t.bait_next ? `. Careful: ${t.next} here falls for it` : ' against you')))));
    put(panel, last ? lastPanel() : bestPanel());
  }
  function board() {
    const vis = show || asked, m = best?.move;
    stage.show({ fen: fenAt(at), lastMove: at ? moves[at - 1].uci : null, movable: over ? null : 'turn', eval: m?.eval_before,
      arrows: vis && m && !last ? [{ uci: m.uci, kind: 'better' }] : [],
      caption: h('p', null, at ? h('b.san', null, numbered(fenAt(at - 1), moves[at - 1].san)) : 'Starting position', m && `. ${evalWords(m.eval_before, m.fen_before)}`) });
  }
  function bestPanel() {
    const who = parseFen(fenAt(at)).turn;
    const hide = h('label.check', null, h('input', { type: 'checkbox', checked: !show, onchange: (e) => { show = !e.target.checked; asked = false; draw(); } }), ' Let me guess first');
    const good = at > 0 && h('button.btn', { onclick: wasItGood }, `Was ${numbered(fenAt(at - 1), moves[at - 1].san)} good?`);
    if (error) return errorBox(error, refresh);
    if (over) return h('article.note', null, h('p.headline', null, over === 'checkmate' ? `Checkmate. ${cap(other(who))} wins.` : over === 'stalemate' ? 'Stalemate. The game is a draw.' : 'The game is a draw.'), good);
    if (!best) return loading('Looking for the best move…');
    if (!show && !asked) return h('article.note', null, h('p.headline', null, `${cap(who)} to move. What would you play?`), h('p', null, 'Play it on the board, then ask whether it was good.'),
      h('div.row', null, h('button.btn.primary', { onclick: () => { asked = true; draw(); } }, 'Show the best move'), good), hide);
    const m = best.move;
    const card = study.card(m, { title: `Best for ${cap(who)}: ${numbered(m.fen_before, m.san)}`, lead: h('div.row', null, good, hide) });
    const rest = best.top.slice(1);
    if (rest.length) card.append(h('section', null, h('h3', null, 'Next best'), h('div.chips', null, rest.map((a) => h('button.chip', { title: `${evalWords(a.eval)}. Play it`, onclick: () => tryMove(a.uci) }, numbered(m.fen_before, a.san), ' ', h('span.dim', null, evalText(a.eval)))))));
    card.append(h('div.row', null, h('button.btn.primary', { onclick: () => tryMove(m.uci) }, `Play ${m.san}`), h('a.btn', { href: playUrl(text(), side) }, 'Play on against an opponent')));
    return card;
  }
  async function tryMove(uci) {
    const fen = fenAt(at), mine = turn, m = (await legal(fen)).moves.find((x) => x.uci === uci);
    if (m && mine === turn && !signal.aborted) { study.reset(); play(m); }
  }
  function lastPanel() {
    const back = h('button.btn', { onclick: () => { last = null; study.reset(); draw(); } }, 'Back to the best move');
    if (last.error) return [errorBox(last.error, wasItGood), back];
    if (!last.move) return loading(`Looking at ${last.m.san}…`);
    return study.card(last.move, { lead: h('div.row', null, back) });
  }

  ctx.keys((k) => {
    if (k === 'ArrowLeft') step(-1); else if (k === 'ArrowRight') step(1); else if (k === 'f') stage.flip();
    else if (k === 'Escape' && study.active) study.close(); else return false;
    return true;
  });
  stage.orientation = side;
  put(sides, segmented('side', 'I play', [['white', 'I play White'], ['black', 'I play Black']], side, setSide));
  const m = query.get('m') || '';
  input.value = m;
  if (m) await load(m); else refresh();
}
