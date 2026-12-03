"""Evens — clear a deck of colour cards by picking sets where every colour shows up an even number
of times (pure, server-authoritative logic). Solo daily port of the 2-player race in xpoes123/games.

Each card is a non-empty subset of k colours (a k-bit number, 2^k − 1 cards). A grab is valid when
the XOR of the picked cards is 0. Any k+1 nonzero vectors in a k-bit space are dependent, so a full
table of k+1 always has a grab; the whole deck XORs to 0 and so does every grab, so whatever is
left once the deck runs out is itself a grab — every board clears.

Board payload: {"k": 6, "deck": [...]}     (deck order; the first k+1 are the opening table)
Solution:      {"moves": [[c, ...], ...]}   (grabs in order; each refills its slots from the deck)
"""

from __future__ import annotations

import random

ID = "evens"
NAME = "Evens"
ICON = "🎨"
SURFACE = "web"
DIFFICULTIES = ["easy", "medium", "hard"]
RANK_ORDER = ("secondary_score", "primary_score")   # time first; card count is fixed per board
HOWTO = (
    "Pick cards so every **colour** shows up an **even** number of times — the lights above the "
    "table show which colours are odd right now. When every light goes dark the cards clear and "
    "new ones deal in. There's always a grab on the table. Clear the whole deck; fastest wins."
)

_COLOURS = {"easy": 4, "medium": 5, "hard": 6}


def xor_all(cards) -> int:
    x = 0
    for c in cards:
        x ^= c
    return x


def generate(seed: int, difficulty: str) -> dict:
    k = _COLOURS.get(difficulty, 5)
    deck = list(range(1, 2 ** k))
    random.Random(seed).shuffle(deck)
    return {"k": k, "deck": deck}


def par(puzzle: dict) -> tuple[int, bool]:
    """Par = cards in the deck (every clear takes all of them)."""
    return len(puzzle["deck"]), False


def validate(puzzle: dict, solution: dict) -> dict | None:
    moves = solution.get("moves")
    deck = list(puzzle["deck"])
    if not isinstance(moves, list) or len(moves) > len(deck):
        return None
    table, rest = deck[:puzzle["k"] + 1], deck[puzzle["k"] + 1:]
    for grab in moves:
        if (not isinstance(grab, list) or not grab or len(set(grab)) != len(grab)
                or not all(isinstance(c, int) and c and c in table for c in grab)
                or xor_all(grab) != 0):
            return None
        for c in grab:
            table[table.index(c)] = rest.pop(0) if rest else 0
    if any(table):
        return None
    return {"solved": True, "primary": len(deck), "secondary": 0}


def share_grid(result: dict, meta: dict) -> str:
    num = meta.get("number")
    secs = result["secondary"] // 1000
    head = f"{ICON} {NAME} #{num}" if num else f"{ICON} {NAME}"
    return f"{head} · {meta.get('difficulty', '')} · {result['primary']} cards · {secs // 60}:{secs % 60:02d}"
