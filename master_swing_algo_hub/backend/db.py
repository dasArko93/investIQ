"""SQLite persistence layer for the Master Trading Journal."""

from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Any

DB_PATH = Path(__file__).resolve().parent.parent / "journal.db"


def _connect() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db() -> None:
    """Create the journal_trades table if it does not exist."""
    with _connect() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS journal_trades (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                trade_date TEXT NOT NULL,
                symbol TEXT NOT NULL,
                sector TEXT DEFAULT '',
                setup TEXT NOT NULL,
                entry_price REAL NOT NULL,
                stop_loss REAL NOT NULL,
                target_price REAL NOT NULL,
                quantity INTEGER NOT NULL,
                rupee_risk REAL NOT NULL,
                exit_price REAL,
                status TEXT NOT NULL DEFAULT 'Open',
                notes TEXT DEFAULT '',
                created_at TEXT DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        conn.commit()


def _enrich_row(row: sqlite3.Row) -> dict[str, Any]:
    item = dict(row)
    entry = float(item["entry_price"])
    sl = float(item["stop_loss"])
    qty = int(item["quantity"])
    risk_per_share = max(entry - sl, 0.0001)
    rupee_risk = float(item["rupee_risk"]) or round(risk_per_share * qty, 2)
    item["rupee_risk"] = round(rupee_risk, 2)

    if item["status"] == "Closed" and item["exit_price"] is not None:
        exit_p = float(item["exit_price"])
        gross_pnl = (exit_p - entry) * qty
        # Delivery CNC friction: 0.1% STT buy + 0.1% STT sell + 0.015% stamp duty buy
        buy_val = entry * qty
        sell_val = exit_p * qty
        stt = 0.001 * buy_val + 0.001 * sell_val
        stamp = 0.00015 * buy_val
        net_pnl = gross_pnl - stt - stamp
        r_mult = (exit_p - entry) / risk_per_share if risk_per_share > 0 else 0.0
        item["net_pnl"] = round(net_pnl, 2)
        item["r_multiple"] = round(r_mult, 2)
    else:
        item["net_pnl"] = None
        item["r_multiple"] = None
    return item


def list_trades() -> list[dict[str, Any]]:
    with _connect() as conn:
        rows = conn.execute(
            "SELECT * FROM journal_trades ORDER BY trade_date DESC, id DESC"
        ).fetchall()
    return [_enrich_row(r) for r in rows]


def create_trade(payload: dict[str, Any]) -> dict[str, Any]:
    entry = float(payload["entry_price"])
    sl = float(payload["stop_loss"])
    qty = int(payload["quantity"])
    rupee_risk = payload.get("rupee_risk")
    if rupee_risk is None or float(rupee_risk) <= 0:
        rupee_risk = round(abs(entry - sl) * qty, 2)

    status = payload.get("status") or "Open"
    exit_price = payload.get("exit_price")
    if status == "Open":
        exit_price = None

    with _connect() as conn:
        cur = conn.execute(
            """
            INSERT INTO journal_trades (
                trade_date, symbol, sector, setup, entry_price, stop_loss,
                target_price, quantity, rupee_risk, exit_price, status, notes
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                payload["trade_date"],
                payload["symbol"].upper().strip(),
                payload.get("sector", ""),
                payload["setup"],
                entry,
                sl,
                float(payload["target_price"]),
                qty,
                float(rupee_risk),
                float(exit_price) if exit_price is not None else None,
                status,
                payload.get("notes", ""),
            ),
        )
        conn.commit()
        row = conn.execute(
            "SELECT * FROM journal_trades WHERE id = ?", (cur.lastrowid,)
        ).fetchone()
    return _enrich_row(row)


def update_trade(trade_id: int, payload: dict[str, Any]) -> dict[str, Any] | None:
    with _connect() as conn:
        existing = conn.execute(
            "SELECT * FROM journal_trades WHERE id = ?", (trade_id,)
        ).fetchone()
        if not existing:
            return None

        status = payload.get("status", existing["status"])
        exit_price = payload.get("exit_price", existing["exit_price"])
        notes = payload.get("notes", existing["notes"])
        if status == "Open":
            exit_price = None

        conn.execute(
            """
            UPDATE journal_trades
            SET status = ?, exit_price = ?, notes = ?
            WHERE id = ?
            """,
            (status, float(exit_price) if exit_price is not None else None, notes, trade_id),
        )
        conn.commit()
        row = conn.execute(
            "SELECT * FROM journal_trades WHERE id = ?", (trade_id,)
        ).fetchone()
    return _enrich_row(row)


def delete_trade(trade_id: int) -> bool:
    with _connect() as conn:
        cur = conn.execute("DELETE FROM journal_trades WHERE id = ?", (trade_id,))
        conn.commit()
        return cur.rowcount > 0
