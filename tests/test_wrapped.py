"""Wrapped: stats builder on a tiny synthetic server + the members-only API gate."""
import asyncio
import importlib.util
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from starlette.requests import Request

spec = importlib.util.spec_from_file_location("wb", Path(__file__).parent.parent / "scripts/wrapped_build.py")
wb = importlib.util.module_from_spec(spec)
spec.loader.exec_module(wb)


def _m(i, uid, text, day, reply_to=None, reacts=()):
    return {"id": str(i), "ch": "general", "ts": f"2026-03-{day:02d}T15:00:00+00:00", "uid": uid,
            "name": uid.upper(), "bot": False, "text": text, "reacts": [list(r) for r in reacts],
            "reply_to": reply_to, "mentions": [], "files": 0, "stickers": 0,
            "dt": datetime.fromisoformat(f"2026-03-{day:02d}T15:00:00+00:00").astimezone(ZoneInfo("America/New_York"))}


def test_build_people_and_server(monkeypatch):
    monkeypatch.setattr(wb, "MIN_MSGS", 3)
    msgs = [_m(i, "a", "knicks parlay tonight 😭", 1 + i % 3, reacts=[("🔥", 4)] if i == 0 else ()) for i in range(6)]
    msgs += [_m(10 + i, "b", "retarded take on the knicks", 5, reply_to="a") for i in range(4)]
    msgs += [_m(20, "c", "hi", 6)]
    server, people, _ = wb.build(msgs, {"a": {"casino": {"hands": 3}}})
    assert server["messages"] == 11 and set(people) == {"a", "b"}          # c is below MIN_MSGS
    a = people["a"]
    assert a["rank"] == 1 and a["streak"] == 3 and a["sharplab"]["casino"]["hands"] == 3
    assert a["top_message"]["reacts"] == 4 and a["emoji"] == [["😭", 6]]
    assert people["b"]["replies_to"] == [["A", 4]] and server["duos"] == [["A", "B", 4]]
    assert not any(w.startswith("retard") for w, _ in server["words"])     # slurs never surface
    assert all("retard" not in q["text"] for q in server["top_messages"])
    assert wb.readable("<@42> hi <:pog:123>", {"42": "A"}) == "@A hi :pog:"


def test_api_requires_session():
    from web import wrapped
    req = Request({"type": "http", "headers": [], "method": "GET", "path": "/"})
    assert asyncio.run(wrapped.wrapped(req)).status_code == 401
