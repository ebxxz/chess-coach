"""Thread-safe Stockfish wrapper. Evaluations are always from White's point of view."""
import math
import os
import queue
import threading
from pathlib import Path

import chess
import chess.engine

DEFAULT_PATH = Path(__file__).resolve().parent.parent / "engine" / ("stockfish.exe" if os.name == "nt" else "stockfish")


def to_eval(score: chess.engine.PovScore) -> dict:
    w = score.white()
    if w.is_mate():
        return {"cp": None, "mate": w.mate()}
    return {"cp": w.score(), "mate": None}


def terminal_eval(board: chess.Board):
    """Eval of a finished position, or None if play continues."""
    if board.is_checkmate():
        return {"cp": None, "mate": 0}
    if board.is_stalemate() or board.is_insufficient_material():
        return {"cp": 0, "mate": None}
    return None


def white_win(ev: dict, turn: chess.Color) -> float:
    """White's win percentage (Lichess model). `turn` is the side to move in the evaluated position."""
    if ev["mate"] is not None:
        if ev["mate"] == 0:
            return 0.0 if turn == chess.WHITE else 100.0
        return 100.0 if ev["mate"] > 0 else 0.0
    cp = max(-1500, min(1500, ev["cp"]))
    return 100 / (1 + math.exp(-0.00368208 * cp))


class Engine:
    workers = 1  # searches that can usefully run at the same time

    def __init__(self, path=None, threads=None, hash_mb=512):
        self.path = str(path or os.environ.get("STOCKFISH") or DEFAULT_PATH)
        self.threads = threads or max(1, (os.cpu_count() or 2) // 4)
        self.hash_mb = hash_mb
        self._lock = threading.Lock()
        self._eng = None
        self._name = None

    def _start(self):
        if self._eng is None:
            self._eng = chess.engine.SimpleEngine.popen_uci(self.path)
            self._eng.configure({"Threads": self.threads, "Hash": self.hash_mb})
            self._name = self._eng.id.get("name", "Stockfish")
        return self._eng

    @property
    def name(self):
        with self._lock:
            self._start()
            return self._name

    def lines(self, board: chess.Board, depth: int, multipv: int = 1) -> list[dict]:
        """[{eval, pv}] best first. A finished position gives one entry with an empty pv."""
        done = terminal_eval(board)
        if done:
            return [{"eval": done, "pv": []}]
        # The time cap only guards against a pathological position blocking the queue.
        limit = chess.engine.Limit(depth=depth, time=20)
        with self._lock:
            for attempt in (0, 1):
                try:
                    infos = self._start().analyse(board, limit, multipv=multipv)
                    break
                except chess.engine.EngineTerminatedError:
                    self._eng = None
                    if attempt:
                        raise
        out = [{"eval": to_eval(i["score"]), "pv": list(i.get("pv", []))} for i in infos if "score" in i]
        return [l for l in out if l["pv"]] or out

    def close(self):
        with self._lock:
            if self._eng is not None:
                try:
                    self._eng.quit()
                except chess.engine.EngineError:
                    pass
                self._eng = None


class EnginePool:
    """Several single-threaded engines behind the interface of Engine, for many independent positions.

    One search per core scales almost linearly; several threads on one search do not.
    """

    def __init__(self, workers=None, path=None, hash_mb=64):
        self.workers = workers or max(1, (os.cpu_count() or 2) // 2)
        self._all = [Engine(path, threads=1, hash_mb=hash_mb) for _ in range(self.workers)]
        self._free = queue.LifoQueue()
        for e in self._all:
            self._free.put(e)

    @property
    def name(self):
        return self._all[0].name

    def lines(self, board, depth, multipv=1):
        e = self._free.get()
        try:
            return e.lines(board, depth, multipv)
        finally:
            self._free.put(e)

    def close(self):
        for e in self._all:
            e.close()
