"""Step 2: python tools/human_book.py games.txt -> data/human/book.tsv.gz, what people of each level play early on."""
import gzip
import sys
from collections import Counter, defaultdict
from pathlib import Path

import chess

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from coach.human import DATA, LICHESS  # noqa: E402

PLIES, MIN_GAMES, MIN_MOVE, BAND = 24, 20, 2, 70


def level_of(elo):
    level, middle = min(LICHESS.items(), key=lambda kv: abs(kv[1] - elo))
    return level if abs(middle - elo) <= BAND else None


class Node:
    __slots__ = ("board", "epd", "uci", "next", "count")

    def __init__(self, board, uci=None):
        self.board, self.epd, self.uci, self.next, self.count = board, board.epd(), uci, {}, None


def main(source):
    root, nodes = Node(chess.Board()), []
    with open(source) as f:
        for line in f:
            white, black, *sans = line.split()
            levels, node = (level_of(int(white)), level_of(int(black))), root
            if levels == (None, None):
                continue
            for i, san in enumerate(sans[:PLIES]):
                child = node.next.get(san)
                if child is None:
                    board = node.board.copy(stack=False)
                    move = board.push_san(san)
                    child = node.next[san] = Node(board, move.uci())
                if node.count is None:
                    node.count = Counter()
                    nodes.append(node)
                if levels[i % 2] is not None:
                    node.count[levels[i % 2], child.uci] += 1
                if child.count is None and i > 5 and len(child.next) == 0:      # seen for the first time: stop here
                    child.count = Counter()
                    nodes.append(child)
                    break
                node = child
    merged = defaultdict(Counter)
    for n in nodes:
        for (level, uci), k in n.count.items():
            merged[level, n.epd][uci] += k
    kept = Counter()
    DATA.mkdir(parents=True, exist_ok=True)
    with open(DATA / "book.tsv.gz", "wb") as raw, gzip.GzipFile(filename="", mode="wb", fileobj=raw, mtime=0) as out:
        for (level, epd), moves in sorted(merged.items()):
            if moves.total() < MIN_GAMES:
                continue
            moves = [f"{u}:{n}" for u, n in moves.most_common() if n >= MIN_MOVE]
            if moves:
                kept[level] += 1
                out.write(f"{level}\t{epd}\t{' '.join(moves)}\n".encode())
    print("positions per level:", dict(kept))


if __name__ == "__main__":
    main(sys.argv[1])
