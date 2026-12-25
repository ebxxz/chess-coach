"""An opponent that plays like people of a given rating.

First from what they really played in the same position (data/human/book.tsv.gz), then from a model of how they
choose (data/human/model.json). Both come from Lichess games; tools/fit_human.py and tools/human_book.py make them.
Levels are chess.com blitz ratings, LICHESS says which Lichess rating the games for each level had.
"""
import gzip
import json
import math
import os
import random
import threading
from pathlib import Path

import chess
import chess.engine

from .engine import DEFAULT_PATH, white_win
from .openings import VALUES, exchange_gain

DATA = Path(__file__).resolve().parent.parent / "data" / "human"
LICHESS = {400: 1020, 600: 1155, 800: 1290, 1000: 1425, 1200: 1555, 1400: 1685, 1600: 1820, 1800: 1950, 2000: 2080}
LEVELS = [*LICHESS, 0]        # 0: Stockfish itself
DEPTHS = (1, 4, 9)            # what is seen at a glance, with some thought, and really
FEATURES = (
    *(f"{k}{d}" for d in DEPTHS for k in ("win", "log")),
    "mate", "check", "capture", "taken", "gives", "recapture", "saves", "attacks", "castles", "promotes", "develops",
    "pawn", "knight", "bishop", "rook", "queen", "king", "back", "far", "centre", "same", "undo")
FULL_DEPTH = 16


def sharpness(level):
    """The model is an average over many people, and one strong player is more consistent than that average.

    Without this, the levels above 1200 play about equally well. Checked by letting the levels play each other.
    """
    return 1 + SHARPEN * max(0, level - 400) / 1600


SHARPEN = 0.8


def scan(eng, board):
    """{move: [eval at each of DEPTHS]} for every legal move, from one search."""
    count = board.legal_moves.count()
    seen = {d: {} for d in DEPTHS}
    with eng.analysis(board, chess.engine.Limit(depth=DEPTHS[-1], time=5), multipv=count, game=object()) as a:
        for info in a:
            if info.get("depth") in seen and info.get("pv") and "score" in info and not (
                    info.get("lowerbound") or info.get("upperbound")):
                seen[info["depth"]][info["pv"][0]] = info["score"].white()
    out, last = {}, {}
    for move in board.legal_moves:
        scores = []
        for d in DEPTHS:
            s = seen[d].get(move, last.get(move))
            last[move] = s
            scores.append(s)
        out[move] = scores
    fallback = chess.engine.Cp(-1000 if board.turn else 1000)
    return {m: [s if s is not None else fallback for s in v] for m, v in out.items()}


def _cp(score, turn):
    v = score.score(mate_score=3000)
    return max(-2000, min(2000, v if turn else -v))


def features(board, scores):
    """[(move, [numbers in the order of FEATURES])]. The board needs its last moves on the stack."""
    me, stack = board.turn, board.move_stack
    last = stack[-1] if stack else None
    own = stack[-2] if len(stack) > 1 else None
    cps = {m: [_cp(s, me) for s in v] for m, v in scores.items()}
    best = [max(v[i] for v in cps.values()) for i in range(len(DEPTHS))]
    win = lambda cp: white_win({"cp": cp, "mate": None}, True)
    top = [win(b) for b in best]
    prev_capture = False
    if last:
        board.pop()
        prev_capture = board.is_capture(last)
        board.push(last)
    null = board.copy(stack=False)
    null.turn = not me
    null.ep_square = None
    loose = {}                 # what each own piece would lose if left where it is
    if not board.is_check():
        for sq in chess.SquareSet(board.occupied_co[me]):
            if board.piece_type_at(sq) != chess.KING and board.attackers(not me, sq):
                loose[sq] = exchange_gain(null, sq)
    out = []
    for move, cp in cps.items():
        piece = board.piece_type_at(move.from_square)
        taken = chess.PAWN if board.is_en_passant(move) else board.piece_type_at(move.to_square) or 0
        castles = board.is_castling(move)
        taken = 0 if castles else taken
        after = board.copy(stack=False)
        after.push(move)
        a, b = move.from_square, move.to_square
        rank = (chess.square_rank(b) - chess.square_rank(a)) * (1 if me else -1)
        attacked = [VALUES[after.piece_type_at(q)] for q in after.attacks(b) & after.occupied_co[not me]
                    if after.piece_type_at(q) != chess.KING]
        centre = lambda q: 3.5 - max(abs(chess.square_file(q) - 3.5), abs(chess.square_rank(q) - 3.5))
        f = []
        for i in range(len(DEPTHS)):
            f += [(top[i] - win(cp[i])) / 10, math.log1p((best[i] - cp[i]) / 30)]
        f += [after.is_checkmate(), after.is_check(), bool(taken), VALUES.get(taken, 0) / 3,
              exchange_gain(after, b) / 3 if after.attackers(not me, b) else 0,
              bool(taken and prev_capture and last.to_square == b), loose.get(a, 0) / 3,
              max(attacked, default=0) / 3 if max(attacked, default=0) > VALUES[piece] else 0, castles,
              1 if move.promotion == chess.QUEEN else -1 if move.promotion else 0,
              piece in (chess.KNIGHT, chess.BISHOP) and chess.square_rank(a) == (0 if me else 7),
              *(piece == p for p in chess.PIECE_TYPES), rank < 0, chess.square_distance(a, b) / 3,
              centre(b) - centre(a), bool(own and own.to_square == a),
              bool(own and own.to_square == a and own.from_square == b)]
        out.append((move, [float(x) for x in f]))
    return out


def chances(rows, weights):
    """Probability of each move of features() under the weights of a level."""
    s = [sum(w * x for w, x in zip(weights, f)) for _, f in rows]
    top = max(s)
    e = [math.exp(x - top) for x in s]
    total = sum(e)
    return [x / total for x in e]


class Human:
    """One engine of its own, so that a reply never waits for an explanation. Safe to share between threads."""

    def __init__(self, path=None, data=DATA, rng=None):
        self.path = str(path or os.environ.get("STOCKFISH") or DEFAULT_PATH)
        self.data, self.rng = Path(data), rng or random.Random()
        self._lock = threading.Lock()
        self._eng = self._model = self._book = None

    def _load(self):
        if self._model is None:
            raw = json.loads((self.data / "model.json").read_text(encoding="utf-8"))
            if raw["features"] != list(FEATURES):
                raise RuntimeError("data/human/model.json does not fit this version. Run tools/fit_human.py again.")
            self._model = {int(k): v for k, v in raw["weights"].items()}
            book = {}
            with gzip.open(self.data / "book.tsv.gz", "rt", encoding="utf-8") as f:
                for line in f:
                    level, epd, moves = line.rstrip("\n").split("\t")
                    book[int(level), epd] = {u: int(n) for u, n in (m.split(":") for m in moves.split(" "))}
            self._book = book

    def _engine(self):
        if self._eng is None:
            self._eng = chess.engine.SimpleEngine.popen_uci(self.path)
            self._eng.configure({"Threads": 1, "Hash": 32})
        return self._eng

    def popular(self, board, level):
        """[(move, share)] of what people of this level played here, most popular first; empty if too few games."""
        with self._lock:
            self._load()
        found = self._book.get((level, board.epd()), {})
        total = sum(found.values())
        moves = [(chess.Move.from_uci(u), n / total) for u, n in found.items()]
        return sorted((m for m in moves if m[0] in board.legal_moves), key=lambda m: -m[1])

    def move(self, board, level):
        """(move, "people" | "model" | "engine")"""
        if level not in LEVELS:
            raise ValueError("There is no opponent of this level.")
        if not any(board.legal_moves):
            raise ValueError("The game is over in this position.")
        if level and (known := self.popular(board, level)):
            return self.rng.choices([m for m, _ in known], [n for _, n in known])[0], "people"
        with self._lock:
            for attempt in (0, 1):
                try:
                    if not level:
                        return self._engine().play(board, chess.engine.Limit(depth=FULL_DEPTH, time=5)).move, "engine"
                    scores = scan(self._engine(), board)
                    break
                except chess.engine.EngineTerminatedError:
                    self._eng = None
                    if attempt:
                        raise
        rows = features(board, scores)
        return self.rng.choices([m for m, _ in rows], chances(rows, [w * sharpness(level) for w in self._model[level]]))[0], "model"

    def close(self):
        with self._lock:
            if self._eng is not None:
                try:
                    self._eng.quit()
                except chess.engine.EngineError:
                    pass
                self._eng = None
