// Renders one Move with its explanation, and plays its two lines out on the stage.
import { h, put, icon, cap } from './ui.js';
import { CLASSES, isMistake, numbered, winPct, evalText, evalWords } from './chess.js';

export const badge = (cls) => h(`span.badge.${cls}`, { title: CLASSES[cls]?.label, 'aria-hidden': 'true' }, CLASSES[cls]?.glyph || '·');

/** Winning chances of the player who moved, before and after. */
export function chances(move) {
  const own = (w) => Math.round(move.color === 'white' ? w : 100 - w);
  const b = winPct(move.eval_before, move.fen_before), a = winPct(move.eval_after, move.fen_after);
  return b === null || a === null ? null : [own(b), own(a)];
}

export class Study {
  /** base() must redraw the stage for "no line open". backLabel names where that is. */
  constructor(stage, { base, themes, backLabel = 'Back to the game', movable = 'turn' }) {
    Object.assign(this, { stage, base, themes, backLabel, movable });
    this.active = null;
    this.views = [];
  }

  reset() { this.active = null; this.views = []; }

  lineInfo(move, kind) {
    const ex = move.explanation;
    return kind === 'best'
      ? { line: ex.best_line, start: move.fen_before, ev: move.eval_before, first: null, tone: 'good', name: `The better way: ${numbered(move.fen_before, move.best.san)}` }
      : { line: ex.refutation, start: move.fen_after, ev: move.eval_after, first: move.uci, tone: isMistake(move.class) ? 'bad' : '', name: `After ${numbered(move.fen_before, move.san)}` };
  }

  open(move, kind, idx) {
    const { line } = this.lineInfo(move, kind);
    this.active = { move, kind, idx: Math.max(0, Math.min(line.moves.length, idx)) };
    this.draw();
  }
  close() { this.active = null; this.mark(); this.base(); }

  /** Returns true when an open line used the step. */
  step(d) {
    if (!this.active) return false;
    const { move, kind, idx } = this.active;
    this.open(move, kind, d === 'first' ? 0 : d === 'last' ? 999 : idx + d);
    return true;
  }

  draw() {
    const { move, kind, idx } = this.active;
    const { line, start, ev, first, tone, name } = this.lineInfo(move, kind);
    const cur = idx ? line.moves[idx - 1] : null, end = idx === line.moves.length;
    const before = idx > 1 ? line.moves[idx - 2].fen : start;
    this.stage.show({
      fen: cur ? cur.fen : start, lastMove: cur ? cur.uci : first, tone, movable: this.movable,
      eval: idx ? line.eval : ev, captionTone: tone,
      caption: [
        h('div.cap-head', null, h('strong', null, name), h('span.dim', null, `step ${idx} of ${line.moves.length}`),
          h('button.btn.small', { onclick: () => this.close() }, this.backLabel)),
        h('p', { 'aria-live': 'polite' }, cur
          ? [h('b.san', null, numbered(before, cur.san)), cur.note ? ' ' + cur.note : null]
          : 'Step forward to play the line out.'),
        end && line.summary && line.summary !== cur?.note && h('p.dim', null, line.summary),
      ],
    });
    this.mark();
  }

  mark() {
    for (const v of this.views) {
      const on = this.active && this.active.move === v.move && this.active.kind === v.kind;
      v.el.classList.toggle('open', !!on);
      v.chips.forEach((c, i) => { if (on && this.active.idx === i + 1) c.setAttribute('aria-current', 'step'); else c.removeAttribute('aria-current'); });
    }
  }

  lineEl(move, kind) {
    const { line, start } = this.lineInfo(move, kind);
    if (!line?.moves?.length) return null;
    let fen = start;
    const chips = line.moves.map((m, i) => {
      const label = i === 0 || fen.split(' ')[1] === 'w' ? numbered(fen, m.san) : m.san;
      fen = m.fen;
      return h('button.chip' + (m.note ? '.noted' : ''), { title: m.note, onclick: () => this.open(move, kind, i + 1) }, label);
    });
    const el = h(`div.line.${kind}`, null,
      h('button.btn.small.play', { onclick: () => {
        const a = this.active, here = a && a.move === move && a.kind === kind;
        this.open(move, kind, here && a.idx < line.moves.length ? a.idx + 1 : 1);
      } }, 'Play it on the board', icon('next')),
      h('div.chips', null, chips));
    this.views.push({ move, kind, el, chips });
    return el;
  }

  /** opts: hideBest, title, onTry(uci) for alternatives, lead (node above the headline) */
  card(move, opts = {}) {
    const ex = move.explanation, bad = isMistake(move.class), isBest = move.best?.uci === move.uci;
    const ch = chances(move), theme = this.themes?.[ex?.themes?.[0]], extra = (ex?.themes || []).slice(1).map((t) => this.themes?.[t]?.label).filter(Boolean);
    const out = h('article.note', null,
      opts.lead,
      h('header', null, CLASSES[move.class]?.glyph && badge(move.class), h('div', null,
        h('h2', null, opts.title || numbered(move.fen_before, move.san)),
        h('p.dim', null, CLASSES[move.class]?.label || cap(move.class),
          ch && ch[0] - ch[1] > 1 ? `. Winning chances ${ch[0]}% → ${ch[1]}%` : ch ? `. Winning chances ${ch[1]}%` : ''))));
    if (!ex) {
      out.append(h('p', null, isBest ? 'This is also the engine’s first choice.' : move.best ? `The engine slightly prefers ${move.best.san}.` : ''));
      return out;
    }
    if (ex.headline && !(opts.hideBest && move.best?.san && ex.headline.includes(move.best.san))) out.append(h('p.headline', null, ex.headline));
    const sec = (cls, title, text, line) => (text || line) && out.append(h('section.' + cls, null, h('h3', null, title), text && h('p', null, text), line));
    sec(bad ? 'bad' : 'plain', bad ? (move.class === 'miss' ? 'What it lets slip' : 'Why it goes wrong') : 'What happens next', ex.why_bad, this.lineEl(move, 'refutation'));
    if (opts.hideBest) return out;
    if (!isBest) sec('good', `Why ${move.best.san} is better`, ex.why_best, this.lineEl(move, 'best'));
    else if (ex.why_best) sec('good', 'Why it works', ex.why_best);
    sec('plain', 'The plan from there', ex.plan);
    if (theme && bad) out.append(h('section.habit', null, h('h3', null, theme.label), h('p', null, theme.lesson), extra.length ? h('p.dim', null, 'Also: ' + extra.join(', ').toLowerCase()) : null));
    const alts = (ex.alternatives || []).filter((a) => a.uci !== move.best?.uci && a.uci !== move.uci);
    if (alts.length) out.append(h('p.alts', null, h('span.dim', null, 'Other good tries: '), alts.map((a) => h('button.chip', {
      title: `${evalWords(a.eval)}. Ask why`, onclick: opts.onTry ? () => opts.onTry(move.fen_before, a) : undefined, disabled: !opts.onTry,
    }, a.san, ' ', h('span.dim', null, evalText(a.eval))))));
    this.mark();
    return out;
  }
}

/** Board decorations for "the moment": what was played against what was better. */
export function moment(move, { hideBest } = {}) {
  const ex = move.explanation, same = move.best?.uci === move.uci;
  const arrows = [{ uci: move.uci, kind: isMistake(move.class) ? 'played' : 'better' }];
  if (!hideBest && !same && move.best) arrows.push({ uci: move.best.uci, kind: 'better' });
  return { fen: move.fen_before, eval: move.eval_before, arrows, marks: hideBest ? {} : ex?.highlights || {} };
}

export const legend = (played, best) => h('p.legend', null,
  h('span.key.played', null, played), best && h('span.key.better', null, best));
