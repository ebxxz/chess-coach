// Reusable chess board: drag or click to move, legal dots, promotion, arrows, marks, keyboard.
//   const b = new Board(host, { legal: fen => Promise<{moves}>, onMove: (move, fen) => {} });
//   b.set({ fen, orientation, movable, lastMove, tone, arrows, marks, badge });
import { h, s, put } from './ui.js';
import { FILES, NAMES, parseFen, checkedKing } from './chess.js';

const PIECE_ORDER = ['K', 'Q', 'R', 'B', 'N', 'P'];

export class Board {
  constructor(host, { legal, onMove, label = 'Chess board', mini = false } = {}) {
    Object.assign(this, { host, legal, onMove, label, mini });
    this.orientation = 'white';
    this.state = {};
    this.items = []; // {el, sq, piece}
    this.sel = null;
    this.cursor = null;
    this.moves = null;
    host.classList.add('board');
    if (mini) host.classList.add('mini');
    this.under = h('div.layer');
    this.men = h('div.layer.men');
    this.over = h('div.layer.over');
    this.svg = s('svg', { viewBox: '0 0 8 8', class: 'layer arrows', 'aria-hidden': 'true' });
    this.coords = h('div.layer.coords', { 'aria-hidden': 'true' });
    host.append(this.coords, this.under, this.men, this.svg, this.over);
    if (mini) { host.setAttribute('role', 'img'); host.setAttribute('aria-label', label); return; }
    this.live = h('div.vh', { 'aria-live': 'polite' });
    this.desc = h('div.vh', { id: 'board-desc-' + (Board.n = (Board.n || 0) + 1) });
    host.append(this.live, this.desc);
    host.tabIndex = 0;
    host.setAttribute('role', 'application');
    host.setAttribute('aria-roledescription', 'chess board');
    host.setAttribute('aria-describedby', this.desc.id);
    host.addEventListener('pointerdown', (e) => this.down(e));
    host.addEventListener('pointermove', (e) => this.drag(e));
    host.addEventListener('pointerup', (e) => this.up(e));
    host.addEventListener('pointercancel', () => this.dropBack());
    host.addEventListener('keydown', (e) => this.key(e));
    host.addEventListener('blur', () => { if (this.cursor && !this.promo) { this.cursor = null; this.paint(); } });
  }

  get flipped() { return this.orientation === 'black'; }
  xy(sq) {
    const f = FILES.indexOf(sq[0]), r = +sq[1] - 1;
    return this.flipped ? [7 - f, r] : [f, 7 - r];
  }
  sqAt(x, y) { return this.flipped ? FILES[7 - x] + (y + 1) : FILES[x] + (8 - y); }
  place(el, sq) { const [x, y] = this.xy(sq); el.style.transform = `translate(${x * 100}%, ${y * 100}%)`; return el; }

  set(next) {
    const flipping = next.orientation && next.orientation !== this.orientation;
    if (next.orientation) this.orientation = next.orientation;
    const samePos = next.fen === this.state.fen;
    this.state = next;
    this.pos = parseFen(next.fen);
    if (!samePos || flipping) { this.closePromo(); this.dropBack(true); }
    if (!samePos) { this.sel = null; this.moves = null; }
    if (flipping || !this.coords.firstChild) this.drawCoords();
    this.layPieces(flipping);
    this.paint();
    if (this.mini) return;
    this.host.setAttribute('aria-label', `${this.label}. ${this.pos.turn === 'white' ? 'White' : 'Black'} to move.` +
      (this.canMove() ? ' Press Enter to choose squares with the arrow keys.' : ''));
    this.desc.textContent = this.describe();
    clearTimeout(this.pre);
    if (this.canMove()) this.pre = setTimeout(() => this.host.isConnected && this.legal(this.pos0()).catch(() => {}), 150);
  }

  pos0() { return this.state.fen; }
  canMove() { const m = this.state.movable; return !this.mini && !!m && (m === 'turn' || m === this.pos.turn); }
  mine(sq) { const p = this.pos.pieces.get(sq); return this.canMove() && p && p[0] === this.pos.turn[0]; }

  describe() {
    const side = (c) => [...this.pos.pieces].filter(([, p]) => p[0] === c)
      .sort((a, b) => PIECE_ORDER.indexOf(a[1][1]) - PIECE_ORDER.indexOf(b[1][1]))
      .map(([sq, p]) => `${NAMES[p[1]]} ${sq}`).join(', ');
    return `White: ${side('w')}. Black: ${side('b')}.`;
  }

  drawCoords() {
    put(this.coords, [...Array(8).keys()].flatMap((i) => [
      h('span.file', { vars: { '--i': i } }, this.sqAt(i, 7)[0]),
      h('span.rank', { vars: { '--i': i } }, this.sqAt(0, i)[1]),
    ]));
  }

  /** Keep elements for pieces that stayed, slide the ones that moved. */
  layPieces(instant) {
    const want = new Map(this.pos.pieces);
    const free = [];
    for (const it of this.items) {
      if (want.get(it.sq) === it.piece) { want.delete(it.sq); it.keep = true; } else free.push(it);
    }
    const dist = (a, b) => Math.hypot(FILES.indexOf(a[0]) - FILES.indexOf(b[0]), a[1] - b[1]);
    for (const [sq, piece] of want) {
      const same = free.filter((i) => i.piece === piece).sort((a, b) => dist(a.sq, sq) - dist(b.sq, sq))[0];
      if (same) { free.splice(free.indexOf(same), 1); same.sq = sq; same.keep = true; same.moved = true; continue; }
      const el = h('img', { src: `/pieces/${piece}.svg`, alt: '', draggable: 'false' });
      this.men.append(el);
      this.items.push({ el, sq, piece, keep: true, fresh: true });
    }
    this.items = this.items.filter((i) => { if (!i.keep) i.el.remove(); return i.keep; });
    for (const it of this.items) {
      const still = instant || it.fresh || (it.moved && this.dropped === it.sq);
      it.el.classList.toggle('instant', !!still);
      this.place(it.el, it.sq);
      it.el.classList.toggle('grab', !!this.mine(it.sq));
      it.keep = it.fresh = it.moved = false;
    }
    this.dropped = null;
  }

  paint() {
    const { lastMove, tone, marks = {}, badge, arrows = [] } = this.state;
    const cell = (cls, sq, ...kids) => this.place(h('div.sq.' + cls, null, ...kids), sq);
    const under = [], over = [];
    if (lastMove) for (const q of [lastMove.slice(0, 2), lastMove.slice(2, 4)]) under.push(cell('last' + (tone ? '.' + tone : ''), q));
    const king = checkedKing(this.pos);
    if (king) under.push(cell('check', king));
    if (this.sel) under.push(cell('sel', this.sel));
    for (const q of marks.bad || []) over.push(cell('mark-bad', q));
    for (const q of marks.good || []) over.push(cell('mark-good', q));
    if (this.sel && this.moves) {
      for (const q of new Set(this.moves.filter((m) => m.uci.startsWith(this.sel)).map((m) => m.uci.slice(2, 4)))) {
        over.push(cell(this.pos.pieces.has(q) ? 'dot.take' : 'dot', q));
      }
    }
    if (badge) over.push(cell('badge-sq', badge.sq, h(`span.badge.${badge.cls}`, null, badge.glyph)));
    if (this.cursor) over.push(cell('cursor', this.cursor));
    put(this.under, under);
    put(this.over, over, this.promo);
    put(this.svg, arrows.map((a) => this.arrow(a)));
  }

  arrow({ uci, kind }) {
    const c = (q) => this.xy(q).map((v) => v + 0.5);
    const [x1, y1] = c(uci.slice(0, 2)), [x2, y2] = c(uci.slice(2, 4));
    const len = Math.hypot(x2 - x1, y2 - y1) || 1, ux = (x2 - x1) / len, uy = (y2 - y1) / len;
    const p = (d, w) => `${(x1 + ux * d - uy * w).toFixed(3)} ${(y1 + uy * d + ux * w).toFixed(3)}`;
    const end = len - 0.12, neck = end - 0.42;
    return s('g', { class: 'arrow ' + kind }, s('path', { class: 'shaft', d: `M${p(0.2, 0)}L${p(neck + 0.05, 0)}` }),
      s('path', { class: 'head', d: `M${p(neck, 0.26)}L${p(end, 0)}L${p(neck, -0.26)}Z` }));
  }

  // ---- choosing and making moves
  async select(sq) {
    this.sel = sq;
    this.paint();
    if (!sq) return;
    const fen = this.pos0();
    try {
      const { moves } = await this.legal(fen);
      if (fen !== this.pos0()) return;
      this.moves = moves;
      if (this.sel === sq) {
        this.paint();
        const n = moves.filter((m) => m.uci.startsWith(sq)).length;
        if (this.cursor) this.say(`${sq} selected, ${n} legal moves`);
      }
    } catch (e) { if (fen === this.pos0()) this.say(e.message); }
  }

  async attempt(from, to) {
    const fen = this.pos0();
    let list;
    try { list = (await this.legal(fen)).moves; } catch (e) { this.say(e.message); this.dropBack(); return; }
    if (fen !== this.pos0() || !this.canMove()) return;
    const found = list.filter((m) => m.uci.slice(0, 4) === from + to);
    if (!found.length) {
      this.dropBack();
      if (this.mine(to) && to !== from) this.select(to); else { this.select(null); this.say(`${from} to ${to} is not legal`); }
      return;
    }
    const pick = found.length > 1 ? await this.promotion(found, to) : found[0];
    if (!pick || fen !== this.pos0()) { this.dropBack(); this.select(null); return; }
    this.dropped = this.wasDragged ? to : null;
    this.wasDragged = false;
    this.sel = null;
    this.say(pick.san);
    this.onMove?.(pick, fen);
    if (fen === this.pos0()) { this.dropped = null; this.dropBack(); this.paint(); } // owner refused the move
  }

  promotion(found, to) {
    return new Promise((done) => {
      const [x, y] = this.xy(to), c = this.pos.turn[0];
      const finish = (m) => { this.promo = null; this.promoDone = null; this.paint(); this.host.focus({ preventScroll: true }); done(m); };
      this.promoDone = () => finish(null);
      this.promo = h('div.promo' + (y > 3 ? '.up' : ''), { role: 'dialog', 'aria-label': 'Promote to', vars: { '--x': x },
        onkeydown: (e) => { if (e.key === 'Escape') finish(null); e.stopPropagation(); } },
      ['q', 'n', 'r', 'b'].map((l) => found.find((m) => m.uci[4] === l)).filter(Boolean).map((m) => h('button', {
        'aria-label': cap1(NAMES[m.uci[4].toUpperCase()]), onclick: () => finish(m),
      }, h('img', { src: `/pieces/${c}${m.uci[4].toUpperCase()}.svg`, alt: '' }))));
      this.paint();
      this.promo.querySelector('button').focus({ preventScroll: true });
    });
  }
  closePromo() { this.promoDone?.(); }

  // ---- pointer
  at(e) {
    const r = this.host.getBoundingClientRect();
    const x = Math.floor(((e.clientX - r.left) / r.width) * 8), y = Math.floor(((e.clientY - r.top) / r.height) * 8);
    return x >= 0 && x < 8 && y >= 0 && y < 8 ? this.sqAt(x, y) : null;
  }
  down(e) {
    if (e.button || !this.canMove() || !e.isPrimary) return;
    if (this.promo) { if (!this.promo.contains(e.target)) this.closePromo(); return; }
    this.cursor = null;
    const sq = this.at(e);
    if (!sq) return;
    if (this.mine(sq)) {
      const it = this.items.find((i) => i.sq === sq);
      this.press = { sq, it, x: e.clientX, y: e.clientY, again: this.sel === sq };
      this.host.setPointerCapture(e.pointerId);
      if (this.sel !== sq) this.select(sq);
    } else if (this.sel) this.press = { sq, target: true };
  }
  drag(e) {
    const p = this.press;
    if (!p || p.target) return;
    if (!p.on && Math.hypot(e.clientX - p.x, e.clientY - p.y) < 5) return;
    p.on = true;
    const r = this.host.getBoundingClientRect(), q = r.width / 8;
    p.it.el.classList.add('drag');
    p.it.el.style.transform = `translate(${e.clientX - r.left - q / 2}px, ${e.clientY - r.top - q / 2}px) scale(1.12)`;
  }
  up(e) {
    const p = this.press;
    if (!p) return;
    this.press = null;
    const sq = this.at(e);
    if (p.target) { if (this.sel && sq === p.sq) this.attempt(this.sel, sq); return; }
    if (p.on) {
      this.held = p.it;
      if (sq && sq !== p.sq) { this.wasDragged = true; this.attempt(p.sq, sq); } else this.dropBack();
    } else if (p.again) this.select(null);
  }
  dropBack(quiet) {
    const it = this.held || this.press?.it;
    this.held = null; this.press = null;
    if (!quiet) this.wasDragged = false;
    if (it) { it.el.classList.remove('drag'); this.place(it.el, it.sq); }
  }

  // ---- keyboard: Enter starts a square cursor, Escape leaves it
  key(e) {
    if (e.ctrlKey || e.metaKey || e.altKey || this.promo) return;
    const go = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] }[e.key];
    const act = e.key === 'Enter' || e.key === ' ';
    if (!this.cursor) {
      if (!act || !this.canMove()) return;
      this.cursor = this.state.lastMove?.slice(2, 4) || this.sqAt(4, 6);
    } else if (go) {
      const [x, y] = this.xy(this.cursor);
      this.cursor = this.sqAt(Math.min(7, Math.max(0, x + go[0])), Math.min(7, Math.max(0, y + go[1])));
    } else if (act) {
      if (this.sel && this.sel !== this.cursor) this.attempt(this.sel, this.cursor);
      else if (this.mine(this.cursor)) this.select(this.sel ? null : this.cursor);
    } else if (e.key === 'Escape') {
      if (this.sel) this.select(null); else this.cursor = null;
    } else return;
    e.preventDefault(); e.stopPropagation();
    this.paint();
    if (this.cursor && !act) {
      const p = this.pos.pieces.get(this.cursor);
      this.say(`${this.cursor}${p ? `, ${p[0] === 'w' ? 'white' : 'black'} ${NAMES[p[1]]}` : ''}`);
    }
  }
  say(t) { this.live.textContent = t; }
}

const cap1 = (t) => t[0].toUpperCase() + t.slice(1);

export function miniBoard({ fen, orientation, arrows, label }) {
  const el = h('div');
  new Board(el, { mini: true, label }).set({ fen, orientation, arrows });
  return el;
}
