"""Backend tests: no network, no engine. Run: .venv/bin/python -m unittest tests.test_backend"""
import http.client
import io
import json
import tempfile
import threading
import time
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

import chess
import chess.pgn

from coach import importers, stats, training
from coach.db import DB, UserError
from coach.openings import ABOUT, POPULAR, book, chosen_by, move_idea
from coach.server import App, Server

PGN = """[Event "Live Chess"]
[Site "Chess.com"]
[Date "2024.05.01"]
[White "Me"]
[Black "Rival"]
[Result "1-0"]
[WhiteElo "1200"]
[BlackElo "1250"]
[TimeControl "180+2"]
[UTCTime "10:00:00"]

1. e4 {[%clk 0:02:59]} e5 {[%clk 0:02:59]} 2. Nf3 {[%clk 0:02:50]} (2. f4 exf4 3. Zz9) Nc6 {[%clk 0:02:50]}
3. Bc4 {[%clk 0:00:10]} Nf6 {[%clk 0:02:30]} 1-0
"""


def pgn(white="Me", black="Rival", result="1-0", moves="1. e4 e5 2. Nf3 Nc6", date="2024.05.01", extra=""):
    return (f'[Event "x"]\n[Date "{date}"]\n[White "{white}"]\n[Black "{black}"]\n[Result "{result}"]\n{extra}\n'
            f"{moves} {result}\n\n")


def fake_move(fen, uci, cls="best", loss=0.0, ply=1, clock=None, theme="hung_piece", best=None):
    board = chess.Board(fen)
    move = chess.Move.from_uci(uci)
    best = chess.Move.from_uci(best) if best else move if loss == 0 else next(m for m in board.legal_moves if m != move)
    after = board.copy()
    after.push(move)
    return {"ply": ply, "color": chess.COLOR_NAMES[board.turn], "san": board.san(move), "uci": uci,
            "fen_before": fen, "fen_after": after.fen(), "class": cls, "win_loss": loss,
            "eval_before": {"cp": 0, "mate": None}, "eval_after": {"cp": 0, "mate": None},
            "best": {"uci": best.uci(), "san": board.san(best)}, "clock": clock, "phase": "opening",
            "explanation": {"headline": "Because", "themes": [theme]} if cls != "best" else None}


class Fakes:
    """Stand-in core: every third ply is a blunder, games against 'Crash' fail."""

    def __init__(self):
        self.gate = threading.Event()
        self.gate.set()
        self.seen, self.colors = [], []

    def engine(self):
        return mock.Mock()

    def analyze(self, text, eng, depth=16, progress=None, user_color=None):
        game = chess.pgn.read_game(io.StringIO(text))
        self.seen.append(game.headers["White"])
        self.colors.append(user_color)
        moves = []
        nodes = list(game.mainline())
        for i, node in enumerate(nodes, 1):
            progress(i - 1, len(nodes))
            while not self.gate.wait(0.01):
                progress(i - 1, len(nodes))
            bad = i % 3 == 0
            moves.append(fake_move(node.parent.board().fen(), node.move.uci(), "blunder" if bad else "best",
                                   25.0 if bad else 0.0, i, node.clock()))
        if game.headers["Black"] == "Crash":
            raise RuntimeError("engine died")
        counts = {c: {"blunder": sum(m["class"] == "blunder" and m["color"] == c for m in moves)}
                  for c in ("white", "black")}
        return {"version": 1, "engine": "fake", "depth": depth, "accuracy": {"white": 80.0, "black": 70.0},
                "counts": counts, "evals": [], "win": [], "moves": moves}

    def explain(self, fen, uci, eng, depth=18):
        return fake_move(fen, uci, loss=0.0 if uci == "a2a3" else 2.0 if uci == "h2h3" else 40.0, best="a2a3")


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "test.db"
        self.web = Path(tmp.name) / "web"
        self.web.mkdir()
        (self.web / "index.html").write_text("<h1>hi</h1>")
        (self.web / "app.js").write_text("1")
        (Path(tmp.name) / "secret.txt").write_text("secret")
        self.fakes = Fakes()
        self.app = self.make_app()

    def make_app(self):
        app = App(DB(self.path), self.fakes.engine, self.fakes.analyze, self.fakes.explain)
        self.addCleanup(app.close)
        return app

    def add(self, text, name="me"):
        return self.app.call("POST", "/api/import", {}, {"source": "pgn", "pgn": text, "username": name})

    def until(self, condition):
        for _ in range(1000):
            if condition():
                return
            time.sleep(0.01)
        self.fail("timed out")

    def wait(self, app=None):
        app = app or self.app
        self.until(lambda: app.db.one("SELECT COUNT(*) n FROM games WHERE status IN ('queued','analyzing')")["n"] == 0
                   and app.worker.current is None)

    def one_game(self):
        return self.app.db.games(1, 0)["games"][0]


class ImportTests(Base):
    def test_pgn_fields_and_duplicates(self):
        r = self.add(PGN + pgn(date="2024.06.01", white="Other", black="ME", result="0-1"))
        self.assertEqual((r["imported"], r["duplicates"]), (2, 0))
        g = self.app.db.games(10, 0)["games"]
        self.assertEqual([x["date"] for x in g], ["2024-06-01", "2024-05-01"])
        self.assertEqual((g[0]["user_color"], g[0]["user_result"]), ("black", "win"))
        self.assertEqual((g[1]["white_elo"], g[1]["time_class"], g[1]["opening"]),
                         (1200, "blitz", "Italian Game: Two Knights Defense"))
        self.assertEqual(self.add(PGN)["duplicates"], 1)

    def test_side_learned_later(self):
        self.app.start()
        self.assertEqual(self.add(PGN, None)["imported"], 1)
        self.wait()
        g = self.one_game()
        self.assertEqual((g["status"], g["user_color"], g["summary"]), ("done", None, None))
        self.assertEqual(stats.compute(self.app.db)["analyzed"], 0)
        self.fakes.gate.clear()
        self.add(PGN, "me")                      # the old analysis is dropped, a new one is queued
        self.assertIsNone(self.app.db.analysis(g["id"]))
        self.until(lambda: len(self.fakes.colors) == 2)
        self.add(PGN, "rival")                   # changes again while the analysis is running
        self.fakes.gate.set()
        self.wait()
        self.assertEqual(self.fakes.colors, [None, "white", "black"])
        self.assertEqual((self.one_game()["user_color"], self.one_game()["summary"]["accuracy"]), ("black", 70.0))
        self.assertEqual(stats.compute(self.app.db)["analyzed"], 1)

    def test_bad_pgn(self):
        for text in ("", "hello world", pgn(moves="1. e4 e5 2. Ke5"), pgn(moves=""),
                     pgn(extra='[Variant "Atomic"]\n'), '[FEN "rubbish"]\n[SetUp "1"]\n\n1. e4 *\n'):
            with self.assertRaises(UserError, msg=text):
                self.add(text)
        r = self.add(pgn(moves="1. e4 Ke4") + pgn())
        self.assertEqual((r["imported"], r["skipped"]), (1, 1))

    def test_chesscom(self):
        base = "https://api.chess.com/pub/player/me/games/"

        def game(n, rules="chess"):
            return {"url": f"https://www.chess.com/game/live/{n}", "rules": rules, "end_time": n,
                    "time_class": "blitz", "pgn": PGN}
        pages = {base + "archives": {"archives": [base + "2024/04", base + "2024/05"]},
                 base + "2024/05": {"games": [game(4), game(5, "chess960"), game(6)]},
                 base + "2024/04": {"games": [game(1), game(2)]}}
        asked = []

        def get(url, *_):
            asked.append(url)
            return json.dumps(pages[url]).encode()

        rec = importers.from_chesscom("ME", 3, get)
        self.assertEqual([r["url"][-1] for r in rec], ["6", "4", "2"])
        self.assertEqual({r["user_color"] for r in rec}, {"white"})
        asked.clear()
        importers.from_chesscom("me", 1, get)
        self.assertEqual(len(asked), 2)      # stops as soon as it has enough

    def link_data(self, **changes):
        info = {"isFinished": True, "type": "chess", "moveList": "mC0KfA!TgvTCegZJvK1TdN80N10R1JR0JCTKCK0ZKS",
                "endTime": 1798350404, "moveTimestamps": "2992,2988,2983",
                "pgnHeaders": {"Event": "Live Chess", "Site": "Chess.com", "Date": "2026.12.27", "White": "Rival",
                               "Black": "Me", "Result": "1-0", "WhiteElo": 262, "BlackElo": 257, "TimeControl": "300",
                               "SetUp": "1", "FEN": chess.STARTING_FEN}}
        return json.dumps({"game": {**info, **changes}}).encode()

    def test_chesscom_link(self):
        for link in ("https://www.chess.com/game/19", "chess.com/game/live/19?move=3",
                     "https://www.chess.com/analysis/game/live/19/review"):
            asked = []
            r = importers.from_chesscom_link(link, {"me"}, lambda url, *_: asked.append(url) or self.link_data())
            self.assertEqual(asked, ["https://www.chess.com/callback/live/game/19"])
            self.assertEqual((r["url"], r["user_color"], r["time_class"], r["played_at"], r["white_elo"], r["date"]),
                             ("https://www.chess.com/game/live/19", "black", "blitz", 1798350404, 262, "2026-12-27"))
            game = next(importers.read_games(r["pgn"]))
            self.assertTrue(game.end().board().is_checkmate())
            self.assertEqual(game.next().clock(), 299.2)
        for link in ("", "https://lichess.org/abcdefgh", "https://evil.com/www.chess.com/game/19",
                     "https://www.chess.com/game/computer/19", "https://www.chess.com/member/me"):
            with self.assertRaisesRegex(UserError, "not a link", msg=link):
                importers.from_chesscom_link(link, set(), self.fail)

    def test_chesscom_link_daily(self):
        def get(url, accept, not_found, service):
            if "/live/" in url:
                raise UserError(not_found, 404)
            return self.link_data(moveTimestamps="1,2,3")
        r = importers.from_chesscom_link("https://www.chess.com/game/19", set(), get)
        self.assertEqual((r["url"], r["time_class"]), ("https://www.chess.com/game/daily/19", "daily"))
        self.assertNotIn("%clk", r["pgn"])
        with self.assertRaisesRegex(UserError, "no game"):
            importers.from_chesscom_link("https://www.chess.com/game/live/19", set(), get)

    def test_chesscom_link_problems(self):
        for data, message in ((self.link_data(isFinished=False), "not finished"),
                              (self.link_data(type="chess960"), "variant"), (self.link_data(moveList=""), "no moves"),
                              (self.link_data(moveList="mC0"), "PGN"), (self.link_data(moveList="aa"), "PGN"),
                              (self.link_data(moveList=None), "PGN"), (b'{"game": []}', "PGN"), (b"<html>", "PGN")):
            with self.assertRaisesRegex(UserError, message, msg=data):
                importers.from_chesscom_link("https://www.chess.com/game/19", set(), lambda *_: data)

    def test_decode_promotions(self):
        white, black = chess.Board("n1n4k/1P6/8/8/8/8/8/K7 w - - 0 1"), chess.Board("k7/8/8/8/8/8/1p6/N1N4K b - - 0 1")
        for board, start, back in ((white, "X", "8"), (black, "j", "1")):
            found = [importers.decode_moves(start + c, board)[0].uci() for c in "{~}(^)[_]@"]
            self.assertEqual([m[2:] for m in found],
                             [f + back + p for p in "qnr" for f in "abc"] + ["a" + back + "b"])

    def test_chesscom_link_is_not_imported_twice(self):
        def send(**body):
            return self.app.call("POST", "/api/import", {}, body)
        listed = {"url": "https://www.chess.com/game/live/19", "rules": "chess", "end_time": 1, "pgn": PGN}
        link = {"source": "chesscom_link", "url": "https://www.chess.com/game/19"}
        with mock.patch.object(
                importers, "from_chesscom_link",
                lambda url, names, real=importers.from_chesscom_link: real(url, names, lambda *_: self.link_data())):
            with self.assertRaisesRegex(UserError, "did not play"):
                send(**link, username="Nobody")
            self.assertEqual(self.app.db.settings()["chesscom_user"], "")
            self.assertEqual(send(**link, username="Me")["imported"], 1)
            self.assertEqual(self.app.db.settings()["chesscom_user"], "Me")
            self.assertEqual(send(**link)["duplicates"], 1)
        pages = iter([{"archives": [importers.CHESSCOM + "x"]}, {"games": [listed]}])
        records = importers.from_chesscom("me", 5, lambda *_: json.dumps(next(pages)).encode())
        self.assertEqual(self.app.db.add_games(records)[:2], ([], 1))
        self.assertEqual(self.add(pgn(extra='[Link "https://www.chess.com/game/19"]\n'))["duplicates"], 1)

    def test_old_short_links_are_converted(self):
        db = self.app.db
        ids = self.add("".join(pgn(date=f"2024.05.0{n}", extra=f'[Link "https://www.chess.com/game/{n}"]\n')
                               for n in (1, 2)))["ids"]
        db.con.execute("UPDATE games SET url='https://www.chess.com/game/1', dedupe='https://www.chess.com/game/1' "
                       "WHERE id=?", (ids[0],))
        db.con.execute("INSERT INTO games (dedupe, url, source, white, black, result, pgn) SELECT "
                       "'https://www.chess.com/game/2', 'https://www.chess.com/game/2', source, white, black, result, pgn "
                       "FROM games WHERE id=?", (ids[1],))
        again = DB(self.path)
        self.addCleanup(again.close)
        self.assertEqual([r["url"].removeprefix("https://www.chess.com/game/") for r in
                          again.all("SELECT url FROM games ORDER BY id")], ["live/1", "live/2", "2"])

    def test_lichess(self):
        text = pgn(extra='[Site "https://lichess.org/abcdefgh"]\n[Variant "Standard"]\n')
        rec = importers.from_lichess("me", 5, lambda url, *_: text.encode())
        self.assertEqual((rec[0]["url"], rec[0]["source"]), ("https://lichess.org/abcdefgh", "lichess"))

    def test_network_errors(self):
        def http_error(code):
            return urllib.error.HTTPError("u", code, "x", {}, io.BytesIO())
        with mock.patch("urllib.request.urlopen", side_effect=http_error(404)):
            with self.assertRaises(UserError) as e:
                importers.from_chesscom("nobody", 5)
            self.assertEqual(e.exception.status, 404)
        with mock.patch("urllib.request.urlopen", side_effect=urllib.error.URLError("down")):
            with self.assertRaisesRegex(UserError, "internet"):
                importers.from_lichess("me", 5)
        with mock.patch("urllib.request.urlopen", side_effect=http_error(429)), mock.patch("time.sleep") as sleep:
            with self.assertRaisesRegex(UserError, "limiting"):
                importers.from_chesscom("me", 5)
            self.assertEqual(sleep.call_count, 1)
        with self.assertRaises(UserError):
            importers.from_chesscom("../x", 5)


class JobTests(Base):
    def test_bad_game_does_not_stop_queue(self):
        self.app.start()
        with self.assertLogs("coach.jobs"):
            self.add(pgn(black="Crash", date="2024.07.01") + pgn())
            self.wait()
        bad, good = self.app.db.games(10, 0)["games"]
        self.assertEqual((bad["status"], good["status"], good["progress"]), ("error", "done", 1.0))
        self.assertIn("engine died", bad["error"])
        with self.assertLogs("coach.jobs"):
            self.assertEqual(self.app.worker.enqueue(), 1)       # "all" retries the failed one only
            self.wait()

    def test_restart_requeues(self):
        self.app.start()
        self.fakes.gate.clear()
        gid = self.add(PGN)["ids"][0]
        self.until(lambda: self.app.worker.status()["running"] == gid)
        self.app.worker.stop()
        self.assertEqual(self.app.db.game(gid)["status"], "queued")
        self.app.db.con.execute("UPDATE games SET status='analyzing'")       # as after a crash
        self.fakes.gate.set()
        app = self.make_app()
        app.start()
        self.wait(app)
        self.assertEqual(app.db.game(gid)["status"], "done")

    def test_delete_while_running(self):
        self.app.start()
        self.fakes.gate.clear()
        gid = self.add(PGN)["ids"][0]
        self.until(lambda: self.app.worker.status()["running"] == gid)
        self.app.call("DELETE", f"/api/games/{gid}", {}, {})
        self.wait()
        self.assertEqual(self.app.db.one("SELECT COUNT(*) n FROM analyses")["n"], 0)

    def test_order_and_reanalysis(self):
        self.app.db.set_settings({"auto_analyze": False})
        ids = self.add(pgn("Me", "a", date="2024.01.01") + pgn("me", "b", date="2024.02.01")
                       + pgn("ME", "c", date="2024.03.01"))["ids"]
        self.assertEqual(self.app.worker.enqueue(), 3)
        self.app.worker.enqueue([ids[0]])                    # asked for explicitly: goes first
        self.app.start()
        self.wait()
        self.assertEqual(self.fakes.seen, ["Me", "ME", "me"])
        self.assertEqual(self.app.worker.enqueue(), 0)
        self.assertEqual(self.app.worker.enqueue([ids[0], 999]), 1)
        self.wait()


class StatsAndTrainingTests(Base):
    def test_no_games(self):
        s = stats.compute(self.app.db)
        self.assertEqual((s["games"], s["accuracy"], s["themes"], s["time_trouble"]), (0, None, [], None))
        self.assertEqual(training.next_card(self.app.db), {"card": None})

    def analysed(self):
        self.app.start()
        self.add(PGN + pgn("Rival", "Me", "1-0", "1. d4 d5 2. c4 e6 3. Nc3 Nf6"))
        self.wait()
        return stats.compute(self.app.db)

    def test_stats_are_user_side_only(self):
        s = self.analysed()      # plies 3 and 6 are blunders in both games; the user's are 3 as White, 6 as Black
        self.assertEqual((s["games"], s["analyzed"], s["moves"], s["accuracy"]), (2, 2, 6, 75.0))
        self.assertEqual(s["record"], {"win": 1, "loss": 1, "draw": 0})
        self.assertEqual((s["themes"][0]["id"], s["themes"][0]["count"], s["themes"][0]["avg_loss"]),
                         ("hung_piece", 2, 25.0))
        self.assertEqual(s["phases"]["opening"], {"moves": 6, "mistakes": 2, "avg_loss": 8.33})
        self.assertEqual(s["time_trouble"], {"low": {"moves": 1, "mistakes": 0}, "normal": {"moves": 2, "mistakes": 1}})
        by_name = {o["name"]: o for o in s["openings"]}
        self.assertEqual(by_name["Italian Game"]["first_mistake"]["san"], "Nf3")
        self.assertEqual(by_name["Italian Game"]["score"], 1.0)

    def test_training(self):
        self.analysed()
        db = self.app.db
        self.assertEqual(training.next_card(db)["card"]["due_count"], 2)
        self.assertEqual(training.next_card(db, "missed_fork"), {"card": None})
        card = db.one("SELECT * FROM cards WHERE played_san='Nf3'")
        now = time.time()

        def ans(uci, t):
            return training.answer(db, card["id"], uci, self.app.explain, t)

        def due():
            return db.one("SELECT due FROM cards WHERE id=?", (card["id"],))["due"]
        wrong = ans("d2d4", now)
        self.assertEqual((wrong["correct"], wrong["accepted"], wrong["original"]["san"]), (False, False, "Nf3"))
        self.assertFalse(ans("g1f3", now)["accepted"])                   # the mistake from the game
        self.assertEqual(ans("a2a3", now + 5)["due"], wrong["due"])      # copying the answer earns nothing
        ok = ans("h2h3", now + 700)
        self.assertEqual((ok["correct"], ok["accepted"]), (False, True))
        self.assertAlmostEqual(due(), now + 700 + 86400, delta=1)
        t = due() + 1
        ans("a2a3", t)
        self.assertAlmostEqual(due(), t + 3 * 86400, delta=1)
        before = due()
        self.app.worker.enqueue([card["game_id"]])                      # a new analysis keeps the schedule
        self.wait()
        self.assertEqual(due(), before)
        with self.assertRaises(UserError):
            ans("e1e8", t)
        with self.assertRaises(UserError):
            training.next_card(db, "nonsense")


class OpeningTests(unittest.TestCase):
    def test_transposition(self):
        board = chess.Board()
        moves = [board.push_san(s) for s in "c4 e6 Nc3 Nf6 d4 d5".split()]
        name = book().classify(chess.Board(), moves)[0].name
        self.assertTrue(name.startswith("Queen's Gambit Declined"), name)
        self.assertEqual(book().classify(chess.Board("4k3/8/8/8/8/8/4P3/4K3 w - - 0 1"), []), (None, []))

    def test_curated_names_exist(self):
        for name in [*POPULAR, *ABOUT]:
            self.assertIsNotNone(book().find(name), name)

    def test_search(self):
        b = book()
        self.assertEqual(b.search()[0]["name"], "Italian Game")
        self.assertEqual(b.search("sicilian defence")[0]["name"], "Sicilian Defense")
        self.assertEqual(b.search("grunfeld")[0]["name"], "Grünfeld Defense")
        self.assertEqual(b.search("1.e4 c6")[0]["name"], "Caro-Kann Defense")
        self.assertEqual(b.search("C50", "white")[0]["eco"], "C50")
        self.assertEqual(b.search("zzzz"), [])
        rare = b.find("Grob Opening")
        self.assertIn(rare.id, [o["id"] for o in b.search(played={rare.id: 2})])
        self.assertLessEqual(len(b.search("sicilian")), 60)

    def test_colors(self):
        for name, color in {"Sicilian Defense": "black", "Italian Game": "white", "Englund Gambit": "black",
                            "Queen's Gambit Declined": "black", "King's Gambit Accepted": "white",
                            "Indian Defense: London System": "white", "Vienna Gambit, with Max Lange Defense": "white",
                            "Italian Game: Two Knights Defense": "black"}.items():
            self.assertEqual(chosen_by(name), color, name)

    def test_details(self):
        b = book()
        for o in b.openings[::25]:
            d = b.detail(o.id)
            self.assertEqual([m["san"] for m in d["moves"]], o.san)
            self.assertTrue(d["about"] and all(m["idea"].endswith(".") for m in d["moves"]))
            for c in d["continuations"]:
                self.assertIn(c["id"], b.by_id)

    def test_ideas(self):
        def idea(line):
            board = chess.Board()
            *before, last = line.split()
            for s in before:
                board.push_san(s)
            return move_idea(board, board.parse_san(last))
        for line, words in {
            "e4 e5 Nf3": ["Develops the knight", "attacks the undefended pawn on e5"],
            "e4 e5 Nf3 Nf6": ["counter-attack"],
            "d4 d5 c4": ["gambit", "challenges the pawn on d5"],
            "e4 e5 Nf3 Nc6 Bc4 Bc5 O-O": ["Castles kingside"],
            "d4 Nf6 c4 e6 Nc3 Bb4": ["pins the knight on c3"],
            "e4 e5 Bc4 Nc6 Qh5": ["threatens checkmate on f7"],
            "e4 e5 Bc4 Nc6 Qh5 Nf6 Qxf7#": ["checkmate"],
            "e4 d5 exd5 Qxd5": ["Recaptures"],
            "e4 e5 Nf3 Nc6 Bc4 Nf6 Ng5 d5 exd5 Nxd5 Nxf7": ["Gives up the knight"],
            "e4 g6": ["g7", "long diagonal"],
        }.items():
            for w in words:
                self.assertIn(w, idea(line), line)
        self.assertNotIn("gambit", idea("e4"))


class HttpTests(Base):
    def setUp(self):
        super().setUp()
        self.server = Server(self.app, 0, self.web)
        self.port = self.server.server_address[1]
        self.app.start()
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)

    def req(self, method, path, body=None, headers=None):
        con = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        try:
            con.request(method, path, body if body is None or isinstance(body, (bytes, str)) else json.dumps(body),
                        headers or {})
            r = con.getresponse()
            data = r.read()
            js = r.headers["Content-Type"].startswith("application/json")
            return r.status, json.loads(data) if js else data, r.headers
        finally:
            con.close()

    def test_static(self):
        status, data, h = self.req("GET", "/")
        self.assertEqual((status, data, h["Cache-Control"]), (200, b"<h1>hi</h1>", "no-store"))
        self.assertTrue(self.req("GET", "/static/app.js")[2]["Content-Type"].startswith("text/javascript"))
        for path in ("/static/../secret.txt", "/static/%2e%2e/secret.txt", "/static/..%2fsecret.txt",
                     "/static//etc/passwd", "/static/", "/static/%00", "/nope", "/pieces/xK.svg"):
            self.assertEqual(self.req("GET", path)[0], 404, path)
        status, data, h = self.req("GET", "/pieces/wK.svg")
        self.assertIn(b"white-king", data)
        self.assertTrue(h["Content-Type"].startswith("image/svg+xml"))
        self.assertIn(b"black-king", self.req("GET", "/pieces/bK.svg")[1])

    def test_foreign_requests(self):
        ok = f"http://127.0.0.1:{self.port}"
        self.assertEqual(self.req("POST", "/api/settings", {}, {"Origin": ok})[0], 200)
        self.assertEqual(self.req("POST", "/api/settings", {}, {"Origin": "https://evil.example"})[0], 403)
        self.assertEqual(self.req("POST", "/api/settings", {}, {"Origin": "null"})[0], 403)
        self.assertEqual(self.req("GET", "/api/games", None, {"Host": "evil.example"})[0], 403)

    def test_bad_input(self):
        start = chess.STARTING_FEN
        for method, path, body, want in [
            ("POST", "/api/settings", "{", 400), ("POST", "/api/settings", "[]", 400),
            ("POST", "/api/settings", {"depth": 99}, 400), ("POST", "/api/settings", {"depth": True}, 400),
            ("POST", "/api/settings", {"nope": 1}, 400), ("POST", "/api/import", {"source": "x"}, 400),
            ("POST", "/api/import", {"source": "chesscom", "username": "a b", "max": 5}, 400),
            ("POST", "/api/import", {"source": "pgn"}, 400), ("POST", "/api/analyze", {}, 400),
            ("POST", "/api/analyze", {"ids": ["x"]}, 400), ("POST", "/api/explain", {"fen": "x", "uci": "e2e4"}, 400),
            ("POST", "/api/explain", {"fen": "8/8/8/8/8/8/8/8 w - - 0 1", "uci": "e2e4"}, 400),
            ("POST", "/api/explain", {"fen": start, "uci": "e2e5"}, 400), ("POST", "/api/explain", {"fen": start}, 400),
            ("POST", "/api/training/answer", {"id": 1, "uci": "e2e4"}, 404), ("GET", "/api/games?limit=x", None, 400),
            ("GET", "/api/games/7", None, 404), ("DELETE", "/api/games/7", None, 404), ("GET", "/api/nope", None, 404),
            ("PUT", "/api/games", None, 405), ("GET", "/api/openings?color=red", None, 400),
            ("GET", "/api/openings/0123456789", None, 404),
        ]:
            status, data, _ = self.req(method, path, body)
            self.assertEqual(status, want, (path, body, data))
            self.assertIn("error", data)
        status, _, _ = self.req("POST", "/api/import", None, {"Content-Length": str(10**9)})
        self.assertEqual(status, 413)

    def test_no_internals_in_errors(self):
        self.app._explain = mock.Mock(side_effect=RuntimeError("/home/secret/path"))
        with self.assertLogs("coach.server"):
            status, data, _ = self.req("POST", "/api/explain", {"fen": chess.STARTING_FEN, "uci": "e2e4"})
        self.assertEqual(status, 500)
        self.assertNotIn("secret", data["error"])

    def test_whole_flow(self):
        status, r, _ = self.req("POST", "/api/import", {"source": "pgn", "pgn": PGN, "username": "ME"})
        self.assertEqual((status, r["imported"]), (200, 1))
        self.wait()
        self.assertEqual(self.req("GET", "/api/games?limit=5&offset=0")[1]["total"], 1)
        g = self.req("GET", f"/api/games/{r['ids'][0]}")[1]
        self.assertEqual((g["game"]["status"], len(g["moves"]), g["start_fen"]), ("done", 6, chess.STARTING_FEN))
        self.assertEqual(g["moves"][0]["san"], "e4")
        self.assertEqual(self.req("GET", "/api/stats")[1]["analyzed"], 1)
        card = self.req("GET", "/api/training/next?theme=")[1]["card"]
        self.assertTrue(self.req("POST", "/api/training/answer", {"id": card["id"], "uci": "a2a3"})[1]["correct"])
        legal = self.req("POST", "/api/legal", {"fen": chess.STARTING_FEN})[1]
        self.assertEqual((len(legal["moves"]), legal["over"]), (20, None))
        mate = "rnb1kbnr/pppp1ppp/8/4p3/6Pq/5P2/PPPPP2P/RNBQKBNR w KQkq - 1 3"
        self.assertEqual(self.req("POST", "/api/legal", {"fen": mate})[1],
                         {"moves": [], "check": True, "over": "checkmate"})
        italian = self.req("GET", "/api/openings?q=italian%20game")[1]["openings"][0]
        self.assertEqual((italian["name"], italian["played"]), ("Italian Game", 1))
        self.assertEqual(self.req("GET", f"/api/openings/{italian['id']}")[1]["color"], "white")
        self.assertEqual(self.req("GET", f"/api/openings/{italian['id']}/stats")[1],
                         {"games": 1, "win": 1, "draw": 0, "loss": 0})
        self.assertEqual(self.req("DELETE", f"/api/games/{r['ids'][0]}")[0], 200)
        self.assertEqual(self.req("GET", "/api/training/next")[1], {"card": None})


if __name__ == "__main__":
    unittest.main()
