"""Rebuild shared/daily_games/rushhour_bank.txt from Michael Fogleman's exhaustive 6×6 Rush Hour
database (https://www.michaelfogleman.com/rush/, rush.txt.gz: "moves board cluster" per line,
moves = slides of any distance, i.e. the same metric as our solver).

    curl -LO https://www.michaelfogleman.com/static/rush/rush.txt.gz
    uv run python scripts/build_rushhour_bank.py rush.txt.gz

Keeps wall-free boards only and samples a fixed-seed set per difficulty tier.
"""
import gzip
import random
import sys
from pathlib import Path

TIERS = {"easy": (16, 21), "medium": (24, 31), "hard": (33, 39), "expert": (40, 99)}
PER_TIER = 500
OUT = Path(__file__).resolve().parent.parent / "shared/daily_games/rushhour_bank.txt"

pools = {t: [] for t in TIERS}
with gzip.open(sys.argv[1], "rt") as f:
    for line in f:
        moves, board, _ = line.split()
        if "x" in board:
            continue
        for t, (lo, hi) in TIERS.items():
            if lo <= int(moves) <= hi:
                pools[t].append(f"{t} {moves} {board}")
rng = random.Random(2026)
out = []
for t, rows in pools.items():
    out += sorted(rng.sample(rows, min(PER_TIER, len(rows))))
    print(t, len(rows), "available")
OUT.write_text("\n".join(out) + "\n")
print("wrote", len(out), "boards to", OUT)
