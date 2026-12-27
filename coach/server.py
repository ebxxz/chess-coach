"""HTTP server: static files and the JSON API described in SPEC.md. Listens on 127.0.0.1 only."""
import json
import logging
import mimetypes
import os
import re
import threading
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

import chess
import chess.engine
import chess.pgn
import chess.svg

from . import importers, stats, training
from .db import DB, ROOT, UserError
from .human import LEVELS, Human
from .jobs import Worker
from . import testboard, traps
from .openings import book
from .themes import THEMES

log = logging.getLogger("coach.server")
WEB = ROOT / "web"
MAX_BODY = 16 * 1024 * 1024
MAX_IMPORT = 1000
TYPES = {".html": "text/html", ".js": "text/javascript", ".mjs": "text/javascript", ".css": "text/css",
         ".json": "application/json", ".svg": "image/svg+xml", ".webmanifest": "application/manifest+json"}
TEXT = ("text/", "application/json", "application/manifest+json", "image/svg+xml")
SVG = ('<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" viewBox="0 0 45 45">'
       "{}</svg>")


def _engine():
    from .engine import Engine
    return Engine()


def _engine_pool():
    from .engine import EnginePool
    return EnginePool()


def _analyze(*args, **kw):
    from .analyze import analyze_game
    return analyze_game(*args, **kw)


def _best(*args, **kw):
    from .analyze import best_move
    return best_move(*args, **kw)


def _explain(*args, **kw):
    from .analyze import explain_move
    return explain_move(*args, **kw)


# ---------------------------------------------------------------- input checks
def need(cond, message, status=400):
    if not cond:
        raise UserError(message, status)


def as_int(value, name, low, high):
    if isinstance(value, str) and re.fullmatch(r"-?\d{1,12}", value):
        value = int(value)
    need(isinstance(value, int) and not isinstance(value, bool) and low <= value <= high,
         f"“{name}” must be a whole number from {low} to {high}.")
    return value


def as_str(value, name, max_len=200):
    need(isinstance(value, str) and len(value) <= max_len, f"“{name}” must be text of at most {max_len} characters.")
    return value


def as_board(fen):
    try:
        board = chess.Board(as_str(fen, "fen"))
    except ValueError:
        raise UserError("This is not a valid position (FEN).") from None
    need(board.is_valid(), "This position is not possible in chess.")     # the engine may crash on such input
    return board


def as_game(moves):
    """The board after a list of moves in UCI notation, with its history."""
    need(isinstance(moves, list) and len(moves) <= 600, "“moves” must be a list of at most 600 moves.")
    board = chess.Board()
    for uci in moves:
        try:
            board.push(board.parse_uci(as_str(uci, "moves", 5)))
        except ValueError:
            raise UserError("The game contains a move that is not possible.") from None
    return board


def as_level(level):
    need(isinstance(level, int) and not isinstance(level, bool) and level in LEVELS,
         "“level” must be one of " + ", ".join(map(str, LEVELS)) + ".")
    return level


def as_reader(side):
    """Whom the explanation addresses as "you"; without a side, the player to move."""
    need(side in (None, "white", "black"), "side must be white or black.")
    return {} if side is None else {"reader": side == "white"}


class App:
    """The application behind the HTTP layer. Engine functions can be replaced for tests."""

    def __init__(self, db=None, engine_factory=_engine, analyze=_analyze, explain=_explain,
                 pool_factory=None, best=_best, human=None):
        self.db = db or DB()
        self.engine_factory = engine_factory
        self._explain = explain
        self._best = best
        self.human = human or Human()
        self.engine = None                 # for interactive requests; the worker has its own
        self.engine_lock = threading.Lock()
        self.import_lock = threading.Lock()
        # Whole games are analysed on many positions at once; a replaced engine is used for both.
        pool_factory = pool_factory or (_engine_pool if engine_factory is _engine else engine_factory)
        self.worker = Worker(self.db, pool_factory, analyze)
        g = r"/api/games/(\d{1,12})"
        self.routes = [(method, re.compile(pattern), fn) for method, pattern, fn in [
            ("GET", "/api/themes", lambda q, b: THEMES),
            ("GET", "/api/settings", lambda q, b: self.db.settings()),
            ("POST", "/api/settings", self.save_settings),
            ("POST", "/api/import", self.import_games),
            ("GET", "/api/games", self.games),
            ("GET", g, self.game),
            ("DELETE", g, self.delete_game),
            ("POST", "/api/analyze", self.analyze),
            ("GET", "/api/jobs", lambda q, b: self.worker.status()),
            ("POST", "/api/explain", self.explain_request),
            ("POST", "/api/legal", self.legal),
            ("GET", "/api/stats", lambda q, b: stats.compute(self.db)),
            ("GET", "/api/training/next", lambda q, b: training.next_card(self.db, q.get("theme") or None)),
            ("POST", "/api/training/answer", self.answer),
            ("GET", "/api/openings", self.openings),
            ("POST", "/api/best", self.best),
            ("POST", "/api/line", self.line),
            ("GET", "/api/levels", lambda q, b: {"levels": LEVELS}),
            ("POST", "/api/reply", self.reply),
            ("POST", "/api/play/save", self.save_play),
            ("GET", "/api/traps", lambda q, b: {"traps": traps.listing(self.db)}),
            ("GET", "/api/traps/([a-z-]{1,40})", self.trap),
            ("GET", "/api/openings/([0-9a-f]{10})", self.opening),
            ("GET", "/api/openings/([0-9a-f]{10})/stats", self.opening_stats),
        ]]

    def start(self):
        self.worker.start()
        threading.Thread(target=book, daemon=True).start()     # load the opening book ahead of the first request

    def close(self):
        self.worker.stop()
        engine, self.engine = self.engine, None
        if engine is not None:
            engine.close()
        self.human.close()
        self.db.close()

    def call(self, method, path, query, body):
        allowed = set()
        for m, pattern, fn in self.routes:
            match = pattern.fullmatch(path)
            if match:
                if m == method:
                    return fn(query, body, *match.groups())
                allowed.add(m)
        raise UserError("Method not allowed.", 405) if allowed else UserError("Not found.", 404)

    def explain(self, fen, uci, side=None):
        board = as_board(fen)
        uci = as_str(uci, "uci", 5)
        try:
            legal = chess.Move.from_uci(uci) in board.legal_moves
        except ValueError:
            legal = False
        need(legal, "That move is not legal in this position.")
        return self._ask(self._explain, board.fen(), uci, **as_reader(side))

    def _ask(self, fn, *args, **kw):
        """Run an engine question on the interactive engine."""
        with self.engine_lock:
            if self.engine is None:
                self.engine = self.engine_factory()
            engine = self.engine
        return self._guard(fn, *args, engine, **kw)

    @staticmethod
    def _guard(fn, *args, **kw):
        try:
            return fn(*args, **kw)
        except ValueError as e:
            raise UserError(str(e)) from None
        except (chess.engine.EngineError, OSError):
            log.exception("engine")
            raise UserError("The chess engine (engine/stockfish) does not work. Details are in the terminal.",
                            503) from None

    # --- handlers: (query, body, *path groups) -> JSON value
    def save_settings(self, q, b):
        checks = {
            "chesscom_user": lambda v: importers.check_username(v) if as_str(v, "chesscom_user").strip() else "",
            "lichess_user": lambda v: importers.check_username(v) if as_str(v, "lichess_user").strip() else "",
            "depth": lambda v: as_int(v, "depth", 6, 30),
            "auto_analyze": lambda v: v if isinstance(v, bool) else need(False, "“auto_analyze” must be true or false.")}
        unknown = set(b) - set(checks)
        need(not unknown, f"Unknown setting: {', '.join(sorted(unknown))}.")
        self.db.set_settings({k: checks[k](v) for k, v in b.items()})
        return self.db.settings()

    def import_games(self, q, b):
        source = b.get("source")
        need(source in ("chesscom", "chesscom_link", "lichess", "pgn"),
             "“source” must be chesscom, chesscom_link, lichess or pgn.")
        need(self.import_lock.acquire(blocking=False), "Another import is still running.", 409)
        try:
            skipped = 0
            if source == "pgn":
                name = as_str(b.get("username") or "", "username", 100).strip()
                text = as_str(b.get("pgn"), "pgn", MAX_BODY)
                records, skipped = importers.from_pgn(text, {name.lower()} if name else self.db.known_names())
                remember = {"pgn_user": name} if name else {}
            elif source == "chesscom_link":
                name = as_str(b.get("username") or "", "username", 100).strip()
                name = importers.check_username(name) if name else ""
                record = importers.from_chesscom_link(as_str(b.get("url"), "url", 500),
                                                      {name.lower()} if name else self.db.known_names())
                need(not name or record["user_color"], f"{name} did not play in this game. It was "
                     f"{record['white']} against {record['black']}. Leave the name empty to import it anyway.")
                records, remember = [record], {"chesscom_user": name} if name else {}
            else:
                name = importers.check_username(as_str(b.get("username"), "username"))
                limit = as_int(b.get("max", 50), "max", 1, MAX_IMPORT)
                records = (importers.from_chesscom if source == "chesscom" else importers.from_lichess)(name, limit)
                remember = {f"{source}_user": name}
            ids, duplicates, changed = self.db.add_games(records)
            self.db.set_settings(remember)
        finally:
            self.import_lock.release()
        if (ids or changed) and self.db.settings()["auto_analyze"]:
            self.worker.enqueue_new(ids + changed)
        return {"imported": len(ids), "duplicates": duplicates, "ids": ids, "skipped": skipped}

    def games(self, q, b):
        return self.db.games(as_int(q.get("limit", 50), "limit", 1, 1000),
                             as_int(q.get("offset", 0), "offset", 0, 10**9), self.worker.current)

    def game(self, q, b, gid):
        gid = int(gid)
        game = self.db.game(gid, self.worker.current)
        need(game, "This game does not exist.", 404)
        parsed = next(importers.read_games(self.db.pgn(gid)))
        board = parsed.board()
        start, moves = board.fen(), []
        for i, move in enumerate(parsed.mainline_moves(), 1):
            san = board.san(move)
            board.push(move)
            moves.append({"ply": i, "san": san, "uci": move.uci(), "fen": board.fen()})
        return {"game": game, "analysis": self.db.analysis(gid), "moves": moves, "start_fen": start}

    def delete_game(self, q, b, gid):
        need(self.db.delete_game(int(gid)), "This game does not exist.", 404)
        self.worker.cancel(int(gid))
        return {"deleted": int(gid)}

    def analyze(self, q, b):
        if b.get("all") is True:
            return {"queued": self.worker.enqueue()}
        ids = b.get("ids")
        need(isinstance(ids, list) and 0 < len(ids) <= 10000, "Give “ids” (a list of games) or “all”: true.")
        return {"queued": self.worker.enqueue([as_int(i, "ids", 1, 10**12) for i in ids])}

    def explain_request(self, q, b):
        return self.explain(b.get("fen"), b.get("uci"), b.get("side"))

    def best(self, q, b):
        board = as_board(b.get("fen"))
        need(any(board.legal_moves), "The game is over in this position.")
        return self._ask(self._best, board.fen(), **as_reader(b.get("side")))

    def reply(self, q, b):
        """The opponent's move, and what people of that level play in this position."""
        level, board = as_level(b.get("level")), as_game(b.get("moves"))
        need(any(board.legal_moves), "The game is over in this position.")
        move, source = self._guard(self.human.move, board, level)
        popular = [{"san": board.san(m), "share": round(p, 3)} for m, p in self.human.popular(board, level)[:4]] \
            if source == "people" else []
        san = board.san(move)
        board.push(move)
        return {"move": {"uci": move.uci(), "san": san, "fen": board.fen()}, "source": source, "popular": popular}

    def save_play(self, q, b):
        """Put a game against the built-in opponent among the user's games and analyse it."""
        level, board, side = as_level(b.get("level")), as_game(b.get("moves")), b.get("side")
        need(side in ("white", "black"), "side must be white or black.")
        need(len(board.move_stack) > 1, "Play a few moves first.")
        result = b.get("result", "*")
        need(result in ("1-0", "0-1", "1/2-1/2", "*"), "“result” is not a chess result.")
        game, now = chess.pgn.Game.from_board(board), datetime.now(timezone.utc)
        them = f"Opponent, level {level}" if level else "Stockfish"
        white, black = ("You", them) if side == "white" else (them, "You")
        game.headers.update({"Event": "Game against the coach", "Site": "Chess Coach", "Date": now.strftime("%Y.%m.%d"),
                             "UTCTime": now.strftime("%H:%M:%S"), "White": white, "Black": black, "Result": result})
        ids, _, _ = self.db.add_games([importers.make_record(game, "play", {"you"})])
        need(ids, "This game is saved already.", 409)
        self.worker.enqueue(ids)
        return {"id": ids[0]}

    def line(self, q, b):
        line = testboard.read_line(as_str(b.get("text", ""), "text", 4000))
        return {**line, **testboard.about(line["moves"])}

    def legal(self, q, b):
        board = as_board(b.get("fen"))
        moves = []
        for move in board.legal_moves:
            san = board.san(move)
            board.push(move)
            moves.append({"uci": move.uci(), "san": san, "fen": board.fen()})
            board.pop()
        over = ("checkmate" if board.is_checkmate() else "stalemate" if board.is_stalemate() else
                "draw" if board.is_insufficient_material() or board.is_seventyfive_moves() else None)
        return {"moves": moves, "check": board.is_check(), "over": over}

    def answer(self, q, b):
        return training.answer(self.db, as_int(b.get("id"), "id", 1, 10**12), b.get("uci"), self.explain)

    def openings(self, q, b):
        color = q.get("color") or None
        need(color in (None, "white", "black"), "“color” must be white or black.")
        return {"openings": book().search(as_str(q.get("q", ""), "q"), color, stats.openings_played(self.db))}

    def opening(self, q, b, oid):
        detail = book().detail(oid)
        need(detail, "This opening does not exist.", 404)
        return detail

    def trap(self, q, b, tid):
        detail = traps.detail(self.db, tid)
        need(detail, "This trap does not exist.", 404)
        return detail

    def opening_stats(self, q, b, oid):
        need(oid in book().by_id, "This opening does not exist.", 404)
        return stats.opening_record(self.db, oid)


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "chess-coach"
    sys_version = ""
    timeout = 60

    def log_message(self, fmt, *args):
        log.debug(fmt, *args)

    def send_error(self, code, message=None, explain=None):      # malformed requests: JSON instead of an HTML page
        self.close_connection = True
        self._send(code, "application/json", json.dumps({"error": message or "Bad request."}).encode())

    def _send(self, status, ctype, data):
        if ctype.startswith(TEXT):
            ctype += "; charset=utf-8"
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        if self.close_connection:
            self.send_header("Connection", "close")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)

    def _check_origin(self):
        """Only our own page may talk to us: blocks other websites and DNS rebinding."""
        port = self.server.server_address[1]
        hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}
        need(self.headers.get("Host", "").lower() in hosts, "Requests must be addressed to localhost.", 403)
        origin = self.headers.get("Origin")
        if self.command not in ("GET", "HEAD"):
            need(origin is None or origin.lower() in {f"http://{h}" for h in hosts}, "Foreign origin.", 403)

    def _body(self):
        need("Transfer-Encoding" not in self.headers, "Send a Content-Length.", 411)
        length = self.headers.get("Content-Length") or "0"
        need(length.isdigit(), "Bad Content-Length.")
        need(int(length) <= MAX_BODY, "The request is too large (16 MB at most).", 413)
        raw = self.rfile.read(int(length))
        self.body_read = True
        if self.command != "POST":
            return {}
        try:
            body = json.loads(raw or b"{}")
        except (ValueError, RecursionError):
            raise UserError("The request body is not valid JSON.") from None
        need(isinstance(body, dict), "The request body must be a JSON object.")
        return body

    def _static(self, path):
        if m := re.fullmatch(r"/pieces/([wb])([KQRBNP])\.svg", path):
            symbol = m[2] if m[1] == "w" else m[2].lower()
            return self._send(200, "image/svg+xml", SVG.format(chess.svg.PIECES[symbol]).encode())
        name = "index.html" if path == "/" else path.removeprefix("/static/") if path.startswith("/static/") else None
        need(name and "\0" not in name, "Not found.", 404)
        root = self.server.web.resolve()
        file = (root / name).resolve()
        need(file.is_relative_to(root) and file.is_file(), "Not found.", 404)
        ctype = TYPES.get(file.suffix.lower()) or mimetypes.guess_type(file.name)[0] or "application/octet-stream"
        self._send(200, ctype, file.read_bytes())

    def _handle(self):
        self.body_read = self.command in ("GET", "HEAD") and not self.headers.get("Content-Length")
        try:
            self._check_origin()
            body = self._body()
            url = urlsplit(self.path)
            path = unquote(url.path)
            if path.startswith("/api/"):
                query = {k: v[-1] for k, v in parse_qs(url.query).items()}
                method = "GET" if self.command == "HEAD" else self.command
                status, result = 200, self.server.app.call(method, path, query, body)
            else:
                need(self.command in ("GET", "HEAD"), "Method not allowed.", 405)
                return self._static(path)
        except UserError as e:
            status, result = e.status, {"error": str(e)}
        except (BrokenPipeError, ConnectionResetError, TimeoutError):
            self.close_connection = True
            return
        except Exception:
            log.exception("%s %s", self.command, self.path)
            status, result = 500, {"error": "Something went wrong inside the app. Details are in the terminal."}
        if not self.body_read:
            self.close_connection = True      # unread body bytes would be taken for the next request
        self._send(status, "application/json", json.dumps(result, ensure_ascii=False).encode())

    do_GET = do_HEAD = do_POST = do_DELETE = do_PUT = do_PATCH = do_OPTIONS = _handle


class Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = os.name != "nt"        # on Windows this would let two copies share the port

    def __init__(self, app, port=8137, web=WEB):
        self.app = app
        self.web = Path(web)
        super().__init__(("127.0.0.1", port), Handler)

    def handle_error(self, request, client_address):
        log.debug("connection problem", exc_info=True)       # browsers drop connections all the time
