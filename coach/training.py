"""Training on one's own mistakes with spaced repetition (a simplified SM-2)."""
import time

from .db import UserError, iso
from .themes import THEMES

DAY = 86400
RETRY = 600            # a failed card comes back after ten minutes
ACCEPT_LOSS = 3.0      # win% a move may lose and still count as solved


def next_card(db, theme=None, now=None):
    now = now or time.time()
    if theme and theme not in THEMES:
        raise UserError(f"Unknown theme “{theme}”.")
    where, args = ("due<=? AND theme=?", (now, theme)) if theme else ("due<=?", (now,))
    due = db.one(f"SELECT COUNT(*) n FROM cards WHERE {where}", args)["n"]
    # repetitions first, then new cards, the costliest mistakes first
    row = db.one(f"SELECT * FROM cards WHERE {where} ORDER BY seen=0, due, win_loss DESC, id LIMIT 1", args)
    if row is None:
        return {"card": None}
    return {"card": {**{k: row[k] for k in ("id", "game_id", "ply", "fen", "color", "theme", "played_san")},
                     "due_count": due}}


def schedule(card, solved, now):
    """New (reps, ease, interval in seconds, due, lapses)."""
    reps, ease, interval, lapses = card["reps"], card["ease"], card["interval"], card["lapses"]
    if not solved:
        return 0, max(1.3, ease - 0.2), 0, now + RETRY, lapses + 1
    if card["due"] > now:      # practised again before it was due, e.g. right after seeing the answer
        return reps, ease, interval, card["due"], lapses
    interval = DAY if reps == 0 else 3 * DAY if reps == 1 else interval * ease
    return reps + 1, min(3.0, ease + 0.05), interval, now + interval, lapses


def answer(db, card_id, uci, explain, now=None):
    """explain: callable (fen, uci) -> Move; raises ValueError for illegal moves."""
    card = db.one("SELECT * FROM cards WHERE id=?", (card_id,))
    if card is None:
        raise UserError("This training card no longer exists.", 404)
    analysis = db.analysis(card["game_id"])
    original = next((m for m in analysis["moves"] if m["ply"] == card["ply"]), None) if analysis else None
    if original is None:
        raise UserError("This training card no longer exists.", 404)
    move = explain(card["fen"], uci)
    correct = move["uci"] in (original["best"]["uci"], move["best"]["uci"])
    # the move from the game is the mistake itself (the UI also sends it for "give up"), never a solution
    if move["uci"] == original["uci"]:
        correct = accepted = False
    else:
        accepted = correct or move["win_loss"] <= ACCEPT_LOSS
    now = now or time.time()
    with db.tx() as con:
        card = con.execute("SELECT * FROM cards WHERE id=?", (card_id,)).fetchone()
        if card is None:
            raise UserError("This training card no longer exists.", 404)
        reps, ease, interval, due, lapses = schedule(card, accepted, now)
        # the same position from other games is the same exercise
        con.execute("UPDATE cards SET reps=?, ease=?, interval=?, due=?, lapses=?, seen=seen+1 WHERE position=?",
                    (reps, ease, interval, due, lapses, card["position"]))
    return {"correct": correct, "accepted": accepted, "move": move, "original": original, "due": iso(due)}
