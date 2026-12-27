"""Get games from chess.com, lichess or pasted PGN and turn them into database records."""
import hashlib
import http.client
import io
import json
import re
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone

import chess
import chess.pgn

from .db import UserError
from .openings import book

USER_AGENT = "chess-coach/0.1 (local personal tool)"
CHESSCOM = "https://api.chess.com/"
LICHESS_GAME = re.compile(r"https://lichess\.org/([A-Za-z0-9]{8})(?:[A-Za-z0-9]{4})?(?:/(?:white|black))?/?$")
CHESSCOM_GAME = re.compile(r"(?:https?://)?(?:www\.)?chess\.com/(?:[a-z-]+/)?game/(?:(live|daily)/)?(\d{1,20})(?:[/?#].*)?",
                           re.I)
# How chess.com's own pages write moves: two characters each, from and to square; "to" also covers promotions and drops.
MOVE_CODE = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789!?{~}(^)[_]@"
USERNAME = re.compile(r"[A-Za-z0-9_-]{2,30}")
MAX_PASTED_GAMES = 2000


def fetch(url, accept, not_found, service):
    """GET as bytes; network trouble becomes a UserError. One retry when rate limited."""
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": accept})
    for attempt in (0, 1):
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            e.close()
            if e.code in (404, 410):
                raise UserError(not_found, 404) from None
            if e.code == 429 and attempt == 0:
                wait = e.headers.get("Retry-After") or ""
                time.sleep(min(int(wait), 30) if wait.isdigit() else 5)
                continue
            if e.code == 429:
                raise UserError(f"{service} is limiting requests right now. Try again in a minute.", 502) from None
            raise UserError(f"{service} answered with an error ({e.code}). Try again later.", 502) from None
        except (http.client.HTTPException, OSError):
            raise UserError(f"Could not reach {service}. Check your internet connection.", 502) from None


class _MainlineBuilder(chess.pgn.GameBuilder):
    """Ignores side variations: errors inside them do not matter and they are never analysed."""

    def begin_variation(self):
        return chess.pgn.SKIP

    def end_variation(self):       # also called for skipped ones
        pass

    def handle_error(self, error):
        self.game.errors.append(error)   # reported by us, not logged


def read_games(text):
    # Games pasted one after the other often lack the blank line that separates them.
    text = re.sub(r'(?m)^([^\[\s].*)\n(?=\[\w+ ")', r"\1\n\n", text.replace("\r\n", "\n"))
    stream = io.StringIO(text)
    while True:
        try:
            game = chess.pgn.read_game(stream, Visitor=_MainlineBuilder)
        except ValueError:      # e.g. an unusable FEN header
            yield None
            continue
        if game is None:
            return
        yield game


def _int(value):
    return int(value) if value and value.isdigit() and int(value) else None


def _date(h):
    for key in ("UTCDate", "Date", "EndDate"):
        m = re.fullmatch(r"(\d{4})\.(\d\d)\.(\d\d)", h.get(key, ""))
        if m:
            try:
                return datetime(*map(int, m.groups()), tzinfo=timezone.utc)
            except ValueError:
                pass
    return None


def _time_class(h):
    m = re.search(r"\b(ultrabullet|bullet|blitz|rapid|classical|correspondence)\b", h.get("Event", ""), re.I)
    if m:
        return m[1].lower()
    tc = h.get("TimeControl", "")
    if "/" in tc and tc.startswith("1/"):
        return "daily"
    m = re.fullmatch(r"(\d+)(?:\+(\d+))?", tc)
    if not m:
        return None
    total = int(m[1]) + 40 * int(m[2] or 0)
    return "bullet" if total < 180 else "blitz" if total < 600 else "rapid" if total < 1800 else "classical"


def is_standard(h):
    return h.get("Variant", "Standard").lower() in ("standard", "chess", "from position", "normal", "")


def chesscom_url(kind, number):
    """The form the public game list uses, so that a game is recognised whichever way it comes in."""
    return f"https://www.chess.com/game/{(kind or 'live').lower()}/{number}"


def make_record(game, source, names, url=None, time_class=None, played_at=None):
    """Database columns for a parsed game, or None if there is nothing to analyse."""
    h = game.headers
    moves = list(game.mainline_moves())
    if not moves or game.errors or not is_standard(h) or not game.board().is_valid():
        return None
    if url is None:
        link, site = h.get("Link", ""), h.get("Site", "")
        if re.match(r"https://(www\.)?chess\.com/", link):
            url = link
        elif LICHESS_GAME.match(site):
            url = site
    if url and (m := LICHESS_GAME.match(url)):
        url = "https://lichess.org/" + m[1]
    elif url and (m := CHESSCOM_GAME.fullmatch(url)):
        url = chesscom_url(*m.groups())
    white, black = h.get("White", "?"), h.get("Black", "?")
    ours = [c for c, n in (("white", white), ("black", black)) if n.lower() in names]
    date = _date(h)
    if played_at is None:
        t = re.fullmatch(r"(\d\d):(\d\d):(\d\d)", h.get("UTCTime", ""))
        seconds = int(t[1]) * 3600 + int(t[2]) * 60 + int(t[3]) if t else 0
        played_at = date.timestamp() + seconds if date else 0
    result = h.get("Result", "*")
    tags = [h.get(k, "") for k in ("Event", "Site", "Date", "Round", "White", "Black", "Result", "UTCTime", "FEN")]
    digest = hashlib.sha256("\n".join(tags + [m.uci() for m in moves]).encode()).hexdigest()
    opening, path = book().classify(game.board(), moves)
    return {
        "dedupe": url or "pgn:" + digest, "source": source, "url": url, "white": white, "black": black,
        "white_elo": _int(h.get("WhiteElo")), "black_elo": _int(h.get("BlackElo")),
        "result": result if result in ("1-0", "0-1", "1/2-1/2") else "*",
        "date": date.strftime("%Y-%m-%d") if date else None, "played_at": played_at,
        "time_class": time_class or _time_class(h), "time_control": h.get("TimeControl"),
        "opening": opening.name if opening else None, "eco": opening.eco if opening else h.get("ECO"),
        "opening_path": json.dumps(path), "user_color": ours[0] if len(ours) == 1 else None, "pgn": str(game)}


def check_username(name):
    name = (name or "").strip().lstrip("@")
    if not USERNAME.fullmatch(name):
        raise UserError("Enter a valid username (letters, digits, - and _).")
    return name


def _json(data, service):
    try:
        value = json.loads(data)
        if isinstance(value, dict):
            return value
    except ValueError:
        pass
    raise UserError(f"{service} sent an answer this app does not understand. Try again later.", 502)


def from_chesscom(username, limit, get=fetch):
    name = check_username(username)
    unknown = f"There is no chess.com player called “{name}”."
    archives = _json(get(f"{CHESSCOM}pub/player/{name.lower()}/games/archives", "application/json",
                         unknown, "chess.com"), "chess.com").get("archives", [])
    records = []
    for url in reversed(archives):
        if not url.startswith(CHESSCOM):
            continue
        month = _json(get(url, "application/json", unknown, "chess.com"), "chess.com").get("games", [])
        for g in sorted(month, key=lambda g: g.get("end_time", 0), reverse=True):
            if g.get("rules") != "chess" or not g.get("pgn"):
                continue
            game = next(read_games(g["pgn"]), None)
            record = game and make_record(game, "chesscom", {name.lower()}, g.get("url"), g.get("time_class"),
                                          g.get("end_time"))
            if record:
                records.append(record)
                if len(records) >= limit:
                    return records
    return records


def decode_moves(text, board):
    """The moves in chess.com's compact notation, starting from board. ValueError if they make no sense."""
    if len(text) % 2:
        raise ValueError("odd number of characters")
    board, moves = board.copy(), []
    for a, b in zip(text[::2], text[1::2]):
        start, end = MOVE_CODE.index(a), MOVE_CODE.index(b)
        if start > 63:
            raise ValueError("drops are not standard chess")
        if start == end:
            raise ValueError("not a move")         # python-chess takes a1a1 for a pass
        promotion = ""
        if end > 63:
            piece, side = divmod(end - 64, 3)      # side: takes to the left, straight on, takes to the right
            promotion = "qnrb"[piece]
            end = start + (8 if board.turn else -8) + side - 1
            if not 0 <= end < 64:
                raise ValueError("promotion off the board")
        moves.append(board.push_uci(chess.square_name(start) + chess.square_name(end) + promotion))
    return moves


def from_chesscom_link(link, names, get=fetch):
    """One finished game by its address. Unlike the public game list this is up to date at once, but undocumented."""
    m = CHESSCOM_GAME.fullmatch(link.strip())
    if not m:
        raise UserError("This is not a link to a chess.com game. It should look like https://www.chess.com/game/123456789.")
    kind, number = (m[1] or "").lower(), m[2]
    missing = "chess.com has no game at this link."
    for kind in [kind] if kind else ["live", "daily"]:
        try:
            data = _json(get(f"https://www.chess.com/callback/{kind}/game/{number}", "application/json", missing,
                             "chess.com"), "chess.com")
            break
        except UserError as e:
            if e.status != 404:
                raise UserError(f"{e} You can also paste the game as PGN.", e.status) from None
            error = e
    else:
        raise error
    try:
        info = data["game"]
        if not info["isFinished"]:
            raise UserError("This game is not finished yet.")
        if info["type"] != "chess":
            raise UserError("This game is a variant. Only standard chess can be imported.")
        given = info["pgnHeaders"]
        game = chess.pgn.Game()
        if given.get("FEN"):
            game.setup(given["FEN"])
        for key in ("Event", "Site", "Date", "White", "Black", "Result", "ECO", "WhiteElo", "BlackElo", "TimeControl",
                    "Termination"):
            if given.get(key) is not None:
                game.headers[key] = str(given[key])
        game.headers["Link"] = url = chesscom_url(kind, number)
        clocks = (info.get("moveTimestamps") or "").split(",") if kind == "live" else []
        node = game
        for i, move in enumerate(decode_moves(info["moveList"], game.board())):
            node = node.add_variation(move)
            if i < len(clocks) and clocks[i].isdigit():
                node.set_clock(int(clocks[i]) / 10)
        ended = info.get("endTime")
        record = make_record(game, "chesscom", names, url, "daily" if kind == "daily" else None,
                             ended if isinstance(ended, (int, float)) else None)
    except (KeyError, TypeError, ValueError, AttributeError):
        raise UserError("chess.com sent this game in a form this app does not understand. Paste it as PGN instead.",
                        502) from None
    if not record:
        raise UserError("This game has no moves to analyse.")
    return record


def from_lichess(username, limit, get=fetch):
    name = check_username(username)
    url = (f"https://lichess.org/api/games/user/{name}?max={limit}&clocks=true&evals=false&opening=false"
           "&perfType=ultraBullet,bullet,blitz,rapid,classical,correspondence")
    text = get(url, "application/x-chess-pgn", f"There is no lichess player called “{name}”.", "lichess")
    records = (make_record(g, "lichess", {name.lower()}) for g in read_games(text.decode("utf-8", "replace")) if g)
    return [r for r in records if r]


def from_pgn(text, names):
    """Returns (records, number of games that could not be used)."""
    records, skipped = [], 0
    for game in read_games(text.lstrip("\ufeff")):
        record = game and make_record(game, "pgn", names)
        if record:
            records.append(record)
        else:
            skipped += 1
        if len(records) + skipped > MAX_PASTED_GAMES:
            raise UserError(f"Too many games at once (the limit is {MAX_PASTED_GAMES}).")
    if not records:
        raise UserError("No usable game found in this PGN. It needs legal moves of standard chess.")
    return records, skipped
