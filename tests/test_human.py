"""The opponents and their endpoints. Needs Stockfish."""
import random
import tempfile
import unittest
from pathlib import Path

import chess

from coach.db import DB, UserError
from coach.human import FEATURES, LEVELS, LICHESS, Human, chances, features, scan, sharpness
from coach.server import App


def after(*sans):
    board = chess.Board()
    for san in sans:
        board.push_san(san)
    return board


class HumanTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.human = Human(rng=random.Random(3))

    @classmethod
    def tearDownClass(cls):
        cls.human.close()

    def test_every_level_answers_with_a_legal_move(self):
        for board in (after("e4", "e5", "Nf3", "Nc6", "Bb5"), after("a4", "h5", "a5", "h4", "Ra4", "Rh5"),
                      chess.Board("8/P6k/8/8/8/8/7K/8 w - - 0 1"), chess.Board("7k/8/8/8/8/8/6q1/7K w - - 0 1")):
            for level in LEVELS:
                self.assertIn(self.human.move(board, level)[0], board.legal_moves)

    def test_plays_what_people_play_in_the_opening(self):
        board = after("e4", "e5", "Nf3", "Nc6", "Bb5")
        for level in LICHESS:
            known = self.human.popular(board, level)
            self.assertIn("a6", [board.san(m) for m, _ in known[:4]])
            self.assertLessEqual(sum(p for _, p in known), 1.0001)
        self.assertEqual(self.human.move(board, 400)[1], "people")
        self.assertEqual(self.human.move(board, 0)[1], "engine")

    def test_stronger_levels_lose_less(self):
        boards = [chess.Board(f) for f in (
            "r2q1rk1/ppp2ppp/2npbn2/2b1p1B1/2B1P3/2NP1N2/PPP2PPP/R2Q1RK1 w - - 0 8",
            "2r3k1/pp3ppp/4p3/3pP3/1q1P4/1P3N2/P4PPP/2R1Q1K1 b - - 0 22", "8/5pk1/6p1/1p2P3/1P3P2/3r2P1/R4K2/8 w - - 0 40")]
        self.human.popular(boards[0], 400)       # loads the model
        rows = [features(b, scan(self.human._engine(), b)) for b in boards]
        loss = [sum(p * f[FEATURES.index("win9")] for r in rows for p, (_, f) in zip(
            chances(r, [w * sharpness(k) for w in self.human._model[k]]), r)) for k in (400, 1200, 2000)]
        self.assertGreater(loss[0], loss[1] * 1.2)
        self.assertGreater(loss[1], loss[2] * 1.2)

    def test_endpoints(self):
        with tempfile.TemporaryDirectory() as d:
            app = App(DB(Path(d) / "t.db"), human=self.human)
            try:
                post = lambda path, **body: app.call("POST", path, {}, body)
                self.assertEqual(app.call("GET", "/api/levels", {}, {}), {"levels": LEVELS})
                r = post("/api/reply", moves=["e2e4"], level=400)
                self.assertEqual((r["source"], r["move"]["fen"].split()[1]), ("people", "w"))
                self.assertTrue(r["popular"])
                for bad in ({"moves": ["e2e5"], "level": 400}, {"moves": ["zz"], "level": 400}, {"moves": "e2e4", "level": 400},
                            {"moves": [], "level": 401}, {"moves": [], "level": True}, {"moves": [None], "level": 400},
                            {"moves": ["f2f3", "e7e5", "g2g4", "d8h4"], "level": 400}):
                    with self.assertRaises(UserError):
                        post("/api/reply", **bad)
                mate = ["f2f3", "e7e5", "g2g4", "d8h4"]
                gid = post("/api/play/save", moves=mate, side="black", level=400, result="0-1")["id"]
                g = app.call("GET", f"/api/games/{gid}", {}, {})["game"]
                self.assertEqual((g["black"], g["user_color"], g["user_result"], g["status"]), ("You", "black", "win", "queued"))
                for bad in ({"side": "x"}, {"moves": ["e2e4"]}, {"result": "2-0"}):
                    with self.assertRaises(UserError):
                        post("/api/play/save", **{"moves": mate, "side": "black", "level": 400, **bad})
            finally:
                app.db.close()


if __name__ == "__main__":
    unittest.main()
