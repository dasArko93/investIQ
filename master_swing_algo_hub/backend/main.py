"""FastAPI server for Master Swing Algo Hub — NSE Large & Mid Cap."""

from __future__ import annotations

from pathlib import Path
from typing import Literal

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from backend import db, screener

ROOT_DIR = Path(__file__).resolve().parent.parent
FRONTEND_DIR = ROOT_DIR / "frontend"

app = FastAPI(title="Master Swing Algo Hub — NSE Large & Mid Cap", version="1.0.0")

# Initialize SQLite journal DB on startup
db.init_db()


class WatchlistAddRequest(BaseModel):
    symbol: str = Field(..., min_length=2, max_length=25)
    name: str | None = None
    cap_tier: Literal["Large Cap", "Mid Cap"] = "Large Cap"
    sector: str = "Equity"


class JournalCreateRequest(BaseModel):
    trade_date: str
    symbol: str
    sector: str = ""
    setup: str
    entry_price: float = Field(..., gt=0)
    stop_loss: float = Field(..., gt=0)
    target_price: float = Field(..., gt=0)
    quantity: int = Field(..., gt=0)
    rupee_risk: float | None = None
    exit_price: float | None = None
    status: Literal["Open", "Closed"] = "Open"
    notes: str = ""


class JournalUpdateRequest(BaseModel):
    status: Literal["Open", "Closed"] | None = None
    exit_price: float | None = None
    notes: str | None = None


@app.get("/api/regime")
def api_regime(
    vix_threshold: float = Query(20.0, ge=10.0, le=45.0),
    refresh: bool = Query(False),
):
    return screener.get_market_regime(vix_threshold=vix_threshold, force_refresh=refresh)


@app.get("/api/watchlist")
def api_watchlist(refresh: bool = Query(False)):
    return screener.get_screened_watchlist(force_refresh=refresh)


@app.get("/api/stock/{symbol}")
def api_stock(symbol: str, bars: int = Query(120, ge=30, le=260)):
    data = screener.get_stock_chart_data(symbol, bars=bars)
    if data is None:
        raise HTTPException(status_code=404, detail=f"No market data found for {symbol}")
    return data


@app.post("/api/watchlist")
def api_add_watchlist(req: WatchlistAddRequest):
    sym = req.symbol.upper().strip()
    if not sym.endswith(".NS"):
        sym = f"{sym}.NS"

    items = screener.load_watchlist_config()
    if any(i["symbol"].upper() == sym for i in items):
        raise HTTPException(status_code=409, detail=f"{sym} is already in watchlist")

    entry = {
        "symbol": sym,
        "name": (req.name or sym.replace(".NS", "")).strip(),
        "cap_tier": req.cap_tier,
        "sector": req.sector.strip() or "Equity",
    }
    items.append(entry)
    screener.save_watchlist_config(items)
    return {"added": entry, "count": len(items)}


@app.delete("/api/watchlist/{symbol}")
def api_delete_watchlist(symbol: str):
    sym = symbol.upper().strip()
    if not sym.endswith(".NS"):
        sym = f"{sym}.NS"

    items = screener.load_watchlist_config()
    new_items = [i for i in items if i["symbol"].upper() != sym]
    if len(new_items) == len(items):
        raise HTTPException(status_code=404, detail=f"{sym} not found in watchlist")

    screener.save_watchlist_config(new_items)
    return {"removed": sym, "count": len(new_items)}


@app.get("/api/journal")
def api_get_journal():
    trades = db.list_trades()
    closed = [t for t in trades if t["status"] == "Closed" and t["net_pnl"] is not None]
    open_trades = [t for t in trades if t["status"] == "Open"]

    wins = [t for t in closed if t["net_pnl"] > 0]
    win_rate = round(len(wins) / len(closed) * 100.0, 1) if closed else 0.0
    avg_r = (
        round(sum(t["r_multiple"] for t in closed if t["r_multiple"] is not None) / len(closed), 2)
        if closed
        else 0.0
    )
    total_pnl = round(sum(t["net_pnl"] for t in closed), 2)
    open_risk = round(sum(t["rupee_risk"] for t in open_trades), 2)

    sector_counts: dict[str, int] = {}
    for t in open_trades:
        sec = t.get("sector") or "Other"
        sector_counts[sec] = sector_counts.get(sec, 0) + 1

    return {
        "trades": trades,
        "stats": {
            "total_trades": len(trades),
            "open_count": len(open_trades),
            "closed_count": len(closed),
            "win_rate_pct": win_rate,
            "avg_r": avg_r,
            "total_net_pnl": total_pnl,
            "open_rupee_risk": open_risk,
            "open_sector_counts": sector_counts,
        },
    }


@app.post("/api/journal")
def api_create_journal(req: JournalCreateRequest):
    return db.create_trade(req.model_dump())


@app.patch("/api/journal/{trade_id}")
def api_update_journal(trade_id: int, req: JournalUpdateRequest):
    updated = db.update_trade(trade_id, req.model_dump(exclude_none=True))
    if updated is None:
        raise HTTPException(status_code=404, detail="Trade not found")
    return updated


@app.delete("/api/journal/{trade_id}")
def api_delete_journal(trade_id: int):
    if not db.delete_trade(trade_id):
        raise HTTPException(status_code=404, detail="Trade not found")
    return {"deleted": trade_id}


# Serve static frontend
app.mount("/static", StaticFiles(directory=str(FRONTEND_DIR)), name="static")


@app.get("/")
def serve_index():
    return FileResponse(str(FRONTEND_DIR / "index.html"))
