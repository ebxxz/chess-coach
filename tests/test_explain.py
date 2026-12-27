"""Explanations on positions whose reason is known. Needs engine/stockfish."""
import unittest

import chess

from coach import tactics as t
from coach.analyze import analyze_game, explain_move
from coach.engine import Engine, EnginePool, white_win
from coach.explain import Walk, swap_text, Voice
from coach.themes import THEMES

ENG = Engine(threads=2, hash_mb=128)


def tearDownModule():
    ENG.close()


def ex(fen, uci, depth=14):
    m = explain_move(fen, uci, ENG, depth)
    return m, m["explanation"]


class Tactics(unittest.TestCase):
    def test_exchange_values(self):
        b = chess.Board("4k3/8/2p5/3p4/8/8/3Q4/3RK3 w - - 0 1")
        self.assertEqual(t.see(b, chess.D5), 0)  # pawn is protected by a pawn
        b = chess.Board("4k3/8/8/3p4/8/8/3Q4/3RK3 w - - 0 1")
        self.assertEqual(t.see(b, chess.D5), 1)

    def test_pinned_defender_does_not_count(self):
        # the knight on e7 is pinned to its king and cannot recapture on d5
        b = chess.Board("4k3/4n3/8/3p4/8/2N5/8/4R1K1 w - - 0 1")
        self.assertEqual(t.see(b, chess.D5), 1)

    def test_motifs(self):
        b = chess.Board("r3k3/8/8/3N4/8/8/8/4K3 w - - 0 1")
        self.assertEqual(t.motif(b, chess.Move.from_uci("d5c7"))[0], "fork")
        b = chess.Board("4k3/8/2n5/8/8/8/8/4KB2 w - - 0 1")
        self.assertEqual(t.motif(b, chess.Move.from_uci("f1b5"))[0], "pin")

    def test_line_material(self):
        b = chess.Board("4k3/8/8/3r4/8/2N5/8/4K3 w - - 0 1")
        w = Walk(b, [chess.Move.from_uci("c3d5"), chess.Move.from_uci("e8d7")], True)
        self.assertEqual(w.change, 5)
        self.assertEqual(swap_text(w, False, Voice(True, None)), "Black loses a rook")

    def test_win_percentage(self):
        self.assertAlmostEqual(white_win({"cp": 0, "mate": None}, True), 50)
        self.assertEqual(white_win({"cp": None, "mate": 0}, True), 0)


class Explanations(unittest.TestCase):
    def check(self, m, e, theme):
        self.assertIn(theme, e["themes"], e)
        self.assertTrue(set(e["themes"]) <= set(THEMES))

    def test_hung_piece(self):
        m, e = ex("rnbqkbnr/ppp1pppp/8/3p4/4P3/8/PPPP1PPP/RNBQKBNR w KQkq - 0 2", "f1a6")
        self.check(m, e, "hung_piece")
        self.assertEqual(m["class"], "blunder")

    def test_known_threat_after_a_move_that_hardly_matters(self):
        # bxc3 was threatened already and still comes, but White is winning so clearly that no theme is given
        m, e = ex("4k3/8/8/2p5/1p6/2N5/5PPP/R2Q2K1 w - - 0 1", "g1f1", 10)
        self.assertEqual(e["themes"], [])
        self.assertIn("already threatening bxc3", e["why_bad"])

    def test_allowed_mate(self):
        m, e = ex("r1bqkbnr/pppp1ppp/2n5/4p3/2B1P3/5Q2/PPPP1PPP/RNB1K1NR b KQkq - 3 3", "a7a6")
        self.check(m, e, "allowed_mate")
        self.assertEqual(e["refutation"]["moves"][0]["san"], "Qxf7#")

    def test_missed_mate(self):
        m, e = ex("rnbqkbnr/pppp1ppp/8/4p3/6P1/5P2/PPPPP2P/RNBQKBNR b KQkq - 0 2", "b8c6")
        self.check(m, e, "missed_mate")

    def test_ignored_threat_with_fork(self):
        m, e = ex("r1bqkb1r/pppp1ppp/2n2n2/4p1N1/2B1P3/8/PPPP1PPP/RNBQK2R b KQkq - 5 4", "h7h6")
        self.check(m, e, "ignored_threat")
        self.assertIn("forks", e["why_bad"])

    def test_missed_fork(self):
        m, e = ex("r3k3/8/8/3N4/8/8/6PP/6K1 w - - 0 1", "g2g3")
        self.check(m, e, "missed_fork")
        self.assertIn("Nc7+", e["headline"])

    def test_playing_mate_is_not_an_error(self):
        m, e = ex("rnbqkbnr/pppp1ppp/8/4p3/6P1/5P2/PPPPP2P/RNBQKBNR b KQkq - 0 2", "d8h4")
        self.assertIn(m["class"], ("best", "book"))
        self.assertEqual(m["win_loss"], 0.0)

    def test_equal_alternative_is_not_called_a_loss(self):
        m, e = ex("8/8/4k3/8/4P3/4K3/8/8 w - - 0 1", "e4e5")
        self.assertNotIn("loses", e["headline"])

    def test_capture_that_only_keeps_the_balance(self):
        # Kxh2 takes a bishop, but Nxg5 takes a knight: it must not be sold as winning material
        m, e = ex("rnbqr1k1/ppp2ppp/8/3p2N1/3Pn3/3B3P/PPP2PPb/RNBQ1RK1 w - - 3 10", "g1h1")
        self.assertNotIn("missed_capture", e["themes"])
        self.assertIn("Nxg5", e["why_best"])
        self.assertNotIn("free", e["why_best"])

    def test_illegal(self):
        with self.assertRaises(ValueError):
            explain_move(chess.STARTING_FEN, "e2e5", ENG)
        with self.assertRaises(ValueError):
            explain_move("nonsense", "e2e4", ENG)


class Games(unittest.TestCase):
    def test_scholars_mate(self):
        seen = []
        a = analyze_game("1. e4 e5 2. Bc4 Nc6 3. Qh5 Nf6 4. Qxf7# 1-0", ENG, 12, lambda d, n: seen.append(d / n), "black")
        self.assertEqual(len(a["evals"]), len(a["moves"]) + 1)
        self.assertEqual(a["win"][-1], 100)
        bad = a["moves"][5]
        self.assertEqual(bad["class"], "blunder")
        self.assertIn("allowed_mate", bad["explanation"]["themes"])
        self.assertEqual(seen, sorted(seen))
        self.assertEqual(seen[-1], 1)
        for m in a["moves"]:  # every line must replay legally from its start
            if m["explanation"]:
                for key, fen in (("refutation", m["fen_after"]), ("best_line", m["fen_before"])):
                    b = chess.Board(fen)
                    for x in m["explanation"][key]["moves"]:
                        b.push_uci(x["uci"])
                        self.assertEqual(b.fen(), x["fen"])

    def test_pool(self):
        pgn = "1. e4 e5 2. Bc4 Nc6 3. Qh5 Nf6 4. Qxf7# 1-0"
        pool = EnginePool(3, hash_mb=16)
        try:
            seen = []
            a = analyze_game(pgn, pool, 12, lambda d, n: seen.append(d / n), "black")
            self.assertEqual([m["ply"] for m in a["moves"]], list(range(1, 8)))
            self.assertEqual([m["san"] for m in a["moves"]][-1], "Qxf7#")
            self.assertEqual(a["moves"][5]["class"], "blunder")
            self.assertIn("allowed_mate", a["moves"][5]["explanation"]["themes"])
            self.assertEqual((seen, seen[-1]), (sorted(seen), 1))

            def stop(done, total):
                raise KeyError("stop")
            with self.assertRaises(KeyError):
                analyze_game(pgn, pool, 12, stop)
            self.assertEqual(pool._free.qsize(), 3)  # every engine was handed back
        finally:
            pool.close()

    def test_bad_pgn(self):
        for pgn in ("", "1. e4 e5 2. Ke5", '[White "a"]\n\n*'):
            with self.assertRaises(ValueError):
                analyze_game(pgn, ENG, 8)


if __name__ == "__main__":
    unittest.main()
