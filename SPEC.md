# Chess Coach: contract between modules

Local, free, single-user chess coach. Python 3.14 in `.venv`, stdlib + `chess` (python-chess 2.0) only, no node,
no CDN, no build step. Run: `.venv/bin/python -m coach` -> http://127.0.0.1:8137 (bind 127.0.0.1 only).

Purpose: import my games, show each mistake with WHY it is one, what the better move achieves and the further steps;
find my recurring mistakes; train on them; learn openings.

## Ownership
- core: `coach/themes.py coach/engine.py coach/explain.py coach/analyze.py`, tests/test_explain.py
- backend: `coach/__main__.py server.py db.py jobs.py importers.py openings.py stats.py training.py`, tests/test_backend.py
- frontend: everything in `web/`
Do not edit files you do not own; report needed contract changes instead. No git commits.

## Core Python interface
```python
from coach.engine import Engine
eng = Engine(path=None, threads=None, hash_mb=512)   # thread-safe (internal lock), lazy start, .close()
from coach.analyze import analyze_game, explain_move
analyze_game(pgn: str, eng, depth=16, progress=None, user_color=None) -> Analysis   # progress(done:int, total:int); user_color picks who is 'you'
explain_move(fen: str, uci: str, eng, depth=18) -> Move            # any position; ValueError if illegal
```
EnginePool(workers=None) has the same interface and searches several positions at once (one thread each).
Background analysis uses an EnginePool; interactive requests use one Engine.

## Data types (JSON)
Eval = {"cp": int|null, "mate": int|null}  ALWAYS White's point of view. mate>0: White mates in n; mate 0 => checkmate on board,
       the winner is the side NOT to move. Draw on board: cp 0.
Line = {"moves": [{"uci","san","fen","note": str|null}], "eval": Eval, "summary": str}   fen = position AFTER the move
Move = {
  "ply": int (1-based), "color": "white"|"black", "san", "uci", "fen_before", "fen_after",
  "class": "book"|"best"|"excellent"|"good"|"inaccuracy"|"mistake"|"blunder"|"miss"|"forced",
  "win_loss": float,            # win-probability points (0-100) the mover lost
  "eval_before": Eval, "eval_after": Eval,
  "best": {"uci","san"},        # engine's choice (may equal the played move)
  "clock": float|null,          # seconds left after move
  "phase": "opening"|"middlegame"|"endgame",
  "explanation": null | Explanation    # present for inaccuracy, mistake, blunder, miss; always present from explain_move
}
Explanation = {
  "headline": str,              # one sentence: the core reason
  "why_bad": str,               # what goes wrong after the played move
  "why_best": str,              # what the better move achieves
  "plan": str,                  # the further steps, in words
  "themes": [theme id, ...],    # first = primary; ids in coach/themes.py THEMES
  "refutation": Line,           # starts with the opponent's reply to the played move
  "best_line": Line,            # starts with the best move from fen_before
  "alternatives": [{"uci","san","eval": Eval}],
  "highlights": {"bad": [square,...], "good": [square,...]}   # squares worth marking, e.g. "e4"
}
"miss" = the opponent erred and the mover failed to punish it. Mistake classes = inaccuracy, mistake, blunder, miss.
Analysis = {"version": int, "engine": str, "depth": int, "accuracy": {"white": float, "black": float},
  "counts": {"white": {class: n}, "black": {class: n}},
  "evals": [Eval, ...], "win": [float,...],   # index = ply, 0..N; win = White win% 0-100
  "moves": [Move, ...]}

Game = {"id": int, "source": "chesscom"|"lichess"|"pgn", "url": str|null, "white","black","white_elo","black_elo" (int|null),
  "result": "1-0"|"0-1"|"1/2-1/2"|"*", "date": "YYYY-MM-DD"|null, "time_class": str|null,
  "opening": str|null, "eco": str|null, "user_color": "white"|"black"|null, "user_result": "win"|"loss"|"draw"|null,
  "status": "new"|"queued"|"analyzing"|"done"|"error", "progress": float 0..1, "error": str|null,
  "summary": null | {"accuracy": float|null, "inaccuracy": int, "mistake": int, "blunder": int, "miss": int}}  # user's side

## HTTP API (JSON; errors: 4xx/5xx {"error": str}; reject POST/DELETE whose Origin/Host is not our own localhost)
GET  /                         web/index.html; /static/* = web/*
GET  /pieces/{wK..bP}.svg      from chess.svg.PIECES
GET  /api/themes               THEMES
GET  /api/settings             {"chesscom_user","lichess_user","depth": int, "auto_analyze": bool}
POST /api/settings             same shape, partial
POST /api/import               {"source":"chesscom"|"lichess","username","max":int} | {"source":"pgn","pgn":str,"username":str|null}
                               | {"source":"chesscom_link","url":str,"username":str|null}   one game, no chess.com list delay
                               -> {"imported": n, "duplicates": n, "ids":[...]}; also remembers username
GET  /api/games?limit&offset   {"total", "games":[Game]} newest first
GET  /api/games/{id}           {"game": Game, "analysis": Analysis|null, "moves": [{"ply","san","uci","fen"}], "start_fen": str}
DELETE /api/games/{id}
POST /api/analyze              {"ids":[int]} | {"all": true}  -> {"queued": n}   (re-analyses done games only if listed in ids)
GET  /api/jobs                 {"running": id|null, "progress": 0..1, "queued": n}
POST /api/explain              {"fen","uci","side"?} -> Move
POST /api/best                 {"fen","side"?} -> {"move": Move (the best move, explained), "top":[{"uci","san","eval"}]}; side = who is "you"
POST /api/line                 {"text": typed moves} -> {"moves":[{"uci","san","fen"}],"error": str|null,"opening":{"id","name"}|null,
                               "traps":[{"id","name","side","next": san,"bait_next": bool}]}
GET  /api/levels               {"levels": [400, 600, ... 2000, 0]}   Chess.com blitz ratings; 0 = Stockfish
POST /api/reply                {"moves": [uci], "level"} -> {"move":{"uci","san","fen"},"source":"people"|"model"|"engine",
                               "popular":[{"san","share"}]}   the opponent's move; see coach/human.py
POST /api/play/save            {"moves": [uci],"side","level","result"?} -> {"id"}   adds the game (source "play") and analyses it
POST /api/legal                {"fen"} -> {"moves":[{"uci","san","fen"}], "check": bool, "over": null|"checkmate"|"stalemate"|"draw"}
GET  /api/stats                {"games": n, "analyzed": n, "moves": n, "accuracy": float|null,
     "record": {"win","loss","draw"}, "trend": [{"game_id","date","accuracy"}] oldest first,
     "themes": [{"id","label","group","lesson","count","per_game": float,"avg_loss": float,
                 "recent_per_game": float|null, "previous_per_game": float|null,
                 "examples":[{"game_id","ply","san","best_san","headline","fen_before","win_loss"}]}],  # by total cost, primary theme only
     "phases": {"opening":{"moves","mistakes","avg_loss"},...},
     "time_trouble": {"low": {"moves","mistakes"}, "normal": {...}} | null,   # low = under 10% of the base time left
     "openings": [{"name","eco","color","games","win","draw","loss","score": 0..1,"avg_opening_loss",
                   "first_mistake":{"fen","san","best_san","count","game_id","ply"}|null}]}
GET  /api/training/next?theme= {"card": null | {"id","game_id","ply","fen","color","theme","played_san","due_count": n}}
     # one card per own mistake/blunder/miss, spaced repetition (SM-2-like or Leitner), stats use user's side only
POST /api/training/answer      {"id","uci"} -> {"correct": bool, "accepted": bool (within 3 win% of the best), "move": Move, "original": Move, "due": iso}
GET  /api/openings?q&color     {"openings":[{"id","eco","name","san":[...],"played": n}]}  max 60; empty q: common + mine first
GET  /api/openings/{id}        {"id","eco","name","color","moves":[{"uci","san","fen","name": str|null,"idea": str}],"start_fen",
                                "continuations":[{"id","san","name"}], "about": str}
GET  /api/openings/{id}/stats  {"games","win","draw","loss"}
GET  /api/traps                {"traps":[{"id","name","alias","opening","side","san" (up to the losing move),"risk","games":[{"game_id","ply","what"}]}]}
                               what: user set it: "sprung"|"missed"|"declined"; against the user: "fell"|"avoided"
GET  /api/traps/{id}           like an opening, plus "trap": {"bait": ply,"safe":[san],"avoid","risk","games",
                               "orders":[{"name","moves","branches":[{"at": ply,"fen","san","fen_after","answer","text"}]}]}
