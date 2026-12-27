"""Turns engine lines into reasons.

Every sentence is derived from the board or from a Stockfish line, never from a guess. When no concrete
reason is found the text says so instead of inventing one.
"""
import chess
from chess import BISHOP, KING, KNIGHT, PAWN, QUEEN, ROOK

from . import tactics as t
from .engine import white_win
from .tactics import VAL, at, join

MAX_LINE = 10


class Voice:
    """Who is 'you'. reader: the colour the reader played, or None for neutral colour names."""

    def __init__(self, mover, reader):
        self.mover, self.reader = mover, reader

    def _who(self, color):
        if self.reader is None:
            return "White" if color else "Black"
        return "you" if color == self.reader else "your opponent"

    def s(self, color, verb, third=None):
        """subject + verb: 'you lose' / 'Black loses'"""
        w = self._who(color)
        return f"{w} {verb if w == 'you' else third or verb + 's'}"

    def obj(self, color):
        return self._who(color)

    def poss(self, color):
        w = self._who(color)
        return "your" if w == "you" else "your opponent's" if w == "your opponent" else w + "'s"


def cap1(s):
    """Capitalise a sentence, but leave pawn moves such as 'h6' or 'exd5' alone."""
    return s if len(s) > 1 and s[0] in "abcdefgh" and s[1] in "12345678x" else s[:1].upper() + s[1:]


def pct(ev, turn, color):
    w = white_win(ev, turn)
    return w if color else 100 - w


def verdict(ev, turn, color, v):
    """Evaluation in words, for `color`."""
    if ev["mate"] is not None:
        winner = (not turn) if ev["mate"] == 0 else ev["mate"] > 0
        return f"{v.s(winner, 'have', 'has')} a forced mate" if ev["mate"] else f"{v.s(winner, 'win')} by checkmate"
    cp = ev["cp"] if color else -ev["cp"]
    side = color if cp > 0 else not color
    a = abs(cp)
    if a < 40:
        return "the position is about equal"
    if a < 100:
        return f"{v.s(side, 'are', 'is')} slightly better"
    if a < 200:
        return f"{v.s(side, 'are', 'is')} clearly better"
    if a < 500:
        return f"{v.s(side, 'have', 'has')} a large advantage"
    return f"{v.s(side, 'are', 'is')} winning"


class Walk:
    """A line played out from `board`, with material bookkeeping for `color`."""

    def __init__(self, board, pv, color, limit=MAX_LINE):
        self.color = color
        self.moves, self.boards = [], [board.copy(stack=False)]
        self.taken = []  # per ply: (owner of the lost piece, piece type) or None
        self.promos = []
        for m in pv[:limit]:
            b = self.boards[-1]
            if not b.is_legal(m):
                break
            pt = t.captured_type(b, m)
            self.taken.append((not b.turn, pt) if pt else None)
            self.promos.append((b.turn, m.promotion) if m.promotion else None)
            self.moves.append(m)
            b = b.copy(stack=False)
            b.push(m)
            self.boards.append(b)
        self.bal = [t.material(b, color) for b in self.boards]
        self.quiet = [k for k in range(1, len(self.boards)) if self._is_quiet(k)]
        self.change, self.key = 0, 0
        if self.quiet:
            # The tail of an engine line is unreliable, so stop at the first quiet point where most of the
            # final material change has happened and is never given back.
            diff = {k: self.bal[k] - self.bal[0] for k in self.quiet}
            final = diff[self.quiet[-1]]
            sign = 1 if final > 0 else -1
            self.key = self.quiet[-1]
            for k in reversed(self.quiet):
                if final == 0 and diff[k] != 0 or diff[k] * sign < 0.6 * abs(final):
                    break
                self.key = k
            self.change = diff[self.key]

    def _is_quiet(self, k):
        """No exchange is in progress after k plies."""
        if k < len(self.moves):
            return not self.taken[k] and not self.promos[k]
        last = self.moves[-1]
        return not self.taken[-1] or t.see(self.boards[-1], last.to_square) == 0

    def swap(self):
        """What each side lost until the material settled, equal pieces cancelled: (color lost, other lost)."""
        lost = {True: [], False: []}
        for k in range(self.key):
            if self.taken[k]:
                owner, pt = self.taken[k]
                lost[owner].append(pt)
            if self.promos[k]:
                side, pt = self.promos[k]
                lost[not side].append(("new", pt))
        a, b = lost[self.color], lost[not self.color]
        kind = lambda x: 3 if x in (KNIGHT, BISHOP) else x
        for x in list(a):
            y = next((y for y in b if kind(y) == kind(x)), None)
            if y is not None:
                a.remove(x)
                b.remove(y)
        return a, b


def pieces(lst):
    """[PAWN, PAWN, ROOK] -> 'a rook and two pawns'"""
    out = []
    news = [x for x in lst if isinstance(x, tuple)]
    plain = [x for x in lst if not isinstance(x, tuple)]
    for pt in (QUEEN, ROOK, BISHOP, KNIGHT, PAWN):
        n = plain.count(pt)
        nm = chess.piece_name(pt)
        if n:
            out.append(f"a {nm}" if n == 1 else f"{ {2: 'two', 3: 'three', 4: 'four'}.get(n, n)} {nm}s")
    return join(out) if out else ("a pawn promoted to a " + chess.piece_name(news[0][1]) if news else "")


def swap_text(walk, loser, v):
    """'you lose a knight for a pawn' from the point of view of `loser`; '' if it is not a clear loss."""
    a, b = walk.swap()
    if loser != walk.color:
        a, b = b, a
    new = [x for x in a if isinstance(x, tuple)]
    if new:
        return f"{v.s(not loser, 'get')} a new {chess.piece_name(new[0][1])}"
    a = [x for x in a if not isinstance(x, tuple)]
    b = [x for x in b if not isinstance(x, tuple)]
    if not a:
        return ""
    if a == [ROOK] and len(b) == 1 and b[0] in (KNIGHT, BISHOP):
        return f"{v.s(loser, 'lose')} the exchange (a rook for a {chess.piece_name(b[0])})"
    return f"{v.s(loser, 'lose')} {pieces(a)}" + (f" for {pieces(b)}" if b else "")


def loot(lst, other):
    """What was lost, as a short noun phrase for a headline."""
    if lst == [ROOK] and len(other) == 1 and other[0] in (KNIGHT, BISHOP):
        return "the exchange"
    return pieces(lst) or "material"


def payoff(walk, side):
    """' The point is Bxf5, which takes the pawn.' - the later capture by `side` that decides the line."""
    for k in range(walk.key - 1, 0, -1):
        b, m = walk.boards[k], walk.moves[k]
        if b.turn == side and walk.taken[k] and t.see_move(b, m) > 0 and k > 1:
            return f" The point is {b.san(m)}, which takes the {chess.piece_name(walk.taken[k][1])}."
    return ""


def line_json(walk, ev, summary, skip=0):
    """Line for the UI; skip drops leading plies (the played move in a refutation)."""
    out = []
    for k in range(skip, len(walk.moves)):
        b, m = walk.boards[k], walk.moves[k]
        prev = walk.moves[k - 1].to_square if k and walk.taken[k - 1] else None
        f = t.facts(b, m, prev)
        note = "Checkmate." if walk.boards[k + 1].is_checkmate() else cap1(join(f[:2])) + "." if f else None
        out.append({"uci": m.uci(), "san": b.san(m), "fen": walk.boards[k + 1].fen(), "note": note})
    return {"moves": out, "eval": ev, "summary": summary}


def first_motif(walk, side, upto):
    """First tactical motif by `side` within the first `upto` plies: (ply index, motif)."""
    for k in range(min(upto, len(walk.moves))):
        if walk.boards[k].turn == side:
            m = t.motif(walk.boards[k], walk.moves[k])
            if m:
                return k, m
    return None


KIND_THEME = {"fork": "fork", "pin": "pin", "skewer": "pin", "discovery": "discovery"}


def why_lost(board, move, walk, v):
    """Mechanism by which the played move loses material: (theme, sentence, squares)."""
    me = board.turn
    after, reply = walk.boards[1], walk.moves[1]
    rs = after.san(reply)
    psan = board.san(move)
    cap = t.captured_type(after, reply)
    if cap and t.see_move(after, reply) > 0 and not after.is_en_passant(reply):
        sq = reply.to_square
        thing = f"{v.poss(me)} {at(after, sq)}"
        mo = t.motif(after, reply)
        extra = f" It also {mo[1]}." if mo else ""
        if sq == move.to_square:
            if board.is_capture(move):
                return ("bad_trade", f"{psan} takes a {chess.piece_name(t.captured_type(board, move))}, but {rs} "
                        f"takes back and the exchange does not add up.{extra}", [sq])
            return "hung_piece", f"{psan} puts the {t.name(after, sq)} on a square where {rs} simply takes it.{extra}", [sq]
        was = t.hanging(board, me).get(sq, 0)
        if was:
            return ("ignored_threat", f"{cap1(thing)} was already under attack before this move, and {psan} does "
                    f"nothing about it, so {rs} takes it.{extra}", [sq])
        if move.from_square in board.attackers(me, sq) and move.to_square not in after.attackers(me, sq):
            return ("hung_piece", f"The {t.name(board, move.from_square)} on {chess.square_name(move.from_square)} was "
                    f"protecting {thing}. After {psan} it no longer does, and {rs} takes it.{extra}",
                    [sq, move.from_square])
        if move.from_square in chess.SquareSet.between(reply.from_square, sq):
            return ("hung_piece", f"{psan} opens the line from {chess.square_name(reply.from_square)} to "
                    f"{chess.square_name(sq)}, so {rs} takes {thing}.{extra}", [sq, move.from_square])
        return "hung_piece", f"{psan} allows {rs}, which wins {thing}.{extra}", [sq]
    found = first_motif(walk, not me, walk.key)
    if found:
        k, (kind, phrase, sqs) = found
        san = walk.boards[k].san(walk.moves[k])
        text = (f"{psan} allows {san}, which {phrase}." if k == 1 else
                f"After {psan} {rs}, the point is {san} a few moves later, which {phrase}.")
        return "allowed_" + KIND_THEME[kind], text, sqs
    was, now = t.hanging(after, me), t.hanging(walk.boards[2], me)
    new = [s for s in now if s not in was]
    if new and not walk.boards[2].is_check():
        s = max(new, key=lambda s: now[s])
        tail = " and it has no good way out" if any(
            m.to_square == s and walk.taken[i] for i, m in enumerate(walk.moves) if i >= 3) else ""
        return "allowed_tactic", f"{psan} allows {rs}, which attacks {v.poss(me)} {at(walk.boards[2], s)}{tail}.", [s]
    what = t.facts(after, reply)
    return ("allowed_tactic", f"{psan} allows the forcing sequence starting with {rs}"
            + (f", which {join(what[:2])}." if what else ".") + payoff(walk, not me), [reply.to_square])


def why_wins(board, walk, v):
    """Mechanism by which the best move wins material: (theme, sentence, squares)."""
    me, best = board.turn, walk.moves[0]
    san = board.san(best)
    cap = t.captured_type(board, best)
    if cap and t.see_move(board, best) > 0 and not best.promotion:
        sq = best.to_square
        guarded = bool(board.attackers(not me, sq))
        why = "is not worth enough to its defenders to stop the capture" if guarded else "has no defender"
        text = f"{cap1(v.poss(not me))} {at(board, sq)} {why}: {san} wins material." if board.piece_at(sq) else f"{san} wins a pawn."
        mo = t.motif(board, best)
        return "missed_capture", text + (f" It also {mo[1]}." if mo else ""), [sq]
    if any(walk.promos[:walk.key]):
        return "missed_promotion", f"{san} gets a pawn through to promotion.", [best.to_square]
    found = first_motif(walk, me, walk.key)
    if found:
        k, (kind, phrase, sqs) = found
        s = walk.boards[k].san(walk.moves[k])
        text = f"{san} {phrase}." if k == 0 else f"{san} prepares {s}, which {phrase}."
        return "missed_" + KIND_THEME[kind], text, sqs
    f = t.facts(board, best)
    return "missed_tactic", f"{san} starts a forcing sequence" + (f": it {join(f[:2])}." if f else ".") + payoff(walk, me), [best.to_square]


# --- quiet positions -------------------------------------------------------------------------------------------

def features(b, color):
    """Countable positional facts for one side."""
    k = b.king(color)
    pawns = b.pieces(PAWN, color)
    files = [chess.square_file(s) for s in pawns]
    kf = chess.square_file(k)
    ahead = 1 if color else -1
    shield = sum(1 for f in range(max(0, kf - 1), min(7, kf + 1) + 1) for d in (1, 2)
                 if 0 <= chess.square_rank(k) + d * ahead < 8
                 and chess.square(f, chess.square_rank(k) + d * ahead) in pawns)
    minors = b.pieces(KNIGHT, color) | b.pieces(BISHOP, color)
    home = sum(1 for pt in (KNIGHT, BISHOP) for s in t.home_minor(color, pt) if b.piece_at(s) == chess.Piece(pt, color))
    zone = chess.SquareSet(chess.BB_KING_ATTACKS[k])
    enemy = chess.SquareSet()
    for s in zone:
        enemy |= b.attackers(not color, s)
    return {
        "undeveloped": home,
        "castle_rights": b.has_castling_rights(color),
        "king_home": kf in (3, 4),
        "shield": shield,
        "king_attackers": sum(1 for s in enemy if b.piece_type_at(s) not in (PAWN, KING)),
        "centre": sum(1 for s in t.CENTER if s in pawns),
        "mobility": sum(len(b.attacks(s) & ~b.occupied_co[color]) for s in minors | b.pieces(ROOK, color) | b.pieces(QUEEN, color)),
        "doubled": len(files) - len(set(files)),
        "isolated": sum(1 for f in files if f - 1 not in files and f + 1 not in files),
        "passed": sum(1 for s in pawns if t.is_passed(b, s)),
        "bishop_pair": len(b.pieces(BISHOP, color)) >= 2,
        "run": max((chess.square_rank(s) if color else 7 - chess.square_rank(s) for s in pawns if t.is_passed(b, s)), default=0),
        "queens": len(b.pieces(QUEEN, color)),
        "open_rooks": sum(1 for s in b.pieces(ROOK, color) if t.file_open(b, chess.square_file(s))),
    }


def compare(played, best, me, v, opening, endgame):
    """Differences between the ends of two equally long lines: [(weight, theme, sentence)]."""
    pm, po, bm, bo = features(played, me), features(played, not me), features(best, me), features(best, not me)
    my = v.poss(me)
    n = lambda x, w: f"{x} {w}{'' if x == 1 else 's'}"
    out = []

    def add(w, theme, text):
        out.append((w, theme, text))

    if not endgame:
        if pm["king_home"] and not bm["king_home"]:
            add(3, "king_safety", f"{my} king is still in the centre, where in the better line it is already castled away")
        elif bm["castle_rights"] and pm["king_home"] and not pm["castle_rights"]:
            add(3, "king_safety", f"{v.s(me, 'lose')} the right to castle")
        if pm["king_attackers"] - bm["king_attackers"] >= 1 and pm["king_attackers"] >= 2:
            add(2, "king_safety", f"{pm['king_attackers']} enemy pieces aim at the squares around {my} king, against "
                f"{bm['king_attackers']} in the better line")
        if bm["shield"] - pm["shield"] >= 1 and not pm["king_home"]:
            add(1.5, "king_safety", f"{my} king has less pawn cover ({n(pm['shield'], 'pawn')} in front of it instead of {bm['shield']})")
    if opening and pm["undeveloped"] > bm["undeveloped"]:
        add(2.5, "development", f"{v.s(me, 'have', 'has')} {n(pm['undeveloped'], 'minor piece')} still at home instead of {bm['undeveloped']}")
    if opening and po["undeveloped"] < bo["undeveloped"]:
        add(1.5, "development", f"{v.s(not me, 'get')} another piece developed in the meantime")
    dc = (bm["centre"] - bo["centre"]) - (pm["centre"] - po["centre"])
    if dc >= 1 and not endgame:
        lead = pm["centre"] - po["centre"]
        add(1.6 * dc, "center_control", f"{v.s(not me, 'have', 'has')} more pawns in the centre" if lead < 0 else
            f"{v.s(me, 'give')} up the stronger pawn centre that the better line keeps")
    if endgame and po["run"] >= 4 and po["run"] > bo["run"]:
        add(3, "endgame_technique", f"{v.poss(not me)} passed pawn gets further than in the better line, now {n(7 - po['run'], 'step')} from promotion")
    if endgame and bm["run"] >= 4 and bm["run"] > pm["run"]:
        add(2.8, "endgame_technique", f"{my} passed pawn does not get as far as in the better line")
    if bm["queens"] and bo["queens"] and not pm["queens"] and not po["queens"]:
        add(2, "positional", f"the queens come off, and the position without them suits {v.obj(not me)} better")
    if pm["doubled"] > bm["doubled"]:
        add(1.4, "pawn_structure", f"{v.s(me, 'end')} up with doubled pawns")
    if pm["isolated"] > bm["isolated"]:
        add(1.4, "pawn_structure", f"{v.s(me, 'get')} an isolated pawn that no other pawn can protect")
    if po["passed"] > bo["passed"]:
        add(2.2 if endgame else 1.5, "endgame_technique" if endgame else "pawn_structure",
            f"{v.s(not me, 'get')} a passed pawn")
    if bm["passed"] > pm["passed"]:
        add(2.2 if endgame else 1.5, "endgame_technique" if endgame else "pawn_structure",
            f"{v.s(me, 'miss', 'misses')} the chance to create a passed pawn")
    if bm["bishop_pair"] and not pm["bishop_pair"]:
        add(1.2, "positional", f"{v.s(me, 'give')} up the bishop pair")
    if bm["open_rooks"] > pm["open_rooks"]:
        add(1.3, "passive_piece", f"{v.s(me, 'have', 'has')} no rook on the open file that the better line takes over"
            if not pm["open_rooks"] else f"{v.s(me, 'have', 'has')} fewer rooks on open files")
    dm = (bm["mobility"] - bo["mobility"]) - (pm["mobility"] - po["mobility"])
    if dm >= 8:
        add(min(2.4, dm / 8) * (0.5 if endgame else 1), "passive_piece", f"{my} pieces are less active ({pm['mobility']} squares to move to "
            f"instead of {bm['mobility']})" if bm["mobility"] - pm["mobility"] >= 4 else
            f"{v.poss(not me)} pieces become more active ({po['mobility']} squares to move to instead of {bo['mobility']})")
    return sorted(out, key=lambda x: -x[0])


# --- threats ---------------------------------------------------------------------------------------------------

def threat(board, side, eng, depth=12):
    """What `side` would do with a free move now: (san, text squares, Walk) if it wins material or mates."""
    if board.is_check() or board.is_game_over():
        return None
    b = t.as_turn(board, side)
    if not b.is_valid() or not any(b.legal_moves):
        return None
    ln = eng.lines(b, depth)[0]
    if not ln["pv"]:
        return None
    w = Walk(b, ln["pv"], side)
    mate = ln["eval"]["mate"]
    if mate is not None and (mate > 0) == side:
        return {"san": b.san(ln["pv"][0]), "mate": abs(mate), "walk": w}
    if w.change >= 1:
        return {"san": b.san(ln["pv"][0]), "mate": None, "walk": w}
    return None


def threat_text(th, side, v):
    if th["mate"]:
        return f"{th['san']} with {'checkmate' if th['mate'] == 1 else 'mate in %d' % th['mate']}"
    loss = swap_text(th["walk"], not side, v)
    return f"{th['san']}, after which {loss}" if loss else th["san"]


# --- the explanation -------------------------------------------------------------------------------------------

def plan_text(walk, v, end):
    """The better line told step by step."""
    parts, me = [], walk.color
    upto = min(len(walk.moves), max(5, walk.key))
    own = 0
    for k in range(0, upto):
        b, m = walk.boards[k], walk.moves[k]
        if b.turn != me:
            continue
        own += 1
        if own > 4:
            break
        prev = walk.moves[k - 1].to_square if k and walk.taken[k - 1] else None
        f = t.facts(b, m, prev)
        does = f", which {join(f[:2])}" if f else ""
        if k == 0:
            parts.append(f"Start with {b.san(m)}{does}.")
        else:
            parts.append(f"If {walk.boards[k - 1].san(walk.moves[k - 1])}, continue {b.san(m)}{does}.")
    if walk.boards[upto].is_checkmate():
        return " ".join(parts)
    parts.append(f"After that, {end}.")
    return " ".join(parts)


def explain(board, move, before, after_line, eng, reader=None, is_miss=False):
    """board: position before `move`. before: engine lines (best first). after_line: engine line after `move`."""
    me = board.turn
    v = Voice(me, reader)
    psan = board.san(move)
    best = before[0]
    bmove = best["pv"][0]
    bsan = board.san(bmove)
    nb = board.copy(stack=False)
    nb.push(move)
    ev_best, ev_play = best["eval"], after_line["eval"]
    bw = Walk(board, best["pv"], me, 14 if ev_best["mate"] is not None else MAX_LINE)
    rw = Walk(board, [move, *after_line["pv"]], me, 15 if ev_play["mate"] is not None else MAX_LINE + 1)
    same = bmove == move
    now = verdict(ev_play, nb.turn, me, v)
    could = verdict(ev_best, me, me, v)
    mates_me = ev_play["mate"] is not None and (ev_play["mate"] == 0 or (ev_play["mate"] > 0) != me)
    if ev_play["mate"] == 0:
        mates_me = False  # the played move itself is checkmate
    # Nobody "misses" a mate in 12; beyond a few moves it is just a winning position.
    had_mate = ev_best["mate"] is not None and (ev_best["mate"] > 0) == me and 0 < abs(ev_best["mate"]) <= 5
    kept_mate = ev_play["mate"] is not None and not mates_me
    endgame, opening = t.is_endgame(board), board.fullmove_number <= 14

    themes, bad, good, headline, why_bad = [], [], [], "", ""
    allowed = missed = None
    weak = False  # headline has no concrete move behind it yet
    small = pct(ev_best, me, me) - pct(ev_play, not me, me) < 5

    if same:
        f = t.facts(board, move)
        headline = f"{psan} is the engine's first choice."
        why_bad = "Nothing goes wrong: this is the best move here."
    else:
        lost = -rw.change if len(rw.moves) > 1 else 0  # negative if the played line still wins material
        gain = bw.change
        lose_txt = swap_text(rw, me, v) if lost >= 1 else ""
        if mates_me:
            n = abs(ev_play["mate"])
            rs = nb.san(rw.moves[1])
            allowed = ("allowed_mate", f"{psan} allows {rs}" + (", which is checkmate." if n == 1 else
                       f", and {v.s(not me, 'force')} mate in {n}."), [nb.king(me), rw.moves[1].to_square])
        elif lost >= 1 and gain + lost >= 1 and lose_txt:
            th, text, sq = why_lost(board, move, rw, v)
            allowed = (th, f"{text} In the end {lose_txt}.", sq)
        if had_mate and not kept_mate:
            n = abs(ev_best["mate"])
            missed = ("missed_mate", f"{bsan} " + ("is checkmate." if n == 1 else f"forces mate in {n}."),
                      [bmove.to_square, board.king(not me)])
        elif gain >= 1 and gain + lost >= 1 and swap_text(bw, not me, v):
            th, text, sq = why_wins(board, bw, v)
            missed = (th, f"{text} {cap1(swap_text(bw, not me, v))}.", sq)

        # No material changes hands in the lines, but a fork or discovery on the very next move still is the reason.
        soft = False
        if not allowed and not missed and not small:
            for walk, k, side in ((bw, 0, "missed_"), (rw, 1, "allowed_")):
                mo = t.motif(walk.boards[k], walk.moves[k]) if len(walk.moves) > k else None
                if mo:
                    san = walk.boards[k].san(walk.moves[k])
                    soft = True
                    x = (side + KIND_THEME[mo[0]], f"{san} {mo[1]}." if k == 0 else f"{psan} allows {san}, which {mo[1]}.", mo[2])
                    if k == 0:
                        missed = x
                    else:
                        allowed = x
                    break
        missed_first = missed and (is_miss or not allowed or missed[0] == "missed_mate" or
                                   (not mates_me and gain > lost))
        order = [x for x in ((missed, allowed) if missed_first else (allowed, missed)) if x]
        themes = [x[0] for x in order]
        if allowed:
            bad = allowed[2]
            why_bad = allowed[1]
        if missed:
            good = missed[2]

        quiet = []
        if not order:
            n = min(len(rw.boards), len(bw.boards), 9) - 1
            n -= n % 2 == 0 and n > 1  # end both lines on the same side to move, after the mover's move
            quiet = compare(rw.boards[n], bw.boards[n], me, v, opening, endgame)[:3]
            themes = list(dict.fromkeys(q[1] for q in quiet)) or ["endgame_technique" if endgame else "positional"]

        # A reply that hits a piece worth more than a pawn costs the mover a move.
        tempo = next((f for f in t.facts(nb, rw.moves[1]) if f.startswith("attacks the") and "pawn" not in f),
                     None) if len(rw.moves) > 1 and not order else None
        reply_threat = threat(rw.boards[2], not me, eng) if len(rw.moves) > 1 and not missed else None
        if small:
            quiet = []
        if not why_bad:
            bits = []
            if len(rw.moves) > 1:
                rs, rf = nb.san(rw.moves[1]), t.facts(nb, rw.moves[1], move.to_square if rw.taken[0] else None)
                if missed:
                    bits.append(f"{psan} lets the chance go. {cap1(v.s(not me, 'reply', 'replies'))} {rs}"
                                + (f", which {join(rf[:2])}." if rf else "."))
                else:
                    bits.append(f"The strongest reply is {rs}" + (f", which {join(rf[:2])}." if rf else "."))
                    if reply_threat:
                        bits.append(f"That creates a threat: {threat_text(reply_threat, not me, v)}.")
            if quiet:
                bits.append("A few moves later " + "; ".join(q[2] for q in quiet) + ".")
            elif not missed and len(bits) < 2:
                bits.append("There is no single tactical reason here. The engine simply gets more out of "
                            f"{bsan}, as the two lines below show.")
            why_bad = " ".join(bits)
        why_bad += f" Now {now}."

        if small:
            why_bad = f"The difference is small. " + (f"The strongest reply is {nb.san(rw.moves[1])}. " if len(rw.moves) > 1 else "") + f"Now {now}."
            themes = []
            headline = f"{psan} is playable. {bsan} is only a little better."
        elif missed_first and missed:
            headline = f"{psan} misses {bsan}, which " + (
                "is checkmate" if had_mate and abs(ev_best["mate"]) == 1 else
                f"forces mate in {abs(ev_best['mate'])}" if missed[0] == "missed_mate" else
                t.motif(board, bmove)[1] if soft else "wins " + loot(*reversed(bw.swap()))) + "."
        elif allowed and allowed[0] == "allowed_mate":
            headline = allowed[1]
        elif allowed:
            headline = allowed[1] if soft else f"{psan} loses {loot(*rw.swap())} to {nb.san(rw.moves[1])}."
        elif tempo:
            headline = f"{psan} lets {v.obj(not me)} gain time with {nb.san(rw.moves[1])}, which {tempo}."
        elif reply_threat:
            headline = f"After {psan}, {nb.san(rw.moves[1])} threatens {reply_threat['san']}."
        elif quiet:
            weak = True
            headline = f"After {psan}, {quiet[0][2].split(' (')[0]}."
        else:
            weak = True
            headline = f"{psan} gives up some of the advantage that {bsan} would keep." if pct(ev_best, me, me) > 55 \
                else f"{psan} makes the position harder than {bsan} would."

    danger = None if same else threat(board, not me, eng)
    # what the better move achieves
    bf = t.facts(board, bmove)
    prefix = f"{bsan} {join(bf[:3])}." if bf else f"{bsan} improves the position without a direct threat."
    if missed:
        why_best = missed[1]
    else:
        why_best = prefix
        ba = bw.boards[1]
        # The capture wins a piece on its own square, but the line gives the material back elsewhere.
        if bw.taken and bw.taken[0] and bw.change == 0 and t.see_move(board, bmove) > 0 and not small:
            back = next((k for k in range(1, len(bw.moves)) if bw.taken[k] and bw.boards[k].turn != me), None)
            if back is not None:
                why_best += (f" {cap1(v.s(not me, 'win'))} the material back with {bw.boards[back].san(bw.moves[back])}, "
                             "so the gain is in the position, not in material.")
        th = threat(ba, me, eng)
        if not same and danger and bw.change >= 0 and f"{danger['san']}" not in why_best:
            why_best += f" It deals with the threat of {danger['san']}."
        if th:
            tt = threat_text(th, me, v)
            if weak:
                headline = f"{psan} misses {bsan}, which threatens {th['san']}."
            why_best = f"{bsan} creates a threat: {tt}." if not bf else f"{why_best} It also carries a threat: {tt}."
        if not same and not small and len(rw.moves) > 1 and rw.moves[1] not in (None, bmove):
            rep = rw.moves[1]
            if ba.piece_at(rep.from_square) == nb.piece_at(rep.from_square) and not t.captured_type(nb, rep):
                b2 = t.as_turn(ba, not me)
                if not b2.is_legal(rep):
                    why_best += f" It rules out {nb.san(rep)}."
                elif t.see_move(b2, rep) < 0 <= t.see_move(nb, rep):
                    why_best += f" It makes {nb.san(rep)} impossible, because the {t.name(nb, rep.from_square)} would be lost there."
        if not same and rw.change < 0 and bw.change >= 0 and allowed and not small:
            why_best += " It keeps the material that the played move loses."
        if not good:
            good = [bmove.to_square]
    if not bw.boards[1].is_checkmate():
        why_best += f" With it, {could}."

    if danger and len(rw.moves) > 1 and danger["san"] == nb.san(rw.moves[1]) and allowed and "ignored_threat" not in themes:
        why_bad = f"{cap1(v.s(not me, 'were', 'was'))} already threatening {danger['san']} before this move. {why_bad}"
        if themes and themes[0].startswith("allowed") and themes[0] != "allowed_mate":
            themes.insert(0, "ignored_threat")

    alts = []
    for ln in before[1:]:
        if ln["pv"] and pct(ln["eval"], me, me) >= pct(ev_best, me, me) - 5 and ln["pv"][0] != move:
            alts.append({"uci": ln["pv"][0].uci(), "san": board.san(ln["pv"][0]), "eval": ln["eval"]})

    show = lambda w, ev: len(w.moves) if ev["mate"] is not None else min(len(w.moves), max(6, w.key + 1))
    rw_n, bw_n = show(rw, ev_play), show(bw, ev_best)
    ref = line_json(rw, ev_play, cap1(now) + ".", skip=1)
    ref["moves"] = ref["moves"][:max(0, rw_n - 1)]
    bl = line_json(bw, ev_best, cap1(could) + ".")
    bl["moves"] = bl["moves"][:bw_n]
    sqn = lambda l: [chess.square_name(s) for s in dict.fromkeys(l)]
    return {"headline": cap1(headline), "why_bad": cap1(why_bad), "why_best": cap1(why_best),
            "plan": plan_text(bw, v, could), "themes": list(dict.fromkeys(themes)),
            "refutation": ref, "best_line": bl, "alternatives": alts,
            "highlights": {"bad": sqn(bad), "good": sqn(good)}}
