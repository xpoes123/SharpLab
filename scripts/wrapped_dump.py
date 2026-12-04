"""Dump this year's messages from the SharpLab guild for Wrapped (scripts/wrapped_build.py).

REST only (no gateway), with the bot token. Only channels @everyone can see — private/mod channels
are skipped. Includes public threads (active + archived). Writes JSONL, one message per line.

    uv run python scripts/wrapped_dump.py data/wrapped/messages.jsonl [--since 2026-01-01]
"""

import argparse
import asyncio
import json
import os
import time
from datetime import datetime, timezone
from pathlib import Path

import httpx
from dotenv import load_dotenv

load_dotenv(".env")
API = "https://discord.com/api/v10"
VIEW = 1 << 10
TEXTISH = {0, 5}            # text, announcement
THREAD_PARENTS = {0, 5, 15}  # forum posts are threads too


def snowflake(dt: datetime) -> int:
    return (int(dt.timestamp() * 1000) - 1420070400000) << 22


async def get(c: httpx.AsyncClient, path: str, **params):
    while True:
        r = await c.get(API + path, params=params)
        if r.status_code == 429:
            await asyncio.sleep(float(r.json().get("retry_after", 1)) + 0.1)
            continue
        if r.status_code in (403, 404):
            return None
        r.raise_for_status()
        if r.headers.get("x-ratelimit-remaining") == "0":
            await asyncio.sleep(float(r.headers.get("x-ratelimit-reset-after", 1)))
        return r.json()


def public(ch: dict, guild_id: str, everyone_perms: int) -> bool:
    perms = everyone_perms
    for ow in ch.get("permission_overwrites", []):
        if ow["id"] == guild_id:
            perms = (perms & ~int(ow["deny"])) | int(ow["allow"])
    return bool(perms & VIEW)


def slim(m: dict, channel: str) -> dict:
    ref = m.get("referenced_message") or {}
    return {
        "id": m["id"], "ch": channel, "ts": m["timestamp"],
        "uid": m["author"]["id"], "name": m["author"].get("global_name") or m["author"]["username"],
        "bot": bool(m["author"].get("bot")), "text": m.get("content", ""),
        "reacts": [[r["emoji"].get("name") or "", r["count"]] for r in m.get("reactions", [])],
        "reply_to": (ref.get("author") or {}).get("id"),
        "mentions": [u["id"] for u in m.get("mentions", [])],
        "files": len(m.get("attachments", [])), "stickers": len(m.get("sticker_items", [])),
    }


async def dump_channel(c, ch_id: str, label: str, after: int, out) -> int:
    n, cursor = 0, after
    while True:
        batch = await get(c, f"/channels/{ch_id}/messages", limit=100, after=cursor)
        if not batch:
            return n
        batch.sort(key=lambda m: int(m["id"]))
        for m in batch:
            out.write(json.dumps(slim(m, label)) + "\n")
        n += len(batch)
        cursor = int(batch[-1]["id"])
        if len(batch) < 100:
            return n


async def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("out")
    ap.add_argument("--since", default="2026-01-01")
    a = ap.parse_args()
    guild = os.environ["DISCORD_GUILD_ID"].split(",")[0].strip()
    after = snowflake(datetime.fromisoformat(a.since).replace(tzinfo=timezone.utc))
    headers = {"Authorization": f"Bot {os.environ['DISCORD_BOT_TOKEN']}"}
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    async with httpx.AsyncClient(headers=headers, timeout=30) as c:
        roles = await get(c, f"/guilds/{guild}/roles")
        everyone = int(next(r for r in roles if r["id"] == guild)["permissions"])
        chans = [ch for ch in await get(c, f"/guilds/{guild}/channels") if public(ch, guild, everyone)]
        names = {ch["id"]: ch["name"] for ch in chans}
        targets = [(ch["id"], ch["name"]) for ch in chans if ch["type"] in TEXTISH]
        active = (await get(c, f"/guilds/{guild}/threads/active")) or {"threads": []}
        threads = {t["id"]: t for t in active["threads"] if t.get("parent_id") in names}
        for ch in chans:
            if ch["type"] not in THREAD_PARENTS:
                continue
            before = None
            while True:
                params = {"limit": 100, **({"before": before} if before else {})}
                page = await get(c, f"/channels/{ch['id']}/threads/archived/public", **params)
                if not page:
                    break
                for t in page["threads"]:
                    threads[t["id"]] = t
                if not page.get("has_more") or not page["threads"]:
                    break
                before = page["threads"][-1]["thread_metadata"]["archive_timestamp"]
        targets += [(t["id"], names[t["parent_id"]]) for t in threads.values()]   # threads roll up to parent
        total = 0
        with open(a.out, "w") as out:
            for ch_id, label in targets:
                n = await dump_channel(c, ch_id, label, after, out)
                total += n
                if n:
                    print(f"#{label}: {n}", flush=True)
    print(f"{total} messages from {len(targets)} channels/threads in {time.time() - t0:.0f}s")


if __name__ == "__main__":
    asyncio.run(main())
