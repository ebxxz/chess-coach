// Two SVG charts drawn at their real width: the win graph of a game, and accuracy over time.
import { h, s, put, fmtDate } from './ui.js';
import { CLASSES } from './chess.js';

function frame(cls, height, label, paint) {
  const svg = s('svg', { height, role: 'img', 'aria-label': label }), tip = h('div.tip', { hidden: true });
  const el = h('div.chart.' + cls, null, svg, tip);
  let last = 0;
  const ro = new ResizeObserver(() => { const w = Math.floor(el.clientWidth); if (w && w !== last) { last = w; svg.setAttribute('width', w); svg.setAttribute('viewBox', `0 0 ${w} ${height}`); paint(svg, w, height); } });
  ro.observe(el);
  return { el, svg, stop: () => ro.disconnect(),
    tip(x, ...kids) { tip.hidden = false; put(tip, kids); tip.style.left = Math.max(0, Math.min(el.clientWidth - tip.offsetWidth, x - tip.offsetWidth / 2)) + 'px'; },
    hide() { tip.hidden = true; } };
}

export function winGraph({ win, marks, label, pick }) {
  const n = Math.max(1, win.length - 1);
  let at = 0, W = 0, H = 0, line, hair;
  const X = (p) => (p / n) * (W - 12) + 6, Y = (w) => H - (w / 100) * H;
  const f = frame('win', 68, 'White’s winning chances through the game. The move list below gives the same moments as text.', (svg, w, hh) => {
    W = w; H = hh;
    const pts = win.map((v, i) => `${X(i).toFixed(1)} ${Y(v).toFixed(1)}`);
    line = s('line', { class: 'now', y1: 0, y2: H }); hair = s('line', { class: 'hair', y1: 0, y2: H, visibility: 'hidden' });
    put(svg, s('rect', { class: 'bg', width: W, height: H }), s('path', { class: 'area', d: `M0 ${H}L0 ${Y(win[0])}L${pts.join('L')}L${W} ${Y(win[win.length - 1])}L${W} ${H}Z` }),
      s('line', { class: 'mid', x1: 0, x2: W, y1: H / 2, y2: H / 2 }), hair, line,
      marks.map((m) => s('circle', { class: 'pt ' + m.cls, cx: X(m.ply), cy: Math.max(6, Math.min(H - 6, Y(win[m.ply]))), r: 5 })));
    api.cursor(at);
  });
  const near = (e) => {
    const r = f.svg.getBoundingClientRect(), x = e.clientX - r.left;
    const m = marks.find((k) => Math.abs(X(k.ply) - x) < 7);
    return m ? m.ply : Math.max(0, Math.min(n, Math.round(((x - 6) / (W - 12)) * n)));
  };
  f.svg.addEventListener('pointermove', (e) => {
    const p = near(e), m = marks.find((k) => k.ply === p), w = Math.round(win[p]);
    hair.setAttribute('x1', X(p)); hair.setAttribute('x2', X(p)); hair.setAttribute('visibility', 'visible');
    f.tip(X(p), h('b', null, w >= 50 ? `White ${w}%` : `Black ${100 - w}%`), ' ', label(p), m && `, ${CLASSES[m.cls].label.toLowerCase()}`);
  });
  f.svg.addEventListener('pointerleave', () => { hair?.setAttribute('visibility', 'hidden'); f.hide(); });
  f.svg.addEventListener('click', (e) => pick(near(e)));
  const api = { el: f.el, stop: f.stop, cursor(p) { at = p; line?.setAttribute('x1', X(p)); line?.setAttribute('x2', X(p)); } };
  return api;
}

export function accuracyChart(trend) {
  const vals = trend.map((t) => t.accuracy), lo = Math.max(0, Math.floor((Math.min(...vals) - 5) / 10) * 10), hi = 100;
  let W = 0;
  const H = 190, L = 40, R = 14, T = 12, B = 26, n = trend.length;
  const X = (i) => (n === 1 ? (L + W - R) / 2 : L + (i / (n - 1)) * (W - L - R)), Y = (v) => T + (1 - (v - lo) / (hi - lo)) * (H - T - B);
  // running average of up to five games, so one bad day does not read as a trend
  const avg = vals.map((_, i) => { const a = vals.slice(Math.max(0, i - 4), i + 1); return a.reduce((x, y) => x + y, 0) / a.length; });
  let hair;
  const f = frame('acc-chart', H, `Accuracy over ${n} games`, (svg, w) => {
    W = w;
    hair = s('line', { class: 'hair', y1: T, y2: H - B, visibility: 'hidden' });
    const ticks = [];
    for (let v = lo; v <= hi; v += hi - lo > 50 ? 20 : 10) ticks.push(v);
    put(svg, ticks.map((v) => [s('line', { class: 'grid', x1: L, x2: W - R, y1: Y(v), y2: Y(v) }), s('text', { x: L - 8, y: Y(v) + 4, 'text-anchor': 'end' }, v + '%')]),
      hair, n > 2 && s('path', { class: 'avg', d: 'M' + avg.map((v, i) => `${X(i).toFixed(1)} ${Y(v).toFixed(1)}`).join('L') }),
      n < 80 && vals.map((v, i) => s('circle', { class: 'dot', cx: X(i), cy: Y(v), r: 4 })),
      s('text', { x: L, y: H - 6 }, fmtDate(trend[0].date)), n > 1 && s('text', { x: W - R, y: H - 6, 'text-anchor': 'end' }, fmtDate(trend[n - 1].date)));
  });
  const near = (e) => Math.max(0, Math.min(n - 1, Math.round(((e.clientX - f.svg.getBoundingClientRect().left - L) / (W - L - R)) * (n - 1))));
  f.svg.addEventListener('pointermove', (e) => {
    const i = near(e);
    hair.setAttribute('x1', X(i)); hair.setAttribute('x2', X(i)); hair.setAttribute('visibility', 'visible');
    f.tip(X(i), h('b', null, `${Math.round(vals[i])}%`), ` ${fmtDate(trend[i].date)}`, n > 2 && h('span.dim', null, `, average ${Math.round(avg[i])}%`));
  });
  f.svg.addEventListener('pointerleave', () => { hair?.setAttribute('visibility', 'hidden'); f.hide(); });
  f.svg.addEventListener('click', (e) => { location.hash = `#/game/${trend[near(e)].game_id}`; });
  return f;
}
