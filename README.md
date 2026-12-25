# Chess Coach

A free, local chess coach. It imports your games, analyses them with Stockfish and explains each mistake:
why it is one, what the better move achieves, and the further steps. It also finds your most common mistakes,
turns them into practice positions, teaches openings and opening traps, and has opponents to play against.

## Start on Windows

1. Download `ChessCoach-windows.zip` from the [latest release](https://github.com/ebxxz/chess-coach/releases/latest).
   Everything is inside, there is nothing to install.
2. Extract it. Do not start it from inside the ZIP.
3. Double-click `start.bat`. If Windows warns about it, choose **More info**, then **Run anyway**.

The app opens in your browser at http://127.0.0.1:8137. Close the black window to stop it. To update, extract a newer
release over the old folder; your games stay.

`start.bat` also works in a copy of the source code. It then needs [Python](https://www.python.org/downloads/) 3.11 or
newer and downloads the rest on the first start.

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

## Making a release

Push a tag such as `v1.2.0`. GitHub tests the app on Windows, builds the ZIP (`tools/build_windows.py`) and publishes it.

## Licence

GNU General Public License v3 or later, see `LICENSE`. The data in `data/openings` and `data/human` comes from CC0 sources.
