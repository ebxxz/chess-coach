import { h, put, loading, segmented, plural } from '../ui.js';
import { api } from '../api.js';
import { detail, sanLine } from './openings.js';

const fold = (s) => s.normalize('NFKD').replace(/[\u0300-\u036f]/g, '').toLowerCase();

export async function view(root, ctx) {
  if (ctx.args[0]) return detail(root, ctx, 'traps');
  put(root, loading());
  const { traps } = await api('/traps', { signal: ctx.signal });
  let q = ctx.query.get('q') || '', side = ctx.query.get('side') || '', first = ctx.query.get('first') || '';
  const chips = h('div.row.first-moves');
  const list = h('div.op-list'), n = (t, w) => t.games.filter((g) => g.what === w).length;
  const record = (t) => [[n(t, 'fell'), 'fell for it'], [n(t, 'avoided'), 'avoided it'], [n(t, 'sprung'), 'it worked'], [n(t, 'missed'), 'missed the punishment']]
    .filter(([k]) => k).map(([k, text]) => `${text} ${plural(k, 'time')}`).join(', ');
  function pick() {
    const pool = traps.filter((t) => !side || t.side === side), moves = new Map();
    for (const t of pool) for (const m of t.first) moves.set(m, (moves.get(m) || 0) + 1);
    if (first && !moves.has(first)) first = '';
    const sorted = [...moves].sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0]));
    put(chips, h('span', null, side === 'white' ? 'You start with' : 'White starts with'), segmented('first', 'First move', [['', 'Any move'], ...sorted.map(([m, k]) => [m, `1. ${m} (${k})`])], first, (v) => { first = v; draw(); }));
  }
  function draw() {
    const p = new URLSearchParams(Object.entries({ q, side, first }).filter(([, v]) => v));
    ctx.address('#/traps' + (p.size ? '?' + p : ''));
    const words = fold(q).split(/\s+/).filter(Boolean);
    const hits = traps.filter((t) => (!side || t.side === side) && (!first || t.first.includes(first)) && words.every((w) => fold(`${t.name} ${t.alias || ''} ${t.opening}`).includes(w)));
    put(list, hits.length ? hits.map((t) => h('a.op-item', { href: `#/traps/${t.id}` }, h('b', null, t.name), h('span.san', null, sanLine(first && first !== t.san[0] && t.alt ? t.alt : t.san)),
      h('span.dim', null, `For ${t.side === 'white' ? 'White' : 'Black'}, ${t.opening}. ${t.risk}.`), record(t) && h('span.dim', null, `In your games: ${record(t)}.`)))
      : h('p.empty', null, 'No trap matches. Try another first move or side.'));
  }
  const input = h('input', { type: 'search', id: 'q', value: q, placeholder: 'Name or opening, such as ICBM or Ruy Lopez', oninput: () => { q = input.value; draw(); } });
  put(root, h('div.head', null, h('h1', null, 'Traps')), h('p', null, 'Learn to set them, and how not to fall for them.'),
    h('div.row.search', { role: 'search' }, h('label.grow', { for: 'q' }, h('span.vh', null, 'Search traps'), input),
      segmented('side', 'Side', [['', 'Both sides'], ['white', 'For White'], ['black', 'For Black']], side, (v) => { side = v; pick(); draw(); })), chips, list);
  pick();
  draw();
}
