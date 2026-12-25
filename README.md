# Chess Coach

A free, local chess coach. It imports your games, analyses them with Stockfish and explains each mistake:
why it is one, what the better move achieves, and the further steps. It also finds your most common mistakes,
turns them into practice positions, teaches openings and opening traps, and has opponents to play against.

## Start

    ./start.sh            # opens http://127.0.0.1:8137, stop with Ctrl-C

First-time setup on another machine: `python -m venv .venv && .venv/bin/pip install -r requirements.txt`,
and put a Stockfish binary at `engine/stockfish` (or set `STOCKFISH=/path/to/stockfish`).

Games and settings are stored in `data/coach.db`. The network is only used to fetch your games.

## Tests

    .venv/bin/python -m unittest tests.test_backend     # no engine, no network
    .venv/bin/python -m unittest tests.test_explain     # needs Stockfish
    .venv/bin/python -m unittest tests.test_traps       # needs Stockfish
    .venv/bin/python -m unittest tests.test_testboard   # needs Stockfish
    .venv/bin/python -m unittest tests.test_human       # needs Stockfish

`SPEC.md` describes the modules and the HTTP API. Explanations are in `coach/explain.py`, board facts in `coach/tactics.py`.

## Opponents

The opponents of the Play page (`coach/human.py`) play like people of a rating, using two files in `data/human`, made
from Lichess games: what people really played in the opening, and a model of how they choose afterwards. Ratings are
Chess.com blitz; the Lichess rating taken for each is in `LICHESS` (the one for 400 is an extrapolation). To make the
files again, see `tools/read_games.py`, `tools/human_book.py` and `tools/fit_human.py`, in this order.

Games behind the opponents: database.lichess.org (CC0). Opening names: lichess-org/chess-openings (CC0). Engine: Stockfish (GPLv3). Pieces and rules: python-chess (GPLv3).

## Licence

GNU General Public License v3 or later, see `LICENSE`. The data in `data/openings` and `data/human` comes from CC0 sources.
