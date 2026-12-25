// Small DOM helpers. Text always goes through text nodes; nothing here parses HTML.
const SVG = 'http://www.w3.org/2000/svg';

function fill(el, kids) {
  for (const k of kids.flat(Infinity)) {
    if (k === null || k === undefined || k === false) continue;
    el.append(k instanceof Node ? k : document.createTextNode(String(k)));
  }
  return el;
}

function props(el, p) {
  for (const [k, v] of Object.entries(p || {})) {
    if (v === null || v === undefined || v === false) continue;
    if (k.startsWith('on')) el.addEventListener(k.slice(2), v);
    else if (k === 'value' || k === 'checked' || k === 'disabled') el[k] = v;
    else if (k === 'vars') for (const [n, x] of Object.entries(v)) el.style.setProperty(n, x);
    else el.setAttribute(k, v === true ? '' : v);
  }
  return el;
}

/** h('div.card.big', {id: 'x', onclick: fn}, 'text', child) */
export function h(spec, p, ...kids) {
  const [tag, ...cls] = spec.split('.');
  const el = document.createElement(tag);
  if (cls.length) el.className = cls.join(' ');
  if (tag === 'button') el.type = 'button';
  return fill(props(el, p), kids);
}

export function s(tag, p, ...kids) {
  return fill(props(document.createElementNS(SVG, tag), p), kids);
}

export function put(el, ...kids) {
  el.replaceChildren();
  return fill(el, kids);
}

const ICONS = {
  prev: 'M15 5l-7 7 7 7', next: 'M9 5l7 7-7 7',
  first: 'M18 5l-7 7 7 7M6 5v14', last: 'M6 5l7 7-7 7M18 5v14',
  flip: 'M7 4v14M3.5 14.5L7 18l3.5-3.5M17 20V6M13.5 9.5L17 6l3.5 3.5',
  sun: 'M12 8a4 4 0 100 8 4 4 0 000-8M12 2v3M12 19v3M2 12h3M19 12h3M5 5l2 2M17 17l2 2M19 5l-2 2M7 17l-2 2',
  moon: 'M20 14.5A8.5 8.5 0 019.5 4 8.5 8.5 0 1020 14.5z',
  bin: 'M5 7h14M10 7V4h4v3M7 7l1 13h8l1-13',
};
export function icon(name) {
  return s('svg', { viewBox: '0 0 24 24', class: 'icon', 'aria-hidden': 'true' }, s('path', { d: ICONS[name] }));
}

export function toast(text, isError) {
  const t = h(isError ? 'div.toast.error' : 'div.toast', null, text);
  document.getElementById('toasts').append(t);
  setTimeout(() => t.remove(), isError ? 7000 : 4000);
}

export const plural = (n, one, many) => `${n} ${n === 1 ? one : many || one + 's'}`;
export const cap = (t) => (t ? t[0].toUpperCase() + t.slice(1) : '');
export const num = (x, d = 0) => (x === null || x === undefined ? '–' : Number(x).toFixed(d));

export function fmtDate(d) {
  if (!d) return '';
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(d);
  if (!m) return String(d);
  return new Date(+m[1], +m[2] - 1, +m[3]).toLocaleDateString(undefined, { day: 'numeric', month: 'short', year: 'numeric' });
}

export const store = {
  get(k, d) { try { return JSON.parse(localStorage.getItem('coach.' + k)) ?? d; } catch { return d; } },
  set(k, v) { try { localStorage.setItem('coach.' + k, JSON.stringify(v)); } catch { /* private mode */ } },
};

export const loading = (text = 'Loading…') => h('div.state', { role: 'status' }, h('span.spinner', { 'aria-hidden': 'true' }), text);

export function errorBox(err, retry) {
  return h('div.state.error', { role: 'alert' }, h('p', null, err.message || String(err)),
    retry && h('button.btn', { onclick: retry }, 'Try again'));
}

/** Radio group drawn as joined buttons. options: [[value, label], ...] */
export function segmented(name, label, options, value, onchange) {
  return h('fieldset.seg', null, h('legend.vh', null, label), options.map(([v, text]) => h('label', null,
    h('input', { type: 'radio', name, value: v, checked: v === value, onchange: () => onchange(v) }), h('span', null, text))));
}
