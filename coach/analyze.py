"""Game analysis: evaluates every position, classifies the moves and explains the mistakes."""
import io
import math
from concurrent.futures import ThreadPoolExecutor, as_completed
from functools import lru_cache, partial
from pathlib import Path

import chess
import chess.pgn

from .engine import white_win
from .explain import explain
from .tactics import is_endgame

VERSION = 1
MISTAKES = ("inaccuracy", "mistake", "blunder", "miss")
CLASSES = ("book", "forced", "best", "excellent", "good", *MISTAKES)


@lru_cache(maxsize=1)
def book_positions() -> frozenset:
    out = set()
    for f in (Path(__file__).resolve().parent.parent / "data" / "openings").glob("*.tsv"):
        for row in f.read_text(encoding="utf-8").splitlines()[1:]:
            b = chess.Board()
            for tok in row.split("\t")[2].split():
                if not tok[0].isdigit():
                    b.push_san(tok)
                    out.add(b.epd())
    return frozenset(out)


def classify(loss, is_best, legal, in_book, opp_loss, win_after, win_before_opp):
    if loss < 5:
        if legal == 1:
            return "forced"
        if in_book:
            return "book"
        return "best" if is_best else "excellent" if loss < 2 else "good"
    # The opponent slipped, the mover did not use it, and is about where they were before the slip.
    if opp_loss >= 10 and loss >= 10 and win_after >= win_before_opp - 5:
        return "miss"
    return "inaccuracy" if loss < 10 else "mistake" if loss < 20 else "blunder"


def phase(board):
    if is_endgame(board):
        return "endgame"
    return "opening" if board.fullmove_number <= 12 else "middlegame"


def accuracy(losses):
    """Per-move accuracy after the Lichess formula; harmonic mean pulls single disasters down."""
    if not losses:
        return None
    acc = [max(1.0, min(100.0, 103.1668 * math.exp(-0.04354 * l) - 3.1669)) for l in losses]
    return round((sum(acc) / len(acc) + len(acc) / sum(1 / a for a in acc)) / 2, 1)


def _move(board, move, before, after, eng, reader, *, force=False, cls_args=None, explain_it=True):
    """Build a Move record. before/after: engine lines for the positions around the move."""
    me = board.turn
    nb = board.copy()
    nb.push(move)
    w0, w1 = white_win(before[0]["eval"], me), white_win(after[0]["eval"], not me)
    best = before[0]["pv"][0]
    loss = 0.0 if best == move else max(0.0, (w0 - w1) if me else (w1 - w0))
    opp_loss, prev_win = cls_args or (0.0, 0.0)
    cls = classify(loss, best == move, board.legal_moves.count(), nb.epd() in book_positions(),
                   opp_loss, w1 if me else 100 - w1, prev_win)
    rec = {
        "ply": board.ply() + 1, "color": "white" if me else "black", "san": board.san(move), "uci": move.uci(),
        "fen_before": board.fen(), "fen_after": nb.fen(), "class": cls, "win_loss": round(loss, 1),
        "eval_before": before[0]["eval"], "eval_after": after[0]["eval"],
        "best": {"uci": best.uci(), "san": board.san(best)}, "clock": None, "phase": phase(board), "explanation": None,
    }
    if explain_it and (force or cls in MISTAKES):
        rec["explanation"] = explain(board, move, before, after[0], eng, reader, cls == "miss")
    return rec


def explain_move(fen, uci, eng, depth=18, reader="mover"):
    """Explain any move in any position. reader: 'mover' addresses the side to move as 'you'."""
    try:
        board = chess.Board(fen)
        move = chess.Move.from_uci(uci)
    except ValueError as e:
        raise ValueError(f"Invalid position or move: {e}") from None
    if not board.is_valid() or not board.is_legal(move):
        raise ValueError("This move is not legal in this position.")
    before = eng.lines(board, depth, 3)
    nb = board.copy()
    nb.push(move)
    after = eng.lines(nb, depth)
    return _move(board, move, before, after, eng, board.turn if reader == "mover" else reader, force=True)


def best_move(fen, eng, depth=18, reader=None):
    """The engine's choice, explained, and the runners-up: {"move": Move, "top": [{uci, san, eval}]}."""
    try:
        board = chess.Board(fen)
    except ValueError as e:
        raise ValueError(f"Invalid position: {e}") from None
    if not board.is_valid() or not any(board.legal_moves):
        raise ValueError("There is no move to find in this position.")
    before = [l for l in eng.lines(board, depth, 3) if l["pv"]]
    if not before:
        raise ValueError("There is no move to find in this position: it is a draw.")
    move = before[0]["pv"][0]
    nb = board.copy()
    nb.push(move)
    rec = _move(board, move, before, eng.lines(nb, depth), eng, reader, force=True)
    return {"move": rec, "top": [{"uci": l["pv"][0].uci(), "san": board.san(l["pv"][0]), "eval": l["eval"]} for l in before]}


def analyze_game(pgn, eng, depth=16, progress=None, user_color=None):
    """user_color ('white'/'black'/None) decides who the explanations address as 'you'."""
    game = chess.pgn.read_game(io.StringIO(pgn))
    if game is None:
        raise ValueError("No game found in this PGN.")
    if game.errors:
        raise ValueError(f"The PGN contains an invalid move: {game.errors[0]}")
    nodes = list(game.mainline())
    if not nodes:
        raise ValueError("This game has no moves.")
    reader = {"white": chess.WHITE, "black": chess.BLACK}.get(user_color)
    n = len(nodes)
    boards = [game.board(), *(x.board() for x in nodes)]
    moves, losses = [], {True: [], False: []}

    with ThreadPoolExecutor(eng.workers) as pool:
        def run(jobs, start, share):
            """Run {key: function} side by side; report progress from `start`, worth `share` of the whole."""
            futures = {pool.submit(f): k for k, f in jobs.items()}
            out = {}
            try:
                for i, fut in enumerate(as_completed(futures), 1):
                    out[futures[fut]] = fut.result()
                    if progress:
                        progress(int((n + 1) * (start + share * i / len(jobs))), n + 1)
            except BaseException:
                for fut in futures:  # failed or stopped by the caller: do not start the rest
                    fut.cancel()
                raise
            return out

        first = run({i: partial(eng.lines, b, depth) for i, b in enumerate(boards)}, 0, 0.6)
        lines = [first[i] for i in range(n + 1)]
        wins = [white_win(l[0]["eval"], b.turn) for l, b in zip(lines, boards)]

        def record(i, before, after, prev_loss, explain_it=False):
            prev = (prev_loss, wins[i - 1] if boards[i].turn else 100 - wins[i - 1]) if i else (0.0, 0.0)
            return _move(boards[i], nodes[i].move, before, after, eng, reader, cls_args=prev, explain_it=explain_it)

        # Look again, deeper, before calling a move a mistake: the first pass can be wrong.
        # Whether a move is suspicious depends only on its own loss, so the order does not matter here.
        suspects = [i for i in range(n) if record(i, lines[i], lines[i + 1], 0.0)["class"] in MISTAKES]
        jobs = {}
        for i in suspects:
            jobs[i, 0] = partial(eng.lines, boards[i], depth + 2, 3)
            jobs[i, 1] = partial(eng.lines, boards[i + 1], depth + 2)
        deep = run(jobs, 0.6, 0.3)

        explain_jobs = {}
        for i in range(n):  # in order: a "miss" depends on the opponent's move before it
            pair = (deep[i, 0], deep[i, 1]) if (i, 0) in deep else (lines[i], lines[i + 1])
            prev_loss = moves[-1]["win_loss"] if moves else 0.0
            rec = record(i, *pair, prev_loss)
            if rec["class"] in MISTAKES:
                explain_jobs[i] = partial(record, i, *pair, prev_loss, True)
            moves.append(rec)
        for i, rec in run(explain_jobs, 0.9, 0.1).items():
            moves[i] = rec

    for i, rec in enumerate(moves):
        rec["ply"], rec["clock"] = i + 1, nodes[i].clock()
        losses[boards[i].turn].append(rec["win_loss"])
    if progress:
        progress(n + 1, n + 1)
    counts = {c: {k: sum(m["color"] == c and m["class"] == k for m in moves) for k in CLASSES} for c in ("white", "black")}
    return {"version": VERSION, "engine": eng.name, "depth": depth,
            "accuracy": {"white": accuracy(losses[True]), "black": accuracy(losses[False])},
            "counts": counts, "evals": [l[0]["eval"] for l in lines], "win": [round(w, 1) for w in wins], "moves": moves}
