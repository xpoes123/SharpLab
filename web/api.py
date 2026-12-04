"""SharpLab Web API — leaderboards + game engine + sports dashboard."""

import asyncio
import json
import os
import time
from collections import defaultdict
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from math import isqrt

import aiosqlite
from fastapi import FastAPI, Path, Query, Request, WebSocket
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from db.schema import init_db
from shared.elo import championship_points
from web.sudoku import router as sudoku_router, sudoku_websocket, cleanup_stale_rooms
from web.figgie import router as figgie_router, figgie_websocket, cleanup_stale_figgie_rooms
from web.bingo import router as bingo_router, bingo_websocket, cleanup_stale_bingo_rooms
from web.trading_floor import router as tf_router, tf_websocket, cleanup_stale_tf_rooms
from web.solitairechess import router as sc_router, solchess_websocket, cleanup_stale_solchess_rooms
from web.minesweeper import router as minesweeper_router, minesweeper_websocket, cleanup_stale_minesweeper_rooms
from web.blotto import router as blotto_router, blotto_websocket, cleanup_stale_blotto_rooms
from web.tictactoe import router as tictactoe_router, tictactoe_websocket, cleanup_stale_tictactoe_rooms
from web.connect4 import router as connect4_router, connect4_websocket, cleanup_stale_connect4_rooms
from web.beauty import router as beauty_router, beauty_websocket, cleanup_stale_beauty_rooms
from web.rps import router as rps_router, rps_websocket, cleanup_stale_rps_rooms
from web.battleship import router as battleship_router, battleship_websocket, cleanup_stale_battleship_rooms
from web.reversi import router as reversi_router, reversi_websocket, cleanup_stale_reversi_rooms
from web.liarsdice import router as liarsdice_router, liarsdice_websocket, cleanup_stale_liarsdice_rooms
from web.penalties import router as penalties_router, penalties_websocket, cleanup_stale_penalties_rooms
from web.pd import router as pd_router, pd_websocket, cleanup_stale_pd_rooms
from web.contraband import router as contraband_router, contraband_websocket, cleanup_stale_contraband_rooms
from web.wall import router as wall_router, wall_websocket
from web.wall_bets import router as wall_bets_router
from web.wall_election import router as wall_election_router
from web.wall_election_live import router as wall_election_live_router
from web.wallstreet import router as wallstreet_router, wallstreet_websocket, cleanup_stale_wallstreet_rooms, refund_all_wallstreet_rooms
from web.hq import router as hq_router, quote_refresh_loop
from web.cards import router as cards_router
from web.casino import router as casino_router
from web.arcade import router as arcade_router
from web.g_wordle import router as wordle_router
from web.g_geo import router as geo_router
from web.g_pokedle import router as pokedle_router
from web.g_mastermind import router as mastermind_router
from web.g_mathsprint import router as mathsprint_router
from web.g_zetamac import router as zetamac_router
from web.g_pokehoops import router as pokehoops_router
from web.g_tallgrass import router as tallgrass_router
from web.vid import router as vid_router
from web.g_math24 import router as math24_router
from web.g_countdown import router as countdown_router
from web.g_nbaguess import router as nbaguess_router
from web.g_stockguess import router as stockguess_router
from web.g_quizbowl import router as quizbowl_router
from web.g_sequence import router as sequence_router
from web.g_valorant import router as valorant_router
from web.g_showdown import router as showdown_router
from web.blackjack import router as blackjack_router
from web.baccarat import router as baccarat_router
from web.breakout import router as breakout_router
from web.videopoker import router as videopoker_router
from web.hilo import router as hilo_router
from web.craps import router as craps_router
from web.crapless import router as crapless_router
from web.horserace import router as horserace_router
from web.sicbo import router as sicbo_router
from web.threecardpoker import router as threecardpoker_router
from web.sim import router as sim_router
from web.daily import router as daily_router
from web.wrapped import router as wrapped_router
from web import inflight
from web.uth import router as uth_router
from web.paigow import router as paigow_router

DB_PATH = os.environ.get("SHARPLAB_DB_PATH", "data/sharplab.db")

_ANALYTICS_RATE: dict[str, list[float]] = defaultdict(list)


def _ts(s: str | None) -> datetime | None:
    """Parse a UTC ISO 8601 string (tolerating a trailing 'Z') to a datetime."""
    if not s:
        return None
    try:
        return datetime.fromisoformat(s.replace("Z", "+00:00"))
    except ValueError:
        return None


def _consensus_fair(payloads) -> dict | None:
    """Average de-vigged (no-vig) home win probability across books that quote a
    two-way moneyline. This is the market's *fair* number — the honest CLV
    benchmark, with the bookmaker margin stripped out."""
    from shared.odds_utils import devig_two_way
    probs = []
    for p in payloads:
        if not p:
            continue
        h, a = p.get("ml_home"), p.get("ml_away")
        if h is None or a is None:
            continue
        try:
            hp, _ = devig_two_way(h, a)
        except (ValueError, ZeroDivisionError):
            continue
        probs.append(hp)
    if not probs:
        return None
    home = sum(probs) / len(probs)
    return {"home": round(home * 100, 1), "away": round((1 - home) * 100, 1), "books": len(probs)}


def _is_pregame(captured_at: str | None, start_time: str | None) -> bool:
    """True if a snapshot was taken at/before tip-off. Polls captured after the
    game starts are LIVE in-game prices, not the closing line — exclude them so
    every open/close reflects the pre-match market only."""
    c, s = _ts(captured_at), _ts(start_time)
    if c is None:
        return False
    if s is None:
        return True  # unknown start → keep (can't prove it's in-game)
    return c <= s + timedelta(minutes=2)  # tiny grace for clock skew


@asynccontextmanager
async def lifespan(app: FastAPI):
    await init_db()
    try:
        await inflight.restore_all()   # bring back any hands persisted at the last shutdown
    except Exception:
        pass
    cleanup_task = asyncio.create_task(cleanup_stale_rooms())
    figgie_cleanup_task = asyncio.create_task(cleanup_stale_figgie_rooms())
    bingo_cleanup_task = asyncio.create_task(cleanup_stale_bingo_rooms())
    tf_cleanup_task = asyncio.create_task(cleanup_stale_tf_rooms())
    sc_cleanup_task = asyncio.create_task(cleanup_stale_solchess_rooms())
    ms_cleanup_task = asyncio.create_task(cleanup_stale_minesweeper_rooms())
    blotto_cleanup_task = asyncio.create_task(cleanup_stale_blotto_rooms())
    ttt_cleanup_task = asyncio.create_task(cleanup_stale_tictactoe_rooms())
    c4_cleanup_task = asyncio.create_task(cleanup_stale_connect4_rooms())
    beauty_cleanup_task = asyncio.create_task(cleanup_stale_beauty_rooms())
    rps_cleanup_task = asyncio.create_task(cleanup_stale_rps_rooms())
    bs_cleanup_task = asyncio.create_task(cleanup_stale_battleship_rooms())
    rev_cleanup_task = asyncio.create_task(cleanup_stale_reversi_rooms())
    ld_cleanup_task = asyncio.create_task(cleanup_stale_liarsdice_rooms())
    pen_cleanup_task = asyncio.create_task(cleanup_stale_penalties_rooms())
    pd_cleanup_task = asyncio.create_task(cleanup_stale_pd_rooms())
    contraband_cleanup_task = asyncio.create_task(cleanup_stale_contraband_rooms())
    wallstreet_cleanup_task = asyncio.create_task(cleanup_stale_wallstreet_rooms())
    quote_task = asyncio.create_task(quote_refresh_loop())   # keep HQ stock prices warm
    yield
    # Snapshot open hands so a deploy/restart resumes them instead of dropping the player mid-game.
    try:
        await inflight.persist_all()
    except Exception:
        pass
    quote_task.cancel()
    cleanup_task.cancel()
    figgie_cleanup_task.cancel()
    bingo_cleanup_task.cancel()
    tf_cleanup_task.cancel()
    sc_cleanup_task.cancel()
    ms_cleanup_task.cancel()
    blotto_cleanup_task.cancel()
    ttt_cleanup_task.cancel()
    c4_cleanup_task.cancel()
    beauty_cleanup_task.cancel()
    rps_cleanup_task.cancel()
    bs_cleanup_task.cancel()
    rev_cleanup_task.cancel()
    ld_cleanup_task.cancel()
    pen_cleanup_task.cancel()
    pd_cleanup_task.cancel()
    contraband_cleanup_task.cancel()
    wallstreet_cleanup_task.cancel()
    await refund_all_wallstreet_rooms()  # in-memory rooms die with the process — return buy-ins


app = FastAPI(title="SharpLab", docs_url=None, redoc_url=None, lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["https://sharplab.djiang.xyz", "http://localhost:8000"],
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type", "X-Api-Key", "Authorization"],
)

# Mount game routers
app.include_router(sudoku_router)
app.include_router(figgie_router)
app.include_router(bingo_router)
app.include_router(tf_router)
app.include_router(sc_router)
app.include_router(minesweeper_router)
app.include_router(blotto_router)
app.include_router(hq_router)
app.include_router(cards_router)
app.include_router(casino_router)
app.include_router(arcade_router)
app.include_router(wordle_router)
app.include_router(geo_router)
app.include_router(pokedle_router)
app.include_router(mastermind_router)
app.include_router(mathsprint_router)
app.include_router(zetamac_router)
app.include_router(pokehoops_router)
app.include_router(tallgrass_router)
app.include_router(vid_router)
app.include_router(math24_router)
app.include_router(countdown_router)
app.include_router(nbaguess_router)
app.include_router(stockguess_router)
app.include_router(quizbowl_router)
app.include_router(sequence_router)
app.include_router(showdown_router)
app.include_router(valorant_router)
app.include_router(blackjack_router)
app.include_router(baccarat_router)
app.include_router(breakout_router)
app.include_router(videopoker_router)
app.include_router(hilo_router)
app.include_router(craps_router)
app.include_router(crapless_router)
app.include_router(horserace_router)
app.include_router(sicbo_router)
app.include_router(threecardpoker_router)
app.include_router(sim_router)
app.include_router(daily_router)
app.include_router(wrapped_router)
app.include_router(uth_router)
app.include_router(paigow_router)
app.include_router(tictactoe_router)
app.include_router(connect4_router)
app.include_router(beauty_router)
app.include_router(rps_router)
app.include_router(battleship_router)
app.include_router(reversi_router)
app.include_router(liarsdice_router)
app.include_router(penalties_router)
app.include_router(pd_router)
app.include_router(contraband_router)
app.include_router(wallstreet_router)
app.include_router(wall_router)
app.include_router(wall_bets_router)
app.include_router(wall_election_router)
app.include_router(wall_election_live_router)


# WebSocket endpoint (not on the API router — different path pattern)
@app.websocket("/ws/wall")
async def ws_wall(websocket: WebSocket):
    await wall_websocket(websocket)


@app.websocket("/ws/sudoku/{room_id}")
async def ws_sudoku(websocket: WebSocket, room_id: str):
    await sudoku_websocket(websocket, room_id)


@app.websocket("/ws/figgie/{room_id}")
async def ws_figgie(websocket: WebSocket, room_id: str):
    await figgie_websocket(websocket, room_id)


@app.websocket("/ws/bingo/{room_id}")
async def ws_bingo(websocket: WebSocket, room_id: str):
    await bingo_websocket(websocket, room_id)


@app.websocket("/ws/tradingfloor/{room_id}")
async def ws_tradingfloor(websocket: WebSocket, room_id: str):
    await tf_websocket(websocket, room_id)


@app.websocket("/ws/solitairechess/{room_id}")
async def ws_solitairechess(websocket: WebSocket, room_id: str):
    await solchess_websocket(websocket, room_id)


@app.websocket("/ws/minesweeper/{room_id}")
async def ws_minesweeper(websocket: WebSocket, room_id: str):
    await minesweeper_websocket(websocket, room_id)


@app.websocket("/ws/blotto/{room_id}")
async def ws_blotto(websocket: WebSocket, room_id: str):
    await blotto_websocket(websocket, room_id)


@app.websocket("/ws/tictactoe/{room_id}")
async def ws_tictactoe(websocket: WebSocket, room_id: str):
    await tictactoe_websocket(websocket, room_id)


@app.websocket("/ws/connect4/{room_id}")
async def ws_connect4(websocket: WebSocket, room_id: str):
    await connect4_websocket(websocket, room_id)


@app.websocket("/ws/beauty/{room_id}")
async def ws_beauty(websocket: WebSocket, room_id: str):
    await beauty_websocket(websocket, room_id)


@app.websocket("/ws/rps/{room_id}")
async def ws_rps(websocket: WebSocket, room_id: str):
    await rps_websocket(websocket, room_id)


@app.websocket("/ws/battleship/{room_id}")
async def ws_battleship(websocket: WebSocket, room_id: str):
    await battleship_websocket(websocket, room_id)


@app.websocket("/ws/reversi/{room_id}")
async def ws_reversi(websocket: WebSocket, room_id: str):
    await reversi_websocket(websocket, room_id)




@app.websocket("/ws/liarsdice/{room_id}")
async def ws_liarsdice(websocket: WebSocket, room_id: str):
    await liarsdice_websocket(websocket, room_id)


@app.websocket("/ws/penalties/{room_id}")
async def ws_penalties(websocket: WebSocket, room_id: str):
    await penalties_websocket(websocket, room_id)


@app.websocket("/ws/pd/{room_id}")
async def ws_pd(websocket: WebSocket, room_id: str):
    await pd_websocket(websocket, room_id)


@app.websocket("/ws/contraband/{room_id}")
async def ws_contraband(websocket: WebSocket, room_id: str):
    await contraband_websocket(websocket, room_id)


@app.websocket("/ws/wallstreet/{room_id}")
async def ws_wallstreet(websocket: WebSocket, room_id: str):
    await wallstreet_websocket(websocket, room_id)

# ── Static data (replicated from bot cogs to avoid importing bot deps) ───────

GAME_LABELS: dict[str, str] = {
    "blackjack": "Blackjack",
    "plinko": "Plinko",
    "craps": "Craps",
    "hilo": "Hi-Lo",
    "roulette": "Roulette",
    "crash": "Crash",
    "videopoker": "Video Poker",
    "uth": "Texas Hold'em",
    "baccarat": "Baccarat",
    "breakout": "Breakout Blackjack",
    "paigow": "Pai Gow",
    "bingo": "Bingo",
    "horserace": "Horse Race",
    "stockmarket": "Stock Market",
    "stockguess": "Stock Guess",
    "math24": "Math 24",
    "countdown": "Countdown",
    "mastermind": "Mastermind",
    "liarsdice": "Liar's Dice",
    "slots": "Slots",
    "nbasim": "NBA Sim",
    "nflsim": "NFL Sim",
    "mlbsim": "MLB Sim",
    "tennissim": "Tennis Sim",
    "soccersim": "Soccer Sim",
    "penalties": "Penalties",
    "tictactoe": "Tic Tac Toe",
    "rps": "Rock Paper Scissors",
    "geography": "Geography",
    "wordle": "Wordle",
    "nba-trivia": "NBA Trivia",
    "nfl-trivia": "NFL Trivia",
    "sudoku": "Sudoku Sprint",
    "duel": "Duels",
    "tournament": "Tournaments",
    "figgie": "Figgie",
    "mathsprint": "Math Sprint",
    "zetamac": "Zetamac",
    "tradingfloor": "Trading Floor",
    "solitaire-chess": "Solitaire Chess",
    "minesweeper": "Minesweeper Race",
    "blotto": "Colonel Blotto",
    "beauty": "Beauty Contest",
    "pd": "Prisoner's Dilemma",
    "contraband": "Contraband",
    "wallstreet": "Wall Street Poker",
    "pokehoops": "Poké Hoops",
}

ALL_ACHIEVEMENTS = [
    {"id": "first_game", "name": "First Steps", "description": "Play your first casino game", "category": "Progression", "emoji": "\U0001f3ae"},
    {"id": "play_10", "name": "Regular", "description": "Play 10 casino games", "category": "Progression", "emoji": "\U0001f3af"},
    {"id": "play_100", "name": "Grinder", "description": "Play 100 casino games", "category": "Progression", "emoji": "\u2699\ufe0f"},
    {"id": "play_500", "name": "Veteran", "description": "Play 500 casino games", "category": "Progression", "emoji": "\U0001f396\ufe0f"},
    {"id": "first_win", "name": "Winner", "description": "Win your first casino game", "category": "Winning", "emoji": "\U0001f3c6"},
    {"id": "streak_3", "name": "Hot Streak", "description": "Win 3 games in a row", "category": "Winning", "emoji": "\U0001f525"},
    {"id": "streak_5", "name": "On Fire", "description": "Win 5 games in a row", "category": "Winning", "emoji": "\U0001f525"},
    {"id": "streak_10", "name": "Unstoppable", "description": "Win 10 games in a row", "category": "Winning", "emoji": "\U0001f4a5"},
    {"id": "big_win", "name": "Big Winner", "description": "Profit 1000+ coins in one game", "category": "Winning", "emoji": "\U0001f4b0"},
    {"id": "jackpot", "name": "Jackpot", "description": "Profit 5000+ coins in one game", "category": "Winning", "emoji": "\U0001f48e"},
    {"id": "explore_5", "name": "Explorer", "description": "Play 5 different games", "category": "Diversity", "emoji": "\U0001f5fa\ufe0f"},
    {"id": "explore_15", "name": "World Traveler", "description": "Play 15 different games", "category": "Diversity", "emoji": "\U0001f30d"},
    {"id": "explore_all", "name": "Completionist", "description": "Play every casino game at least once", "category": "Diversity", "emoji": "\u2b50"},
    {"id": "duel_win", "name": "Challenger", "description": "Win a duel", "category": "Social", "emoji": "\u2694\ufe0f"},
    {"id": "duel_10", "name": "Duelist", "description": "Win 10 duels", "category": "Social", "emoji": "\U0001f5e1\ufe0f"},
    {"id": "tourney_win", "name": "Tournament Victor", "description": "Win a tournament", "category": "Social", "emoji": "\U0001f3c5"},
    {"id": "tourney_5", "name": "Champion", "description": "Win 5 tournaments", "category": "Social", "emoji": "\U0001f451"},
    {"id": "daily_1", "name": "Task Master", "description": "Complete a daily challenge", "category": "Daily", "emoji": "\U0001f4cb"},
    {"id": "daily_all", "name": "Dedicated", "description": "Complete all 3 daily challenges in one day", "category": "Daily", "emoji": "\U0001f4cb"},
    {"id": "daily_7", "name": "Devoted", "description": "Complete all daily challenges 7 days in a row", "category": "Daily", "emoji": "\U0001f5d3\ufe0f"},
    {"id": "coins_5k", "name": "Thousandaire", "description": "Reach 5,000 coin balance", "category": "Wealth", "emoji": "\U0001f4b5"},
    {"id": "coins_25k", "name": "Wealthy", "description": "Reach 25,000 coin balance", "category": "Wealth", "emoji": "\U0001f4b0"},
    {"id": "coins_100k", "name": "Mogul", "description": "Reach 100,000 coin balance", "category": "Wealth", "emoji": "\U0001f911"},
    {"id": "wager_50k", "name": "High Roller", "description": "Wager 50,000+ total coins", "category": "Wealth", "emoji": "\U0001f3b2"},
    {"id": "wager_500k", "name": "Whale", "description": "Wager 500,000+ total coins", "category": "Wealth", "emoji": "\U0001f40b"},
]

ACHIEVEMENTS_BY_ID = {a["id"]: a for a in ALL_ACHIEVEMENTS}

ELO_GAME_LABELS: dict[str, str] = {
    "speed_math": "Speed Math",
    "trivia": "Trivia",
    "guess_number": "Guess the Number",
    "tictactoe": "Tic Tac Toe",
    "word_scramble": "Word Scramble",
    "nim": "Nim",
    "battleship": "Battleship",
    "rps": "Rock Paper Scissors",
    "pokemon": "Pokemon",
    "valorant": "Valorant Guess",
    "math24": "Math 24",
    "mathsprint": "Math Sprint",
    "zetamac": "Zetamac",
    "geography": "Geography",
    "wordle": "Wordle",
    "countdown": "Countdown",
    "quizbowl": "Quiz Bowl",
    "mastermind": "Mastermind",
    "liarsdice": "Liar's Dice",
    "stockguess": "Stock Guess",
    "nba-trivia": "NBA Trivia",
    "nfl-trivia": "NFL Trivia",
    "sudoku": "Sudoku Sprint",
    "figgie": "Figgie",
    "tradingfloor": "Trading Floor",
    "minesweeper": "Minesweeper Race",
    "blotto": "Colonel Blotto",
}

MIN_ELO_GAMES = 5


def compute_level(xp: int) -> int:
    return isqrt(xp // 50) + 1


def xp_for_level(level: int) -> int:
    return 50 * (level - 1) ** 2


# ── DB helpers ───────────────────────────────────────────────────────────────


async def _db() -> aiosqlite.Connection:
    db = await aiosqlite.connect(DB_PATH)
    db.row_factory = aiosqlite.Row
    await db.execute("PRAGMA query_only = ON")
    return db


async def _fetch_all(sql: str, params: tuple = ()) -> list[dict]:
    db = await _db()
    try:
        cursor = await db.execute(sql, params)
        return [dict(r) for r in await cursor.fetchall()]
    finally:
        await db.close()


async def _fetch_one(sql: str, params: tuple = ()) -> dict | None:
    db = await _db()
    try:
        cursor = await db.execute(sql, params)
        row = await cursor.fetchone()
        return dict(row) if row else None
    finally:
        await db.close()


# ── Username enrichment ──────────────────────────────────────────────────────


async def _enrich_users(rows: list[dict], user_key: str = "discord_user") -> list[dict]:
    """Add username and avatar_url from discord_users cache."""
    if not rows:
        return rows
    user_ids = list({r[user_key] for r in rows})
    placeholders = ",".join("?" for _ in user_ids)
    cache = await _fetch_all(
        f"SELECT discord_user, username, avatar_url FROM discord_users "
        f"WHERE discord_user IN ({placeholders})",
        tuple(user_ids),
    )
    lookup = {r["discord_user"]: r for r in cache}
    for row in rows:
        cached = lookup.get(row[user_key])
        row["username"] = cached["username"] if cached else f"User {row[user_key][:8]}"
        row["avatar_url"] = cached["avatar_url"] if cached else None
    return rows


# ── API Endpoints ────────────────────────────────────────────────────────────


@app.get("/api/v1/health")
async def health():
    try:
        row = await _fetch_one(
            "SELECT COUNT(DISTINCT discord_user) AS players FROM casino_wallets"
        )
        players = row["players"] if row else 0
        db_size = os.path.getsize(DB_PATH) / (1024 * 1024)
        return {"status": "ok", "players": players, "db_size_mb": round(db_size, 1)}
    except Exception as e:
        return JSONResponse({"status": "error", "detail": str(e)}, status_code=500)


@app.get("/api/v1/casino/leaderboard")
async def casino_leaderboard(limit: int = Query(25, ge=1, le=100)):
    rows = await _fetch_all(
        """SELECT
                w.discord_user,
                w.balance,
                COALESCE(SUM(h.wagered), 0) AS total_wagered,
                COALESCE(SUM(h.payout), 0)  AS total_payout,
                COALESCE(SUM(h.payout) - SUM(h.wagered), 0) AS net_profit,
                COUNT(h.id) AS rounds
            FROM casino_wallets w
            LEFT JOIN casino_history h ON w.discord_user = h.discord_user
            GROUP BY w.discord_user
            ORDER BY w.balance DESC
            LIMIT ?""",
        (limit,),
    )
    await _enrich_users(rows)
    return {"leaderboard": rows}


@app.get("/api/v1/casino/leaderboard/{game}")
async def casino_game_leaderboard(game: str, limit: int = Query(25, ge=1, le=100)):
    if game not in GAME_LABELS:
        return JSONResponse({"error": f"Unknown game: {game}"}, status_code=404)
    rows = await _fetch_all(
        """SELECT
                discord_user,
                COALESCE(SUM(wagered), 0) AS total_wagered,
                COALESCE(SUM(payout), 0)  AS total_payout,
                COALESCE(SUM(payout) - SUM(wagered), 0) AS net_profit,
                COUNT(*) AS rounds
            FROM casino_history
            WHERE game = ?
            GROUP BY discord_user
            ORDER BY net_profit DESC
            LIMIT ?""",
        (game, limit),
    )
    for row in rows:
        row["roi"] = round(
            (row["net_profit"] / row["total_wagered"] * 100) if row["total_wagered"] else 0, 1,
        )
    await _enrich_users(rows)
    return {"game": game, "game_label": GAME_LABELS[game], "leaderboard": rows}


@app.get("/api/v1/trading/leaderboard")
async def trading_leaderboard(limit: int = Query(25, ge=1, le=100)):
    rows = await _fetch_all(
        """SELECT
                discord_user,
                SUM(payout) - SUM(wager) AS net_profit,
                SUM(wager) AS total_wagered,
                COUNT(*) AS num_bets,
                SUM(CASE WHEN status = 'won' THEN 1 ELSE 0 END) AS num_won,
                SUM(CASE WHEN status = 'lost' THEN 1 ELSE 0 END) AS num_lost,
                CASE WHEN SUM(wager) > 0
                    THEN (SUM(payout) - SUM(wager)) * 100.0 / SUM(wager)
                    ELSE 0
                END AS roi,
                AVG(clv) AS avg_clv
            FROM paper_bets
            WHERE status IN ('won', 'lost', 'push')
            GROUP BY discord_user
            ORDER BY net_profit DESC
            LIMIT ?""",
        (limit,),
    )
    for row in rows:
        row["roi"] = round(row["roi"] or 0, 1)
        row["avg_clv"] = round(row["avg_clv"], 2) if row["avg_clv"] else None
    await _enrich_users(rows)
    return {"leaderboard": rows}


@app.get("/api/v1/elo/games")
async def elo_games():
    return {"games": [{"key": k, "label": v} for k, v in ELO_GAME_LABELS.items()]}


@app.get("/api/v1/elo/standings")
async def elo_standings(limit: int = Query(50, ge=1, le=100)):
    """F1-style championship standings across all ELO games."""
    # Fetch all qualified ratings
    rows = await _fetch_all(
        """SELECT discord_user, game, rating, games_played, wins, losses, draws
           FROM elo_ratings
           WHERE games_played >= ?
           ORDER BY game, rating DESC""",
        (MIN_ELO_GAMES,),
    )

    if not rows:
        return {"standings": []}

    # Group by game, compute positions
    by_game: dict[str, list[dict]] = {}
    for r in rows:
        by_game.setdefault(r["game"], []).append(r)

    player_points: dict[str, int] = {}
    player_breakdown: dict[str, list[dict]] = {}
    player_best_rating: dict[str, float] = {}
    player_total_games: dict[str, int] = {}

    for game_key, lb in by_game.items():
        label = ELO_GAME_LABELS.get(game_key, game_key)
        for pos, entry in enumerate(lb, 1):
            pts = championship_points(pos)
            if pts == 0:
                break
            uid = entry["discord_user"]
            player_points[uid] = player_points.get(uid, 0) + pts
            player_breakdown.setdefault(uid, []).append({
                "game": label,
                "rating": round(entry["rating"]),
                "position": pos,
                "points": pts,
            })

    # Collect best rating and total games for each player with points
    for r in rows:
        uid = r["discord_user"]
        if uid not in player_points:
            continue
        if uid not in player_best_rating or r["rating"] > player_best_rating[uid]:
            player_best_rating[uid] = r["rating"]
        player_total_games[uid] = player_total_games.get(uid, 0) + r["games_played"]

    sorted_players = sorted(
        player_points.items(), key=lambda x: x[1], reverse=True,
    )[:limit]

    standings = []
    for uid, total_pts in sorted_players:
        standings.append({
            "discord_user": uid,
            "total_points": total_pts,
            "best_rating": round(player_best_rating.get(uid, 1000)),
            "total_games": player_total_games.get(uid, 0),
            "breakdown": player_breakdown.get(uid, []),
        })

    await _enrich_users(standings)
    return {"standings": standings}


@app.get("/api/v1/elo/leaderboard/{game}")
async def elo_game_leaderboard(game: str, limit: int = Query(50, ge=1, le=100)):
    if game not in ELO_GAME_LABELS:
        return JSONResponse({"error": f"Unknown game: {game}"}, status_code=404)

    rows = await _fetch_all(
        """SELECT discord_user, rating, games_played, wins, losses, draws, peak_rating
           FROM elo_ratings
           WHERE game = ? AND games_played >= ?
           ORDER BY rating DESC
           LIMIT ?""",
        (game, MIN_ELO_GAMES, limit),
    )

    await _enrich_users(rows)
    return {"game": game, "game_label": ELO_GAME_LABELS[game], "leaderboard": rows}


@app.get("/api/v1/player/{user_id}")
async def player_profile(user_id: str):
    # Username
    cached = await _fetch_one(
        "SELECT username, avatar_url FROM discord_users WHERE discord_user = ?",
        (user_id,),
    )
    username = cached["username"] if cached else f"User {user_id[:8]}"
    avatar_url = cached["avatar_url"] if cached else None

    # XP / Level
    xp_row = await _fetch_one(
        "SELECT total_xp, level FROM user_xp WHERE discord_user = ?", (user_id,),
    )
    total_xp = xp_row["total_xp"] if xp_row else 0
    level = xp_row["level"] if xp_row else 1
    next_level_xp = xp_for_level(level + 1)

    # Casino balance
    bal_row = await _fetch_one(
        "SELECT balance FROM casino_wallets WHERE discord_user = ?", (user_id,),
    )
    balance = bal_row["balance"] if bal_row else 0

    # Casino stats
    casino = await _fetch_one(
        """SELECT
                COALESCE(SUM(wagered), 0) AS total_wagered,
                COALESCE(SUM(payout), 0)  AS total_payout,
                COALESCE(SUM(payout) - SUM(wagered), 0) AS net_profit,
                COUNT(*) AS rounds
            FROM casino_history WHERE discord_user = ?""",
        (user_id,),
    )

    # Per-game breakdown
    per_game = await _fetch_all(
        """SELECT
                game,
                COALESCE(SUM(wagered), 0) AS total_wagered,
                COALESCE(SUM(payout), 0)  AS total_payout,
                COALESCE(SUM(payout) - SUM(wagered), 0) AS net_profit,
                COUNT(*) AS rounds
            FROM casino_history WHERE discord_user = ?
            GROUP BY game ORDER BY rounds DESC""",
        (user_id,),
    )
    for row in per_game:
        row["game_label"] = GAME_LABELS.get(row["game"], row["game"])

    # Paper trading stats
    paper = await _fetch_one(
        """SELECT
                COALESCE(SUM(wager), 0) AS total_wagered,
                COALESCE(SUM(payout), 0) AS total_payout,
                COALESCE(SUM(payout) - SUM(wager), 0) AS net_profit,
                SUM(CASE WHEN status = 'won' THEN 1 ELSE 0 END) AS num_won,
                SUM(CASE WHEN status = 'lost' THEN 1 ELSE 0 END) AS num_lost,
                SUM(CASE WHEN status = 'push' THEN 1 ELSE 0 END) AS num_push,
                AVG(clv) AS avg_clv
            FROM paper_bets
            WHERE discord_user = ? AND status IN ('won', 'lost', 'push')""",
        (user_id,),
    )

    # Achievements
    unlocked = await _fetch_all(
        "SELECT achievement_id, unlocked_at FROM user_achievements "
        "WHERE discord_user = ? ORDER BY unlocked_at ASC",
        (user_id,),
    )
    unlocked_ids = {a["achievement_id"] for a in unlocked}
    achievements = []
    for a in ALL_ACHIEVEMENTS:
        achievements.append({
            **a,
            "unlocked": a["id"] in unlocked_ids,
        })

    # Duels
    duel = await _fetch_one(
        """SELECT
               SUM(CASE WHEN winner_id = ? THEN 1 ELSE 0 END) AS wins,
               SUM(CASE WHEN winner_id IS NOT NULL AND winner_id != ? THEN 1 ELSE 0 END) AS losses
           FROM duels
           WHERE status = 'finished'
             AND (challenger_id = ? OR opponent_id = ?)""",
        (user_id, user_id, user_id, user_id),
    )

    # Tournaments
    tourney = await _fetch_one(
        """SELECT
               COUNT(*) AS entries,
               SUM(CASE WHEN final_place = 1 THEN 1 ELSE 0 END) AS wins,
               COALESCE(SUM(payout), 0) AS total_payout
           FROM tournament_entries WHERE discord_user = ?""",
        (user_id,),
    )

    # ELO ratings
    elo_rows = await _fetch_all(
        """SELECT game, rating, games_played, wins, losses, draws, peak_rating
           FROM elo_ratings WHERE discord_user = ? ORDER BY rating DESC""",
        (user_id,),
    )
    elo_ratings = []
    for r in elo_rows:
        r["game_label"] = ELO_GAME_LABELS.get(r["game"], r["game"])
        r["provisional"] = r["games_played"] < MIN_ELO_GAMES
        elo_ratings.append(r)

    return {
        "user_id": user_id,
        "username": username,
        "avatar_url": avatar_url,
        "level": level,
        "total_xp": total_xp,
        "next_level_xp": next_level_xp,
        "balance": balance,
        "casino": dict(casino) if casino else {"total_wagered": 0, "total_payout": 0, "net_profit": 0, "rounds": 0},
        "per_game": per_game,
        "paper_trading": dict(paper) if paper else None,
        "achievements": achievements,
        "duels": dict(duel) if duel and duel["wins"] is not None else {"wins": 0, "losses": 0},
        "tournaments": dict(tourney) if tourney and tourney["entries"] is not None else {"entries": 0, "wins": 0, "total_payout": 0},
        "elo_ratings": elo_ratings,
    }


@app.get("/api/v1/games")
async def list_games():
    return {"games": [{"key": k, "label": v} for k, v in GAME_LABELS.items()]}


# ── Dashboard API ────────────────────────────────────────────────────────────

SOURCE_LABELS: dict[str, str] = {
    "draftkings": "DraftKings",
    "fanduel": "FanDuel",
    "betmgm": "BetMGM",
    "pinnacle": "Pinnacle",
    "kalshi": "Kalshi",
    "polymarket": "Polymarket",
}


@app.get("/api/v1/dashboard/slate")
async def dashboard_slate(sport: str = Query("all")):
    """Today's games with current odds from all tracked sources."""
    now = datetime.now(timezone.utc)
    start = (now - timedelta(days=1)).replace(hour=6, minute=0, second=0).isoformat()
    end = (now + timedelta(days=6)).isoformat()

    if sport == "all":
        games = await _fetch_all(
            "SELECT * FROM games WHERE start_time >= ? AND start_time <= ? ORDER BY start_time ASC",
            (start, end),
        )
    else:
        games = await _fetch_all(
            "SELECT * FROM games WHERE sport = ? AND start_time >= ? AND start_time <= ? ORDER BY start_time ASC",
            (sport, start, end),
        )

    game_ids = [g["game_id"] for g in games]
    if game_ids:
        placeholders = ",".join("?" for _ in game_ids)
        snapshots = await _fetch_all(
            f"""SELECT s.game_id, s.source, s.payload, s.captured_at
                FROM odds_snapshots s
                INNER JOIN (
                    SELECT game_id, source, MAX(captured_at) AS max_cap
                    FROM odds_snapshots
                    WHERE game_id IN ({placeholders}) AND kind = 'poll'
                    GROUP BY game_id, source
                ) latest ON s.game_id = latest.game_id AND s.source = latest.source
                    AND s.captured_at = latest.max_cap
                WHERE s.kind = 'poll'""",
            tuple(game_ids),
        )
    else:
        snapshots = []

    odds_by_game: dict[str, dict] = {}
    for snap in snapshots:
        gid = snap["game_id"]
        odds_by_game.setdefault(gid, {})[snap["source"]] = {
            **json.loads(snap["payload"]),
            "captured_at": snap["captured_at"],
        }

    result = []
    for g in games:
        result.append({
            "game_id": g["game_id"],
            "home_team": g["home_team"],
            "away_team": g["away_team"],
            "start_time": g["start_time"],
            "sport": g["sport"],
            "status": g["status"],
            "home_score": g.get("home_score"),
            "away_score": g.get("away_score"),
            "odds": odds_by_game.get(g["game_id"], {}),
            "fair": _consensus_fair(odds_by_game.get(g["game_id"], {}).values()),
        })
    return {"games": result, "updated_at": now.isoformat()}


@app.get("/api/v1/dashboard/line-movement/{game_id}")
async def dashboard_line_movement(game_id: str = Path(...)):
    """All poll + close snapshots for a game, chronologically."""
    game = await _fetch_one(
        "SELECT game_id, home_team, away_team, start_time, sport, status FROM games WHERE game_id = ?",
        (game_id,),
    )
    if not game:
        return JSONResponse({"error": "Game not found"}, status_code=404)

    polls = await _fetch_all(
        """SELECT source, captured_at, payload
           FROM odds_snapshots
           WHERE game_id = ? AND kind = 'poll'
           ORDER BY captured_at ASC""",
        (game_id,),
    )
    closes = await _fetch_all(
        """SELECT source, captured_at, payload
           FROM odds_snapshots
           WHERE game_id = ? AND kind = 'close'
           ORDER BY captured_at ASC""",
        (game_id,),
    )

    snap_list = []
    for s in polls:
        # Pre-match analysis only — drop in-game live prices captured after tip.
        if not _is_pregame(s["captured_at"], game["start_time"]):
            continue
        snap_list.append({
            "source": s["source"],
            "captured_at": s["captured_at"],
            **json.loads(s["payload"]),
        })

    close_map: dict[str, dict] = {}
    for s in closes:
        close_map[s["source"]] = {
            "captured_at": s["captured_at"],
            **json.loads(s["payload"]),
        }

    return {
        **game,
        "snapshots": snap_list,
        "close": close_map,
    }


@app.get("/api/v1/dashboard/results")
async def dashboard_results(sport: str = Query("all"), limit: int = Query(10, ge=1, le=50)):
    """Recently completed games with scores and closing line analysis."""
    if sport == "all":
        games = await _fetch_all(
            """SELECT game_id, home_team, away_team, start_time, sport, status,
                      home_score, away_score
               FROM games
               WHERE status = 'final' AND home_score IS NOT NULL
               ORDER BY start_time DESC LIMIT ?""",
            (limit,),
        )
    else:
        games = await _fetch_all(
            """SELECT game_id, home_team, away_team, start_time, sport, status,
                      home_score, away_score
               FROM games
               WHERE status = 'final' AND home_score IS NOT NULL AND sport = ?
               ORDER BY start_time DESC LIMIT ?""",
            (sport, limit),
        )

    pref = ["draftkings", "fanduel", "betmgm", "caesars", "fanatics"]
    game_ids = [g["game_id"] for g in games]
    if game_ids:
        _ph = ",".join("?" * len(game_ids))
        all_polls_rows = await _fetch_all(
            f"SELECT game_id, source, captured_at, payload FROM odds_snapshots "
            f"WHERE game_id IN ({_ph}) AND kind = 'poll' ORDER BY captured_at ASC",
            tuple(game_ids),
        )
        all_closes_rows = await _fetch_all(
            f"SELECT game_id, source, captured_at, payload FROM odds_snapshots "
            f"WHERE game_id IN ({_ph}) AND kind = 'close'",
            tuple(game_ids),
        )
    else:
        all_polls_rows, all_closes_rows = [], []
    polls_by_game: dict[str, list] = {gid: [] for gid in game_ids}
    for r in all_polls_rows:
        polls_by_game[r["game_id"]].append(r)
    closes_by_game: dict[str, list] = {gid: [] for gid in game_ids}
    for r in all_closes_rows:
        closes_by_game[r["game_id"]].append(r)

    results = []
    for g in games:
        polls = polls_by_game.get(g["game_id"], [])
        closes = closes_by_game.get(g["game_id"], [])
        close_meta = {r["source"]: (r["captured_at"], json.loads(r["payload"])) for r in closes}
        close_by = {s: p for s, (c, p) in close_meta.items()}
        poll_by: dict[str, list] = {}
        poll_cap: dict[str, str] = {}  # last pre-tip poll capture time per source
        for r in polls:
            # Pre-match only: the closing line is the last poll BEFORE tip-off.
            if not _is_pregame(r["captured_at"], g["start_time"]):
                continue
            poll_by.setdefault(r["source"], []).append(json.loads(r["payload"]))
            poll_cap[r["source"]] = r["captured_at"]  # ordered ASC → ends as the last

        # One book for open + close: prefer one with a real close, else most polled.
        book = (next((b for b in pref if b in close_by), None)
                or next((b for b in pref if b in poll_by), None)
                or next(iter(close_by), None) or next(iter(poll_by), None))
        open_line = poll_by.get(book, [None])[0] if book else None
        # Real close snapshot if we have one, else the last poll as a close proxy.
        close = close_by.get(book) or (poll_by.get(book, [None])[-1] if book else None)
        close_is_real = book in close_by

        margin = g["home_score"] - g["away_score"] if g["home_score"] is not None else None
        combined = (g["home_score"] + g["away_score"]) if g["home_score"] is not None else None

        # Fair (no-vig) consensus across ALL books, open vs close — the honest
        # closing-line value benchmark.
        open_fair = _consensus_fair([v[0] for v in poll_by.values() if v])
        close_fair = _consensus_fair([close_by.get(s) or (poll_by.get(s) or [None])[-1]
                                      for s in set(close_by) | set(poll_by)])

        # How fresh the close is: minutes before tip it was captured (the closing
        # line's quality). Real tip-off captures are seconds-to-minutes; proxies
        # are the last poll, so up to the poll interval old.
        close_cap = close_meta[book][0] if book in close_meta else poll_cap.get(book)
        cap_dt, start_dt = _ts(close_cap), _ts(g["start_time"])
        close_lead_min = round((start_dt - cap_dt).total_seconds() / 60) if (cap_dt and start_dt) else None

        entry: dict = {**g, "book": book, "open": open_line, "close": close,
                       "close_is_real": close_is_real, "open_fair": open_fair, "close_fair": close_fair,
                       "close_lead_min": close_lead_min}
        if close and margin is not None:
            spread = close.get("spread")
            total = close.get("total")
            if spread is not None:
                ats = margin + spread
                entry["ats_margin"] = ats
                entry["home_covered"] = ats > 0 if ats != 0 else None
            if total is not None and combined is not None:
                entry["total_result"] = "over" if combined > total else ("under" if combined < total else "push")
                entry["total_margin"] = round(abs(combined - total), 1)

        results.append(entry)

    return {"results": results}


@app.post("/api/v1/analytics/event")
async def analytics_event(request: Request):
    """Record a cookieless analytics event (pageview / duration). Privacy-friendly:
    IPs are SHA-256 hashed and truncated, never stored raw."""
    import hashlib
    body_bytes = await request.body()
    if len(body_bytes) > 4096:
        raise HTTPException(status_code=413, detail="Payload too large")
    client_ip = request.client.host if request.client else "unknown"
    now = time.time()
    window = [t for t in _ANALYTICS_RATE[client_ip] if now - t < 60]
    if len(window) >= 30:
        raise HTTPException(status_code=429, detail="Too many requests")
    _ANALYTICS_RATE[client_ip] = window + [now]
    try:
        body = json.loads(body_bytes)
    except Exception:
        return JSONResponse({"ok": False}, status_code=400)
    etype = str(body.get("type", ""))[:32]
    if etype not in ("pageview", "duration"):
        return JSONResponse({"ok": False}, status_code=400)
    ua = (request.headers.get("user-agent") or "")[:240]
    fwd = request.headers.get("x-forwarded-for", "")
    ip = fwd.split(",")[0].strip() if fwd else (request.client.host if request.client else "")
    ip_hash = hashlib.sha256(ip.encode()).hexdigest()[:16] if ip else ""
    extras = {k: v for k, v in body.items() if k not in ("type", "sid", "page", "ref", "ts")}
    if extras:
        extras = {k[:64]: str(v)[:256] for k, v in list(extras.items())[:5]}
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "INSERT INTO web_events (ts, sid, type, page, ref, ua, ip_hash, data) VALUES (?,?,?,?,?,?,?,?)",
            (int(body.get("ts") or 0), str(body.get("sid", ""))[:64], etype,
             str(body.get("page", ""))[:300], str(body.get("ref", ""))[:300], ua, ip_hash,
             json.dumps(extras) if extras else None),
        )
        await db.commit()
    return {"ok": True}


@app.get("/api/v1/analytics/stats")
async def analytics_stats(request: Request):
    """Aggregate site analytics for the /hq/analytics dashboard — owner only."""
    from web import auth
    owner = os.environ.get("OWNER_DISCORD_ID", "")
    sess = auth.read_session(request)
    if not owner or not sess or str(sess.get("id")) != owner:
        return JSONResponse({"error": "forbidden"}, status_code=403)
    now = int(datetime.now(timezone.utc).timestamp() * 1000)
    day = 86_400_000

    async def one(sql, args=()):
        row = await _fetch_one(sql, args)
        return (list(row.values())[0] if row else 0) or 0

    total_pv = await one("SELECT COUNT(*) FROM web_events WHERE type='pageview'")
    uniques = await one("SELECT COUNT(DISTINCT sid) FROM web_events")
    pv_24h = await one("SELECT COUNT(*) FROM web_events WHERE type='pageview' AND ts > ?", (now - day,))
    pv_7d = await one("SELECT COUNT(*) FROM web_events WHERE type='pageview' AND ts > ?", (now - 7 * day,))
    uniq_7d = await one("SELECT COUNT(DISTINCT sid) FROM web_events WHERE ts > ?", (now - 7 * day,))

    top_pages = await _fetch_all(
        "SELECT page, COUNT(*) AS views, COUNT(DISTINCT sid) AS visitors FROM web_events "
        "WHERE type='pageview' GROUP BY page ORDER BY views DESC LIMIT 20")
    referrers = await _fetch_all(
        "SELECT ref, COUNT(*) AS count FROM web_events WHERE type='pageview' AND ref != '' "
        "AND ref NOT LIKE '%sharplab.djiang.xyz%' GROUP BY ref ORDER BY count DESC LIMIT 12")
    dwell = await _fetch_all(
        "SELECT page, AVG(CAST(json_extract(data,'$.ms') AS REAL))/1000.0 AS avg_sec, COUNT(*) AS n "
        "FROM web_events WHERE type='duration' AND data IS NOT NULL GROUP BY page ORDER BY n DESC LIMIT 20")
    daily = await _fetch_all(
        "SELECT (ts/?)*? AS day, COUNT(*) AS views, COUNT(DISTINCT sid) AS visitors FROM web_events "
        "WHERE type='pageview' AND ts > ? GROUP BY day ORDER BY day", (day, day, now - 30 * day))

    # Signed-in members: who has logged in (OAuth) and how often they visit.
    members = await _fetch_all(
        "SELECT json_extract(data,'$.username') AS handle, "
        "SUM(type='member_visit') AS visits, SUM(type='login') AS logins, "
        "MAX(ts) AS last_seen, MIN(ts) AS first_seen "
        "FROM web_events WHERE type IN ('member_visit','login') AND data IS NOT NULL "
        "GROUP BY handle ORDER BY visits DESC, last_seen DESC LIMIT 100")

    return {
        "total_pageviews": total_pv, "unique_visitors": uniques,
        "pv_24h": pv_24h, "pv_7d": pv_7d, "uniq_7d": uniq_7d,
        "top_pages": top_pages, "referrers": referrers,
        "dwell": [d for d in dwell if d.get("avg_sec")], "daily": daily,
        "members": [m for m in members if m.get("handle")],
    }


@app.get("/api/v1/dashboard/injuries")
async def dashboard_injuries():
    """Current injury report sorted by severity."""
    rows = await _fetch_all(
        """SELECT player_name, team, status, detail, updated_at
           FROM injuries
           WHERE status IN ('Out', 'Doubtful', 'Questionable', 'Day-To-Day')
           ORDER BY
               CASE status
                   WHEN 'Out' THEN 0
                   WHEN 'Doubtful' THEN 1
                   WHEN 'Questionable' THEN 2
                   WHEN 'Day-To-Day' THEN 3
                   ELSE 4
               END,
               team, player_name"""
    )
    return {"injuries": rows}
