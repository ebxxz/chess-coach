import { h, put, cap, loading, errorBox } from '../ui.js';
import { api, explain, legal, themes, isAbort } from '../api.js';
import { Stage } from '../stage.js';
import { Study, moment, legend } from '../study.js';
import { isMistake, numbered } from '../chess.js';

function dueText(iso) {
  const t = Date.parse(iso);
  if (Number.isNaN(t)) return '';
  const d = Math.round((t - Date.now()) / 864e5);
  return d <= 0 ? 'It comes back later today.' : d === 1 ? 'It comes back tomorrow.' : `It comes back in ${d} days.`;
}

export async function view(root, ctx) {
  const { signal, query } = ctx;
  let theme = query.get('theme') || '';
  put(root, loading('Finding a position…'));
  const themeMap = await themes();
  let card = null, phase = 'load', tried = null, original = null, result = null, turn = 0, error = null, atOriginal = false;

  const stage = new Stage({ on: { move: onMove, step: (d) => study.step(d) } });
  const study = new Study(stage, { base: drawBoard, themes: themeMap, backLabel: 'Back to the position', movable: null });
  const panel = h('div.coach-body');
  const pick = h('select', { id: 'theme-pick', onchange: (e) => { theme = e.target.value; ctx.address('#/practice' + (theme ? `?theme=${encodeURIComponent(theme)}` : '')); next(); } },
    h('option', { value: '' }, 'All my mistakes'), Object.entries(themeMap).map(([id, t]) => h('option', { value: id }, t.label)));
  pick.value = themeMap[theme] ? theme : '';
  const due = h('span.dim');
  const grid = h('div.study-grid', null, stage.el, h('section.coach', { 'aria-label': 'Coach' }, panel));
  const alt = h('div', { hidden: true });
  put(root, h('div.head', null, h('h1', null, 'Practice'), h('div.row.filter', null, h('label', { for: 'theme-pick' }, 'Work on'), pick, due)), alt, grid);

  async function next() {
    const mine = ++turn;
    phase = 'load'; error = null; study.reset();
    put(panel, loading('Finding a position…'));
    try {
      const r = await api('/training/next' + (theme ? `?theme=${encodeURIComponent(theme)}` : ''), { signal });
      if (mine !== turn) return;
      card = r.card;
      phase = card ? 'ask' : 'none'; tried = original = result = null; atOriginal = false;
      grid.hidden = !card; alt.hidden = !!card;
      if (!card) { due.textContent = ''; put(alt, none()); return; }
      due.textContent = card.due_count ? `${card.due_count} due` : '';
      stage.orientation = card.color;
      draw();
    } catch (e) {
      if (isAbort(e) || mine !== turn) return;
      grid.hidden = true; alt.hidden = false; put(alt, errorBox(e, next));
    }
  }
  const none = () => h('div.empty', null, h('p.lede', null, theme ? `Nothing to practise for “${themeMap[theme]?.label || theme}” right now.` : 'Nothing to practise right now.'),
    h('p.dim', null, 'Cards come from your own analysed games. A position you have solved returns after a few days.'),
    h('div.row', null, theme && h('button.btn.primary', { onclick: () => { pick.value = ''; pick.dispatchEvent(new Event('change')); } }, 'Practise all my mistakes'), h('a.btn', { href: '#/games' }, 'Go to my games')));

  async function onMove(m) {
    if (phase !== 'ask') return;
    const mine = turn;
    tried = { ...m }; phase = 'busy'; error = null;
    draw();
    try {
      if (!result) {
        const r = await api('/training/answer', { body: { id: card.id, uci: m.uci }, signal });
        if (mine !== turn) return;
        result = r; original = r.original; tried.move = r.move; tried.ok = r.correct || r.accepted;
      } else {
        tried.move = await explain(card.fen, m.uci);
        if (mine !== turn || signal.aborted) return;
        tried.ok = m.uci === original.best.uci || tried.move.win_loss <= 3;
      }
      phase = 'answered';
    } catch (e) { if (isAbort(e) || mine !== turn) return; error = e; tried = null; phase = 'ask'; }
    study.reset(); draw();
  }
  async function giveUp() {
    const mine = turn;
    if (!original) {
      phase = 'busy'; draw();
      try {
        // The card is graded as missed by answering with the move from the game.
        const m = (await legal(card.fen)).moves.find((x) => x.san === card.played_san);
        const r = await api('/training/answer', { body: { id: card.id, uci: m.uci }, signal });
        if (mine !== turn) return;
        result = r; original = r.original;
      } catch (e) { if (isAbort(e) || mine !== turn) return; error = e; phase = 'ask'; draw(); return; }
    }
    tried = null; atOriginal = true; phase = 'answered'; study.reset(); draw();
  }

  function draw() { study.active ? study.draw() : drawBoard(); drawPanel(); }
  function drawBoard() {
    if (study.active) return study.draw();
    const side = cap(card.color);
    if (phase === 'answered' && atOriginal) return stage.show({ ...moment(original), caption: legend(`Played: ${original.san}`, `Better: ${original.best.san}`) });
    if (tried) return stage.show({ fen: tried.fen, lastMove: tried.uci, tone: phase === 'answered' ? (tried.ok ? 'good' : 'bad') : '', eval: tried.move?.eval_after, caption: h('p', null, `You tried ${numbered(card.fen, tried.san)}`) });
    stage.show({ fen: card.fen, movable: phase === 'ask' ? card.color : null, caption: h('p', null, `${side} to move`) });
  }
  function drawPanel() {
    study.views = [];
    if (phase === 'busy') { put(panel, loading(tried ? `Checking ${tried.san}…` : 'Getting the answer…')); return; }
    const nextBtn = h('button.btn.primary', { onclick: next }, 'Next position');
    if (phase === 'ask') {
      const t = themeMap[card.theme];
      put(panel, h('article.note', null, h('p.headline', null, 'Find a better move'), h('p', null, `This is from one of your games. You played ${numbered(card.fen, card.played_san)}, and it cost you.`),
        error && h('p.err', { role: 'alert' }, error.message),
        t && h('details.hintbox', null, h('summary', null, 'Give me a hint'), h('p', null, t.label + '. ' + t.lesson)),
        h('div.row', null, h('button.btn', { onclick: giveUp }, 'Show the answer'), h('button.btn.quiet', { onclick: next }, 'Skip'))));
      return;
    }
    const open = h('a', { href: `#/game/${card.game_id}?ply=${card.ply}&m=1` }, 'See it in the game');
    if (atOriginal) { put(panel, study.card(original, { lead: h('div.verdict', null, h('div.row', null, nextBtn, open)) })); return; }
    const exact = tried.uci === original.best.uci;
    const lead = tried.ok
      ? h('div.verdict.yes', { role: 'status' }, h('p', null, exact ? `Yes. ${tried.san} is the best move.` : `${tried.san} works too. The engine’s first choice is ${original.best.san}.`, ' ', h('span.dim', null, dueText(result.due))), h('div.row', null, nextBtn, h('button.btn', { onclick: () => { atOriginal = true; study.reset(); draw(); } }, 'Compare with the game'), open))
      : h('div.verdict.no', { role: 'status' }, h('p', null, tried.uci === original.uci ? 'That is the move from the game again.' : isMistake(tried.move.class) ? `${tried.san} is not it yet.` : `${tried.san} is playable, but there is something better.`), h('div.row', null, h('button.btn.primary', { onclick: () => { tried = null; phase = 'ask'; study.reset(); draw(); } }, 'Try again'), h('button.btn', { onclick: giveUp }, 'Show the answer'), h('button.btn.quiet', { onclick: next }, 'Next position')));
    put(panel, study.card(tried.move, { lead, hideBest: !tried.ok }));
  }

  ctx.keys((k) => {
    if (k === 'ArrowLeft') return study.step(-1);
    if (k === 'ArrowRight') return study.step(1);
    if (k === 'f') { stage.flip(); return true; }
    if (k === 'Escape' && study.active) { study.close(); return true; }
    if (k === 'n' && phase === 'answered') { next(); return true; }
    return false;
  });
  await next();
}
