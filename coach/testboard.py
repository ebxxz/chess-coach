"""The test board: reads typed moves and says what is known about a position without the engine."""
import re

import chess

from . import traps
from .openings import book, move_text

MAX_PLIES = 400


def _read(board, token):
    """A move typed as SAN or as squares, forgiving about capital letters and check signs."""
    token = token.rstrip("+#!?")
    tries = [token, token[:1].upper() + token[1:]]
    if re.fullmatch(r"[a-h][1-8][a-h][1-8][qrbnQRBN]?", token):
        move = chess.Move.from_uci(token.lower())
        return move if move in board.legal_moves else None
    if re.fullmatch(r"[0oO]-[0oO](-[0oO])?", token):
        tries = [re.sub("[0o]", "O", token)]
    for t in tries:
        try:
            return board.parse_san(t)
        except ValueError:
            continue
    return None


def read_line(text):
    """{"moves": [{uci, san, fen}], "error": str|None}; everything before a wrong move is kept."""
    board, out, sans = chess.Board(), [], []
    for token in re.sub(r"\d+\s*(\.+|…)|…|\.{2,}", " ", text).replace(",", " ").split()[:MAX_PLIES]:
        if token in ("1-0", "0-1", "1/2-1/2", "*"):
            break
        move = _read(board, token)
        if move is None:
            where = f"after {move_text(sans)}" if sans else "as the first move"
            hint = " Knight moves need an N, such as Nf3 or Nxe5." if re.fullmatch(r"x?[a-h]?x?[a-h][1-8]", token.rstrip("+#!?")) else ""
            return {"moves": out, "error": f"“{token[:20]}” is not possible {where}.{hint}"}
        san = board.san(move)
        board.push(move)
        sans.append(san)
        out.append({"uci": move.uci(), "san": san, "fen": board.fen()})
    return {"moves": out, "error": None}


def about(moves):
    """Opening name and the traps that can still arise after these moves (a list of {uci, ...})."""
    board, name = chess.Board(), None
    for m in moves:
        board.push_uci(m["uci"])
        if named := book().by_epd.get(board.epd()):
            name = {"id": named[0].id, "name": named[0].name}
    return {"opening": name, "traps": traps.from_position(board.epd())}
