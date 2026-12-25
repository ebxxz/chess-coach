import { h, put, plural, num, loading, fmtDate, cap } from '../ui.js';
import { api } from '../api.js';
import { miniBoard } from '../board.js';
import { accuracyChart } from '../charts.js';
import { parseFen, numbered } from '../chess.js';

const x1 = (v) => (v >= 10 ? Math.round(v) : v.toFixed(1));

function trendEl(t) {
  const a = t.previous_per_game, b = t.recent_per_game;
  if (a === null || a === undefined || b === null || b === undefined) return null;
  const same = Math.abs(a - b) < 0.05 || Math.abs(a - b) < a * 0.1;
  return h('span.trend.' + (same ? 'same' : b < a ? 'down' : 'up'), null, same ? `→ Steady at ${b.toFixed(1)} a game` : b < a ? `↓ Better: ${a.toFixed(1)} → ${b.toFixed(1)} a game` : `↑ More often: ${a.toFixed(1)} → ${b.toFixed(1)} a game`);
}

const example = (e) => h('a.example', { href: `#/game/${encodeURIComponent(e.game_id)}?ply=${e.ply}&m=1` },
  miniBoard({ fen: e.fen_before, orientation: parseFen(e.fen_before).turn, label: `Position before ${e.san}` }),
  h('span', null, h('b', null, `${numbered(e.fen_before, e.san)}, better ${e.best_san}`), h('span', null, e.headline)));

const bars = (rows) => {
  const max = Math.max(...rows.map((r) => r.v), 0.001);
  return h('dl.bars', null, rows.map((r) => [h('dt', null, r.name), h('dd', { title: r.note }, h('i', { vars: { '--p': (r.v / max) * 100 + '%' } }), h('b', null, r.text), h('span.dim', null, r.note))]));
};
const rate = (o) => (o.moves ? (o.mistakes / o.moves) * 100 : 0);

export async function view(root, { signal }) {
  put(root, loading('Adding up your games…'));
  const st = await api('/stats', { signal });
  if (!st.analyzed) {
    put(root, h('div.empty', null, h('h1', null, 'My mistakes'), h('p.lede', null, st.games ? 'None of your games have been analysed yet. Once a few are done, this page shows which mistakes keep coming back and what to do about them.' : 'Import and analyse a few games, and this page shows which mistakes keep coming back and what to do about them.'), h('a.btn.primary', { href: '#/games' }, st.games ? 'Go and analyse them' : 'Import games')));
    return;
  }
  const [top, ...rest] = st.themes, r = st.record;
  const total = st.themes.reduce((a, t) => a + t.count * t.avg_loss, 0) || 1;
  const share = (t) => Math.round((t.count * t.avg_loss / total) * 100);
  const facts = (t) => h('p.facts', null, h('b', null, plural(t.count, 'time')), `, about ${x1(t.avg_loss)} points of winning chances each. `, trendEl(t));
  const practise = (t, main) => h('a.btn' + (main ? '.primary' : ''), { href: `#/practice?theme=${encodeURIComponent(t.id)}` }, 'Practise this');

  const ph = Object.entries(st.phases || {}).filter(([, p]) => p.moves);
  const worstPhase = [...ph].sort((a, b) => rate(b[1]) - rate(a[1]))[0];
  const tt = st.time_trouble, ttx = tt && tt.low.moves && tt.normal.moves && rate(tt.normal) ? rate(tt.low) / rate(tt.normal) : null;

  put(root,
    h('div.head', null, h('h1', null, 'My mistakes'), h('p.dim', null, `From ${plural(st.analyzed, 'analysed game')}: ${r.win} won, ${r.loss} lost, ${r.draw} drawn. Average accuracy ${num(st.accuracy)}%.`)),
    st.analyzed < 5 && h('p.hintbar', null, 'With only a few games these numbers jump around. They become useful from about ten games.'),
    top ? h('section.panel.top-theme', null, h('div', null, h('p.dim', null, `Your costliest habit, ${share(top)}% of everything you gave away`), h('h2', null, top.label), facts(top), h('p.lesson', null, top.lesson), h('div.row', null, practise(top, true))), h('div.examples', null, top.examples.slice(0, 3).map(example)))
      : h('p.panel', null, 'No mistakes recorded so far.'),
    rest.length > 0 && h('section', null, h('h2', null, 'Everything else, costliest first'), h('div.themes', null, rest.map((t) => h('details.theme', null,
      h('summary', null, h('span.t-name', null, t.label), h('span.t-bar', { title: `${share(t)}% of the total cost` }, h('i', { vars: { '--p': Math.max(1, share(t) / Math.max(1, share(top)) * 100) + '%' } })), h('span.t-n', null, plural(t.count, 'time')), h('span.t-share', null, `${share(t)}%`)),
      h('div.theme-body', null, facts(t), h('p.lesson', null, t.lesson), h('div.examples', null, t.examples.slice(0, 3).map(example)), practise(t))))), h('p.dim', null, 'The bar and percentage show each theme’s share of all the winning chances you gave away.')),
    h('div.two', null,
      worstPhase && h('section.panel', null, h('h2', null, `${cap(worstPhase[0])} is where you slip most`), bars(ph.map(([k, p]) => ({ name: cap(k), v: rate(p), text: rate(p).toFixed(1), note: ` per 100 moves (${p.mistakes} in ${p.moves})` })))),
      tt && tt.low.moves > 0 && h('section.panel', null, h('h2', null, ttx === null ? 'Time trouble' : ttx > 1.3 ? `Short on time, you err ${ttx.toFixed(1)} times as often` : 'The clock is not your problem'), bars([['Under 10% of your time', tt.low], ['Enough time', tt.normal]].map(([name, p]) => ({ name, v: rate(p), text: rate(p).toFixed(1), note: ` per 100 moves (${p.mistakes} in ${p.moves})` }))))));
  const trend = st.trend.filter((t) => t.accuracy !== null);
  if (trend.length > 1) {
    const c = accuracyChart(trend);
    signal.addEventListener('abort', c.stop);
    root.append(h('section.panel', null, h('h2', null, 'Accuracy over time'), h('p.dim', null, 'Each dot is a game, the line is the average of the last five. Click a dot to open the game.'), c.el,
      h('details', null, h('summary', null, 'Show as a table'), h('div.scroll', null, h('table', null, h('thead', null, h('tr', null, h('th', null, 'Date'), h('th', null, 'Accuracy'), h('th', null, 'Game'))), h('tbody', null, [...trend].reverse().map((t) => h('tr', null, h('td', null, fmtDate(t.date) || '–'), h('td', null, num(t.accuracy) + '%'), h('td', null, h('a', { href: `#/game/${t.game_id}` }, 'Open'))))))))));
  }
}
