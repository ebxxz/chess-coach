// Play against an opponent that moves like people of a chosen rating, from the start or from any position reached elsewhere.
import { h, put, loading, errorBox, segmented, store } from '../ui.js';
import { api, explain, legal, themes, sleep, isAbort } from '../api.js';
import { Stage } from '../stage.js';
import { Study } from '../study.js';
import { isMistake, numbered, parseFen, other } from '../chess.js';

const START = 'rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1';
const cap = (c) => (c === 'white' ? 'White' : 'Black');
const levelName = (l) => (l ? `About ${l}` : 'Stockfish, full strength');
/** Address of a game that starts after these moves (SAN). */
export const playUrl = (moves, side) => '#/play?' + new URLSearchParams({ ...(moves && { m: moves }), side });

export async function view(root, ctx) {
  const { signal, query } = ctx;
  const [{ levels }, themeMap] = await Promise.all([api('/levels', { signal }), themes().catch(() => ({}))]);
  let level = store.get('level', 400), side = query.get('side') === 'black' ? 'black' : 'white', watch = store.get('watch', true);
  if (!levels.includes(level)) level = 400;
  let moves = [], base = [], at = 0, run = 0, playing = false, thinking = false, over = null, error = null, opening = null, shown = null, saving = false;
  let notes = new Map(); // number of my move in the game -> {move} once it turned out to be a mistake
  const stage = new Stage({ orientation: side, on: { move: onMove, step } });
  const study = new Study(stage, { base: () => draw(), themes: themeMap, backLabel: 'Back to the game', movable: null });
  const panel = h('div.coach-body');
  put(root, h('div.head', null, h('h1', null, 'Play')), h('div.study-grid', null, stage.el, h('section.coach', { 'aria-label': 'Coach' }, panel)));

  const fenAt = (i) => (i ? moves[i - 1].fen : START), turn = () => parseFen(fenAt(moves.length)).turn;
  const label = (i) => numbered(fenAt(i), moves[i].san);
  const uci = () => moves.map((m) => m.uci);

  function begin(from) {
    base = from; moves = [...from]; notes = new Map(); playing = true; over = null; stage.orientation = side;
    next();
  }
  /** The position changed: see whether the game is over, and let the opponent move when it is their turn. */
  async function next() {
    const mine = ++run, ok = () => mine === run && !signal.aborted;
    at = moves.length; shown = null; error = null; thinking = turn() !== side; study.reset();
    ctx.address('#/play?' + new URLSearchParams({ ...(moves.length && { m: moves.map((m) => m.san).join(' '), n: base.length }), side }));
    draw();
    try {
      const fen = fenAt(at);
      if (at <= 30) api('/line', { body: { text: moves.map((m) => m.san).join(' ') } }).then((r) => { if (ok() && r.opening) { opening = r.opening; draw(); } }).catch(() => {});
      if (!at) opening = null;
      const l = await legal(fen);
      if (!ok()) return;
      const key = (f) => f.split(' ').slice(0, 4).join(' ');
      const same = [START, ...moves.map((m) => m.fen)].filter((f) => key(f) === key(fen)).length;
      const draws = l.over === 'stalemate' ? 'Stalemate' : l.over === 'draw' ? 'Neither side can give mate' : same >= 3 ? 'The same position came up three times' : +fen.split(' ')[4] >= 100 ? 'Fifty moves without a capture or pawn move' : null;
      if (l.over === 'checkmate') end(turn() === 'white' ? '0-1' : '1-0', 'Checkmate');
      else if (draws) end('1/2-1/2', draws);
      if (over || !thinking) return;
      const [r] = await Promise.all([api('/reply', { body: { moves: uci(), level }, signal }), sleep(700, signal)]);
      if (!ok()) return;
      moves.push({ ...r.move, popular: r.popular });
      next();
    } catch (e) { if (ok() && !isAbort(e)) { error = e; draw(); } }
  }
  function end(result, why) { over = { result, why }; thinking = false; draw(); }

  function onMove(m, fen) {
    moves.push(m);
    const n = moves.length, list = notes;
    next();
    if (watch) explain(fen, m.uci, side).then((x) => { if (!signal.aborted && list === notes && moves[n - 1] === m && isMistake(x.class)) { list.set(n, x); if (!study.active) draw(); } }).catch(() => {});
  }
  function backTo(n) { // keep the first n moves
    moves = moves.slice(0, n); over = null;
    notes = new Map([...notes].filter(([k]) => k <= n));
    next();
  }
  /** Where the user was last to move, before their latest move; -1 if they have not moved. */
  function lastTurn() {
    for (let i = moves.length - 1; i >= 0; i--) if (parseFen(fenAt(i)).turn === side) return i;
    return -1;
  }
  function step(d) {
    if (!playing || study.step(d)) return;
    at = d === 'first' ? 0 : d === 'last' ? moves.length : Math.max(0, Math.min(moves.length, at + d));
    draw();
  }

  async function hint() {
    const mine = run;
    const s = shown = { title: 'hint' }; draw();
    try { s.move = (await api('/best', { body: { fen: fenAt(moves.length), side } })).move; } catch (e) { if (mine === run) { shown = null; error = e; } }
    if (mine === run && !signal.aborted) draw();
  }
  async function save() {
    saving = true; draw();
    try {
      const r = await api('/play/save', { body: { moves: uci(), side, level, result: over?.result || '*' } });
      if (!signal.aborted) location.hash = `#/game/${r.id}`;
    } catch (e) { saving = false; error = e; draw(); }
  }

  function draw() {
    if (study.active) study.draw(); else board();
    study.views = [];
    put(panel, !playing ? setup() : shown ? card() : game());
  }
  function board() {
    const live = playing && at === moves.length, them = { name: levelName(level) }, m = shown?.move;
    stage.show({ fen: fenAt(at), lastMove: at ? moves[at - 1].uci : null, movable: live && !over && !thinking ? side : null,
      arrows: live && m && shown.title === 'hint' ? [{ uci: m.uci, kind: 'better' }] : [],
      names: { [side]: { name: 'You' }, [other(side)]: them },
      caption: h('p', null, at ? h('b.san', null, label(at - 1)) : 'Starting position', playing && at < moves.length && ['. You are looking back. ', h('button.btn.small', { onclick: () => step('last') }, 'Back to the game')]) });
  }
  const pick = (into) => h('label', null, 'Opponent', h('select', { id: 'level', onchange: (e) => { level = +e.target.value; store.set('level', level); into?.(); } },
    levels.map((l) => h('option', { value: String(l), selected: l === level }, levelName(l)))));
  const watcher = () => h('label.check', null, h('input', { type: 'checkbox', checked: watch, onchange: (e) => { watch = e.target.checked; store.set('watch', watch); draw(); } }), ' Tell me when I make a mistake');

  function setup() {
    return h('article.note', null, h('p.headline', null, 'Who do you want to play?'),
      pick(draw),
      h('p.dim', null, 'The numbers are Chess.com blitz ratings. These opponents choose moves the way people of that rating do, including their mistakes.'),
      segmented('side', 'Your side', [['white', 'I play White'], ['black', 'I play Black']], side, (v) => { side = v; stage.orientation = v; draw(); }),
      watcher(),
      h('div.row', null, h('button.btn.primary', { onclick: () => begin([]) }, 'Start the game'), h('a.btn', { href: '#/openings' }, 'Start from an opening')));
  }
  function game() {
    const last = moves[moves.length - 1], back = lastTurn(), note = watch && notes.get(back + 1), seen = !thinking && last?.popular?.length ? last.popular : null;
    const said = seen?.find((p) => p.san === last.san), rest = seen?.filter((p) => p.san !== last.san && p.share >= 0.03) || [];
    const pct = (x) => `${Math.max(1, Math.round(x * 100))}%`;
    const won = over && over.result !== '1/2-1/2' && (over.result === '1-0') === (side === 'white');
    return h('article.note', null,
      h('p.headline', { role: 'status' }, over ? `${over.why}. ${over.result === '1/2-1/2' ? 'The game is a draw.' : won ? 'You won!' : 'You lost.'}` : thinking ? 'Your opponent is thinking…' : last ? `They played ${label(moves.length - 1)}. Your move.` : 'Your move'),
      opening && h('p.dim', null, opening.name),
      error && errorBox(error, () => next()),
      note && h('div.verdict.no', null, h('p', null, h('b', null, `${numbered(note.fen_before, note.san)} was ${{ inaccuracy: 'not the best', mistake: 'a mistake', blunder: 'a blunder' }[note.class] || 'a mistake'}. `), note.explanation?.headline),
        h('div.row', null, h('button.btn.small', { onclick: () => { shown = { title: 'why', move: note }; draw(); } }, 'Show me why'), h('button.btn.small', { onclick: () => backTo(back) }, 'Take it back'))),
      seen && h('p.dim', null, said ? `${pct(said.share)} of players at this level choose ${last.san} here.` : `${last.san} is a rare choice at this level.`, rest.length > 0 && ` Others play ${rest.map((p) => `${p.san} (${pct(p.share)})`).join(', ')}.`),
      over ? h('div.row', null, h('button.btn.primary', { disabled: saving, onclick: save }, saving ? 'Saving…' : 'Save and review it'), h('button.btn', { onclick: () => begin(base) }, base.length ? 'Same opening again' : 'Play again'))
        : h('div.row', null, h('button.btn', { disabled: thinking, onclick: hint }, 'Hint'), h('button.btn', { disabled: back < 0, onclick: () => backTo(back) }, 'Take back'),
          h('button.btn', { disabled: moves.length < 2, onclick: () => { run++; at = moves.length; study.reset(); end(side === 'white' ? '0-1' : '1-0', 'You resigned'); } }, 'Resign')),
      moves.length > 0 && h('div.chips', null, moves.map((m, i) => h('button.chip', { 'aria-current': at === i + 1 && 'step', onclick: () => { at = i + 1; draw(); } }, i % 2 ? m.san : label(i)))),
      h('section', null, pick(draw), watcher(),
        h('div.row', null, !over && base.length > 0 && h('button.btn.small', { onclick: () => begin(base) }, 'Restart from the opening'), h('button.btn.small', { onclick: () => { run++; playing = false; moves = []; base = []; at = 0; over = null; error = null; opening = null; thinking = false; ctx.address('#/play'); study.reset(); draw(); } }, 'New game'),
          moves.length > 0 && h('a.btn.small', { href: `#/test?${new URLSearchParams({ m: moves.map((m) => m.san).join(' '), side })}` }, 'Open on the test board'))));
  }
  function card() {
    const close = h('button.btn.primary', { onclick: () => { shown = null; study.reset(); draw(); } }, 'Back to the game');
    if (!shown.move) return loading('Looking for a good move…');
    const m = shown.move;
    return study.card(m, shown.title === 'hint' ? { title: `Try ${numbered(m.fen_before, m.san)}`, lead: h('div.row', null, close) }
      : { lead: h('div.row', null, close, h('button.btn', { onclick: () => backTo(lastTurn()) }, 'Take it back')) });
  }

  ctx.keys((k) => {
    if (k === 'ArrowLeft') step(-1); else if (k === 'ArrowRight') step(1); else if (k === 'f') stage.flip();
    else if (k === 'Escape' && study.active) study.close(); else return false;
    return true;
  });
  const text = query.get('m');
  if (text) {
    put(panel, loading());
    const r = await api('/line', { body: { text }, signal });
    const n = Number(query.get('n') ?? r.moves.length); // how many of them are the opening the game started from
    begin(r.moves);
    base = r.moves.slice(0, n);
  } else draw();
}
