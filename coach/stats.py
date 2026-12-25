"""What the user's analysed games say about their play. Works on the per-game digests made by db.make_digest."""
import json
from collections import Counter, defaultdict

from .db import position_key, user_result
from .openings import family
from .themes import THEMES

EXAMPLES = 6
RECENT = 20        # games per side of the "getting better?" comparison
MIN_RECENT = 5


def _mean(values, digits=2):
    values = [v for v in values if v is not None]
    return round(sum(values) / len(values), digits) if values else None


def compute(db):
    total = db.one("SELECT COUNT(*) n FROM games")["n"]
    games = []
    for r in db.all("SELECT g.id, g.date, g.result, g.user_color, g.opening, g.eco, a.digest FROM games g "
                    "JOIN analyses a ON a.game_id=g.id WHERE g.user_color IS NOT NULL AND a.digest IS NOT NULL "
                    "ORDER BY g.played_at, g.id"):
        g = dict(r)
        g["digest"] = json.loads(g["digest"])
        games.append(g)
    record = Counter(user_result(g["result"], g["user_color"]) for g in games)
    return {
        "games": total, "analyzed": len(games), "moves": sum(g["digest"]["moves"] for g in games),
        "accuracy": _mean((g["digest"]["accuracy"] for g in games), 1),
        "record": {k: record[k] for k in ("win", "loss", "draw")},
        "trend": [{"game_id": g["id"], "date": g["date"], "accuracy": g["digest"]["accuracy"]} for g in games
                  if g["digest"]["accuracy"] is not None],
        "themes": _themes(games), "phases": _phases(games), "time_trouble": _time_trouble(games),
        "openings": _openings(games)}


def _themes(games):
    found = defaultdict(list)          # theme -> [(index of the game, game id, mistake)]
    for i, g in enumerate(games):
        for m in g["digest"]["mistakes"]:
            found[m["theme"] if m["theme"] in THEMES else "positional"].append((i, g["id"], m))
    n = len(games)
    window = min(RECENT, n // 2)
    compare = window >= MIN_RECENT
    out = []
    for theme, items in found.items():
        recent = sum(i >= n - window for i, _, _ in items)
        previous = sum(n - 2 * window <= i < n - window for i, _, _ in items)
        examples, used = [], set()
        for _, gid, m in sorted(items, key=lambda x: -x[2]["win_loss"]):
            if gid not in used and len(examples) < EXAMPLES:      # one per game, for variety
                used.add(gid)
                examples.append({"game_id": gid, **{k: m[k] for k in (
                    "ply", "san", "best_san", "headline", "fen_before", "win_loss")}})
        info = THEMES[theme]
        out.append({
            "id": theme, "label": info["label"], "group": info["group"], "lesson": info["lesson"],
            "count": len(items), "per_game": round(len(items) / n, 2),
            "avg_loss": _mean(m["win_loss"] for _, _, m in items),
            "recent_per_game": round(recent / window, 2) if compare else None,
            "previous_per_game": round(previous / window, 2) if compare else None,
            "examples": examples})
    cost = {t: sum(m["win_loss"] for _, _, m in items) for t, items in found.items()}
    return sorted(out, key=lambda t: -cost[t["id"]])


def _phases(games):
    out = {}
    for phase in ("opening", "middlegame", "endgame"):
        moves, mistakes, loss = map(sum, zip((0, 0, 0.0), *(g["digest"]["phases"][phase] for g in games)))
        out[phase] = {"moves": moves, "mistakes": mistakes, "avg_loss": round(loss / moves, 2) if moves else 0.0}
    return out


def _time_trouble(games):
    timed = [g["digest"]["time"] for g in games if g["digest"]["time"]]
    if not timed:
        return None
    return {k: {"moves": sum(t[k][0] for t in timed), "mistakes": sum(t[k][1] for t in timed)}
            for k in ("low", "normal")}


def _openings(games):
    groups = defaultdict(list)
    for g in games:
        if g["opening"]:
            groups[family(g["opening"]), g["user_color"]].append(g)
    out = []
    for (name, color), items in groups.items():
        results = Counter(user_result(g["result"], color) for g in items)
        decided = results["win"] + results["draw"] + results["loss"]
        moves = sum(g["digest"]["phases"]["opening"][0] for g in items)
        loss = sum(g["digest"]["phases"]["opening"][2] for g in items)
        first = defaultdict(list)      # (position, move) -> [(game id, mistake)]
        for g in items:
            m = next((m for m in g["digest"]["mistakes"] if m["phase"] == "opening"), None)
            if m:
                first[position_key(m["fen_before"]), m["san"]].append((g["id"], m))
        mistake = None
        if first:
            same = max(first.values(), key=lambda v: (len(v), v[-1][1]["win_loss"]))
            gid, m = same[-1]
            mistake = {"fen": m["fen_before"], "san": m["san"], "best_san": m["best_san"], "count": len(same),
                       "game_id": gid, "ply": m["ply"]}
        out.append({
            "name": name, "eco": Counter(g["eco"] for g in items).most_common(1)[0][0], "color": color,
            "games": len(items), "win": results["win"], "draw": results["draw"], "loss": results["loss"],
            "score": round((results["win"] + results["draw"] / 2) / decided, 3) if decided else 0.0,
            "avg_opening_loss": round(loss / moves, 2) if moves else 0.0, "first_mistake": mistake})
    return sorted(out, key=lambda o: (-o["games"], o["name"], o["color"]))


def openings_played(db):
    """opening id -> number of the user's games that went through it."""
    counts = Counter()
    for r in db.all("SELECT opening_path FROM games WHERE user_color IS NOT NULL"):
        counts.update(json.loads(r["opening_path"]))
    return counts


def opening_record(db, oid):
    record = Counter()
    n = 0
    for r in db.all("SELECT result, user_color, opening_path FROM games WHERE user_color IS NOT NULL"):
        if oid in json.loads(r["opening_path"]):
            n += 1
            record[user_result(r["result"], r["user_color"])] += 1
    return {"games": n, "win": record["win"], "draw": record["draw"], "loss": record["loss"]}
