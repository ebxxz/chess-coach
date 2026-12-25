export class ApiError extends Error {
  constructor(message, status) { super(message); this.status = status; }
}

export async function api(path, { method, body, signal } = {}) {
  let res;
  try {
    res = await fetch('/api' + path, {
      method: method || (body ? 'POST' : 'GET'), signal,
      headers: body ? { 'Content-Type': 'application/json' } : undefined,
      body: body ? JSON.stringify(body) : undefined,
    });
  } catch (e) {
    if (e.name === 'AbortError') throw e;
    throw new ApiError('The chess coach program is not answering. Is it still running?', 0);
  }
  let data = null;
  try { data = await res.json(); } catch (e) { if (e.name === 'AbortError') throw e; }
  if (!res.ok) throw new ApiError((data && data.error) || `The request failed (${res.status}).`, res.status);
  return data;
}

export const isAbort = (e) => e && e.name === 'AbortError';

/** Small promise cache: failed entries are dropped so they can be retried. */
function cached(max, load) {
  const m = new Map();
  return (key) => {
    if (m.has(key)) { const v = m.get(key); m.delete(key); m.set(key, v); return v; }
    const p = load(key);
    m.set(key, p);
    p.catch(() => m.delete(key));
    if (m.size > max) m.delete(m.keys().next().value);
    return p;
  };
}

export const legal = cached(400, (fen) => api('/legal', { body: { fen } }));
const explainKey = cached(200, (k) => { const [fen, uci, side] = k.split('|'); return api('/explain', { body: { fen, uci, ...(side && { side }) } }); });
/** side: whom the text addresses as "you"; without it, the player who moved. */
export const explain = (fen, uci, side = '') => explainKey(`${fen}|${uci}|${side}`);
const themesOnce = cached(1, () => api('/themes'));
export const themes = () => themesOnce('all');

export function sleep(ms, signal) {
  return new Promise((ok, no) => {
    const stop = () => { clearTimeout(t); no(new DOMException('Aborted', 'AbortError')); };
    const t = setTimeout(() => { signal?.removeEventListener('abort', stop); ok(); }, ms);
    if (signal?.aborted) stop(); else signal?.addEventListener('abort', stop, { once: true });
  });
}
