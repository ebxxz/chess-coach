"""Opening book: naming games, and the data behind the openings trainer."""
import csv
import hashlib
import re
import threading
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path

import chess

DATA = Path(__file__).resolve().parent.parent / "data" / "openings"
VALUES = {chess.PAWN: 1, chess.KNIGHT: 3, chess.BISHOP: 3, chess.ROOK: 5, chess.QUEEN: 9, chess.KING: 100}
CENTRE = chess.SquareSet([chess.D4, chess.E4, chess.D5, chess.E5])
MINORS = (chess.KNIGHT, chess.BISHOP)
HOME = {(c, p): chess.SquareSet(chess.Board().pieces(p, c)) for c in chess.COLORS for p in chess.PIECE_TYPES}
SCAN_PLIES = 60       # no named line is longer than this

# ---------------------------------------------------------------- one-sentence ideas, derived from the board


def _name(board, square):
    return f"{chess.piece_name(board.piece_type_at(square))} on {chess.square_name(square)}"


def _join(parts):
    return parts[0] if len(parts) == 1 else ", ".join(parts[:-1]) + " and " + parts[-1]


def exchange_gain(board, square):
    """Material the side to move wins by capturing on the square, both sides free to stop (0 if nothing)."""
    captures = [m for m in board.legal_moves if m.to_square == square and board.is_capture(m)]
    if not captures or board.piece_type_at(square) is None:
        return 0
    move = min(captures, key=lambda m: VALUES[board.piece_type_at(m.from_square)])
    gain = VALUES[board.piece_type_at(square)]
    after = board.copy(stack=False)
    after.push(move)
    return max(0, gain - exchange_gain(after, square))


def _mobility(board, square, color):
    return len(board.attacks(square) & ~chess.SquareSet(board.occupied_co[color]))


def _threatens_mate(after):
    if after.is_check():
        return None
    b = after.copy(stack=False)
    b.push(chess.Move.null())
    for m in b.legal_moves:
        if b.gives_checkmate(m):
            return chess.square_name(m.to_square)
    return None


def move_idea(board, move):
    """A short explanation of what a move does. Every clause is checked on the board, nothing is guessed."""
    us, them = board.turn, not board.turn
    piece, start, to = board.piece_type_at(move.from_square), move.from_square, move.to_square
    after = board.copy(stack=False)
    after.push(move)
    sq = chess.square_name(to)
    pname = chess.piece_name(piece)
    capture = board.is_capture(move)
    double_step = piece == chess.PAWN and abs(to - start) == 16
    relative_rank = chess.square_rank(to) if us else 7 - chess.square_rank(to)
    can_be_taken = exchange_gain(after, to)
    extra = []       # verbs in the third person, joined after the lead

    # --- lead: what kind of move it is
    if board.is_castling(move):
        side = "kingside" if board.is_kingside_castling(move) else "queenside"
        lead = f"Castles {side}: the king leaves the centre and the rook joins the game"
        rook = chess.square(5 if side == "kingside" else 3, chess.square_rank(to))
        hit = [s for s in after.attacks(rook) if after.color_at(s) == them and after.piece_type_at(s) != chess.KING]
        if hit:
            lead += f", looking down the {chess.FILE_NAMES[chess.square_file(rook)]}-file at the {_name(after, hit[0])}"
        return lead + "."
    if capture:
        victim = chess.PAWN if board.is_en_passant(move) else board.piece_type_at(to)
        vname = chess.piece_name(victim)
        previous = board.move_stack[-1] if board.move_stack else None
        retakes = False
        if previous and previous.to_square == to:
            before = board.copy()
            before.pop()
            retakes = before.is_capture(previous)
        net = VALUES[victim] - can_be_taken
        if retakes:
            lead = f"Recaptures on {sq} with the {pname}"
        elif board.is_en_passant(move):
            lead = f"Captures the pawn in passing, landing on {sq}"
        elif net < 0:
            lead = f"Gives up the {pname} for the {vname} on {sq}"
        elif can_be_taken and VALUES[piece] >= VALUES[victim]:
            lead = f"Exchanges pawns on {sq}" if piece == victim == chess.PAWN else f"Trades the {pname} for the {vname} on {sq}"
        else:
            lead = f"Takes the {vname} on {sq}"
        if move.promotion:
            extra.append(f"promotes to a {chess.piece_name(move.promotion)}")
    elif move.promotion:
        lead = f"Promotes to a {chess.piece_name(move.promotion)}"
    elif piece == chess.PAWN:
        home_bishop = {1: 2, 6: 5}.get(chess.square_file(to))
        bishop = home_bishop is not None and chess.square(home_bishop, 0 if us else 7)
        nest = chess.square(chess.square_file(to), 1 if us else 6)
        if can_be_taken >= 1:
            lead = f"Offers the pawn on {sq} as a gambit"
        elif to in CENTRE and double_step:
            lead = "Stakes a claim in the centre"
        elif to in CENTRE:
            lead = "Gains space in the centre" if relative_rank >= 4 else "Takes a share of the centre"
        elif (relative_rank == 2 and bishop is not False and after.piece_at(bishop) == chess.Piece(chess.BISHOP, us)
              and after.piece_at(nest) is None):
            lead = f"Prepares to post the bishop on {chess.square_name(nest)}, along the long diagonal"
        elif chess.square_file(to) in (2, 5) and relative_rank == 3:
            targets = [s for s in after.attacks(to) if s in CENTRE]
            lead = f"Fights for the {chess.square_name(targets[0])}-square from the side"
        elif relative_rank >= 3:
            wing = "queenside" if chess.square_file(to) < 4 else "kingside"
            lead = f"Gains space on the {wing}" if chess.square_file(to) not in (3, 4) else "Gains space"
        else:
            lead = f"Makes a small pawn move to {sq}"
    elif board.is_check() and piece != chess.KING:
        lead = f"Blocks the check with the {pname}"
    elif piece in MINORS and start in HOME[us, piece] and relative_rank > 0:
        long_diagonal = piece == chess.BISHOP and to in (chess.B2, chess.G2, chess.B7, chess.G7)
        lead = f"Develops the {pname} " + ("to the long diagonal" if long_diagonal else f"to {sq}")
    elif piece == chess.KING:
        lead = "Steps out of check with the king" if board.is_check() else f"Moves the king to {sq}"
        if board.has_castling_rights(us):
            extra.append("gives up the right to castle")
    elif piece == chess.QUEEN and start in HOME[us, piece]:
        lead = f"Brings the queen to {sq}"
    elif piece in MINORS and relative_rank == 0:
        lead = f"Brings the {pname} back to {sq}"
    else:
        lead = f"Moves the {pname} to {sq}"
    if piece not in (chess.PAWN, chess.KING) and not capture and can_be_taken >= 1:
        extra.append("allows it to be captured there")

    # --- what it does to the opponent
    mover_pinned = after.is_pinned(us, to)
    if after.is_checkmate():
        return lead + ", and it is checkmate."
    if after.is_check():
        extra.append("gives check" if to in after.checkers() else
                     f"uncovers a check from the {_name(after, after.checkers().pop())}")
    elif mate := _threatens_mate(after):
        extra.append(f"threatens checkmate on {mate}")

    strong, soft = [], []
    if not mover_pinned:
        old = board.attacks(start) if not capture else chess.SquareSet()
        for s in after.attacks(to):
            t = after.piece_type_at(s)
            if after.color_at(s) != them or t == chess.KING:
                continue
            if piece != chess.PAWN and after.is_pinned(them, s) and not board.is_pinned(them, s):
                strong.append((VALUES[t] + 10, f"pins the {_name(after, s)} to the king"))
            elif VALUES[t] > VALUES[piece]:
                strong.append((VALUES[t] + 5, f"attacks the {_name(after, s)}"))
            elif not after.attackers(them, s):
                strong.append((VALUES[t], f"{'still ' if s in old else ''}attacks the undefended {_name(after, s)}"))
            elif piece == chess.PAWN:
                strong.append((VALUES[t], f"challenges the {_name(after, s)}"))
            elif s not in old or t != chess.PAWN:
                verb = "keeps up" if s in old else "puts"
                soft.append((VALUES[t] + (s in CENTRE), f"{verb} pressure on the {_name(after, s)}"))
    strong.sort(key=lambda x: -x[0])
    soft.sort(key=lambda x: -x[0])
    texts = [text for _, text in strong[:2]]
    if len(texts) == 2 and all(t.startswith("attacks ") for t in texts):
        texts = [f"{texts[0]} and {texts[1].removeprefix('attacks ')}"]
    extra += texts

    # a line opened for one of our own pieces onto something worth hitting
    uncovered = set()
    for s in chess.SquareSet(after.occupied_co[us]):
        if s == to or after.piece_type_at(s) not in (chess.BISHOP, chess.ROOK, chess.QUEEN) or after.is_pinned(us, s):
            continue
        for t in after.attacks(s) - board.attacks(s):
            if t != to and after.color_at(t) == them and after.piece_type_at(t) != chess.KING and (
                    VALUES[after.piece_type_at(t)] > VALUES[after.piece_type_at(s)] or not after.attackers(them, t)):
                extra.append(f"uncovers an attack by the {_name(after, s)} on the {_name(after, t)}")
                uncovered.add(s)
                break

    # --- what it does for our own pieces
    defended = []
    for s in after.attacks(to):
        if after.color_at(s) == us and after.piece_type_at(s) != chess.KING and after.attackers(them, s):
            if s not in board.attacks(start) and not mover_pinned:
                defended.append((VALUES[after.piece_type_at(s)], f"defends the {_name(after, s)}"))
    defended.sort(key=lambda x: -x[0])
    if piece != chess.KING:
        extra += [text for _, text in defended[:1]]
    if piece == chess.PAWN and not defended:
        backed = [s for s in after.attacks(to) if after.color_at(s) == us and after.piece_type_at(s) == chess.PAWN]
        if backed:
            extra.append(f"supports the {_name(after, backed[0])}")
        d4 = chess.D4 if us else chess.D5
        d2 = chess.D2 if us else chess.D7
        if relative_rank == 2 and d4 in after.attacks(to) and after.piece_at(d4) is None \
                and after.piece_at(d2) == chess.Piece(chess.PAWN, us):
            extra.append(f"supports a later {chess.square_name(d4)}")

    # an own centre pawn is left hanging in return for a counter-attack
    if strong and not capture and piece == chess.KNIGHT and not after.is_check() and board.move_stack:
        for s in after.pieces(chess.PAWN, us) & CENTRE:
            if board.move_stack[-1].to_square in after.attackers(them, s) and not after.attackers(us, s) and exchange_gain(after, s):
                extra.append(f"answers the attack on {chess.square_name(s)} with a counter-attack instead of defending"
                             if exchange_gain(_passed(board), s) else f"leaves the {_name(after, s)} undefended")
                break
    extra += [text for _, text in soft[:1]]

    if piece == chess.PAWN:
        opened, shut = [], []
        for s in after.pieces(chess.BISHOP, us) & HOME[us, chess.BISHOP]:
            was, now = _mobility(board, s, us), _mobility(after, s, us)
            if now > was and s not in uncovered:
                opened.append(f"the bishop on {chess.square_name(s)}")
            elif now <= 1 and was >= 4:
                shut.append(f"the bishop on {chess.square_name(s)}")
        for s in after.pieces(chess.QUEEN, us) & HOME[us, chess.QUEEN]:
            if _mobility(after, s, us) > _mobility(board, s, us):
                opened.append("the queen")
        if opened and not capture and not lead.startswith("Prepares"):
            extra.append(f"opens a line for {_join(opened)}")
        if shut:
            extra.append(f"shuts in {_join(shut)} for now")
        if lead.startswith("Makes") or (not extra and not capture and relative_rank <= 3):
            for s in after.attacks(to):
                visitors = [chess.piece_name(p) for p in MINORS if _can_visit(_passed(board), s, p, them)]
                if visitors and after.piece_at(s) is None:
                    extra.append(f"keeps the enemy {_join(visitors).replace(' and ', ' or ')} off {chess.square_name(s)}")
                    break
    elif len(extra) < 2 and piece in MINORS and not mover_pinned:
        eyes = [chess.square_name(s) for s in after.attacks(to) & CENTRE if after.piece_at(s) is None]
        if eyes:
            extra.append(f"controls {_join(eyes)}")

    # castling became possible
    if piece in (chess.KNIGHT, chess.BISHOP, chess.QUEEN) and start in HOME[us, piece]:
        for side, right in (("kingside", board.has_kingside_castling_rights(us)),
                            ("queenside", board.has_queenside_castling_rights(us))):
            rank = 0 if us else 7
            between = [chess.square(f, rank) for f in ((5, 6) if side == "kingside" else (1, 2, 3))]
            if right and start in between and not any(after.piece_at(s) for s in between):
                extra.append(f"clears the way to castle {side}")

    if lead.startswith("Makes") and extra:       # say directly what the small move is for
        first = extra.pop(0)
        lead = first[0].upper() + first[1:]
    if len(extra) == 1:
        return f"{lead} and {extra[0]}."
    return lead + ("; " + _join(extra[:3]) if extra else "") + "."


def _passed(board):
    """The same position with the other side to move (for "what could they do" questions)."""
    b = board.copy(stack=False)
    b.turn = not b.turn
    b.ep_square = None
    return b


def _can_visit(board, square, piece_type, color):
    return board.turn == color and board.piece_at(square) is None and any(
        m.to_square == square and board.piece_type_at(m.from_square) == piece_type for m in board.legal_moves)


# ---------------------------------------------------------------- hand-written introductions
# Longest matching name prefix wins.

_LONDON = (
    "White sets up the same solid formation against almost everything: pawns on d4, e3 and c3, the bishop on f4 outside "
    "the pawn chain, knights on f3 and d2. Typical plans are Ne5, Bd3 and an attack on the kingside. Black should not "
    "play too passively: ...c5 together with ...Qb6 is the principal test, because b2 lost its defender when the "
    "bishop left c1. White has to have an answer to that hit on b2 ready.")

ABOUT = {
    "Italian Game":
        "White aims the bishop at f7, the weakest point next to the black king, and wants to castle quickly and build a "
        "centre with c3 and d4. Black develops just as naturally with ...Bc5 or ...Nf6 and tries to free the game with "
        "...d5. Trap to know: after 3...Nf6 4.Ng5 d5 5.exd5 the natural 5...Nxd5 allows 6.Nxf7, the Fried Liver Attack, "
        "which drags the black king into the open; 5...Na5 is the usual move.",
    "Italian Game: Evans Gambit":
        "White gives up the b-pawn to gain time: after ...Bxb4, c3 hits the bishop and prepares d4 with a big centre and "
        "open lines. Black accepts the pawn and tries to finish development, often giving it back with ...d5 or ...d6 at "
        "the right moment. White must play energetically, because in a quiet game Black is simply a pawn up.",
    "Italian Game: Two Knights Defense":
        "Black counter-attacks e4 instead of copying White's bishop move. White chooses between the sharp 4.Ng5, which "
        "attacks f7, and the quiet 4.d3. After 4.Ng5 d5 5.exd5 Black usually plays 5...Na5 and gets active play for a "
        "pawn; 5...Nxd5 runs into 6.Nxf7 or 6.d4 with a dangerous attack.",
    "Ruy Lopez":
        "White puts pressure on the knight that defends e5 and prepares to castle, then c3 and d4 to build a strong "
        "centre. Black usually asks the bishop with ...a6, supports e5 with ...d6 and expands on the queenside with "
        "...b5. Trap for White to avoid: after ...a6, ...b5 and an early d4, the bishop on b3 can be locked in by "
        "...c5-c4, the so-called Noah's Ark Trap.",
    "Scotch Game":
        "White opens the centre at once with d4 and gets free development in return for releasing the tension. Black "
        "attacks the knight on d4 with ...Bc5 or the pawn on e4 with ...Nf6. Trap to know: after 4.Nxd4 Bc5 5.Nxc6 "
        "Black does not have to recapture immediately, because 5...Qf6 threatens mate on f2.",
    "Vienna Game":
        "White covers e4 first and keeps f4 in reserve, a kind of King's Gambit with better support. Black's best "
        "reaction in the centre is ...Nf6 followed by ...d5. Trap to know: after 2...Nf6 3.f4 taking the pawn with "
        "3...exf4 is bad, because 4.e5 chases the knight back; 3...d5 is the right answer.",
    "King's Gambit":
        "White offers the f-pawn to lure away the e5-pawn, build a centre with d4 and attack along the f-file. Black can "
        "take and hold the pawn with ...g5, return it for quick development, or decline. White's own king is the "
        "weak spot: ...Qh4+ is always in the air, and that is why 3.Nf3 is the main move after 2...exf4.",
    "Four Knights Game":
        "Both sides develop both knights before anything else, which leads to solid, symmetrical play. White usually "
        "continues with Bb5 or d4 to create some tension. Trap to know: after 4.Bc4 Black has the fork trick 4...Nxe4 "
        "5.Nxe4 d5, winning the piece back with a good centre.",
    "Petrov's Defense":
        "Instead of defending e5 Black attacks e4, aiming for a symmetrical, solid game. White tries to use the small "
        "lead in development after 3.Nxe5 d6 4.Nf3 Nxe4 5.d4. Trap to know: Black must play 3...d6 first, since "
        "3...Nxe4 4.Qe2 Nf6 loses the queen to 5.Nc6+.",
    "Philidor Defense":
        "Black supports e5 with a pawn and accepts a slightly cramped but sturdy position. White takes more space with "
        "d4 and develops freely; Black tries to complete development with ...Nf6, ...Nbd7 and ...Be7. Watch out for "
        "Légal's Mate: with bishops on c4 and g4 and a white knight on c3, Nxe5 can work even though it leaves the "
        "queen on d1 to be taken.",
    "Bishop's Opening":
        "White eyes f7 immediately and keeps the f-pawn free to advance. Play often transposes to the Italian or Vienna "
        "Game. Black's most active reply is 2...Nf6, hitting e4 and preparing ...c6 and ...d5.",
    "Danish Gambit":
        "White offers one or two pawns to put both bishops on open diagonals facing the black kingside. Black can take "
        "everything but should then return material with a timely ...d5 to finish development. Greed is the usual way "
        "to lose here: every move spent holding pawns gives White another attacker.",
    "Sicilian Defense":
        "Black fights for d4 with the c-pawn, so the position becomes unbalanced from move one. In the Open Sicilian "
        "White gets quick development and attacking chances on the kingside; Black gets the half-open c-file and an "
        "extra centre pawn. Small trap to know: after 2.d4 cxd4 3.Nf3 e5 White cannot take on e5, since 4.Nxe5 Qa5+ "
        "wins the knight.",
    "Sicilian Defense: Najdorf Variation":
        "The little move 5...a6 keeps white pieces off b5 and prepares ...e5 or ...b5. White chooses between sharp "
        "attacks (6.Bg5, or 6.Be3 with f3, Qd2 and long castling) and quiet development with 6.Be2. Black's counterplay "
        "comes on the queenside and along the c-file, and it has to be quick: with the king still on e8, sacrifices "
        "on b5, e6 and d5 are White's standard motifs.",
    "Sicilian Defense: Dragon Variation":
        "Black's bishop goes to g7, where it rakes the long diagonal towards White's queenside. White's most dangerous "
        "plan is Be3, f3, Qd2, long castling and a pawn storm with h4-h5, trading the dragon bishop by Bh6. Black "
        "answers on the c-file, often with an exchange sacrifice on c3. In these lines speed counts for more than "
        "material.",
    "Sicilian Defense: Alapin Variation":
        "White prepares d4 so that a pawn can recapture there and hold a full centre. Black should strike before that "
        "happens: 2...d5 and 2...Nf6 are the main answers, and both use the fact that White's knight cannot go to c3. "
        "Play is calmer than in the Open Sicilian and often revolves around an isolated white d-pawn.",
    "Sicilian Defense: Smith-Morra Gambit":
        "White gives a pawn for quick development and open c- and d-files, with rooks on c1 and d1, a bishop on c4 and "
        "constant ideas of e5. Black accepts, develops carefully with ...e6, ...d6 and ...a6 and hopes the extra pawn "
        "tells later. The advance e5 is the move Black has to check on every turn.",
    "French Defense":
        "Black builds a solid pawn chain on e6 and d5 and attacks White's centre with ...c5 and sometimes ...f6. White "
        "has more space and chances on the kingside; Black's problem piece is the bishop on c8, shut in by e6. Trap in "
        "the Advance Variation (3.e5 c5 4.c3 Nc6 5.Nf3 Qb6 6.Bd3 cxd4 7.cxd4): 7...Nxd4 8.Nxd4 Qxd4 loses the queen "
        "to 9.Bb5+.",
    "Caro-Kann Defense":
        "Black supports ...d5 with the c-pawn, so that the bishop on c8 is not shut in as in the French. White gets a "
        "little more space and easy development; Black gets a very sound structure and good endgames. Trap to know: "
        "after 3.Nc3 dxe4 4.Nxe4 Nd7 5.Qe2 the careless 5...Ngf6 allows 6.Nd6 mate.",
    "Scandinavian Defense":
        "Black challenges e4 at once and gets clear, easy-to-learn development. The price is time: after 2.exd5 Qxd5 "
        "3.Nc3 the queen has to move again. Black's usual set-up is ...c6, ...Nf6, ...Bf5 and ...e6; the pawn on c6 "
        "also gives a queen on a5 a way back. White develops quickly and gains space with d4.",
    "Pirc Defense":
        "Black lets White build a big centre and plans to attack it later with ...e5 or ...c5, helped by the bishop on "
        "g7. White can play classically with Nf3 and Be2 or aggressively with f4, or with Be3 and Qd2 to trade "
        "the g7-bishop by Bh6. Black must not wait too long with the counterstrike in the centre.",
    "Modern Defense":
        "Black puts the bishop on g7 first and keeps every pawn move in the centre open. White takes the space with e4 "
        "and d4; Black attacks that centre with ...c5, ...d5 or ...e5, depending on the set-up. The flexible move order "
        "delays ...Nf6, so White can also choose set-ups with c4.",
    "Alekhine Defense":
        "Black provokes the white pawns forward and then attacks them with ...d6. White gains space and must show that "
        "the advanced centre is a strength, not a target. The modest set-up with d4 and Nf3 is safer for White than "
        "pushing every pawn, which leaves more to defend.",
    "Queen's Gambit Accepted":
        "Black takes on c4 and uses the time White needs to win the pawn back for ...Nf6, ...e6 and ...c5. White gets a "
        "freer centre and often an isolated d-pawn with active pieces. Trap to know: clinging to the pawn fails, for "
        "example 3.e3 b5 4.a4 c6 5.axb5 cxb5 6.Qf3 and White wins at least a piece's worth on the long diagonal.",
    "Queen's Gambit Declined":
        "Black holds d5 with ...e6 and accepts that the bishop on c8 is shut in for a while. White develops with Nc3, "
        "Bg5 or Bf4 and presses on the c-file or in the centre; Black frees the game with ...c5 or ...dxc4. Trap to "
        "know: after 3.Nc3 Nf6 4.Bg5 Nbd7 5.cxd5 exd5 White cannot win the d-pawn, since 6.Nxd5 Nxd5 7.Bxd8 Bb4+ costs "
        "White a piece.",
    "Queen's Gambit":
        "White offers the c-pawn to draw Black's d-pawn away from the centre. It is not a real sacrifice, because White "
        "can regain the pawn easily, for example with e3 and Bxc4. Black can decline with 2...e6, support the centre "
        "with 2...c6 (the Slav) or take on c4 and develop quickly.",
    "Slav Defense":
        "Black supports d5 with the c-pawn and keeps the diagonal of the bishop on c8 open. White develops with Nf3 and "
        "Nc3 and tries to dominate the centre with e4; Black often takes on c4 and brings the bishop to f5. A pitfall: "
        "if the bishop leaves c8 too early, Qb3 hits the b7-pawn it was guarding.",
    "Semi-Slav Defense":
        "Black combines ...c6 and ...e6 into a very solid centre and then often takes on c4 followed by ...b5 to gain "
        "space on the queenside. White aims for e4 and an attack in the centre. The bishop on c8 is the piece to watch: "
        "Black's game comes alive once ...b5 or ...c5 gives it the long diagonal.",
    "King's Indian Defense":
        "Black lets White take the centre, castles quickly and hits back with ...e5 or ...c5. When the centre gets "
        "locked with d5, White plays on the queenside with c5 and Black attacks the king with ...f5. Pitfall for White "
        "in the main line: after 5.Nf3 O-O 6.Be2 e5 7.dxe5 dxe5 8.Qxd8 Rxd8, taking on e5 wins nothing, as 9.Nxe5 Nxe4 "
        "gets the pawn back.",
    "Nimzo-Indian Defense":
        "Black pins the knight on c3 and so fights for e4 with pieces instead of pawns. Black is often willing to give "
        "the bishop for the knight to double White's c-pawns and then play against them. White relies on the pair of "
        "bishops and a broad centre; 4.Qc2 avoids the doubled pawns, 4.e3 simply develops.",
    "Queen's Indian Defense":
        "Black controls e4 from a distance with the knight on f6 and a bishop on b7 or a6. White usually answers with "
        "g3 and Bg2 to dispute the same long diagonal. The struggle is about the e4-square: if White gets e4 in under "
        "good conditions, the space advantage tells.",
    "Grünfeld Defense":
        "Black allows White a big pawn centre and then attacks it with ...c5, ...Bg7 and ...Nc6. In the exchange "
        "line 4.cxd5 Nxd5 5.e4 Nxc3 6.bxc3 everything turns on d4: White wants to push the passed d-pawn, Black wants "
        "to surround and win it. Black has to act quickly, before the centre rolls forward.",
    "Catalan Opening":
        "White combines d4 and c4 with a bishop on g2 that presses on d5 and the whole long diagonal. Black can close "
        "the centre and play solidly, or take on c4 and try to keep the pawn or gain time while White wins it back. The "
        "pressure on b7 is White's lasting trump, and freeing it with ...c5 is Black's main goal.",
    "London System": _LONDON,
    "Queen's Pawn Game: London System": _LONDON,
    "Queen's Pawn Game: Accelerated London System": _LONDON,
    "Indian Defense: London System": _LONDON,
    "Indian Defense: Accelerated London System": _LONDON,
    "Trompowsky Attack":
        "White develops the bishop before anything else and threatens to double Black's pawns by taking on f6. Black "
        "can allow that and rely on the bishop pair, or attack the bishop at once with 2...Ne4. As in all early bishop "
        "sorties, b2 is left without cover, so ...c5 and ...Qb6 are natural ideas.",
    "English Opening":
        "White controls d5 from the side and keeps the centre flexible, often with g3 and Bg2. Black can take the centre "
        "with ...e5, which gives a Sicilian with colours reversed, or play ...c5 for symmetry. White's typical plan is "
        "space on the queenside with Rb1 and b4. Many lines transpose to queen's pawn openings after d4.",
    "Réti Opening":
        "White attacks the pawn on d5 from the side instead of occupying the centre, and usually puts one or both "
        "bishops on long diagonals. Black can support d5 with ...c6 or ...e6, push ...d4, or take on c4. White regains "
        "a pawn on c4 without trouble, so taking it mostly serves to gain time for development.",
    "Dutch Defense":
        "Black grabs control of e4 with the f-pawn and aims for an attack on the kingside. The price is a slightly "
        "exposed king: the diagonal from h5 to e8 is open. White often plays g3 and Bg2 and works for e4. A warning for "
        "Black: after 2.Bg5 h6 3.Bh4 g5 4.Bg3 f4 5.e3 taking the bishop with 5...fxg3 allows 6.Qh5 mate.",
    "Benoni Defense":
        "Black attacks d4 with the c-pawn and invites d5, which gives White space and Black dynamic play. In the Modern "
        "Benoni Black's bishop on g7 and queenside pawn majority with ...b5 face White's central majority and the "
        "break e5. Black needs activity: in quiet positions the lack of space and the weak pawn on d6 tell.",
    "Benko Gambit":
        "Black gives a pawn on the queenside for lasting pressure on the open a- and b-files, supported by the bishop on "
        "g7. White keeps the extra pawn but often has to defend it for the whole game. The compensation is long-term, so "
        "Black does not mind trading queens. Players with White can also decline the pawn.",
    "Englund Gambit":
        "Black gives up the e-pawn for quick piece play and a few well-known tricks. With accurate moves White is simply "
        "a pawn up. The trap everybody should know: 2.dxe5 Nc6 3.Nf3 Qe7 4.Bf4 Qb4+ 5.Bd2 Qxb2, and now 6.Bc3 loses to "
        "6...Bb4; the correct move is 6.Nc3.",
}

# Shown first when nothing is searched for.
POPULAR = [
    "Italian Game", "Ruy Lopez", "Queen's Gambit", "Queen's Pawn Game: London System", "Sicilian Defense",
    "Caro-Kann Defense", "French Defense", "Scandinavian Defense", "King's Indian Defense", "Queen's Gambit Declined",
    "Slav Defense", "Scotch Game", "Vienna Game", "English Opening", "Nimzo-Indian Defense", "Petrov's Defense",
    "Sicilian Defense: Najdorf Variation", "Sicilian Defense: Dragon Variation", "Sicilian Defense: Alapin Variation",
    "Sicilian Defense: Smith-Morra Gambit", "Italian Game: Two Knights Defense", "Italian Game: Evans Gambit",
    "King's Gambit", "Four Knights Game", "Philidor Defense", "Pirc Defense", "Modern Defense", "Alekhine Defense",
    "Queen's Gambit Accepted", "Semi-Slav Defense", "Grünfeld Defense", "Queen's Indian Defense", "Catalan Opening",
    "Dutch Defense", "Benoni Defense", "Benko Gambit", "Réti Opening", "Trompowsky Attack", "Bishop's Opening",
    "Danish Gambit",
]

BLACK_FAMILIES = ("Queen's Gambit Declined", "Queen's Gambit Accepted", "Englund Gambit", "Benko Gambit",
                  "Elephant Gambit", "Latvian Gambit", "Duras Gambit", "Blumenfeld Countergambit", "Slav Indian",
                  "Queen's Indian Accelerated")
# White's choice although the family is a defence
WHITE_SYSTEMS = re.compile(r"\b(London|Colle|Torre|Veresov) (System|Attack)|Alapin Variation|Smith-Morra Gambit$")


def family(name):
    """"Sicilian Defense: Najdorf Variation" -> "Sicilian Defense"."""
    return re.split(r":|, with", name)[0].strip()


def chosen_by(name):
    if WHITE_SYSTEMS.search(name):
        return "white"
    base = family(name)
    if re.search(r"Defen[cs]e", base) or base.startswith(BLACK_FAMILIES):
        return "black"
    # "Italian Game: Two Knights Defense" is Black's choice too, "..., Fried Liver Attack" is not
    return "black" if re.search(r"Defen[cs]e|Countergambit", re.sub(r", with .*", "", name).split(", ")[-1]) else "white"


def _fold(text):
    text = unicodedata.normalize("NFKD", text.lower())
    text = "".join(c for c in text if not unicodedata.combining(c) and c not in "'’`")
    return re.sub(r"[^a-z0-9+#=-]+", " ", text.replace("defence", "defense")).strip()


def _san_text(text):
    """Normalise typed moves: "1.e4 e5 2. Nf3" -> "e4 e5 nf3"."""
    return re.sub(r"\s+", " ", re.sub(r"\d+\.+", " ", text.lower())).strip()


@dataclass
class Opening:
    id: str
    eco: str
    name: str
    san: list
    ucis: list
    epd: str
    color: str
    search: str
    san_text: str = field(default="")


def move_text(sans):
    return " ".join(f"{i // 2 + 1}.{s}" if i % 2 == 0 else s for i, s in enumerate(sans))


class Book:
    def __init__(self, directory=DATA):
        self.openings = []
        self.by_id = {}
        self.by_epd = {}       # position -> openings named there
        self.through = {}      # position -> {next uci: [openings whose line plays it]}
        nodes = {(): (chess.Board(), chess.Board().epd(), None)}     # san prefix -> board, position, last move
        for path in sorted(Path(directory).glob("*.tsv")):
            with open(path, encoding="utf-8", newline="") as f:
                for row in csv.DictReader(f, delimiter="\t", quoting=csv.QUOTE_NONE):
                    self._add(row, nodes)

    def _add(self, row, nodes):
        sans = [t for t in row["pgn"].split() if not re.fullmatch(r"\d+\.+", t)]
        ucis, epds = [], [nodes[()][1]]
        for i in range(len(sans)):
            key = tuple(sans[:i + 1])
            if key not in nodes:
                board = nodes[key[:-1]][0].copy(stack=False)
                move = board.push_san(sans[i])
                nodes[key] = (board, board.epd(), move.uci())
            ucis.append(nodes[key][2])
            epds.append(nodes[key][1])
        o = Opening(hashlib.sha1(" ".join(ucis).encode()).hexdigest()[:10], row["eco"], row["name"], sans, ucis,
                    epds[-1], chosen_by(row["name"]), _fold(f"{row['eco']} {row['name']}"),
                    " ".join(sans).lower())
        self.openings.append(o)
        self.by_id[o.id] = o
        self.by_epd.setdefault(o.epd, []).append(o)
        for epd, uci in zip(epds, ucis):
            self.through.setdefault(epd, {}).setdefault(uci, []).append(o)

    def classify(self, board, moves):
        """Deepest named position of a game -> (Opening or None, ids of all named positions passed)."""
        board = board.copy(stack=False)
        best, path = None, []
        for move in list(moves)[:SCAN_PLIES]:
            board.push(move)
            named = self.by_epd.get(board.epd())
            if named:
                best = named[0]
                path += [o.id for o in named]
        return best, list(dict.fromkeys(path))

    def find(self, name):
        """Main (shortest) line with exactly this name."""
        return min((o for o in self.openings if o.name == name), key=lambda o: len(o.san), default=None)

    def search(self, q="", color=None, played=None, limit=60):
        played = played or {}
        pool = [o for o in self.openings if color is None or o.color == color]
        words, moves = _fold(q).split(), _san_text(q)
        if not words:
            popular = [o for o in map(self.find, POPULAR) if o and (color is None or o.color == color)]
            shown = {o.id for o in popular}
            mine = sorted((o for o in pool if played.get(o.id) and o.id not in shown),
                          key=lambda o: (-played[o.id], len(o.san)))
            # the user's own first among the popular ones, then the user's other lines between them and the rest
            popular.sort(key=lambda o: -played.get(o.id, 0))
            hits = popular[:20] + mine[:limit - len(popular)] + popular[20:]
        else:
            text = " ".join(words)
            hits = [o for o in pool if all(w in o.search for w in words) or o.san_text.startswith(moves)]
            hits.sort(key=lambda o: (o.san_text != moves, not _fold(o.name).startswith(text), o.name not in POPULAR,
                                     len(o.san), o.name))
        return [{"id": o.id, "eco": o.eco, "name": o.name, "san": o.san, "played": played.get(o.id, 0)}
                for o in hits[:limit]]

    def _weight(self, o):
        return sum(map(len, self.through.get(o.epd, {}).values()))

    def about(self, o):
        key = max((k for k in ABOUT if o.name.startswith(k)), key=len, default=None)
        board = chess.Board()
        for uci in o.ucis:
            board.push_uci(uci)
        if key:
            return ABOUT[key] + ("" if key == o.name else f" This line, the {o.name}, goes {move_text(o.san)}.")
        count = {c: sum(VALUES[p] * len(board.pieces(p, c)) for p in range(1, 6)) for c in chess.COLORS}
        diff = count[True] - count[False]
        side = "White" if diff > 0 else "Black"
        material = ("Material is level" if not diff else
                    f"{side} is {'a pawn' if abs(diff) == 1 else f'{abs(diff)} points of material'} up at this point")
        out = {c: sum(len(HOME[c, p] - board.pieces(p, c)) for p in MINORS) for c in chess.COLORS}
        pieces = lambda n: "no minor pieces" if not n else f"{n} minor piece{'s' if n > 1 else ''}"
        return (f"The {o.name} (ECO {o.eco}) arises after {move_text(o.san)}. {material}; White has moved out or traded "
                f"{pieces(out[True])}, Black {pieces(out[False])}, and it is {'White' if board.turn else 'Black'}'s "
                "move. Step through the moves to see what each one does, then look at the continuations below.")

    def detail(self, oid):
        o = self.by_id.get(oid)
        if o is None:
            return None
        board, moves = chess.Board(), []
        for uci in o.ucis:
            move = chess.Move.from_uci(uci)
            san, idea = board.san(move), move_idea(board, move)
            board.push(move)
            named = self.by_epd.get(board.epd())
            moves.append({"uci": uci, "san": san, "fen": board.fen(), "name": named[0].name if named else None,
                          "idea": idea})
        moves[-1]["name"] = o.name
        continuations = []
        for uci, lines in sorted(self.through.get(o.epd, {}).items(), key=lambda kv: -len(kv[1])):
            move = chess.Move.from_uci(uci)
            after = board.copy(stack=False)
            after.push(move)
            named = self.by_epd.get(after.epd())
            if named:
                target = named[0]
            else:       # not named itself: the best-known of the nearest named lines
                shortest = min(len(x.san) for x in lines)
                target = max((x for x in lines if len(x.san) == shortest), key=self._weight)
            continuations.append({"id": target.id, "san": board.san(move), "name": target.name})
        return {"id": o.id, "eco": o.eco, "name": o.name, "color": o.color, "moves": moves,
                "start_fen": chess.STARTING_FEN, "continuations": continuations, "about": self.about(o)}


_book = None
_lock = threading.Lock()


def book():
    """The shared book, loaded on first use."""
    global _book
    with _lock:
        if _book is None:
            _book = Book()
        return _book
