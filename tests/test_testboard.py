"""Typed moves, trap lookup and the best-move question. The last class needs engine/stockfish."""
import unittest

import chess

from coach.analyze import best_move
from coach.engine import Engine
from coach.testboard import about, read_line
from coach.traps import TRAPS, _moves


def sans(text):
    r = read_line(text)
    return [m["san"] for m in r["moves"]], r["error"]


class Typed(unittest.TestCase):
    def test_forgiving(self):
        want = (["Nf3", "e5", "Nxe5", "Nc6"], None)
        for text in ("Nf3 e5 Nxe5 Nc6", "nf3 e5 nxe5 nc6", "1. Nf3 e5 2. Nxe5 Nc6", "1.Nf3 e5 2.Nxe5 Nc6 *", "g1f3 e7e5 f3e5 b8c6", "1. Nf3, 1... e5 2. Nxe5! 2… Nc6"):
            self.assertEqual(sans(text), want, text)
        self.assertEqual(sans("e4 e5 Nf3 Nc6 Bc4 Bc5 0-0")[0][-1], "O-O")
        self.assertEqual(sans("e4 d5 exd5 c6 bc4")[0][-1], "Bc4")
        self.assertEqual(sans(""), ([], None))

    def test_wrong_move_keeps_the_rest(self):
        got, error = sans("f3 e5 xe5 c6")
        self.assertEqual(got, ["f3", "e5"])
        self.assertIn("“xe5” is not possible after 1.f3 e5", error)
        self.assertIn("Nxe5", error)
        self.assertIsNotNone(sans("<b>x</b>")[1])

    def test_traps_from_here(self):
        d4 = {t["id"] for t in about(read_line("d4")["moves"])["traps"] if t["side"] == "black"}
        self.assertEqual(d4, {"englund", "elephant", "lasker", "budapest-mate"})
        nf3 = about(read_line("Nf3")["moves"])["traps"]
        self.assertEqual([(t["id"], t["next"]) for t in nf3], [("icbm", "d5")])
        line = " ".join(m["san"] for m in _moves("icbm", 1)[0][:9])
        self.assertTrue(about(read_line(line)["moves"])["traps"][0]["bait_next"])
        self.assertEqual(len(about([])["traps"]), len(TRAPS))
        self.assertEqual(about(read_line("e4 c6")["moves"])["opening"]["name"], "Caro-Kann Defense")


class Best(unittest.TestCase):
    def setUp(self):
        self.eng = Engine(threads=2, hash_mb=64)
        self.addCleanup(self.eng.close)

    def test_best(self):
        fen = read_line("Nf3 e5")["moves"][-1]["fen"]
        r = best_move(fen, self.eng, 14, chess.WHITE)
        self.assertEqual(r["move"]["san"], "Nxe5")
        self.assertEqual(r["top"][0]["san"], "Nxe5")
        self.assertEqual(r["move"]["win_loss"], 0)
        self.assertTrue(r["move"]["explanation"]["plan"].startswith("Start with Nxe5"))

    def test_last_mating_move_and_finished_game(self):
        line = read_line("f3 e5 g4")["moves"]
        r = best_move(line[-1]["fen"], self.eng, 10)
        self.assertEqual(r["move"]["san"], "Qh4#")
        with self.assertRaises(ValueError):
            best_move(read_line("f3 e5 g4 Qh4#")["moves"][-1]["fen"], self.eng, 10)


if __name__ == "__main__":
    unittest.main()
