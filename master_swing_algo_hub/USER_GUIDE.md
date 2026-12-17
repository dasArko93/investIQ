# Master Swing Algo Hub — Complete User Guide

A practical, step-by-step playbook for using the **🎯 Master Swing Algo Hub** page inside **InvestIQ** to run a disciplined, 30-minute-per-evening swing trading routine on NSE Large & Mid Cap cash equities (CNC).

> **Core Principle:** Swing trading is a process-driven business capturing **5% to 15% directional swings over 2 to 15 trading days**. Your long-term compounding depends **20% on setup selection** and **80% on strict risk management, position sizing, and emotional discipline**. All orders are placed manually in your broker app using the exact numbers calculated here.

---

## 1. The Daily 30-Minute Evening Workflow (After 3:45 PM IST)

1. **Refresh Data (1 min):** Open **🎯 Master Swing Algo Hub** in the InvestIQ sidebar and click **🔄 Refresh Data** in the top right (data is cached for 20 minutes by default to avoid Yahoo Finance rate limits).
2. **Check the Market Regime Gate (2 min):** Click the regime pill in the header (`🟢 RISK ON | 🟡 CAUTION | 🔴 RISK OFF`).
3. **Filter for Actionable Setups (5 min):** In **📈 Watchlist & Chart**, click **Signals Only** (or scan **Large Cap** / **Mid Cap**).
4. **Verify Structure & Filters (10 min):** Inspect the price chart across `1M`, `3M`, `6M`, and `1Y` timeframes, check the **PDF Filter Badges**, and confirm clean S&R structure.
5. **Size, Score & Sanity-Check (5 min):** Click **Size This Trade →**, move to **🧮 Size & Score**, verify Portfolio Heat, score the setup out of 10, and complete the 9-point checklist.
6. **Execute & Journal (5 min):** Copy the generated **Swing Ticket**, place your CNC delivery order + GTT Stop-Loss in your broker app, and log the trade in **🧠 Strategies, Tax & Journal → Trade Journal**.

---

## 2. Step-by-Step Feature Breakdown

### A. Market Regime Gate (Header Popover)
- **Trend Gate:** Is **Nifty 50** trading above its **200 SMA**?
- **Volatility Gate:** Is **India VIX** below your stress threshold (default `20.0`, adjustable from `12.0` to `35.0`)?

| Regime Status | Trigger Condition | Action & Risk Sizing Rule |
| :--- | :--- | :--- |
| **🟢 RISK ON** | Nifty > 200 SMA **and** VIX < Limit | Full **1.0%–2.0%** risk per trade permitted. |
| **🟡 CAUTION** | Nifty < 200 SMA **or** VIX ≥ Limit | Cut risk per trade in **half** (e.g., **0.5%** instead of 1.0%). |
| **🔴 RISK OFF** | Nifty < 200 SMA **and** VIX ≥ Limit | **Halt all new long entries.** Manage/trail existing open positions only. |

---

### B. Watchlist & Chart (Tab 1)
- **Editable Universe (`watchlist.json`):** Expand **+ Add / Remove Ticker** to add/remove `.NS` stocks with Cap Tier and Sector. Avoid SEBI **ASM / T2T** stocks, stocks `< ₹100`, or turnover `< ₹10 Cr`.
- **Timeframe Dropdown:** Switch between `1M (22 Bars)`, `3M (63 Bars)`, `6M (120 Bars)`, and `1Y (252 Bars)` to inspect both macro structure (200 SMA) and tight bases (20 EMA / 50 EMA).
- **PDF Filter Badges:**
  - **✅ 3M Impulse (`≥ 30%`):** Strong institutional accumulation over 63 bars.
  - **✅ Pullback (`≤ 25%`):** Shallow retracement from 63-day high.
  - **✅ Turnover (`> ₹10 Cr` & Price `> ₹100`):** Institutional liquidity.
  - **🟣 Purple Dot Vol:** High-velocity single-day surge (`> 5%` move with `> 5L` shares).
- Click **Size This Trade →** to send the selected stock's Entry, ATR Stop-Loss, and Ticker straight to Tab 2.

---

### C. Size & Score (Tab 2)
- **Position Sizer:** Computes exact share quantity:
  `Qty = floor((Trading Capital × Risk %) / (Entry − Stop-Loss))`
  Toggle between **Manual SL** (chart support level) and **ATR(14) × k** (`2.0×` for Pullback/Breakout, `1.5×` for Squeeze).
- **Copyable Trade Ticket:** Ready-to-copy summary for placing manual CNC + GTT orders.
- **Portfolio Heat & Risk Math:** Automatically aggregates risk from all `Open` journal trades. Warns if Open Heat exceeds **6%** or if any single sector has **> 2 open positions**. Includes Drawdown Recovery and Break-Even Win Rate charts.
- **5-Point Setup Scorer (`/10`):** `8–10 = Execute`, `6–7 = Watchlist`, `< 6 = Reject`.
- **9-Point Pre-Trade Sanity Checklist:** Complete all 9 checks (including earnings/RBI event calendar) before executing.

---

### D. Strategies, Tax & Journal (Tab 3)
- **3 Algo-Ready Strategies:**
  1. **Trend Pullback (RSI Mean Reversion):** `Close > 200 SMA` AND (`RSI(2) < 10` OR `RSI(3) < 15`). Stop: `2 × ATR(14)`. Exit: `Close > 5 SMA` or `RSI(2) > 70` (10-bar time stop).
  2. **Donchian / Volatility Breakout:** `Close > prior 20D High` AND `Vol > 1.5× 20D Avg` AND `ADX(14) > 20`. Stop: `2 × ATR(14)`. Exit: `Close < 10D Low`.
  3. **Bollinger Squeeze Expansion:** `BB Width(20,2)` in bottom 20th %ile of past 120 bars (within 5 bars) AND `Close > Upper BB` with `Vol > 1.5× 20D Avg`. Stop: `1.5 × ATR(14)`. Exit: `Close < 20 SMA`.
- **Tax & Friction (FY 2025-26):** Live CNC net P&L calculator deducting STT (`0.1%` buy + `0.1%` sell), Stamp Duty (`0.015%` buy), GST (`18%` on fees), and STCG Sec 111A (`20% + 4% cess = 20.8%`).
- **Trade Journal (`journal.db`):** Log `Open` trades to track live Portfolio Heat; close them with Exit Price to auto-calculate CNC friction, Net P&L, R-Multiple, Win Rate, and Avg R.

---

## 3. Managing an Open Trade (6-Phase Lifecycle)
1. **Initial Entry:** Place CNC Buy + immediate GTT Stop-Loss.
2. **Breakeven Stop:** After `+10% to +12%` (or `+1R to +1.5R`), raise GTT SL to Entry.
3. **Optional Pyramiding:** Add a smaller 2nd tranche only on a tight secondary base above the rising 10/20 EMA with its own SL.
4. **Sell Into Strength:** Book 50%–75% into parabolic climax volume spikes (`+25% to +45%`).
5. **Final Trail Exit:** Trail the remainder on a daily close below the 10 EMA / 20 EMA (or strategy exit rule).
6. **Weekly Review:** Close trades in the Journal, prune weak stocks below 200 SMA, and check upcoming earnings every Sunday.
