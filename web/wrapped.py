"""SharpLab Wrapped — serves data/wrapped/wrapped.json (built by scripts/wrapped_build.py) to signed-in
members only: it carries message excerpts, so it never goes in web/static."""

import json
import os
from pathlib import Path

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from web import auth

router = APIRouter(prefix="/api/v1/wrapped")
_PATH = Path(os.environ.get("WRAPPED_PATH", "data/wrapped/wrapped.json"))
_cache: tuple[float, dict] | None = None


@router.get("")
async def wrapped(request: Request):
    global _cache
    sess = auth.read_session(request)
    if not sess:
        return JSONResponse({"error": "sign in with Discord to see Wrapped"}, status_code=401)
    if not _PATH.exists():
        return JSONResponse({"error": "Wrapped isn't built yet"}, status_code=404)
    mtime = _PATH.stat().st_mtime
    if not _cache or _cache[0] != mtime:
        _cache = (mtime, json.loads(_PATH.read_text()))
    return {**_cache[1], "me": sess["id"]}
