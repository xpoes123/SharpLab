"""Build SharpLab Wrapped from a message dump (scripts/wrapped_dump.py) + the SharpLab DB.

    uv run python scripts/wrapped_build.py data/wrapped/messages.jsonl data/wrapped/wrapped.json [--no-llm]

Stats are computed here; "what you talk about" + a persona line come from Claude reading a sample of
each person's messages (cached in data/wrapped/llm_cache.json so reruns don't re-bill). Served,
members-only, by web/wrapped.py at /wrapped.
"""

import argparse
import asyncio
import json
import math
import os
import random
import re
import sys
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from dotenv import load_dotenv  # noqa: E402

from db import queries  # noqa: E402

load_dotenv(Path(__file__).resolve().parent.parent / ".env")
ET = ZoneInfo("America/New_York")
MIN_MSGS = 40                 # below this a personal Wrapped is too thin to be fun
MODEL = "claude-sonnet-5-5"
WORD = re.compile(r"[a-z][a-z']{2,}")
EMOJI = re.compile(r"<a?:(\w+):\d+>|[\U0001F300-\U0001F3FA\U0001F400-\U0001FAFF☀-➿]")  # skips skin tones
# Never surface these as anyone's "words" (the page is shown to the whole server). Profanity is fine.
SLURS = re.compile(r"^(retard|fag|gay|n[i1]gg|tranny|homo|spic|chink|kike|dyke)")
URL = re.compile(r"https?://\S+")
STOP = set("""the and for you that this with have are was but not just what like get its it's
can all out they one about your there would them yeah yes lol lmao im i'm dont don't its
when how who will from why too also then than more any some been were has had did does
going gonna got know think its thats that's now see even still really very much here want
make sure because could should him her his she our their what's i'll i've you're they're
can't didn't isn't wasn't doesn't wouldn't won't let off way time over only into well back
being same thing things need good right who's there's he's she's we're tho though idk ngl
https http www com""".split())


def load(path: str) -> list[dict]:
    msgs = [json.loads(l) for l in open(path)]
    for m in msgs:
        m["dt"] = datetime.fromisoformat(m["ts"]).astimezone(ET)
    return [m for m in msgs if not m["bot"]]


def words(text: str) -> list[str]:
    return [w for w in WORD.findall(URL.sub("", text.lower())) if w not in STOP and not SLURS.match(w)]


def emojis(text: str) -> list[str]:
    return [a or b for a, b in ((m.group(1), m.group(0)) for m in EMOJI.finditer(text))]


def longest_streak(days: set[date]) -> int:
    best = run = 0
    for d in sorted(days):
        run = run + 1 if d - timedelta(days=1) in days else 1
        best = max(best, run)
    return best


def top(counter: Counter, n: int) -> list[list]:
    return [[k, v] for k, v in counter.most_common(n)]


def react_total(m: dict) -> int:
    return sum(c for _, c in m["reacts"])


def readable(text: str, names: dict) -> str:
    """Discord markup → plain text: user mentions → @name, roles → @role, custom emoji → :name:."""
    text = re.sub(r"<@!?(\d+)>", lambda g: "@" + names.get(g.group(1), "someone"), text)
    text = re.sub(r"<@&\d+>", "@role", text)
    text = re.sub(r"<#\d+>", "#channel", text)
    return re.sub(r"<a?:(\w+):\d+>", r":\1:", text)


def quotable(m: dict) -> bool:
    """Fit for the hall of fame: has real words beyond mentions, no slurs."""
    plain = re.sub(r"<[@#][!&]?\d+>", "", m["text"]).strip()
    return len(plain) > 3 and not any(SLURS.match(w) for w in WORD.findall(plain.lower()))


def quote(m: dict, names: dict) -> dict:
    return {"name": names[m["uid"]], "uid": m["uid"], "text": readable(m["text"], names)[:280], "ch": m["ch"],
            "reacts": react_total(m), "emoji": [e for e, _ in m["reacts"]][:5], "date": m["dt"].date().isoformat()}


def signature_words(mine: Counter, total: Counter, n_mine: int, n_total: int, k: int = 8) -> list[str]:
    """Words this person uses far more than the server (smoothed log-odds, min 5 uses)."""
    scored = []
    for w, c in mine.items():
        if c < 5:
            continue
        rest = total[w] - c
        lo = math.log((c + 1) / (n_mine + 1)) - math.log((rest + 1) / (n_total - n_mine + 1))
        scored.append((lo * math.log(c), w))
    return [w for _, w in sorted(scored, reverse=True)[:k]]


def sample_for_llm(ms: list[dict], n: int = 350) -> str:
    ms = [m for m in ms if len(m["text"]) > 12 and not URL.fullmatch(m["text"].strip())]
    rng = random.Random(0)
    pick = sorted(rng.sample(ms, min(n, len(ms))), key=lambda m: m["ts"])
    return "\n".join(f"[{m['dt']:%b} #{m['ch']}] {m['text'][:300]}" for m in pick)


PERSON_PROMPT = """You're writing a fun, warm "Spotify Wrapped"-style card for {name}, a member of SharpLab,
a friend-group Discord server (sports betting, stocks, a casino bot, games, general chat).
Below is a random sample of {name}'s messages from this year, oldest first.

Return ONLY JSON: {{"topics": [3-5 short topic labels, most-discussed first, e.g. "Knicks playoff anxiety"],
"persona": "a 2-5 word title for their role in the server, e.g. 'The Parlay Prophet'",
"blurb": "2 sentences, playful and specific, light teasing ok, like a friend wrote it"}}

Keep it affectionate. Never mention health, romantic relationships, money amounts, jobs/school/career,
or anything that reads as private or embarrassing, and nothing that could read as an accusation (cheating,
insider trading, anything illegal); stick to interests, takes and vibes. Refer to them by name or as
"they", never he/she. No quotes longer than 6 words.

Messages:
{sample}"""

SERVER_PROMPT = """These are random samples from each month of SharpLab, a friend-group Discord server, this year.
Return ONLY JSON: {{"topics": [6-8 short labels for the biggest things the server talked about this year],
"months": {{"<Mon>": "one short line on what that month was about"}} (only months present),
"blurb": "2 sentences summing up the server's year, playful"}}
Stick to shared interests and events; nothing private about any individual.

{sample}"""


async def ask(client, prompt: str) -> dict:
    r = await client.messages.create(model=MODEL, max_tokens=800, messages=[{"role": "user", "content": prompt}])
    text = next(b.text for b in r.content if b.type == "text")   # skip any thinking block
    return json.loads(text[text.index("{"): text.rindex("}") + 1])


async def llm_pass(people: dict, by_user: dict, msgs: list, cache_path: Path) -> dict:
    import anthropic
    cache = json.loads(cache_path.read_text()) if cache_path.exists() else {}
    client = anthropic.AsyncAnthropic()
    sem = asyncio.Semaphore(4)

    async def one(key, prompt):
        if key in cache:
            return
        async with sem:
            try:
                cache[key] = await ask(client, prompt)
                print("llm", key, flush=True)
            except Exception as e:   # one bad card shouldn't sink the build; it just has no topics
                print("llm failed", key, e, flush=True)

    jobs = [one(uid, PERSON_PROMPT.format(name=p["name"], sample=sample_for_llm(by_user[uid])))
            for uid, p in people.items()]
    by_month = defaultdict(list)
    for m in msgs:
        by_month[m["dt"].strftime("%b")].append(m)
    server_sample = "\n\n".join(f"== {mon} ==\n" + sample_for_llm(ms, 60) for mon, ms in by_month.items())
    jobs.append(one("__server__", SERVER_PROMPT.format(sample=server_sample)))
    await asyncio.gather(*jobs)
    cache_path.write_text(json.dumps(cache, indent=1))
    return cache


def build(msgs: list[dict], activity: dict) -> tuple[dict, dict, dict]:
    names, by_user = {}, defaultdict(list)
    for m in msgs:
        names[m["uid"]] = m["name"]
        by_user[m["uid"]].append(m)
    all_words, user_words = Counter(), {}
    for uid, ms in by_user.items():
        user_words[uid] = Counter(w for m in ms for w in words(m["text"]))
        all_words.update(user_words[uid])
    n_words = sum(all_words.values())
    replies = Counter((m["uid"], m["reply_to"]) for m in msgs if m["reply_to"] and m["reply_to"] != m["uid"]
                      and m["reply_to"] in names)
    ranked = sorted(by_user, key=lambda u: -len(by_user[u]))
    rank = {u: i + 1 for i, u in enumerate(ranked)}

    people = {}
    for uid in ranked:
        ms = by_user[uid]
        if len(ms) < MIN_MSGS:
            continue
        hours = Counter(m["dt"].hour for m in ms)
        days = Counter(m["dt"].date() for m in ms)
        out_r = Counter({b: c for (a, b), c in replies.items() if a == uid})
        in_r = Counter({a: c for (a, b), c in replies.items() if b == uid})
        best = max([m for m in ms if quotable(m)] or ms, key=react_total)
        people[uid] = {
            "uid": uid, "name": names[uid], "messages": len(ms), "rank": rank[uid],
            "share": round(100 * len(ms) / len(msgs), 1),
            "channels": top(Counter(m["ch"] for m in ms), 3),
            "peak_hour": hours.most_common(1)[0][0],
            "hours": [hours.get(h, 0) for h in range(24)],
            "night_owl": round(100 * sum(hours.get(h, 0) for h in range(0, 5)) / len(ms)),
            "streak": longest_streak(set(days)),
            "active_days": len(days),
            "busiest_day": [days.most_common(1)[0][0].isoformat(), days.most_common(1)[0][1]],
            "words": signature_words(user_words[uid], all_words, sum(user_words[uid].values()), n_words),
            "emoji": top(Counter(e for m in ms for e in emojis(m["text"])), 5),
            "reactions": sum(react_total(m) for m in ms),
            "top_message": quote(best, names) if react_total(best) >= 3 and quotable(best) else None,
            "replies_to": [[names[u], c] for u, c in out_r.most_common(3)],
            "replied_by": [[names[u], c] for u, c in in_r.most_common(3)],
            "avg_len": round(sum(len(m["text"]) for m in ms) / len(ms)),
            "files": sum(m["files"] for m in ms),
            "first": (lambda f: {"date": f["dt"].date().isoformat(), "text": readable(f["text"], names)[:200]})(
                next((m for m in ms if quotable(m)), ms[0])),
            "sharplab": activity.get(uid, {}),
        }

    months = Counter(m["dt"].strftime("%Y-%m") for m in msgs)
    days = Counter(m["dt"].date() for m in msgs)
    duos = Counter()
    for (a, b), c in replies.items():
        duos[tuple(sorted((a, b)))] += c
    server = {
        "messages": len(msgs), "members": len(by_user), "wrapped_people": len(people),
        "from": msgs[0]["dt"].date().isoformat(), "to": msgs[-1]["dt"].date().isoformat(),
        "channels": top(Counter(m["ch"] for m in msgs), 8),
        "months": sorted(months.items()),
        "hours": [sum(1 for m in msgs if m["dt"].hour == h) for h in range(24)],
        "busiest_day": [days.most_common(1)[0][0].isoformat(), days.most_common(1)[0][1]],
        "top_talkers": [[names[u], len(by_user[u]), u] for u in ranked[:10]],
        "words": top(all_words, 25),
        "emoji": top(Counter(e for m in msgs for e in emojis(m["text"]))
                     + Counter({e: c for m in msgs for e, c in m["reacts"]}), 10),
        "top_messages": [quote(m, names) for m in sorted(filter(quotable, msgs), key=react_total, reverse=True)[:8]],
        "duos": [[names[a], names[b], c] for (a, b), c in duos.most_common(5)],
        "reactions": sum(react_total(m) for m in msgs),
        "files": sum(m["files"] for m in msgs),
    }
    return server, people, by_user


async def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("dump")
    ap.add_argument("out")
    ap.add_argument("--since", default="2026-01-01")
    ap.add_argument("--no-llm", action="store_true")
    a = ap.parse_args()
    msgs = sorted(load(a.dump), key=lambda m: m["ts"])
    activity = await queries.get_wrapped_activity(a.since)
    server, people, by_user = build(msgs, activity)
    if not a.no_llm:
        llm = await llm_pass(people, by_user, msgs, Path(a.out).with_name("llm_cache.json"))
        server["llm"] = llm.get("__server__")
        for uid, p in people.items():
            p["llm"] = llm.get(uid)
    Path(a.out).write_text(json.dumps({"year": a.since[:4], "built": datetime.now(ET).isoformat(),
                                       "server": server, "people": people}))
    print(f"wrapped: {server['messages']} msgs, {len(people)} people → {a.out}")


if __name__ == "__main__":
    asyncio.run(main())
