"""Rush Hour — the second Daily Game plugin (pure, server-authoritative logic).

A 6×6 grid packed with cars (horizontal or vertical, length 2–3). Slide cars along their axis
(any distance = one move) to free the red target car out the exit on the right. Ranked by FEWEST
MOVES (continuous clock still runs); time breaks ties. 6×6 boards come from a bank sampled out of
Fogleman's exhaustive database (scripts/build_rushhour_bank.py) with exact optimal-move pars —
random packing topped out around 10 moves even on "hard" (and 5–10 on the old 8×8 "expert").

Board payload:
  {"size": 6, "exit_row": 2, "target": "X",
   "cars": [{"id","r","c","len","orient"("h"|"v")}, ...]}
A move in a solution: [car_id, delta]  (delta = signed cells; +right/down, -left/up).
"""

from __future__ import annotations

import random
from collections import deque
from functools import cache
from pathlib import Path

ID = "rushhour"
NAME = "Rush Hour"
ICON = "🚗"
SURFACE = "web"
DIFFICULTIES = ["easy", "medium", "hard"]
RANK_ORDER = ("primary_score", "secondary_score")   # fewest moves first, time breaks ties
HOWTO = (
    "Slide the cars to get the **red car** 🟥 out the exit on the right. Cars only move along "
    "their own direction (a slide of any length is **one move**) and can't pass through each "
    "other. Free the red car in **as few moves as you can** — fewest moves wins, and time (the "
    "clock runs continuously across retries) breaks ties. The clock starts on Start."
)

SIZE = 6
EXIT_ROW = 2
TARGET = "X"
_BANK = Path(__file__).with_name("rushhour_bank.txt")   # "tier moves board36" per line


@cache
def _bank() -> dict[str, list[tuple[int, str]]]:
    out: dict[str, list[tuple[int, str]]] = {}
    for line in _BANK.read_text().splitlines():
        tier, moves, board = line.split()
        out.setdefault(tier, []).append((int(moves), board))
    return out


def _from_string(s: str) -> dict:
    """Fogleman board string (row-major 6×6, 'o' empty, 'A' the target) → our board payload."""
    names = iter("ABCDEFGHIJKLMNOPQRSTUVWYZ")
    cars = []
    for ch in dict.fromkeys(c for c in s if c != "o"):
        cells = [i for i, c in enumerate(s) if c == ch]
        r, c = divmod(cells[0], SIZE)
        orient = "h" if cells[1] - cells[0] == 1 else "v"
        cid = TARGET if ch == "A" else next(names)
        cars.append({"id": cid, "r": r, "c": c, "len": len(cells), "orient": orient})
    return {"size": SIZE, "exit_row": EXIT_ROW, "target": TARGET, "cars": cars}


# "expert" is off-rotation (not in DIFFICULTIES, so the cycle is untouched) — the Sunday override in
# shared/daily.py schedules it: the bank's 40–51-move boards.


# ── board / state helpers ─────────────────────────────────────────────────────
def _var(car: dict) -> int:
    """The car's variable coordinate (column for horizontal, row for vertical)."""
    return car["c"] if car["orient"] == "h" else car["r"]


def _cells_at(car: dict, var: int) -> list[tuple[int, int]]:
    if car["orient"] == "h":
        return [(car["r"], var + k) for k in range(car["len"])]
    return [(var + k, car["c"]) for k in range(car["len"])]


def _occupied(cars: list[dict], state: tuple, exclude: int) -> set:
    occ = set()
    for i, car in enumerate(cars):
        if i == exclude:
            continue
        occ.update(_cells_at(car, state[i]))
    return occ


def _solved(cars: list[dict], state: tuple, target: int, size: int = SIZE) -> bool:
    car = cars[target]
    return state[target] + car["len"] - 1 == size - 1     # red car reached the right edge


def _neighbors(cars: list[dict], state: tuple, target: int, size: int = SIZE):
    """Yield (next_state, (car_id, delta)) for every legal single slide (any distance)."""
    for i, car in enumerate(cars):
        occ = _occupied(cars, state, i)
        cur = state[i]
        maxv = size - car["len"]
        # slide toward larger var (right/down), then smaller — stop at first blocked cell
        for step in (1, -1):
            v = cur + step
            while 0 <= v <= maxv:
                new_cell = _cells_at(car, v)[-1 if step > 0 else 0]
                if new_cell in occ:
                    break
                ns = list(state)
                ns[i] = v
                yield tuple(ns), (car["id"], v - cur)
                v += step


def solve(board: dict, want_path: bool = False):
    """BFS for the minimum number of moves to free the target. Returns the optimal move count
    (or None if unsolvable / search bound hit); with want_path=True returns (optimal, moves)."""
    cars = board["cars"]
    target = next(i for i, c in enumerate(cars) if c["id"] == board.get("target", TARGET))
    start = tuple(_var(c) for c in cars)
    size = board.get("size", SIZE)
    if _solved(cars, start, target, size):
        return (0, []) if want_path else 0
    seen = {start}
    q = deque([start])
    parent = {start: None}
    bound = 50_000 if size == SIZE else 400_000    # cap the search so a pathological board is rejected fast, not explored forever
    while q and len(seen) < bound:
        state = q.popleft()
        for ns, mv in _neighbors(cars, state, target, size):
            if ns in seen:
                continue
            seen.add(ns)
            parent[ns] = (state, mv)
            if _solved(cars, ns, target, size):
                depth = 0
                path = []
                cur = ns
                while parent[cur] is not None:
                    prev, mv2 = parent[cur]
                    path.append(list(mv2))
                    cur = prev
                    depth += 1
                path.reverse()
                return (depth, path) if want_path else depth
            q.append(ns)
    return (None, None) if want_path else None


# ── generation ────────────────────────────────────────────────────────────────
def build_solvable(seed: int, difficulty: str) -> dict:
    """A seeded pick from the bank, with its exact par. Deterministic: same (seed, difficulty) →
    same board."""
    moves, s = random.Random(seed).choice(_bank().get(difficulty) or _bank()["medium"])
    return {**_from_string(s), "_par": moves}


def par(puzzle: dict) -> tuple[int, bool]:
    """Exact optimal move count (BFS). approx=False — it's provably minimal."""
    if "_par" in puzzle:
        return puzzle["_par"], False
    opt = solve(puzzle)
    return (opt if opt is not None else 1), opt is None


def is_solvable(puzzle: dict) -> tuple[bool, list]:
    opt, path = solve(puzzle, want_path=True)
    return opt is not None, (path or [])


def _apply(cars_pos: dict, board: dict, car_id: str, delta: int) -> bool:
    """Apply one slide to a mutable {id: var} map. Returns False if illegal."""
    cars = {c["id"]: c for c in board["cars"]}
    car = cars.get(car_id)
    if car is None or delta == 0:
        return False
    cur = cars_pos[car_id]
    maxv = board.get("size", SIZE) - car["len"]
    target = cur + delta
    if not (0 <= target <= maxv):
        return False
    others = set()
    for cid, c in cars.items():
        if cid == car_id:
            continue
        others.update(_cells_at(c, cars_pos[cid]))
    step = 1 if delta > 0 else -1
    v = cur
    while v != target:
        v += step
        edge = _cells_at(car, v)[-1 if step > 0 else 0]
        if edge in others:
            return False
    cars_pos[car_id] = target
    return True


def validate(puzzle: dict, solution: dict) -> dict | None:
    moves = solution.get("moves") or []
    if not isinstance(moves, list) or len(moves) > 200:
        return None
    pos = {c["id"]: _var(c) for c in puzzle["cars"]}
    for mv in moves:
        if not isinstance(mv, (list, tuple)) or len(mv) != 2:
            return None
        if not _apply(pos, puzzle, str(mv[0]), int(mv[1])):
            return None
    car = next(c for c in puzzle["cars"] if c["id"] == puzzle["target"])
    if pos[car["id"]] + car["len"] - 1 != puzzle.get("size", SIZE) - 1:
        return None
    return {"solved": True, "primary": len(moves), "secondary": 0}


def share_grid(result: dict, meta: dict) -> str:
    num = meta.get("number")
    par_v = meta.get("par")
    secs = result["secondary"] // 1000
    t = f"{secs // 60}:{secs % 60:02d}"
    head = f"🚗 Rush Hour #{num}" if num else "🚗 Rush Hour"
    par_str = f" (par {par_v})" if par_v is not None else ""
    return f"{head} · {meta.get('difficulty', '')} · {t} · {result['primary']} moves{par_str}\n🟥🏁"
