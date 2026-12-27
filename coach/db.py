"""SQLite storage. One connection guarded by a lock: simple and safe with the threaded server and the worker."""
import json
import os
import sqlite3
import threading
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

import chess

ROOT = Path(__file__).resolve().parent.parent
MISTAKES = ("inaccuracy", "mistake", "blunder", "miss")
CARD_CLASSES = ("mistake", "blunder", "miss")
DEFAULTS = {"chesscom_user": "", "lichess_user": "", "depth": 16, "auto_analyze": True}

SCHEMA = """
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS games (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  dedupe TEXT NOT NULL UNIQUE,
  source TEXT NOT NULL, url TEXT, white TEXT NOT NULL, black TEXT NOT NULL,
  white_elo INTEGER, black_elo INTEGER, result TEXT NOT NULL,
  date TEXT, played_at REAL NOT NULL DEFAULT 0, time_class TEXT, time_control TEXT,
  opening TEXT, eco TEXT, opening_path TEXT NOT NULL DEFAULT '[]',
  user_color TEXT, pgn TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'new', error TEXT, priority INTEGER NOT NULL DEFAULT 0, queued_at REAL,
  summary TEXT);
CREATE INDEX IF NOT EXISTS games_order ON games (played_at DESC, id DESC);
CREATE INDEX IF NOT EXISTS games_status ON games (status);
CREATE TABLE IF NOT EXISTS analyses (
  game_id INTEGER PRIMARY KEY REFERENCES games(id) ON DELETE CASCADE,
  json TEXT NOT NULL, digest TEXT, created_at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS cards (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  game_id INTEGER NOT NULL REFERENCES games(id) ON DELETE CASCADE,
  ply INTEGER NOT NULL, fen TEXT NOT NULL, position TEXT NOT NULL, color TEXT NOT NULL, theme TEXT NOT NULL,
  played_san TEXT NOT NULL, win_loss REAL NOT NULL,
  reps INTEGER NOT NULL DEFAULT 0, ease REAL NOT NULL DEFAULT 2.5, interval REAL NOT NULL DEFAULT 0,
  due REAL NOT NULL DEFAULT 0, seen INTEGER NOT NULL DEFAULT 0, lapses INTEGER NOT NULL DEFAULT 0,
  UNIQUE (game_id, ply));
CREATE INDEX IF NOT EXISTS cards_due ON cards (due);
"""

GAME_COLUMNS = ("id, source, url, white, black, white_elo, black_elo, result, date, time_class, opening, eco, "
                "user_color, status, error, summary")


class UserError(Exception):
    """A problem to show to the user as is, with the HTTP status to use."""

    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


def default_path():
    return Path(os.environ.get("COACH_DB") or ROOT / "data" / "coach.db")


def iso(ts):
    return datetime.fromtimestamp(ts, timezone.utc).isoformat(timespec="seconds")


def position_key(fen):
    """Position without the move counters, so transpositions compare equal."""
    return chess.Board(fen).epd()


def user_result(result, color):
    if color is None or result not in ("1-0", "0-1", "1/2-1/2"):
        return None
    if result == "1/2-1/2":
        return "draw"
    return "win" if (result == "1-0") == (color == "white") else "loss"


def base_time(time_control):
    """Starting time in seconds of a live game ("180+2" -> 180); None for daily or unknown."""
    try:
        base = float((time_control or "").split("+")[0])
    except ValueError:
        return None
    return base if base > 0 else None


def primary_theme(move):
    themes = (move.get("explanation") or {}).get("themes") or []
    return themes[0] if themes else "positional"


def make_digest(analysis, color, time_control):
    """What statistics need from one game, user's side only, so they never have to load whole analyses."""
    base = base_time(time_control)
    phases = {p: [0, 0, 0.0] for p in ("opening", "middlegame", "endgame")}   # moves, mistakes, loss
    times = {"low": [0, 0], "normal": [0, 0]}
    mistakes = []
    count = 0
    for m in analysis["moves"]:
        if m["color"] != color:
            continue
        count += 1
        bad = m["class"] in MISTAKES
        loss = m.get("win_loss") or 0.0
        ph = phases[m["phase"]]
        ph[0] += 1
        ph[1] += bad
        ph[2] += loss
        if base and m.get("clock") is not None:
            t = times["low" if m["clock"] < 0.1 * base else "normal"]
            t[0] += 1
            t[1] += bad
        if bad:
            mistakes.append({
                "ply": m["ply"], "class": m["class"], "theme": primary_theme(m), "phase": m["phase"],
                "san": m["san"], "best_san": m["best"]["san"], "win_loss": loss, "fen_before": m["fen_before"],
                "headline": (m.get("explanation") or {}).get("headline") or ""})
    return {"moves": count, "accuracy": analysis["accuracy"].get(color), "phases": phases,
            "time": times if times["low"][0] + times["normal"][0] else None, "mistakes": mistakes}


def make_summary(analysis, color):
    counts = analysis["counts"].get(color, {})
    return {"accuracy": analysis["accuracy"].get(color), **{c: counts.get(c, 0) for c in MISTAKES}}


class DB:
    def __init__(self, path=None):
        self.path = Path(path or default_path())
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.lock = threading.RLock()
        self._depth = 0
        self.con = sqlite3.connect(self.path, check_same_thread=False, isolation_level=None)
        self.con.row_factory = sqlite3.Row
        self.con.execute("PRAGMA journal_mode=WAL")
        self.con.execute("PRAGMA synchronous=NORMAL")
        self.con.execute("PRAGMA foreign_keys=ON")
        self.con.executescript(SCHEMA)
        # Pasted games used to keep the short link form. A game that is also there under the usual one stays as it is.
        self.con.execute("UPDATE OR IGNORE games SET url=replace(url, '/game/', '/game/live/'), "
                         "dedupe=replace(url, '/game/', '/game/live/') "
                         "WHERE dedupe=url AND url GLOB 'https://www.chess.com/game/[0-9]*'")

    def close(self):
        with self.lock:
            self.con.close()

    @contextmanager
    def tx(self):
        """Exclusive transaction; nested use joins the outer one."""
        with self.lock:
            outer = self._depth == 0
            if outer:
                self.con.execute("BEGIN IMMEDIATE")
            self._depth += 1
            try:
                yield self.con
            except BaseException:
                if outer:
                    self.con.execute("ROLLBACK")
                raise
            else:
                if outer:
                    self.con.execute("COMMIT")
            finally:
                self._depth -= 1

    def all(self, sql, args=()):
        with self.lock:
            return self.con.execute(sql, args).fetchall()

    def one(self, sql, args=()):
        with self.lock:
            return self.con.execute(sql, args).fetchone()

    # settings
    def _setting(self, key, default=None):
        row = self.one("SELECT value FROM settings WHERE key=?", (key,))
        return json.loads(row["value"]) if row else default

    def settings(self):
        return {k: self._setting(k, v) for k, v in DEFAULTS.items()}

    def set_settings(self, values):
        with self.tx() as con:
            for k, v in values.items():
                con.execute("INSERT INTO settings VALUES (?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                            (k, json.dumps(v)))

    def known_names(self):
        """The user's own account names, lower case."""
        names = (self._setting(k) for k in ("chesscom_user", "lichess_user", "pgn_user"))
        return {n.lower() for n in names if n}

    # games
    @staticmethod
    def _game(row, progress=None):
        g = {k: row[k] for k in row.keys()}
        g["summary"] = json.loads(g["summary"]) if g["summary"] else None
        g["user_result"] = user_result(g["result"], g["user_color"])
        running = progress and progress[0] == g["id"]
        g["progress"] = 1.0 if g["status"] == "done" else progress[1] if running else 0.0
        return g

    def add_games(self, records):
        """records: dicts of column values. Returns (new ids, number of duplicates, ids whose user side changed).

        Explanations address the user as "you", so a changed side makes a stored analysis worthless."""
        ids, duplicates, changed = [], 0, []
        with self.tx() as con:
            for r in records:
                old = con.execute("SELECT id, user_color FROM games WHERE dedupe=?", (r["dedupe"],)).fetchone()
                if old:
                    duplicates += 1
                    if r["user_color"] and r["user_color"] != old["user_color"]:
                        # a running analysis notices the change itself, see save_analysis
                        con.execute("UPDATE games SET user_color=?, summary=NULL, error=NULL, status=CASE WHEN status "
                                    "IN ('analyzing','queued') THEN status ELSE 'new' END WHERE id=?",
                                    (r["user_color"], old["id"]))
                        con.execute("DELETE FROM analyses WHERE game_id=?", (old["id"],))
                        con.execute("DELETE FROM cards WHERE game_id=?", (old["id"],))
                        changed.append(old["id"])
                    continue
                cols = list(r)
                cur = con.execute(f"INSERT INTO games ({','.join(cols)}) VALUES ({','.join('?' * len(cols))})",
                                  [r[c] for c in cols])
                ids.append(cur.lastrowid)
        return ids, duplicates, changed

    def games(self, limit, offset, progress=None):
        with self.lock:
            total = self.one("SELECT COUNT(*) n FROM games")["n"]
            rows = self.all(f"SELECT {GAME_COLUMNS} FROM games ORDER BY played_at DESC, id DESC LIMIT ? OFFSET ?",
                            (limit, offset))
        return {"total": total, "games": [self._game(r, progress) for r in rows]}

    def game(self, gid, progress=None):
        row = self.one(f"SELECT {GAME_COLUMNS} FROM games WHERE id=?", (gid,))
        return self._game(row, progress) if row else None

    def pgn(self, gid):
        row = self.one("SELECT pgn FROM games WHERE id=?", (gid,))
        return row["pgn"] if row else None

    def analysis(self, gid):
        row = self.one("SELECT json FROM analyses WHERE game_id=?", (gid,))
        return json.loads(row["json"]) if row else None

    def delete_game(self, gid):
        with self.tx() as con:
            return con.execute("DELETE FROM games WHERE id=?", (gid,)).rowcount > 0

    # analyses
    def save_analysis(self, gid, analysis, user_color):
        """Store the result and everything derived from it. user_color: the side it was written for.

        False if the game was deleted meanwhile, or the user's side changed (then it is queued again)."""
        with self.tx() as con:
            game = con.execute("SELECT user_color FROM games WHERE id=?", (gid,)).fetchone()
            if game is None:
                return False
            if game["user_color"] != user_color:
                con.execute("UPDATE games SET status='queued' WHERE id=?", (gid,))
                return False
            con.execute("INSERT INTO analyses (game_id, json, created_at) VALUES (?,?,?) ON CONFLICT(game_id) DO "
                        "UPDATE SET json=excluded.json, created_at=excluded.created_at",
                        (gid, json.dumps(analysis, separators=(",", ":")), time.time()))
            self._refresh_user_side(gid, analysis)
            con.execute("UPDATE games SET status='done', error=NULL, priority=0 WHERE id=?", (gid,))
            return True

    def _refresh_user_side(self, gid, analysis):
        """Recompute summary, digest and training cards of a game (inside a transaction)."""
        with self.tx() as con:
            g = con.execute("SELECT user_color, time_control FROM games WHERE id=?", (gid,)).fetchone()
            color = g["user_color"]
            if not color:
                return
            con.execute("UPDATE games SET summary=? WHERE id=?", (json.dumps(make_summary(analysis, color)), gid))
            con.execute("UPDATE analyses SET digest=? WHERE game_id=?",
                        (json.dumps(make_digest(analysis, color, g["time_control"])), gid))
            keep = []
            for m in analysis["moves"]:
                if m["color"] != color or m["class"] not in CARD_CLASSES:
                    continue
                keep.append(m["ply"])
                # an existing card keeps its schedule
                con.execute(
                    "INSERT INTO cards (game_id, ply, fen, position, color, theme, played_san, win_loss) "
                    "VALUES (?,?,?,?,?,?,?,?) ON CONFLICT(game_id, ply) DO UPDATE SET theme=excluded.theme, "
                    "win_loss=excluded.win_loss",
                    (gid, m["ply"], m["fen_before"], position_key(m["fen_before"]), color, primary_theme(m),
                     m["san"], m.get("win_loss") or 0.0))
            marks = ",".join("?" * len(keep))
            con.execute(f"DELETE FROM cards WHERE game_id=? AND ply NOT IN ({marks})", (gid, *keep))
