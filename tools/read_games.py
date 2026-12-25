"""Step 1 of making data/human: python tools/read_games.py lichess_db_standard_rated_....pgn.zst games.txt

The dump comes from https://database.lichess.org (CC0); the first 400 MB of a month are plenty, a cut-off file is fine.
Writes one line per blitz or rapid game between similarly rated people: "white_elo black_elo san san ...".
"""
import collections
import compression.zstd as zstd
import re
import sys

PER_BUCKET = 20000
strip = re.compile(r"\{[^}]*\}|\d+\.+|[?!]|1-0|0-1|1/2-1/2|\*")


def main(source, target):
    kept, tags = collections.Counter(), {}
    with zstd.open(source, "rt", encoding="utf-8") as f, open(target, "w") as out:
        try:
            for line in f:
                if line[0] == "[":
                    key, value = line[1:].split(" ", 1)
                    tags[key] = value.strip()[1:-2]
                elif line[0] == "1":
                    event, elos = tags.get("Event", ""), (tags["WhiteElo"], tags["BlackElo"])
                    if (("Blitz" in event or "Rapid" in event) and all(e.isdigit() for e in elos)
                            and "BOT" not in (tags.get("WhiteTitle"), tags.get("BlackTitle"))
                            and abs(int(elos[0]) - int(elos[1])) <= 200):
                        bucket = sum(map(int, elos)) // 200
                        kept[bucket] += 1
                        if bucket < 10 or kept[bucket] <= PER_BUCKET:
                            print(*elos, *strip.sub(" ", line).split(), file=out)
                    tags = {}
        except EOFError:
            pass        # only the start of the dump was downloaded
    print({b * 100: n for b, n in sorted(kept.items())})


if __name__ == "__main__":
    main(*sys.argv[1:])
