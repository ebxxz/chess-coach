"""The trap lines must be legal and must really work. Needs engine/stockfish."""
import unittest
from concurrent.futures import ThreadPoolExecutor

import chess

from coach.engine import EnginePool, white_win
from coach.traps import TRAPS, _moves, _positions, in_games


class FakeDB:
    def __init__(self, *rows):
        self.rows = [dict(zip(("id", "pgn", "user_color"), r)) for r in rows]

    def all(self, sql):
        return self.rows


class Lines(unittest.TestCase):
    def test_lines(self):
        self.assertEqual(len({t["id"] for t in TRAPS}), len(TRAPS))
        for t in TRAPS:
            with self.subTest(t["id"]):
                board = chess.Board()
                for ply, san in enumerate(t["line"].split(), 1):
                    if ply == t["bait"]:
                        self.assertEqual("black" if board.turn else "white", t["side"])
                        for s in t["safe"]:
                            board.parse_san(s)
                    self.assertEqual(board.san(board.parse_san(san)), san)  # also checks + and #
                    board.push_san(san)
                self.assertTrue(set(t["notes"]) <= set(range(1, ply + 1)))
                self.assertTrue(all(m["idea"] for m in _moves(t["id"])[0]))
                for n, text in t["notes"].items():
                    if text.startswith(("Checkmate", "Mate", "Smothered")):
                        self.assertTrue(chess.Board(_moves(t["id"])[0][n - 1]["fen"]).is_checkmate(), (t["id"], n))

    def test_orders_and_branches(self):
        for t in TRAPS:
            main = _moves(t["id"])[0]
            for i, (_, start, _) in enumerate(t.get("orders", ()), 1):
                moves = _moves(t["id"], i)[0]
                n = len(start.split())
                self.assertLess(n, t["bait"])
                self.assertEqual(moves[n - 1]["fen"].split()[:4], main[n - 1]["fen"].split()[:4], t["id"])  # same position reached
                self.assertEqual(moves[-1]["fen"].split()[0], main[-1]["fen"].split()[0])
            known = [set(_moves(t["id"], i)[1]) for i in range(1 + len(t.get("orders", ())))]
            for moves, answer, _ in t.get("branches", ()):
                *before, other = moves.split()
                board = chess.Board()
                for san in before:
                    board.push_san(san)
                self.assertTrue(any(board.epd() in k for k in known), moves)
                self.assertNotEqual(board.turn, t["side"] == "white")
                board.push_san(other)
                board.parse_san(answer)

    def test_other_move_order_in_games(self):
        db = FakeDB((1, "1. Nf3 d5 2. e4 dxe4 3. Ng5 Nf6 4. d3 exd3 5. Bxd3 h6 6. Nxf7 1-0", "white"))
        self.assertEqual([g["what"] for g in in_games(db)["icbm"]], ["sprung"])

    def test_engine_agrees(self):
        pool = EnginePool(4, hash_mb=32)

        def check(t):
            board = chess.Board()
            for san in t["line"].split()[:t["bait"] - 1]:
                board.push_san(san)

            def score(san):
                b = board.copy()
                b.push_san(san)
                w = white_win(pool.lines(b, 15)[0]["eval"], b.turn)
                return w if t["side"] == "white" else 100 - w
            best = pool.lines(board, 15)[0]
            w = white_win(best["eval"], board.turn)
            return t["id"], w if t["side"] == "white" else 100 - w, score(t["line"].split()[t["bait"] - 1]), [score(s) for s in t["safe"]]
        try:
            with ThreadPoolExecutor(4) as ex:
                for tid, best, bait, safe in ex.map(check, TRAPS):
                    with self.subTest(tid):
                        self.assertGreater(bait, best + 6)
                        self.assertGreater(bait, 57)
                        self.assertLess(max(safe), min(bait, best + 10))
        finally:
            pool.close()

    def test_found_in_games(self):
        icbm = "1. e4 d5 2. Nf3 {[%clk 1:00]} dxe4 3. Ng5 Nf6 4. d3 (4. Nc3 Bf5) exd3 5. Bxd3 "
        db = FakeDB((1, icbm + "h6 6. Nxf7 Kxf7 1-0", "white"), (2, icbm + "h6 6. O-O 1-0", "white"), (3, icbm + "h6?? 6. Nxf7 1-0", "black"),
                    (4, icbm + "e6 0-1", "black"), (5, icbm + "Nc6 0-1", "white"), (6, "1. e4 *", "white"))
        got = {g["game_id"]: g["what"] for g in in_games(db)["icbm"]}
        self.assertEqual(got, {1: "sprung", 2: "missed", 3: "fell", 4: "avoided", 5: "declined"})

    def test_custom_start_is_skipped(self):
        self.assertEqual(_positions('[FEN "8/8/8/8/8/8/8/K1k5 w - - 0 1"]\n\n1. Ka2 *'), {})


if __name__ == "__main__":
    unittest.main()
