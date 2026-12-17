"""Quantitative screening, technical indicators, strategy signals, and regime gate."""

from __future__ import annotations

import json
import math
import pickle
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import yfinance as yf

ROOT_DIR = Path(__file__).resolve().parent.parent
WATCHLIST_PATH = ROOT_DIR / "watchlist.json"
DISK_CACHE_PATH = ROOT_DIR / ".yf_cache.pkl"
CACHE_TTL_SECONDS = 60 * 60  # 60 minutes

# In-memory TTL cache
_CACHE: dict[str, Any] = {
    "history_ts": 0.0,
    "history": {},  # symbol -> pd.DataFrame
    "regime_ts": 0.0,
    "regime": None,
    "screened_key": None,
    "screened": None,
}


def load_watchlist_config() -> list[dict[str, str]]:
    if not WATCHLIST_PATH.exists():
        return []
    with open(WATCHLIST_PATH, "r", encoding="utf-8") as f:
        return json.load(f)


def save_watchlist_config(items: list[dict[str, str]]) -> None:
    with open(WATCHLIST_PATH, "w", encoding="utf-8") as f:
        json.dump(items, f, indent=2)


def _safe_float(val: Any, digits: int = 2) -> float | None:
    if val is None:
        return None
    try:
        f = float(val)
        if math.isnan(f) or math.isinf(f):
            return None
        return round(f, digits)
    except (TypeError, ValueError):
        return None


def _compute_rsi(series: pd.Series, period: int) -> pd.Series:
    delta = series.diff()
    gain = delta.clip(lower=0.0)
    loss = -delta.clip(upper=0.0)
    avg_gain = gain.ewm(alpha=1.0 / period, min_periods=period, adjust=False).mean()
    avg_loss = loss.ewm(alpha=1.0 / period, min_periods=period, adjust=False).mean()
    rs = avg_gain / avg_loss.replace(0.0, np.nan)
    rsi = 100.0 - (100.0 / (1.0 + rs))
    return rsi.fillna(50.0)


def _compute_atr(df: pd.DataFrame, period: int = 14) -> pd.Series:
    high = df["High"]
    low = df["Low"]
    prev_close = df["Close"].shift(1)
    tr = pd.concat(
        [
            (high - low).abs(),
            (high - prev_close).abs(),
            (low - prev_close).abs(),
        ],
        axis=1,
    ).max(axis=1)
    return tr.ewm(alpha=1.0 / period, min_periods=period, adjust=False).mean()


def _compute_adx(df: pd.DataFrame, period: int = 14) -> pd.Series:
    high = df["High"]
    low = df["Low"]
    up_move = high.diff()
    down_move = -low.diff()

    plus_dm = pd.Series(
        np.where((up_move > down_move) & (up_move > 0), up_move, 0.0),
        index=df.index,
    )
    minus_dm = pd.Series(
        np.where((down_move > up_move) & (down_move > 0), down_move, 0.0),
        index=df.index,
    )

    atr = _compute_atr(df, period).replace(0.0, np.nan)
    plus_di = 100.0 * plus_dm.ewm(alpha=1.0 / period, min_periods=period, adjust=False).mean() / atr
    minus_di = 100.0 * minus_dm.ewm(alpha=1.0 / period, min_periods=period, adjust=False).mean() / atr
    dx = 100.0 * (plus_di - minus_di).abs() / (plus_di + minus_di).replace(0.0, np.nan)
    return dx.ewm(alpha=1.0 / period, min_periods=period, adjust=False).mean().fillna(0.0)


def _compute_obv(df: pd.DataFrame) -> pd.Series:
    direction = np.sign(df["Close"].diff().fillna(0.0))
    return (direction * df["Volume"].fillna(0.0)).cumsum()


def _download_single(symbol: str, period: str = "15mo") -> pd.DataFrame | None:
    try:
        df = yf.download(
            symbol,
            period=period,
            interval="1d",
            auto_adjust=True,
            progress=False,
            threads=False,
        )
        if df is None or df.empty:
            return None
        if isinstance(df.columns, pd.MultiIndex):
            df.columns = [c[0] for c in df.columns]
        df = df[["Open", "High", "Low", "Close", "Volume"]].dropna(subset=["Close"])
        if len(df) < 25:
            return None
        return df
    except Exception:
        return None


def _batch_download(symbols: list[str], period: str = "15mo", chunk_size: int = 50) -> dict[str, pd.DataFrame]:
    result: dict[str, pd.DataFrame] = {}
    if not symbols:
        return result

    for i in range(0, len(symbols), chunk_size):
        chunk = symbols[i : i + chunk_size]
        try:
            raw = yf.download(
                tickers=chunk,
                period=period,
                interval="1d",
                auto_adjust=True,
                group_by="ticker",
                progress=False,
                threads=True,
            )
            if raw is None or raw.empty:
                continue

            if len(chunk) == 1:
                sym = chunk[0]
                df = raw.copy()
                if isinstance(df.columns, pd.MultiIndex):
                    df.columns = [c[0] for c in df.columns]
                df = df[["Open", "High", "Low", "Close", "Volume"]].dropna(subset=["Close"])
                if len(df) >= 25:
                    result[sym] = df
                continue

            top_cols = set(raw.columns.get_level_values(0))
            for sym in chunk:
                try:
                    if sym in top_cols:
                        sub = raw[sym][["Open", "High", "Low", "Close", "Volume"]].dropna(subset=["Close"])
                        if len(sub) >= 25:
                            result[sym] = sub
                except Exception:
                    continue
        except Exception:
            for sym in chunk:
                sub = _download_single(sym, period=period)
                if sub is not None:
                    result[sym] = sub
    return result


def _load_disk_cache() -> None:
    if _CACHE["history"] or not DISK_CACHE_PATH.exists():
        return
    try:
        with open(DISK_CACHE_PATH, "rb") as f:
            payload = pickle.load(f)
        if isinstance(payload, dict) and payload.get("history"):
            _CACHE["history"] = payload["history"]
            _CACHE["history_ts"] = float(payload.get("history_ts", 0.0))
    except Exception:
        pass


def _save_disk_cache() -> None:
    try:
        with open(DISK_CACHE_PATH, "wb") as f:
            pickle.dump(
                {"history_ts": _CACHE["history_ts"], "history": _CACHE["history"]},
                f,
            )
    except Exception:
        pass


def get_history_map(symbols: list[str], force_refresh: bool = False) -> dict[str, pd.DataFrame]:
    _load_disk_cache()
    now = time.time()
    cache_expired = (now - _CACHE["history_ts"]) > CACHE_TTL_SECONDS
    missing = [s for s in symbols if s not in _CACHE["history"]]

    if force_refresh or cache_expired:
        downloaded = _batch_download(symbols)
        if downloaded:
            _CACHE["history"] = downloaded
            _CACHE["history_ts"] = now
            _CACHE["screened"] = None
            _save_disk_cache()
    elif missing:
        downloaded = _batch_download(missing)
        if downloaded:
            _CACHE["history"].update(downloaded)
            if not _CACHE["history_ts"]:
                _CACHE["history_ts"] = now
            _CACHE["screened"] = None
            _save_disk_cache()

    return {s: _CACHE["history"][s] for s in symbols if s in _CACHE["history"]}


def enrich_dataframe(df: pd.DataFrame) -> pd.DataFrame:
    d = df.copy()
    close = d["Close"]
    high = d["High"]
    low = d["Low"]
    vol = d["Volume"].fillna(0.0)

    d["SMA5"] = close.rolling(5).mean()
    d["EMA20"] = close.ewm(span=20, adjust=False).mean()
    d["SMA20"] = close.rolling(20).mean()
    d["EMA50"] = close.ewm(span=50, adjust=False).mean()
    d["SMA200"] = close.rolling(200, min_periods=50).mean()

    d["ATR14"] = _compute_atr(d, 14)
    d["RSI2"] = _compute_rsi(close, 2)
    d["RSI3"] = _compute_rsi(close, 3)
    d["RSI14"] = _compute_rsi(close, 14)
    d["ADX14"] = _compute_adx(d, 14)

    std20 = close.rolling(20).std()
    d["BB_UPPER"] = d["SMA20"] + 2.0 * std20
    d["BB_LOWER"] = d["SMA20"] - 2.0 * std20
    d["BB_WIDTH"] = (d["BB_UPPER"] - d["BB_LOWER"]) / d["SMA20"].replace(0.0, np.nan)

    # BB Width percentile over past 120 trading days
    def _pct_rank(arr: np.ndarray) -> float:
        valid = arr[~np.isnan(arr)]
        if len(valid) < 10:
            return 50.0
        cur = valid[-1]
        return float((valid <= cur).sum() / len(valid) * 100.0)

    d["BB_WIDTH_PCTILE"] = d["BB_WIDTH"].rolling(120, min_periods=20).apply(_pct_rank, raw=True)

    d["HIGH20_PRIOR"] = high.shift(1).rolling(20).max()
    d["LOW10_PRIOR"] = low.shift(1).rolling(10).min()
    d["LOW5_PRIOR"] = low.shift(1).rolling(5).min()
    d["AVG_VOL20"] = vol.rolling(20).mean()
    d["TURNOVER_CR"] = (close * vol) / 1e7
    d["AVG_TURNOVER20_CR"] = d["TURNOVER_CR"].rolling(20).mean()
    d["OBV"] = _compute_obv(d)
    d["OBV_EMA20"] = d["OBV"].ewm(span=20, adjust=False).mean()
    d["PCT_CHG"] = close.pct_change() * 100.0
    return d


def analyze_stock(meta: dict[str, str], df: pd.DataFrame) -> dict[str, Any]:
    d = enrich_dataframe(df)
    last = d.iloc[-1]
    prev = d.iloc[-2] if len(d) >= 2 else last

    close = float(last["Close"])
    prev_close = float(prev["Close"])
    daily_chg_pct = ((close - prev_close) / prev_close * 100.0) if prev_close else 0.0

    sma5 = _safe_float(last["SMA5"])
    ema20 = _safe_float(last["EMA20"])
    sma20 = _safe_float(last["SMA20"])
    ema50 = _safe_float(last["EMA50"])
    sma200 = _safe_float(last["SMA200"])
    atr14 = _safe_float(last["ATR14"]) or round(close * 0.02, 2)
    rsi2 = _safe_float(last["RSI2"])
    rsi3 = _safe_float(last["RSI3"])
    rsi14 = _safe_float(last["RSI14"])
    adx14 = _safe_float(last["ADX14"])
    bb_upper = _safe_float(last["BB_UPPER"])
    bb_lower = _safe_float(last["BB_LOWER"])
    bb_width_pctile = _safe_float(last["BB_WIDTH_PCTILE"])
    high20_prior = _safe_float(last["HIGH20_PRIOR"])
    low10_prior = _safe_float(last["LOW10_PRIOR"])
    low5_prior = _safe_float(last["LOW5_PRIOR"])
    avg_vol20 = _safe_float(last["AVG_VOL20"], 0) or 0.0
    vol = float(last["Volume"]) if not pd.isna(last["Volume"]) else 0.0
    vol_ratio = round(vol / avg_vol20, 2) if avg_vol20 > 0 else 0.0
    avg_turnover_cr = _safe_float(last["AVG_TURNOVER20_CR"]) or 0.0
    obv_rising = bool(last["OBV"] > last["OBV_EMA20"])

    # 52-week High / Low position %
    window_252 = d.tail(252)
    high_52w = float(window_252["High"].max())
    low_52w = float(window_252["Low"].min())
    pos_52w = (
        round((close - low_52w) / (high_52w - low_52w) * 100.0, 1)
        if high_52w > low_52w
        else 50.0
    )

    # PDF Screening Rules (Manas Arora & SEBI Safety)
    w63 = d.tail(63)
    low_63 = float(w63["Low"].min())
    high_63 = float(w63["High"].max())
    impulse_3m_pct = round(((high_63 - low_63) / low_63) * 100.0, 1) if low_63 > 0 else 0.0
    pullback_pct = round(((high_63 - close) / high_63) * 100.0, 1) if high_63 > 0 else 0.0
    impulse_pass = impulse_3m_pct >= 30.0
    pullback_pass = pullback_pct <= 25.0
    liquidity_pass = (close > 100.0) and (avg_turnover_cr > 10.0)
    volume_candle_flag = (abs(daily_chg_pct) > 5.0) and (vol > 500_000)

    # 3 Algo-Ready Strategy Signals (strict binary rules on latest close)
    signals: list[dict[str, Any]] = []

    # 1. Trend Pullback (RSI Mean Reversion)
    sig_pullback = (
        sma200 is not None
        and close > sma200
        and ((rsi2 is not None and rsi2 < 10.0) or (rsi3 is not None and rsi3 < 15.0))
    )
    if sig_pullback:
        sl = round(close - 2.0 * atr14, 2)
        tgt = round(close + 2.0 * (close - sl), 2)
        signals.append(
            {
                "id": "trend_pullback",
                "name": "Trend Pullback",
                "short": "RSI Pullback",
                "reversal_confirm": bool(low5_prior is not None and close > low5_prior),
                "exit_hint": "Close > 5 SMA or RSI(2) > 70 (10-bar time stop)",
                "stop_loss": sl,
                "target": tgt,
            }
        )

    # 2. Donchian / Volatility Breakout
    sig_breakout = (
        high20_prior is not None
        and close > high20_prior
        and avg_vol20 > 0
        and vol > 1.5 * avg_vol20
        and adx14 is not None
        and adx14 > 20.0
    )
    if sig_breakout:
        sl = round(close - 2.0 * atr14, 2)
        tgt = round(close + 2.0 * (close - sl), 2)
        signals.append(
            {
                "id": "donchian_breakout",
                "name": "Donchian Breakout",
                "short": "20D Breakout",
                "exit_hint": "Close < 10-day lowest low",
                "stop_loss": sl,
                "target": tgt,
            }
        )

    # 3. Bollinger Squeeze Expansion
    recent_bb_pct = d["BB_WIDTH_PCTILE"].tail(5).dropna()
    squeeze_recent = bool((recent_bb_pct <= 20.0).any()) if len(recent_bb_pct) > 0 else False
    sig_squeeze = (
        squeeze_recent
        and bb_upper is not None
        and close > bb_upper
        and avg_vol20 > 0
        and vol > 1.5 * avg_vol20
    )
    if sig_squeeze:
        sl = round(close - 1.5 * atr14, 2)
        tgt = round(close + 2.0 * (close - sl), 2)
        signals.append(
            {
                "id": "bb_squeeze",
                "name": "BB Squeeze Expansion",
                "short": "BB Squeeze",
                "exit_hint": "Close < 20 SMA",
                "stop_loss": sl,
                "target": tgt,
            }
        )

    # Auto-suggested levels (prefer active signal's SL, else 2x ATR)
    suggested_entry = round(close, 2)
    if signals:
        suggested_sl = signals[0]["stop_loss"]
        suggested_target = signals[0]["target"]
    else:
        suggested_sl = round(close - 2.0 * atr14, 2)
        suggested_target = round(close + 2.0 * (close - suggested_sl), 2)

    return {
        "symbol": meta["symbol"],
        "ticker": meta["symbol"].replace(".NS", ""),
        "name": meta.get("name", meta["symbol"].replace(".NS", "")),
        "cap_tier": meta.get("cap_tier", "Large Cap"),
        "sector": meta.get("sector", "Equity"),
        "last_date": str(d.index[-1].date()),
        "close": round(close, 2),
        "daily_change_pct": round(daily_chg_pct, 2),
        "volume": int(vol),
        "vol_ratio": vol_ratio,
        "indicators": {
            "sma5": sma5,
            "ema20": ema20,
            "sma20": sma20,
            "ema50": ema50,
            "sma200": sma200,
            "atr14": atr14,
            "rsi2": rsi2,
            "rsi3": rsi3,
            "rsi14": rsi14,
            "adx14": adx14,
            "bb_upper": bb_upper,
            "bb_lower": bb_lower,
            "bb_width_pctile": bb_width_pctile,
            "high20_prior": high20_prior,
            "low10_prior": low10_prior,
            "avg_vol20": int(avg_vol20),
            "avg_turnover_cr": avg_turnover_cr,
            "obv_trend": "Rising" if obv_rising else "Falling",
            "high_52w": round(high_52w, 2),
            "low_52w": round(low_52w, 2),
            "pos_52w_pct": pos_52w,
        },
        "pdf_filters": {
            "impulse_3m_pct": impulse_3m_pct,
            "impulse_pass": impulse_pass,
            "pullback_pct": pullback_pct,
            "pullback_pass": pullback_pass,
            "liquidity_pass": liquidity_pass,
            "volume_candle_flag": volume_candle_flag,
        },
        "signals": signals,
        "has_signal": len(signals) > 0,
        "levels": {
            "entry": suggested_entry,
            "stop_loss": suggested_sl,
            "target": suggested_target,
            "risk_per_share": round(suggested_entry - suggested_sl, 2),
            "rrr": 2.0,
        },
    }


def get_screened_watchlist(force_refresh: bool = False) -> dict[str, Any]:
    config = load_watchlist_config()
    symbols = [item["symbol"] for item in config]
    cache_key = (tuple(symbols), _CACHE["history_ts"])
    if not force_refresh and _CACHE["screened"] is not None and _CACHE["screened_key"] == cache_key:
        return _CACHE["screened"]

    history_map = get_history_map(symbols, force_refresh=force_refresh)

    stocks: list[dict[str, Any]] = []
    errors: list[str] = []

    for meta in config:
        sym = meta["symbol"]
        df = history_map.get(sym)
        if df is None or df.empty:
            errors.append(sym)
            continue
        try:
            stocks.append(analyze_stock(meta, df))
        except Exception:
            errors.append(sym)

    payload = {
        "updated_at": datetime.now(timezone.utc).isoformat(),
        "count": len(stocks),
        "errors": errors,
        "stocks": stocks,
    }
    _CACHE["screened"] = payload
    _CACHE["screened_key"] = (tuple(symbols), _CACHE["history_ts"])
    return payload


def get_stock_chart_data(symbol: str, bars: int = 120) -> dict[str, Any] | None:
    sym = symbol.upper().strip()
    if not sym.endswith(".NS"):
        sym = f"{sym}.NS"

    config = load_watchlist_config()
    meta = next(
        (m for m in config if m["symbol"].upper() == sym),
        {"symbol": sym, "name": sym.replace(".NS", ""), "cap_tier": "Large Cap", "sector": "Equity"},
    )

    history_map = get_history_map([sym], force_refresh=False)
    df = history_map.get(sym)
    if df is None:
        df = _download_single(sym)
        if df is not None:
            _CACHE["history"][sym] = df
    if df is None or df.empty:
        return None

    summary = analyze_stock(meta, df)
    d = enrich_dataframe(df).tail(max(15, min(bars, 260)))

    series = {
        "dates": [str(idx.date()) for idx in d.index],
        "close": [_safe_float(v) for v in d["Close"]],
        "open": [_safe_float(v) for v in d["Open"]],
        "high": [_safe_float(v) for v in d["High"]],
        "low": [_safe_float(v) for v in d["Low"]],
        "volume": [int(v) if not pd.isna(v) else 0 for v in d["Volume"]],
        "pct_chg": [_safe_float(v) for v in d["PCT_CHG"]],
        "sma5": [_safe_float(v) for v in d["SMA5"]],
        "ema20": [_safe_float(v) for v in d["EMA20"]],
        "sma20": [_safe_float(v) for v in d["SMA20"]],
        "ema50": [_safe_float(v) for v in d["EMA50"]],
        "sma200": [_safe_float(v) for v in d["SMA200"]],
    }
    return {"summary": summary, "series": series}


def get_market_regime(vix_threshold: float = 20.0, force_refresh: bool = False) -> dict[str, Any]:
    now = time.time()
    if not force_refresh and _CACHE["regime"] is not None and (now - _CACHE["regime_ts"]) <= CACHE_TTL_SECONDS:
        base = dict(_CACHE["regime"])
    else:
        data = _batch_download(["^NSEI", "^INDIAVIX"], period="15mo")
        nifty_df = data.get("^NSEI")
        vix_df = data.get("^INDIAVIX")

        nifty_close = None
        nifty_chg_pct = None
        nifty_sma200 = None
        nifty_above_200 = None

        if nifty_df is not None and len(nifty_df) >= 2:
            nifty_close = _safe_float(nifty_df["Close"].iloc[-1])
            prev = float(nifty_df["Close"].iloc[-2])
            if prev and nifty_close is not None:
                nifty_chg_pct = round((nifty_close - prev) / prev * 100.0, 2)
            sma200_val = nifty_df["Close"].rolling(200, min_periods=50).mean().iloc[-1]
            nifty_sma200 = _safe_float(sma200_val)
            if nifty_close is not None and nifty_sma200 is not None:
                nifty_above_200 = bool(nifty_close > nifty_sma200)

        vix_close = None
        if vix_df is not None and len(vix_df) >= 1:
            vix_close = _safe_float(vix_df["Close"].iloc[-1])

        base = {
            "nifty_close": nifty_close,
            "nifty_change_pct": nifty_chg_pct,
            "nifty_sma200": nifty_sma200,
            "nifty_above_200": nifty_above_200,
            "india_vix": vix_close,
            "updated_at": datetime.now(timezone.utc).isoformat(),
            "data_warning": (nifty_close is None or vix_close is None),
        }
        _CACHE["regime"] = dict(base)
        _CACHE["regime_ts"] = now

    # Evaluate regime against caller's vix_threshold
    above_200 = base.get("nifty_above_200")
    vix = base.get("india_vix")
    vix_ok = (vix < vix_threshold) if vix is not None else True

    if above_200 is False and not vix_ok:
        status = "RISK OFF"
        sizing_hint = "Halt new longs (Nifty < 200 SMA & elevated VIX)"
        sizing_multiplier = 0.0
    elif above_200 is False or not vix_ok:
        status = "CAUTION"
        sizing_hint = "Cut position risk to 50% (VIX elevated or Nifty < 200 SMA)"
        sizing_multiplier = 0.5
    else:
        status = "RISK ON"
        sizing_hint = "Full 1%–2% risk sizing permitted"
        sizing_multiplier = 1.0

    base["vix_threshold"] = vix_threshold
    base["status"] = status
    base["sizing_hint"] = sizing_hint
    base["sizing_multiplier"] = sizing_multiplier
    return base
