# Chess Coach

A free, local chess coach. It imports your games, analyses them with Stockfish and explains each mistake:
why it is one, what the better move achieves, and the further steps. It also finds your most common mistakes,
turns them into practice positions, teaches openings and opening traps, and has opponents to play against.

## Start on Windows

1. Install [Python](https://www.python.org/downloads/) 3.11 or newer.
2. Download this project (green **Code** button, **Download ZIP**) and extract the ZIP. Do not start it from inside the ZIP.
3. Double-click `start.bat`. If Windows warns about it, choose **More info**, then **Run anyway**.

The first start downloads what is missing, including the Stockfish chess engine (about 80 MB). After that it only
takes a moment. The app opens in your browser at http://127.0.0.1:8137. Close the black window to stop it.

## Start on Linux or macOS

You need Python 3.11 or newer and [Stockfish](https://stockfishchess.org/download/). Once:

    python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
    mkdir -p engine && cp /path/to/stockfish engine/stockfish && chmod +x engine/stockfish

Then:

    ./start.sh            # stop with Ctrl-C

Instead of copying Stockfish you can set `STOCKFISH=/path/to/stockfish`.

## Your data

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
