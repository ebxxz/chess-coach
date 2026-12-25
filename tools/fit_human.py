"""Step 3, two commands (the second needs numpy):

    python tools/fit_human.py positions games.txt positions.jsonl     asks Stockfish about positions from real games
    python tools/fit_human.py fit positions.jsonl                     -> data/human/model.json

The model is a choice between all legal moves (multinomial logit). Each weight is a smooth function of the rating.
"""
import json
import random
import sys
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from coach.human import DATA, FEATURES, LICHESS  # noqa: E402

RARE = ("mate", "promotes", "undo")      # too few examples to say how these change with the rating
PER_LEVEL, BAND, WORKERS = 850, 70, 8


def _look(jobs):
    import chess
    import chess.engine
    from coach.human import DEFAULT_PATH, features, scan
    eng = chess.engine.SimpleEngine.popen_uci(str(DEFAULT_PATH))
    eng.configure({"Threads": 1, "Hash": 32})
    out = []
    try:
        for level, sans, ply in jobs:
            board = chess.Board()
            for san in sans[:ply]:
                board.push_san(san)
            if board.legal_moves.count() < 2:
                continue
            played = board.parse_san(sans[ply])
            rows = features(board, scan(eng, board))
            out.append(json.dumps({"level": level, "played": [m for m, _ in rows].index(played),
                                   "x": [[round(v, 4) for v in f] for _, f in rows]}))
    finally:
        eng.quit()
    return out


def positions(source, target):
    rng, found = random.Random(1), defaultdict(list)
    with open(source) as f:
        for line in f:
            white, black, *sans = line.split()
            if len(sans) < 12:
                continue
            ply = rng.randrange(8, len(sans))
            elo = int((white, black)[ply % 2])
            level = min(LICHESS, key=lambda k: abs(LICHESS[k] - elo))
            if abs(LICHESS[level] - elo) <= BAND:
                found[level].append((level, sans, ply))
    jobs = [j for level in LICHESS for j in rng.sample(found[level], PER_LEVEL)]
    rng.shuffle(jobs)
    with ProcessPoolExecutor(WORKERS) as pool, open(target, "w") as out:
        for part in pool.map(_look, [jobs[i::WORKERS * 4] for i in range(WORKERS * 4)]):
            out.writelines(line + "\n" for line in part)


def fit(source):
    import numpy as np
    rows = [json.loads(line) for line in open(source)]
    random.Random(2).shuffle(rows)
    n_test = len(rows) // 5
    scale = lambda level: (LICHESS[level] - 1550) / 530
    basis = lambda level: np.array([1, scale(level), scale(level) ** 2])

    def pack(part):
        x = np.array([f for r in part for f in r["x"]])
        z = np.array([basis(r["level"]) for r in part for _ in r["x"]])
        sizes = np.array([len(r["x"]) for r in part])
        start = np.r_[0, np.cumsum(sizes)[:-1]]
        return x, z, sizes, start, start + np.array([r["played"] for r in part])

    def probs(w, x, z, sizes, start):
        s = np.einsum("nf,nb,bf->n", x, z, w)
        s -= np.repeat(np.maximum.reduceat(s, start), sizes)
        e = np.exp(s)
        return e / np.repeat(np.add.reduceat(e, start), sizes)

    train, test = pack(rows[n_test:]), pack(rows[:n_test])
    size = train[0].std(0) + 1e-9
    ridge = np.array([1e-4, 3e-4, 1e-3])[:, None]

    free = np.ones((3, len(FEATURES)))
    free[1:, [FEATURES.index(f) for f in RARE]] = 0

    w, m, v = np.zeros((3, len(FEATURES))), 0, 0
    x, z, sizes, start, played = train
    x = x / size
    for t in range(1, 601):       # Adam on the whole set
        p = probs(w, x, z, sizes, start)
        p[played] -= 1
        g = np.einsum("n,nb,nf->bf", p, z, x) / len(sizes) + ridge * w
        g *= free
        m, v = 0.9 * m + 0.1 * g, 0.999 * v + 0.001 * g * g
        w = w - 0.03 * (m / (1 - 0.9 ** t)) / (np.sqrt(v / (1 - 0.999 ** t)) + 1e-8)
    w = w / size

    x, z, sizes, start, played = test
    p = probs(w, x, z, sizes, start)
    log = -np.log(p[played])
    top = np.array([p[s:s + k].argmax() + s for s, k in zip(start, sizes)]) == played
    loss = x[:, FEATURES.index("win9")] * 10
    expected = np.add.reduceat(p * loss, start)
    bad = np.add.reduceat(p * (loss >= 20), start)
    levels = np.array([r["level"] for r in rows[:n_test]])
    print("level  same move  surprise (random)  mean loss: people / model   blunders: people / model")
    for level in LICHESS:
        q = levels == level
        print(f"{level:5}  {top[q].mean():9.0%}  {log[q].mean():8.2f} ({np.log(sizes[q]).mean():.2f})  "
              f"{loss[played][q].mean():16.1f} / {expected[q].mean():.1f}  "
              f"{(loss[played][q] >= 20).mean():20.1%} / {bad[q].mean():.1%}")
    weights = {level: [round(float(a), 4) for a in basis(level) @ w] for level in LICHESS}
    (DATA / "model.json").write_text(json.dumps({"features": FEATURES, "weights": weights}, indent=1) + "\n")
    for i, name in enumerate(FEATURES):
        print(f"{name:10}", *(f"{weights[k][i]:7.2f}" for k in (400, 1200, 2000)))


if __name__ == "__main__":
    {"positions": positions, "fit": fit}[sys.argv[1]](*sys.argv[2:])
