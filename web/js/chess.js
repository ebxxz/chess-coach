// Position reading and wording. Legality always comes from the server.
export const FILES = 'abcdefgh';
export const NAMES = { K: 'king', Q: 'queen', R: 'rook', B: 'bishop', N: 'knight', P: 'pawn' };
export const other = (c) => (c === 'white' ? 'black' : 'white');

export function parseFen(fen) {
  const [rows, turn, , , , full] = fen.split(' ');
  const pieces = new Map();
  rows.split('/').forEach((row, r) => {
    let f = 0;
    for (const ch of row) {
      if (ch >= '1' && ch <= '8') f += +ch;
      else pieces.set(FILES[f++] + (8 - r), (ch === ch.toUpperCase() ? 'w' : 'b') + ch.toUpperCase());
    }
  });
  return { pieces, turn: turn === 'b' ? 'black' : 'white', full: +full || 1 };
}

/** Square of the king to move when it is in check, else null. */
export function checkedKing({ pieces, turn }) {
  const me = turn[0], foe = me === 'w' ? 'b' : 'w';
  let king = null;
  for (const [sq, p] of pieces) if (p === me + 'K') king = sq;
  if (!king) return null;
  const kx = FILES.indexOf(king[0]), ky = +king[1];
  const at = (x, y) => (x >= 0 && x < 8 && y > 0 && y < 9 ? pieces.get(FILES[x] + y) : undefined);
  const jumps = [[1, 2], [2, 1], [-1, 2], [-2, 1], [1, -2], [2, -1], [-1, -2], [-2, -1]];
  if (jumps.some(([x, y]) => at(kx + x, ky + y) === foe + 'N')) return king;
  const up = me === 'w' ? 1 : -1;
  if ([-1, 1].some((x) => at(kx + x, ky + up) === foe + 'P')) return king;
  for (let dx = -1; dx <= 1; dx++) for (let dy = -1; dy <= 1; dy++) {
    if (!dx && !dy) continue;
    for (let i = 1; i < 8; i++) {
      const p = at(kx + dx * i, ky + dy * i);
      if (!p) continue;
      if (p[0] === foe && (p[1] === 'Q' || p[1] === (dx && dy ? 'B' : 'R'))) return king;
      break;
    }
  }
  return null;
}

/** "14. Nf3" or "14… Nf3", numbered from the position the move was played in. */
export function numbered(fenBefore, san) {
  const { turn, full } = parseFen(fenBefore);
  return `${full}${turn === 'white' ? '.' : '…'} ${san}`;
}

export const MISTAKES = ['blunder', 'mistake', 'miss', 'inaccuracy'];
export const isMistake = (c) => MISTAKES.includes(c);
export const CLASSES = {
  book: { label: 'Book move', glyph: '' }, forced: { label: 'Only move', glyph: '' },
  best: { label: 'Best move', glyph: '★' }, excellent: { label: 'Excellent', glyph: '!' }, good: { label: 'Good move', glyph: '✓' },
  inaccuracy: { label: 'Inaccuracy', glyph: '?!' }, mistake: { label: 'Mistake', glyph: '?' },
  blunder: { label: 'Blunder', glyph: '??' }, miss: { label: 'Missed chance', glyph: '✕' },
};

/** White's winning chances, 0 to 100. mate 0 = the side to move has been mated. */
export function winPct(ev, fen) {
  if (!ev) return null;
  if (ev.mate !== null && ev.mate !== undefined) {
    if (ev.mate === 0) return fen && parseFen(fen).turn === 'white' ? 0 : 100;
    return ev.mate > 0 ? 100 : 0;
  }
  return 100 / (1 + Math.exp(-0.00368208 * (ev.cp || 0)));
}

export function evalText(ev) {
  if (!ev) return '';
  if (ev.mate !== null && ev.mate !== undefined) return ev.mate === 0 ? '#' : `${ev.mate < 0 ? '-' : ''}M${Math.abs(ev.mate)}`;
  const v = (ev.cp || 0) / 100;
  return `${v > 0 ? '+' : v < 0 ? '−' : ''}${Math.abs(v).toFixed(1)}`;
}

export function evalWords(ev, fen) {
  const w = winPct(ev, fen);
  if (w === null) return 'Not evaluated';
  if (ev.mate === 0) return `Checkmate, ${w ? 'White' : 'Black'} won`;
  const side = w >= 50 ? 'White' : 'Black', d = Math.abs(w - 50);
  if (ev.mate) return `${side} mates in ${Math.abs(ev.mate)}`;
  if (d < 5) return 'About equal';
  if (d < 13) return `${side} is slightly better`;
  if (d < 27) return `${side} is clearly better`;
  return `${side} is winning`;
}
