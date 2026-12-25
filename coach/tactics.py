"""Board facts: exchanges, threats, forks, pins, and short truthful descriptions of moves."""
import chess
from chess import BISHOP, KING, KNIGHT, PAWN, QUEEN, ROOK

VAL = {PAWN: 1, KNIGHT: 3, BISHOP: 3, ROOK: 5, QUEEN: 9, KING: 100}
SLIDERS = (BISHOP, ROOK, QUEEN)
CENTER = (chess.D4, chess.E4, chess.D5, chess.E5)


def name(board, sq):
    return chess.piece_name(board.piece_type_at(sq))


def at(board, sq):
    return f"{name(board, sq)} on {chess.square_name(sq)}"


def material(board, color):
    return sum(VAL[p.piece_type] * (1 if p.color == color else -1)
               for p in board.piece_map().values() if p.piece_type != KING)


def captured_type(board, move):
    if board.is_en_passant(move):
        return PAWN
    return board.piece_type_at(move.to_square) if board.is_capture(move) else None


def see(board, sq):
    """Material the side to move nets by capturing on sq (0 if capturing does not pay)."""
    if board.piece_type_at(sq) in (None, KING) or board.color_at(sq) == board.turn:
        return 0
    caps = list(board.generate_legal_captures(chess.BB_ALL, chess.BB_SQUARES[sq]))
    caps = [m for m in caps if m.to_square == sq and not board.is_en_passant(m)]
    if not caps:
        return 0
    m = min(caps, key=lambda m: (VAL[board.piece_type_at(m.from_square)], -(m.promotion or 0)))
    return max(0, see_move(board, m))


def see_move(board, move):
    gain = VAL.get(captured_type(board, move), 0)
    if move.promotion:
        gain += VAL[move.promotion] - 1
    b = board.copy(stack=False)
    b.push(move)
    return gain - see(b, move.to_square)


def as_turn(board, color):
    b = board.copy(stack=False)
    if b.turn != color:
        b.turn = color
        b.ep_square = None
    return b


def hanging(board, color):
    """{square: material} pieces of `color` the other side could win by a direct capture."""
    b = as_turn(board, not color)
    if b.king(not color) is not None and b.was_into_check():
        return {}  # `color` is in check; "their turn again" is not a meaningful position
    return {sq: g for sq in chess.scan_forward(b.occupied_co[color]) if (g := see(b, sq)) > 0}


def fork_targets(board, move):
    """Targets hit at once by the moved piece; [] unless at least two are really threatened."""
    b = board.copy(stack=False)
    me = b.turn
    b.push(move)
    sq = move.to_square
    if see(b, sq) > 0:
        return []
    mine = VAL[b.piece_type_at(sq)]
    out = []
    for t in b.attacks(sq) & b.occupied_co[not me]:
        pt = b.piece_type_at(t)
        if pt == KING:
            out.append(t)
        elif pt == PAWN:
            continue
        elif VAL[pt] > mine or not b.attackers(not me, t):
            out.append(t)
    return sorted(out, key=lambda t: -VAL[b.piece_type_at(t)]) if len(out) >= 2 else []


def line_hits(board, sq):
    """Pins and skewers by the slider on sq: [(kind, front, behind)]."""
    pt, me = board.piece_type_at(sq), board.color_at(sq)
    if pt not in SLIDERS:
        return []
    out = []
    for front in board.attacks(sq) & board.occupied_co[not me]:
        ray = chess.SquareSet.ray(sq, front)
        behind = [s for s in ray if s != front and front in chess.SquareSet.between(sq, s)]
        behind = [s for s in behind if board.piece_type_at(s)]
        if not behind:
            continue
        b = min(behind, key=lambda s: chess.square_distance(front, s))
        if board.color_at(b) == me:
            continue
        vf, vb = VAL[board.piece_type_at(front)], VAL[board.piece_type_at(b)]
        if vf > 1 and vb > vf and (vb == 100 or vb > VAL[pt]):
            out.append(("pin", front, b))
        elif vf > vb and vf > VAL[pt] and (vb > VAL[pt] or vb > 1 and not board.attackers(not me, b)):
            out.append(("skewer", front, b))
    return out


def discovered(board, move):
    """(slider square, target square) newly attacked because the moved piece left the line."""
    me = board.turn
    b = board.copy(stack=False)
    b.push(move)
    best = None
    for s in chess.scan_forward(b.occupied_co[me]):
        if s == move.to_square or b.piece_type_at(s) not in SLIDERS or board.piece_at(s) != b.piece_at(s):
            continue
        for t in (b.attacks(s) & ~board.attacks(s)) & b.occupied_co[not me]:
            if move.from_square not in chess.SquareSet.between(s, t):
                continue
            pt = b.piece_type_at(t)
            if pt == KING or (pt != PAWN and (VAL[pt] > VAL[b.piece_type_at(s)] or not b.attackers(not me, t))):
                if best is None or VAL[pt] > VAL[b.piece_type_at(best[1])]:
                    best = (s, t)
    return best


def motif(board, move):
    """(kind, phrase, squares) for the tactical point of a move, or None."""
    after = board.copy(stack=False)
    after.push(move)
    sq = move.to_square
    targets = fork_targets(board, move)
    if targets:
        names = ["king" if after.piece_type_at(t) == KING else at(after, t) for t in targets[:3]]
        return "fork", "forks the " + " and the ".join(names), [sq, *targets[:3]]
    disc = discovered(board, move)
    if disc:
        s, t = disc
        what = "gives a discovered check from" if after.piece_type_at(t) == KING else "uncovers an attack by"
        tail = "" if after.piece_type_at(t) == KING else f" against the {at(after, t)}"
        return "discovery", f"{what} the {at(after, s)}{tail}", [s, t]
    if see(after, sq) == 0:
        old = {(f, b) for _, f, b in line_hits(board, move.from_square)}
        for kind, f, b in line_hits(after, sq):
            if (f, b) in old:
                continue
            if kind == "pin":
                return "pin", f"pins the {at(after, f)} to the {name(after, b)}", [sq, f, b]
            return "skewer", f"hits the {at(after, f)} with the {at(after, b)} behind it", [sq, f, b]
    return None


def is_passed(board, sq):
    color = board.color_at(sq)
    f, r = chess.square_file(sq), chess.square_rank(sq)
    ahead = range(r + 1, 8) if color else range(0, r)
    return not any(board.piece_at(chess.square(ff, rr)) == chess.Piece(PAWN, not color)
                   for ff in range(max(0, f - 1), min(7, f + 1) + 1) for rr in ahead)


def is_endgame(board):
    return sum(VAL[p.piece_type] for p in board.piece_map().values() if p.piece_type not in (KING, PAWN)) <= 26


def file_open(board, f):
    return not (board.pawns & chess.BB_FILES[f])


def home_minor(color, pt):
    r = 0 if color else 7
    return {chess.square(f, r) for f in ((1, 6) if pt == KNIGHT else (2, 5))}


def facts(board, move, recapture_sq=None):
    """What the move does, most important first. Neutral wording: no 'you' or 'they'.

    recapture_sq: square on which the previous move captured, if it did."""
    me, them = board.turn, not board.turn
    pt, frm, to = board.piece_type_at(move.from_square), move.from_square, move.to_square
    after = board.copy(stack=False)
    after.push(move)
    out = []
    if after.is_checkmate():
        return ["is checkmate"]
    cap = captured_type(board, move)
    if cap:
        net = see_move(board, move)
        thing = f"the {chess.piece_name(cap)}"
        if recapture_sq == to:
            out.append(f"takes back on {chess.square_name(to)}")
        elif net >= VAL[cap]:
            out.append(f"takes the undefended {chess.piece_name(cap)}" if not after.attackers(them, to) else f"takes {thing}")
        elif net > 0:
            out.append(f"takes {thing} and comes out ahead in the exchange")
        elif net == 0:
            out.append(f"trades {chess.piece_name(pt) + 's' if pt == cap else 'the ' + chess.piece_name(pt) + ' for ' + thing}"
                       if after.attackers(them, to) else f"takes {thing}")
        else:
            out.append(f"gives up the {chess.piece_name(pt)} for {thing}")
    if move.promotion:
        out.append(f"promotes to a {chess.piece_name(move.promotion)}")
    mo = motif(board, move)
    if mo:
        out.append(mo[1])
    if after.is_check() and not (mo and "king" in mo[1]) and not (mo and "check" in mo[1]):
        out.append("gives check")
    if not cap and not move.promotion and see(after, to) > 0:
        out.append(f"offers the {chess.piece_name(pt)}")

    danger = hanging(board, me)
    still = hanging(after, me)
    if frm in danger and to not in still and not cap:
        out.append(f"moves the {chess.piece_name(pt)} out of danger")
    for s in sorted(danger, key=lambda s: -danger[s]):
        if s != frm and s != to and s not in still and board.piece_type_at(s) != PAWN and not after.is_check():
            out.append(f"protects the {at(board, s)}")
            break
    if not mo and not after.is_check():
        was = hanging(board, them)
        now = hanging(after, them)
        fresh = [s for s in now if s not in was and to in after.attackers(me, s)]
        if fresh and see(after, to) == 0:
            t = max(fresh, key=lambda s: now[s])
            out.append(f"attacks the {at(after, t)}")

    if board.is_castling(move):
        out.append("brings the king to safety and the rook into play")
    elif pt in (KNIGHT, BISHOP) and frm in home_minor(me, pt) and board.fullmove_number <= 15:
        out.append(f"develops the {chess.piece_name(pt)}")
    elif pt == PAWN and not cap:
        if is_passed(after, to):
            left = 7 - chess.square_rank(to) if me else chess.square_rank(to)
            if left <= 4 and left:
                out.append(f"pushes the passed pawn, now {left} step{'s' if left > 1 else ''} from promotion")
        elif to in CENTER and board.fullmove_number <= 15:
            out.append("claims space in the centre")
        elif board.fullmove_number <= 20:
            hit = [s for s in after.attacks(to) if s in CENTER and after.piece_type_at(s) == PAWN and after.color_at(s) == them]
            if hit:
                out.append(f"challenges the centre pawn on {chess.square_name(hit[0])}")
    elif pt == ROOK and not cap:
        f = chess.square_file(to)
        if file_open(after, f) and not file_open(board, chess.square_file(frm)):
            out.append("puts the rook on an open file")
        elif chess.square_rank(to) == (6 if me else 1):
            out.append("brings the rook to the seventh rank" if me else "brings the rook to the second rank")
    elif pt == KNIGHT and not cap:
        r = chess.square_rank(to) if me else 7 - chess.square_rank(to)
        f = chess.square_file(to)
        backed = any(after.piece_type_at(s) == PAWN for s in after.attackers(me, to))
        chase = any(after.piece_at(chess.square(ff, rr)) == chess.Piece(PAWN, them)
                    for ff in (f - 1, f + 1) if 0 <= ff < 8
                    for rr in (range(chess.square_rank(to) + 1, 8) if me else range(0, chess.square_rank(to))))
        if 3 <= r <= 5 and backed and not chase:
            out.append("reaches an outpost no pawn can attack")
    elif pt == KING and is_endgame(board) and not board.is_check():
        d = lambda s: min(chess.square_distance(s, c) for c in CENTER)
        if d(to) < d(frm):
            out.append("activates the king")
    if board.is_check() and not out:
        out.append("gets out of check")
    return out


def join(parts):
    return parts[0] if len(parts) == 1 else ", ".join(parts[:-1]) + " and " + parts[-1]
