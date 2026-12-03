"""Evens plugin — XOR grabs, every seeded deck clears, validate replays the deal."""
from itertools import combinations

from shared import daily
from shared.daily_games import evens as ev


def _greedy(board):
    """Play smallest grabs until the table is empty (the witness the plugin promises exists)."""
    k, deck = board["k"], list(board["deck"])
    table, rest, moves = deck[:k + 1], deck[k + 1:], []
    while any(table):
        live = [c for c in table if c]
        grab = next(list(g) for n in range(1, len(live) + 1)
                    for g in combinations(live, n) if ev.xor_all(g) == 0)
        moves.append(grab)
        for c in grab:
            table[table.index(c)] = rest.pop(0) if rest else 0
    return moves


def test_every_difficulty_clears():
    for diff, k in (("easy", 4), ("medium", 5), ("hard", 6)):
        b = ev.generate(daily.seed_for("evens", "2026-12-04"), diff)
        assert b["k"] == k and sorted(b["deck"]) == list(range(1, 2 ** k))
        res = ev.validate(b, {"moves": _greedy(b)})
        assert res["solved"] and res["primary"] == ev.par(b)[0] == 2 ** k - 1


def test_validate_rejects_bad_grabs():
    b = ev.generate(1, "easy")
    moves = _greedy(b)
    assert ev.validate(b, {"moves": moves[:-1]}) is None                 # table not cleared
    assert ev.validate(b, {"moves": [[b["deck"][0]]] + moves}) is None   # odd grab
    assert ev.validate(b, {"moves": [[b["deck"][-1], b["deck"][-1]]]}) is None   # dupes / off-table
    assert ev.validate(b, {"moves": "nope"}) is None


def test_rotation_runs_evens_and_unlock():
    days = [daily.schedule(f"2026-12-{d:02d}")[0] for d in range(4, 28)]
    assert days[0] == "evens"
    assert days.count("evens") > days.count("trappig") and days.count("unlock") > days.count("trappig")
    assert "countdown" in days                                           # pool not aligned to Sundays
