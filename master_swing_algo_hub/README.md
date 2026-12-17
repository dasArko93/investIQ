# Master Swing Algo Hub — NSE Large & Mid Cap

A local, full-stack swing trading workstation for NSE Large & Mid Cap equities. Built with **FastAPI**, **yfinance**, **pandas/numpy**, **SQLite**, and a zero-build **Chart.js** dark-slate frontend.

> No broker APIs, authentication, or auto-execution — designed purely for EOD/delayed quantitative screening, signal detection, risk sizing, Indian tax math (FY 2025-26), and trade journaling.

## Setup & Run

```bash
cd master_swing_algo_hub
pip install -r requirements.txt
uvicorn backend.main:app --reload
```

Then open **http://127.0.0.1:8000** in your browser.

## Project Structure

- `watchlist.json` — Editable NSE Large & Mid Cap stock universe (`.NS` tickers, `cap_tier`, `sector`).
- `backend/screener.py` — `yfinance` TTL-cached data fetcher, technical indicators, Manas Arora/SEBI rules, 3 algo strategies, and Market Regime Gate (`^NSEI`, `^INDIAVIX`).
- `backend/db.py` — SQLite persistence for the Master Trading Journal (`journal.db`).
- `backend/main.py` — FastAPI REST endpoints + static frontend serving.
- `frontend/` — Minimalist dark-slate UI (`index.html`, `styles.css`, `app.js`).

## API Endpoints

- `GET /api/regime` — Nifty 50 vs 200 SMA, India VIX, and `RISK ON` / `CAUTION` / `RISK OFF` status.
- `GET /api/watchlist` — Screened universe with indicators, PDF filter flags, active signals, and suggested levels (`?refresh=true` to bypass cache).
- `GET /api/stock/{symbol}` — 120-bar OHLCV + indicator arrays for charting.
- `POST /api/watchlist` & `DELETE /api/watchlist/{symbol}` — Manage `watchlist.json`.
- `GET /api/journal`, `POST /api/journal`, `PATCH /api/journal/{id}`, `DELETE /api/journal/{id}` — SQLite Trade Journal CRUD.
