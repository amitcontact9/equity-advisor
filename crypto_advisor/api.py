"""Drop-in FastAPI router for the advisor's app/server.py:

    from crypto_advisor.api import router as crypto_router
    app.include_router(crypto_router)

Adds GET /crypto (the tab page), GET /api/crypto/snapshot (also served as /crypto_snapshot.json,
which the page loads), POST /api/crypto/refresh.
Read-only market data; nothing here can trade or connect a wallet or exchange account.
"""
import json
import os

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse, JSONResponse

from .adapters import ROOT
from .snapshot import OUT, build

router = APIRouter()


@router.get("/crypto")
def crypto_page():
    return FileResponse(os.path.join(ROOT, "app", "static", "crypto.html"), headers={"Cache-Control": "no-store"})


@router.get("/api/crypto/snapshot")
def crypto_snapshot():
    if not os.path.exists(OUT):
        build("capture")
    with open(OUT, encoding="utf-8") as fh:
        return JSONResponse(json.load(fh))


@router.get("/crypto_snapshot.json")
def crypto_snapshot_file():
    return crypto_snapshot()


@router.post("/api/crypto/refresh")
def crypto_refresh():
    try:
        return build("live")
    except Exception as e:
        raise HTTPException(502, f"Live crypto refresh failed: {e}. The last snapshot is unchanged.")
