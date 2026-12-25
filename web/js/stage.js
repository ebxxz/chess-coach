// Board with everything that belongs right next to it: names, eval bar, caption, step buttons.
import { h, put, icon } from './ui.js';
import { Board } from './board.js';
import { legal } from './api.js';
import { winPct, evalText, evalWords, other } from './chess.js';

export class Stage {
  /** on: {move(move, fen), step(delta | 'first' | 'last'), flip()} */
  constructor({ on, bar = true, orientation = 'white' }) {
    this.orientation = orientation;
    this.names = null;
    const host = h('div');
    this.board = new Board(host, { legal, onMove: on.move });
    this.top = h('div.player'); this.bottom = h('div.player');
    this.fill = h('i'); this.num = h('span');
    this.bar = h('div.evalbar', { role: 'img', hidden: !bar }, this.fill, this.num);
    this.caption = h('div.caption');
    const btn = (label, ic, fn, key) => h('button.icon-btn', { 'aria-label': label, title: key ? `${label} (${key})` : label, onclick: fn }, icon(ic));
    this.controls = h('div.controls', { role: 'group', 'aria-label': 'Step through moves' },
      on.step && [btn('First', 'first', () => on.step('first')), btn('Back', 'prev', () => on.step(-1), 'left arrow'),
        btn('Forward', 'next', () => on.step(1), 'right arrow'), btn('Last', 'last', () => on.step('last'))],
      btn('Flip the board', 'flip', () => { this.flip(); }, 'f'));
    this.el = h('section.stage', { 'aria-label': 'Board' }, this.top,
      h('div.board-row' + (bar ? '' : '.nobar'), null, this.bar, host), this.bottom, this.controls, this.caption);
  }

  flip(to) {
    this.orientation = to || other(this.orientation);
    if (this.last) this.show(this.last);
  }

  /** st: board state plus eval, caption (nodes), names {white, black} */
  show(st) {
    this.last = st;
    this.board.set({ ...st, orientation: this.orientation });
    if (st.names) this.names = st.names;
    const up = other(this.orientation);
    for (const [el, c] of [[this.top, up], [this.bottom, this.orientation]]) {
      el.hidden = !this.names;
      if (this.names) put(el, h('span.disc.' + c, { 'aria-hidden': 'true' }), h('span.pname', null, this.names[c].name),
        this.names[c].elo && h('span.dim', null, this.names[c].elo), st.clocks?.[c] && h('span.clock', { title: 'Time left' }, st.clocks[c]));
    }
    const w = st.eval ? winPct(st.eval, st.fen) : null;
    this.bar.classList.toggle('none', w === null);
    this.bar.classList.toggle('flipped', this.orientation === 'black');
    this.fill.style.setProperty('--w', (w ?? 50) + '%');
    this.num.textContent = evalText(st.eval).replace(/^[+−-]/, '');
    this.num.className = (w ?? 50) >= 50 ? 'w' : 'b';
    this.bar.setAttribute('aria-label', w === null ? 'Position not evaluated' : `${evalWords(st.eval, st.fen)} (${evalText(st.eval)})`);
    this.bar.title = this.bar.getAttribute('aria-label');
    put(this.caption, st.caption);
    this.caption.className = 'caption' + (st.captionTone ? ' ' + st.captionTone : '');
  }
}
