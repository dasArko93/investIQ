"""Native InvestIQ Streamlit page for Master Swing Algo Hub — NSE Large & Mid Cap."""

import os
import sys
from datetime import date
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

import altair as alt
import pandas as pd
import streamlit as st

from master_swing_algo_hub.backend import db, screener
from master_swing_algo_hub import study_charts
from utils.page_utils import render_sidebar, require_auth

st.set_page_config(
    page_title="Master Swing Algo Hub | InvestIQ",
    layout="wide",
    initial_sidebar_state="expanded",
)

require_auth()
render_sidebar()
db.init_db()


def fmt_inr(val, decimals: int = 2) -> str:
    if val is None:
        return "—"
    return f"₹{val:,.{decimals}f}"


# ---------------------------------------------------------------------------
# Cached Data Loaders (use screener's TTL cache + manual refresh)
# ---------------------------------------------------------------------------
if "swing_vix_thresh" not in st.session_state:
    st.session_state.swing_vix_thresh = 20.0
if "swing_override" not in st.session_state:
    st.session_state.swing_override = False
if "swing_refresh" not in st.session_state:
    st.session_state.swing_refresh = False

# Header + Regime Bar
h_left, h_mid, h_right = st.columns([3.2, 2.8, 1.0])
with h_left:
    st.markdown("## 🎯 Master Swing Algo Hub — NSE Large & Mid Cap")
with h_right:
    if st.button("🔄 Refresh Data", width="stretch"):
        st.session_state.swing_refresh = True

force_refresh = st.session_state.swing_refresh
st.session_state.swing_refresh = False

with st.spinner("Loading NSE EOD market data…"):
    regime = screener.get_market_regime(
        vix_threshold=st.session_state.swing_vix_thresh,
        force_refresh=force_refresh,
    )
    wl_payload = screener.get_screened_watchlist(force_refresh=force_refresh)

stocks = wl_payload.get("stocks", [])
errors = wl_payload.get("errors", [])

effective_status = "RISK ON" if st.session_state.swing_override else regime["status"]
status_emoji = {"RISK ON": "🟢", "CAUTION": "🟡", "RISK OFF": "🔴"}.get(effective_status, "⚪")

with h_mid:
    nifty_txt = f"{regime['nifty_close']:,.2f}" if regime.get("nifty_close") else "—"
    nifty_chg = f" ({regime['nifty_change_pct']:+.2f}%)" if regime.get("nifty_change_pct") is not None else ""
    vix_txt = f"{regime['india_vix']:.2f}" if regime.get("india_vix") is not None else "—"
    with st.popover(f"{status_emoji} {effective_status}  |  Nifty {nifty_txt}{nifty_chg}  |  VIX {vix_txt}", width="stretch"):
        st.markdown("**Market Regime Gate**")
        st.caption(regime["sizing_hint"])
        c1, c2 = st.columns(2)
        c1.metric("Nifty vs 200 SMA", nifty_txt, f"200 SMA: {regime.get('nifty_sma200') or '—'}")
        c2.metric("India VIX", vix_txt, f"Limit: {st.session_state.swing_vix_thresh:.1f}")
        st.session_state.swing_vix_thresh = st.slider(
            "VIX Stress Threshold", 12.0, 35.0, float(st.session_state.swing_vix_thresh), 0.5
        )
        st.session_state.swing_override = st.toggle(
            "Manual Override (Force RISK ON)", value=st.session_state.swing_override
        )

if errors:
    st.warning(f"Yahoo Finance could not load {len(errors)} ticker(s): {', '.join(errors)}")

# ---------------------------------------------------------------------------
# 5-Tab Navigation
# ---------------------------------------------------------------------------
tab1, tab2, tab3, tab4, tab5 = st.tabs([
    "📈 Watchlist & Chart",
    "🧮 Size & Score",
    "🧠 Strategies, Tax & Journal",
    "📚 Study Guide",
    "📊 Chart Study Guide",
])

# ===========================================================================
# TAB 1: WATCHLIST & CHART
# ===========================================================================
with tab1:
    left_col, right_col = st.columns([1.15, 2.35], gap="large")

    with left_col:
        filter_mode = st.segmented_control(
            "Filter",
            ["All", "Large Cap", "Mid Cap", "Signals Only"],
            default="All",
            label_visibility="collapsed",
        )
        search_q = st.text_input("Search", placeholder="Search ticker or sector…", label_visibility="collapsed")

        with st.expander("+ Add / Remove Ticker"):
            with st.form("add_ticker_form", clear_on_submit=True):
                new_sym = st.text_input("NSE Ticker", placeholder="e.g. BAJFINANCE.NS")
                c_cap, c_sec = st.columns(2)
                new_cap = c_cap.selectbox("Cap Tier", ["Large Cap", "Mid Cap"])
                new_sec = c_sec.text_input("Sector", value="Equity")
                new_name = st.text_input("Company Name (optional)")
                if st.form_submit_button("Save Ticker", width="stretch") and new_sym.strip():
                    sym = new_sym.upper().strip()
                    if not sym.endswith(".NS"):
                        sym += ".NS"
                    cfg = screener.load_watchlist_config()
                    if not any(i["symbol"].upper() == sym for i in cfg):
                        cfg.append({
                            "symbol": sym,
                            "name": (new_name or sym.replace(".NS", "")).strip(),
                            "cap_tier": new_cap,
                            "sector": new_sec.strip() or "Equity",
                        })
                        screener.save_watchlist_config(cfg)
                        st.success(f"Added {sym}")
                        st.rerun()
                    else:
                        st.info(f"{sym} is already in watchlist.")

            if stocks:
                rem_sym = st.selectbox("Remove Ticker", ["—"] + [s["symbol"] for s in stocks])
                if rem_sym != "—" and st.button("Remove Selected", width="stretch"):
                    cfg = [i for i in screener.load_watchlist_config() if i["symbol"] != rem_sym]
                    screener.save_watchlist_config(cfg)
                    st.success(f"Removed {rem_sym}")
                    st.rerun()

        # Filter watchlist
        filtered = []
        q = (search_q or "").lower().strip()
        for s in stocks:
            if filter_mode == "Large Cap" and s["cap_tier"] != "Large Cap":
                continue
            if filter_mode == "Mid Cap" and s["cap_tier"] != "Mid Cap":
                continue
            if filter_mode == "Signals Only" and not s["has_signal"]:
                continue
            if q and q not in s["ticker"].lower() and q not in s["name"].lower() and q not in s["sector"].lower():
                continue
            filtered.append(s)

        sig_count = sum(1 for s in filtered if s["has_signal"])
        st.caption(f"Showing **{len(filtered)}** of {len(stocks)} stocks · **{sig_count}** active signal(s)")

        if not filtered:
            st.info("No stocks match this filter.")
        else:
            labels = [
                f"{s['ticker']}  ·  {fmt_inr(s['close'])}  ({s['daily_change_pct']:+.2f}%)"
                + (f"  ⚡ {s['signals'][0]['short']}" if s["has_signal"] else "")
                for s in filtered
            ]
            default_idx = 0
            if "swing_selected_sym" in st.session_state:
                for i, s in enumerate(filtered):
                    if s["symbol"] == st.session_state.swing_selected_sym:
                        default_idx = i
                        break
            with st.container(height=540, border=False):
                chosen_label = st.radio(
                    "Watchlist",
                    labels,
                    index=default_idx,
                    label_visibility="collapsed",
                )
            chosen_stock = filtered[labels.index(chosen_label)]
            st.session_state.swing_selected_sym = chosen_stock["symbol"]

    with right_col:
        sel_sym = st.session_state.get("swing_selected_sym")
        tf_map = {
            "1M (22 Bars)": 22,
            "3M (63 Bars)": 63,
            "6M (120 Bars)": 120,
            "1Y (252 Bars)": 252,
        }
        tf_default = st.session_state.get("swing_tf", "6M (120 Bars)")
        bars_to_fetch = tf_map.get(tf_default, 120)
        chart_data = screener.get_stock_chart_data(sel_sym, bars=bars_to_fetch) if sel_sym else None

        if not chart_data:
            st.info("Select a stock from the watchlist to inspect its chart and levels.")
        else:
            s = chart_data["summary"]
            ind = s["indicators"]
            pf = s["pdf_filters"]
            lvl = s["levels"]
            ser = chart_data["series"]

            # Stock Header
            hc1, hc2 = st.columns([2, 1])
            hc1.markdown(f"### {s['ticker']} — {s['name']}")
            hc1.caption(f"{s['cap_tier']}  ·  {s['sector']}  ·  Last Close: {s['last_date']}  ·  ATR(14): {fmt_inr(ind['atr14'])}")
            hc2.metric("Close", fmt_inr(s["close"]), f"{s['daily_change_pct']:+.2f}%")

            # 52W Range Bar
            pos_52 = max(0.0, min(100.0, float(ind["pos_52w_pct"])))
            st.progress(pos_52 / 100.0, text=f"52W Low {fmt_inr(ind['low_52w'])}  —  {pos_52:.1f}%  —  52W High {fmt_inr(ind['high_52w'])}")

            # Overlay toggles + Timeframe dropdown
            ov_col, tf_col = st.columns([3.2, 1.0])
            with ov_col:
                overlays = st.multiselect(
                    "Chart Overlays",
                    ["5 SMA", "20 EMA", "50 EMA", "200 SMA", "Entry", "SL", "Target"],
                    default=["20 EMA", "50 EMA", "200 SMA", "Entry", "SL", "Target"],
                    label_visibility="collapsed",
                )
            with tf_col:
                selected_tf = st.selectbox(
                    "Timeframe",
                    options=list(tf_map.keys()),
                    index=list(tf_map.keys()).index(tf_default),
                    key="swing_tf",
                    label_visibility="collapsed",
                )
                if tf_map[selected_tf] != bars_to_fetch:
                    chart_data = screener.get_stock_chart_data(sel_sym, bars=tf_map[selected_tf])
                    ser = chart_data["series"]

            df_chart = pd.DataFrame({
                "Date": pd.to_datetime(ser["dates"]),
                "Close": ser["close"],
                "5 SMA": ser["sma5"],
                "20 EMA": ser["ema20"],
                "50 EMA": ser["ema50"],
                "200 SMA": ser["sma200"],
                "Entry": [lvl["entry"]] * len(ser["dates"]),
                "SL": [lvl["stop_loss"]] * len(ser["dates"]),
                "Target": [lvl["target"]] * len(ser["dates"]),
                "Daily %": ser["pct_chg"],
            })

            all_series_order = ["Close", "5 SMA", "20 EMA", "50 EMA", "200 SMA", "Entry", "SL", "Target"]
            all_series_colors = ["#0f172a", "#64748b", "#0d9488", "#d97706", "#7c3aed", "#0284c7", "#e11d48", "#059669"]
            active_cols = ["Close"] + [c for c in all_series_order[1:] if c in overlays]

            melted = df_chart.melt(
                id_vars=["Date"], value_vars=active_cols, var_name="Series", value_name="Price"
            ).dropna()
            melted["Style"] = melted["Series"].apply(lambda x: "Level" if x in ("Entry", "SL", "Target") else "Price")

            legend_sel = alt.selection_point(fields=["Series"], bind="legend", toggle="true")
            hover = alt.selection_point(fields=["Date"], nearest=True, on="pointerover", empty=False)

            color_enc = alt.Color(
                "Series:N",
                sort=all_series_order,
                scale=alt.Scale(domain=all_series_order, range=all_series_colors),
                legend=alt.Legend(title="Series (click to highlight)", orient="right"),
            )

            lines = alt.Chart(melted).mark_line(strokeWidth=2).encode(
                x=alt.X("Date:T", title=None),
                y=alt.Y("Price:Q", scale=alt.Scale(zero=False), title="Price (₹)"),
                color=color_enc,
                strokeDash=alt.StrokeDash(
                    "Style:N",
                    scale=alt.Scale(domain=["Price", "Level"], range=[[1, 0], [6, 4]]),
                    legend=None,
                ),
                opacity=alt.condition(legend_sel, alt.value(1.0), alt.value(0.15)),
            ).add_params(legend_sel)

            points = lines.mark_point(filled=True, size=55).encode(
                opacity=alt.condition(hover, alt.value(1.0), alt.value(0.0)),
            )

            tooltip_fields = [alt.Tooltip("Date:T", title="Date", format="%d %b %Y")] + [
                alt.Tooltip(f"{col}:Q", title=col, format=",.2f") for col in active_cols
            ]
            crosshair = alt.Chart(df_chart).mark_rule(color="#94a3b8", strokeDash=[3, 3], strokeWidth=1).encode(
                x="Date:T",
                opacity=alt.condition(hover, alt.value(0.85), alt.value(0.0)),
                tooltip=tooltip_fields,
            ).add_params(hover)

            combined_chart = alt.layer(lines, points, crosshair).properties(height=360).interactive()
            st.altair_chart(combined_chart, width="stretch")

            with st.expander("Daily % Change Bar Chart"):
                pct_bar = alt.Chart(df_chart.dropna(subset=["Daily %"])).mark_bar().encode(
                    x=alt.X("Date:T", title=None),
                    y=alt.Y("Daily %:Q", title="Daily %"),
                    color=alt.condition(alt.datum["Daily %"] >= 0, alt.value("#10b981"), alt.value("#f43f5e")),
                    tooltip=["Date:T", alt.Tooltip("Daily %:Q", format="+.2f")],
                ).properties(height=150)
                st.altair_chart(pct_bar, width="stretch")

            # Key Levels Strip
            k1, k2, k3 = st.columns(3)
            k1.metric("Suggested Entry", fmt_inr(lvl["entry"]))
            k2.metric("Stop-Loss (ATR)", fmt_inr(lvl["stop_loss"]))
            k3.metric("1:2 R:R Target", fmt_inr(lvl["target"]))

            # PDF Filter Badges
            b1, b2, b3, b4 = st.columns(4)
            b1.markdown(f"{'✅' if pf['impulse_pass'] else '⚪'} **3M Impulse:** `{pf['impulse_3m_pct']}%`")
            b2.markdown(f"{'✅' if pf['pullback_pass'] else '⚪'} **Pullback:** `-{pf['pullback_pct']}%`")
            b3.markdown(f"{'✅' if pf['liquidity_pass'] else '⚪'} **Turnover:** `₹{ind['avg_turnover_cr']} Cr`")
            b4.markdown(f"{'🟣 **Purple Dot Vol**' if pf['volume_candle_flag'] else '⚪ Normal Vol'}")

            if st.button("Size This Trade →", type="primary"):
                st.session_state.sz_ticker = s["ticker"]
                st.session_state.sz_entry = float(lvl["entry"])
                st.session_state.sz_sl = float(lvl["stop_loss"])
                st.session_state.sz_atr = float(ind["atr14"])
                st.session_state.sz_risk_pct = 0.5 if effective_status == "CAUTION" else 1.0
                st.toast(f"Pre-filled {s['ticker']} in Size & Score tab!")

# ===========================================================================
# TAB 2: SIZE & SCORE
# ===========================================================================
with tab2:
    sz_ticker = st.session_state.get("sz_ticker", stocks[0]["ticker"] if stocks else "STOCK")
    st.markdown(f"### Position Sizer — `{sz_ticker}`")
    if effective_status == "CAUTION":
        st.warning("Regime is CAUTION: Consider halving your risk % (e.g., 0.5% instead of 1.0%).")
    elif effective_status == "RISK OFF":
        st.error("Regime is RISK OFF: New long entries are discouraged until Nifty/VIX stabilize.")

    c1, c2, c3, c4 = st.columns(4)
    capital = c1.number_input("Trading Capital (₹)", min_value=10000.0, value=200000.0, step=10000.0)
    risk_pct = c2.number_input("Risk per Trade (%)", min_value=0.25, max_value=5.0, value=float(st.session_state.get("sz_risk_pct", 1.0)), step=0.25)
    entry_p = c3.number_input("Entry Price (₹)", min_value=1.0, value=float(st.session_state.get("sz_entry", 500.0)), step=0.5)
    sl_mode = c4.radio("Stop-Loss Mode", ["Manual SL", "ATR(14) × k"], horizontal=True)

    if sl_mode == "Manual SL":
        sl_p = st.number_input("Stop-Loss Price (₹)", min_value=0.5, value=float(st.session_state.get("sz_sl", 475.0)), step=0.5)
    else:
        atr_val = float(st.session_state.get("sz_atr", round(entry_p * 0.02, 2)))
        atr_mult = st.slider(f"ATR Multiplier (ATR = {fmt_inr(atr_val)})", 0.5, 4.0, 2.0, 0.25)
        sl_p = max(0.5, round(entry_p - atr_mult * atr_val, 2))
        st.caption(f"Computed ATR Stop-Loss: **{fmt_inr(sl_p)}**")

    risk_per_share = max(entry_p - sl_p, 0.01)
    max_risk_rs = capital * (risk_pct / 100.0)
    qty = int(max_risk_rs // risk_per_share) if entry_p > sl_p else 0
    deployed = qty * entry_p
    deployed_pct = (deployed / capital * 100.0) if capital > 0 else 0.0
    target_1_2 = entry_p + 2.0 * risk_per_share

    o1, o2, o3 = st.columns(3)
    o1.metric("Share Quantity", f"{qty:,} Shares", f"1:2 Target: {fmt_inr(target_1_2)}")
    o2.metric("Total Capital Deployed", fmt_inr(deployed, 0), f"{deployed_pct:.1f}% of equity")
    o3.metric("Max Rupee Risk", fmt_inr(qty * risk_per_share, 0), f"{fmt_inr(risk_per_share)} / share")

    ticket_str = f"SWING TICKET | {sz_ticker} | Entry: {fmt_inr(entry_p)} | SL: {fmt_inr(sl_p)} | Target (1:2): {fmt_inr(target_1_2)} | Qty: {qty} | Max Risk: {fmt_inr(qty * risk_per_share, 0)}"
    st.code(ticket_str, language=None)

    # Accordion 1: Portfolio Heat & Risk Math
    trades_all = db.list_trades()
    open_trades = [t for t in trades_all if t["status"] == "Open"]
    open_risk = sum(t["rupee_risk"] for t in open_trades)
    heat_pct = (open_risk / capital * 100.0) if capital > 0 else 0.0
    sec_counts: dict[str, int] = {}
    for t in open_trades:
        sec = t.get("sector") or "Other"
        sec_counts[sec] = sec_counts.get(sec, 0) + 1

    with st.expander(f"🔥 Portfolio Heat & Risk Math (Open Heat: {heat_pct:.1f}%)", expanded=False):
        if heat_pct > 6.0:
            st.error(f"Portfolio heat ({heat_pct:.1f}%) exceeds the 6% safety cap!")
        for sec, cnt in sec_counts.items():
            if cnt > 2:
                st.warning(f"Sector concentration alert: {cnt} open positions in {sec} (max 2 recommended).")

        rc1, rc2 = st.columns(2)
        with rc1:
            dd_df = pd.DataFrame({
                "Loss": [f"-{l}%" for l in [5, 10, 15, 20, 25, 30, 40, 50]],
                "Gain Required (%)": [round((l / (100 - l)) * 100, 1) for l in [5, 10, 15, 20, 25, 30, 40, 50]],
            })
            st.caption("Non-Linear Drawdown Recovery (%)")
            st.bar_chart(dd_df.set_index("Loss"))
        with rc2:
            be_df = pd.DataFrame({
                "Reward to Risk": [f"1:{r}" for r in [1.0, 1.5, 2.0, 2.5, 3.0, 3.5, 4.0]],
                "Breakeven Win Rate (%)": [round((1 / (1 + r)) * 100, 1) for r in [1.0, 1.5, 2.0, 2.5, 3.0, 3.5, 4.0]],
            })
            st.caption("Break-Even Win Rate vs. Reward-to-Risk")
            st.line_chart(be_df.set_index("Reward to Risk"))

    # Accordion 2: 5-Point Setup Scorer
    with st.expander("⭐ 5-Point Setup Scorer (/10)", expanded=False):
        criteria = [
            "1. Trend Alignment (Daily + Weekly HH/HL uptrend)",
            "2. Price Structure (Clean S&R zone / tight consolidation / pattern)",
            "3. Volume Confirmation (Breakout/bounce vol > 1.5x–2x 20D avg)",
            "4. Sector Relative Strength (Top 3 leading sectors vs Nifty)",
            "5. Risk-to-Reward Ratio (RRR >= 1:2 to logical resistance)",
        ]
        total_score = 0
        for idx, label in enumerate(criteria):
            val = st.segmented_control(label, [0, 1, 2], default=0, key=f"score_{idx}")
            total_score += int(val or 0)
        if total_score >= 8:
            st.success(f"Score: {total_score} / 10 — High-Probability Setup (Execute)")
        elif total_score >= 6:
            st.warning(f"Score: {total_score} / 10 — Watchlist Only (Wait for Retest)")
        else:
            st.error(f"Score: {total_score} / 10 — Reject Setup")

    # Accordion 3: 9-Point Pre-Trade Sanity Checklist
    with st.expander("✅ 9-Point Pre-Trade Sanity Checklist", expanded=False):
        checks = [
            "1. Trend Check: Price above slope-up 50 EMA on Daily chart",
            "2. Impulse & Retracement: Surged >30% from 3M low, pullback <20–25%",
            "3. Liquidity Check: Daily turnover > ₹10 Cr & price > ₹100 (No ASM/T2T)",
            "4. Chart Pattern / Zone: Clean S&R zone, pullback, or breakout trigger",
            "5. Volume Confirmation: Breakout/bounce volume > 1.5x 20D avg volume",
            "6. Exact Stop-Loss Defined: Structural chart SL marked prior to order",
            "7. Position Sized to Risk: Share qty sized so max loss = 1%–2% capital",
            "8. Reward-to-Risk Ratio: Target distance >= 2x SL distance (RRR >= 1:2)",
            "9. Event Calendar Check: No earnings results or major RBI policy traps",
        ]
        done_cnt = sum(st.checkbox(c, key=f"chk_{i}") for i, c in enumerate(checks))
        st.progress(done_cnt / 9.0, text=f"{done_cnt} / 9 checks completed")

# ===========================================================================
# TAB 3: STRATEGIES, TAX & JOURNAL
# ===========================================================================
with tab3:
    sub = st.segmented_control(
        "Section",
        ["Strategies", "Tax & Friction (FY 2025-26)", "Trade Journal"],
        default="Strategies",
        label_visibility="collapsed",
    )

    if sub == "Strategies":
        strat_defs = [
            (
                "trend_pullback",
                "1. Trend Pullback (RSI Mean Reversion)",
                "Close > 200 SMA AND (RSI(2) < 10 OR RSI(3) < 15). Exit: Close > 5 SMA or RSI(2) > 70. Stop: 2 × ATR(14) (10-bar time stop).",
                "signal = (df['Close'] > df['SMA200']) & ((df['RSI2'] < 10) | (df['RSI3'] < 15))\nstop_loss = entry - 2.0 * df['ATR14']",
            ),
            (
                "donchian_breakout",
                "2. Donchian / Volatility Breakout",
                "Close > prior 20-day highest high AND Volume > 1.5 × 20-day avg volume AND ADX(14) > 20. Exit: Close < 10-day lowest low. Stop: 2 × ATR(14).",
                "signal = (df['Close'] > df['HIGH20_PRIOR']) & (df['Volume'] > 1.5 * df['AVG_VOL20']) & (df['ADX14'] > 20)\nstop_loss = entry - 2.0 * df['ATR14']",
            ),
            (
                "bb_squeeze",
                "3. Bollinger Squeeze Expansion",
                "BB Width(20, 2) in bottom 20th %ile of past 120 bars (within last 5 bars) AND Close > Upper BB with Volume > 1.5 × 20D avg. Exit: Close < 20 SMA. Stop: Entry − 1.5 × ATR(14).",
                "squeeze = (df['BB_WIDTH_PCTILE'].rolling(5).min() <= 20)\nsignal = squeeze & (df['Close'] > df['BB_UPPER']) & (df['Volume'] > 1.5 * df['AVG_VOL20'])",
            ),
        ]
        for sid, sname, srules, scode in strat_defs:
            with st.container(border=True):
                st.markdown(f"#### {sname}")
                st.caption(srules)
                matches = [x for x in stocks if any(sig["id"] == sid for sig in x["signals"])]
                if matches:
                    st.success("Triggered today: " + ", ".join(f"**{m['ticker']}** ({fmt_inr(m['close'])})" for m in matches))
                else:
                    st.info("No watchlist stocks currently triggering this signal.")
                st.code(scode, language="python")

        with st.expander("📘 PDF Screening Rules & 4-Layer Confluence Reference"):
            p1, p2, p3 = st.columns(3)
            p1.markdown("**Manas Arora 30% / 20–25% Rule**\n- 3M impulse surge ≥ 30%\n- Shallow pullback ≤ 20–25%\n- Volume candle: >5L shares & >5% move")
            p2.markdown("**4-Layer Confluence**\n- L1 Trend: Above rising 50 EMA\n- L2 Momentum: RSI 40–50 / MACD\n- L3 Location: S&R or Fib 50%/61.8%\n- L4 Volume: OBV rising + >1.5× avg")
            p3.markdown("**SEBI ASM / T2T Safety**\n- Avoid ASM / T2T circuit traps\n- Price > ₹100, Turnover > ₹10 Cr\n- Max 2 open trades per sector")

    elif sub == "Tax & Friction (FY 2025-26)":
        st.markdown("### CNC Delivery Net P&L & STCG Calculator (FY 2025-26)")
        tc1, tc2, tc3, tc4 = st.columns(4)
        tx_buy = tc1.number_input("Buy Price (₹)", value=1000.0, step=10.0)
        tx_sell = tc2.number_input("Sell Price (₹)", value=1120.0, step=10.0)
        tx_qty = tc3.number_input("Quantity", value=100, min_value=1, step=10)
        tx_fees = tc4.number_input("Brokerage + Exch/SEBI (₹)", value=40.0, step=5.0)

        buy_val, sell_val = tx_buy * tx_qty, tx_sell * tx_qty
        gross = sell_val - buy_val
        stt = 0.001 * buy_val + 0.001 * sell_val
        stamp = 0.00015 * buy_val
        gst = 0.18 * tx_fees
        charges = stt + stamp + tx_fees + gst
        pre_tax = gross - charges
        stcg = pre_tax * 0.20 * 1.04 if pre_tax > 0 else 0.0
        post_tax = pre_tax - stcg

        m1, m2, m3, m4, m5 = st.columns(5)
        m1.metric("Gross P&L", fmt_inr(gross))
        m2.metric("STT + Stamp + GST", fmt_inr(charges))
        m3.metric("Pre-Tax Net", fmt_inr(pre_tax))
        m4.metric("STCG (20.8%)", fmt_inr(stcg))
        m5.metric("Post-Tax Net", fmt_inr(post_tax))

        st.markdown("#### Indian Trading Tax Matrix (FY 2025-26 / AY 2026-27)")
        tax_df = pd.DataFrame([
            {"Segment": "Swing CNC (≤12m)", "Tax Head": "STCG (Sec 111A)", "Rate": "Flat 20% + 4% Cess", "STT": "0.1% Buy & Sell", "ITR / Carry-Forward": "ITR-2/3 · 8 Yrs vs STCG/LTCG"},
            {"Segment": "Positional (>12m)", "Tax Head": "LTCG (Sec 112A)", "Rate": "12.5% (> ₹1.25L)", "STT": "0.1% Buy & Sell", "ITR / Carry-Forward": "ITR-2/3 · 8 Yrs vs LTCG"},
            {"Segment": "Intraday (MIS)", "Tax Head": "Speculative Bus.", "Rate": "Slab (up to 30%)", "STT": "0.025% Sell only", "ITR / Carry-Forward": "ITR-3 · 4 Yrs vs Speculative"},
            {"Segment": "F&O Derivatives", "Tax Head": "Non-Speculative", "Rate": "Slab (up to 30%)", "STT": "0.0625% Opt / 0.0125% Fut", "ITR / Carry-Forward": "ITR-3 · 8 Yrs vs Non-Salary"},
        ])
        st.dataframe(tax_df, width="stretch", hide_index=True)
        st.caption("**Sec 44AB Audit Note:** F&O turnover = sum of absolute profits & losses. CA audit mandatory above ₹1 Cr (or ₹10 Cr if 95%+ digital). Swing CNC delivery is Capital Gains (no Sec 44AB audit).")

    else:
        # Trade Journal (SQLite)
        closed = [t for t in trades_all if t["status"] == "Closed" and t["net_pnl"] is not None]
        wins = [t for t in closed if t["net_pnl"] > 0]
        wr = round(len(wins) / len(closed) * 100.0, 1) if closed else 0.0
        avg_r = round(sum(t["r_multiple"] for t in closed if t["r_multiple"] is not None) / len(closed), 2) if closed else 0.0
        tot_pnl = round(sum(t["net_pnl"] for t in closed), 2)

        js1, js2, js3, js4 = st.columns(4)
        js1.metric("Win Rate", f"{wr}%")
        js2.metric("Avg R-Multiple", f"{avg_r}R")
        js3.metric("Closed Net P&L", fmt_inr(tot_pnl, 0))
        js4.metric("Open Portfolio Heat", f"{fmt_inr(open_risk, 0)} ({heat_pct:.1f}%)")

        with st.expander("+ Log New Swing Trade"):
            with st.form("log_trade_form", clear_on_submit=True):
                f1, f2, f3, f4 = st.columns(4)
                j_date = f1.date_input("Date", value=date.today())
                j_sym = f2.text_input("Ticker", value=st.session_state.get("sz_ticker", "RELIANCE"))
                j_setup = f3.text_input("Setup", value="Trend Pullback")
                j_sec = f4.text_input("Sector", value="Banking")

                f5, f6, f7, f8 = st.columns(4)
                j_entry = f5.number_input("Entry (₹)", min_value=1.0, value=float(st.session_state.get("sz_entry", 500.0)))
                j_sl = f6.number_input("Stop-Loss (₹)", min_value=0.5, value=float(st.session_state.get("sz_sl", 475.0)))
                j_tgt = f7.number_input("Target (₹)", min_value=1.0, value=round(j_entry + 2 * max(j_entry - j_sl, 1.0), 2))
                j_qty = f8.number_input("Quantity", min_value=1, value=max(1, qty))

                f9, f10 = st.columns(2)
                j_status = f9.selectbox("Status", ["Open", "Closed"])
                j_exit = f10.number_input("Exit Price (if Closed)", min_value=0.0, value=0.0)

                if st.form_submit_button("Save Trade to SQLite", type="primary"):
                    db.create_trade({
                        "trade_date": str(j_date),
                        "symbol": j_sym,
                        "sector": j_sec,
                        "setup": j_setup,
                        "entry_price": j_entry,
                        "stop_loss": j_sl,
                        "target_price": j_tgt,
                        "quantity": int(j_qty),
                        "status": j_status,
                        "exit_price": j_exit if (j_status == "Closed" and j_exit > 0) else None,
                    })
                    st.success("Trade logged!")
                    st.rerun()

        if not trades_all:
            st.info("No trades logged yet.")
        else:
            st.dataframe(
                pd.DataFrame(trades_all)[[
                    "id", "trade_date", "symbol", "setup", "entry_price", "stop_loss",
                    "target_price", "quantity", "rupee_risk", "exit_price", "net_pnl", "r_multiple", "status"
                ]],
                width="stretch",
                hide_index=True,
            )
            mc1, mc2, mc3 = st.columns([1.2, 1.2, 1.0])
            sel_id = mc1.selectbox("Manage Trade ID", [t["id"] for t in trades_all])
            exit_px = mc2.number_input("Exit Price (₹) to Close", min_value=0.0, value=0.0)
            if mc3.button("Close Trade", width="stretch") and exit_px > 0:
                db.update_trade(int(sel_id), {"status": "Closed", "exit_price": exit_px})
                st.rerun()
            if mc3.button("Delete Trade", width="stretch"):
                db.delete_trade(int(sel_id))
                st.rerun()

# ===========================================================================
# TAB 4: STUDY GUIDE (THE MASTER SWING TRADER + APP PLAYBOOK)
# ===========================================================================
with tab4:
    sg_left, sg_right = st.columns([3.5, 1.2])
    with sg_left:
        st.markdown("### 📚 The Master Swing Trader — Study Document & Playbook")
        st.caption(
            "Complete Indian Equity Swing Trading reference (NSE/BSE · FY 2025-26) paired with your daily workflow in this hub."
        )
    with sg_right:
        guide_path = ROOT_DIR / "master_swing_algo_hub" / "USER_GUIDE.md"
        if guide_path.exists():
            st.download_button(
                "⬇️ Download Playbook (.md)",
                data=guide_path.read_text(encoding="utf-8"),
                file_name="Master_Swing_Trading_Guide.md",
                mime="text/markdown",
                width="stretch",
            )

    st.info(
        "**Core Master Principle:** Swing trading is not about predicting market tops or bottoms, nor watching 5-minute charts during office hours. "
        "It is a disciplined, process-driven business capturing **5% to 15% directional swings over 2 to 15 trading days**. "
        "Longevity depends **20% on setup selection** and **80% on strict risk management, position sizing, and emotional discipline**."
    )

    with st.expander("🎨 HD Interactive Chart Study Guide (Beginner's Visual Reference)", expanded=True):
        chart_choice = st.segmented_control(
            "Select HD Study Chart",
            [
                "4-Layer Confluence",
                "Cup & Handle",
                "Double Bottom (W)",
                "6-Phase Trade Lifecycle",
                "S&R Breakout & Retest",
            ],
            default="4-Layer Confluence",
            label_visibility="collapsed",
        )
        if chart_choice == "4-Layer Confluence":
            st.altair_chart(study_charts.render_4layer_confluence_chart(), width="stretch")
            st.caption("**Key Takeaway:** Wait for price to pull back onto a rising 50 EMA while RSI(14) dips into the 40–50 bullish support zone — then enter on a volume expansion candle.")
        elif chart_choice == "Cup & Handle":
            st.altair_chart(study_charts.render_cup_and_handle_chart(), width="stretch")
            st.caption("**Key Takeaway:** A smooth rounding cup shows gradual institutional accumulation, followed by a tight low-volume handle. Enter on the neckline breakout with >2× average volume; Target = Neckline + Cup Depth.")
        elif chart_choice == "Double Bottom (W)":
            st.altair_chart(study_charts.render_double_bottom_chart(), width="stretch")
            st.caption("**Key Takeaway:** Twin lows at equal or slightly higher support show sellers are exhausted. Confirm only on a decisive close above the central neckline.")
        elif chart_choice == "6-Phase Trade Lifecycle":
            st.altair_chart(study_charts.render_trade_lifecycle_chart(), width="stretch")
            st.caption("**Key Takeaway:** Protect downside first (SL → Breakeven at +10–12%), pyramid only on a tight secondary base, book 50–75% into climax volume strength, and trail the final tranche with the 10 EMA.")
        else:
            st.altair_chart(study_charts.render_sr_setups_chart(), width="stretch")
            st.caption("**Key Takeaway:** Draw Support & Resistance as price **zones** (not thin lines). Old resistance becomes new support after a breakout — the low-volume retest offers the highest R:R entry.")

    with st.expander("⏱️ Daily 30-Minute Evening Workflow (How to Use This Page)", expanded=False):
        st.markdown(
            """
1. **Refresh Data (1 min):** After 3:45 PM IST, click **🔄 Refresh Data** in the top right to pull fresh EOD data for all 250 NSE Large & Mid Cap stocks.
2. **Check the Market Regime Gate (2 min):** Click the header regime pill:
   - **🟢 RISK ON** (`Nifty > 200 SMA` & `VIX < 20`): Full **1%–2%** risk per trade.
   - **🟡 CAUTION** (Nifty < 200 SMA *or* VIX spiked): Cut risk in **half** (e.g., **0.5%**).
   - **🔴 RISK OFF** (Nifty < 200 SMA *and* VIX high): **Halt new longs**; manage open trades only.
3. **Scan Signals (5 min):** In **📈 Watchlist & Chart**, select **Signals Only** (or browse Large Cap / Mid Cap).
4. **Inspect Multi-Timeframe Chart & PDF Badges (10 min):** Switch between `1Y`, `6M`, `3M`, and `1M` timeframes. Verify ✅ **3M Impulse (≥30%)**, ✅ **Shallow Pullback (≤25%)**, and ✅ **Turnover (>₹10 Cr)**.
5. **Size, Score & Sanity-Check (5 min):** Click **Size This Trade →**, confirm **Open Portfolio Heat ≤ 6%** and **≤ 2 open positions per sector**, score **≥ 8/10**, and tick all **9 Pre-Trade Sanity Checks**.
6. **Execute & Journal (5 min):** Copy the **Swing Ticket**, place your CNC delivery order + GTT Stop-Loss in your broker app, and log it in **Trade Journal**.
            """
        )

    with st.expander("Chapter 1 — Foundations & Indian Market Architecture"):
        st.markdown(
            """
- **Holding Period:** 2 to 15 trading days (occasionally up to 4 weeks) in **Cash and Carry (CNC)** delivery mode — ideal for salaried professionals (30–45 mins evening review).
- **Structural Upward Drift:** Corporate earnings growth creates a natural long-term upward bias in cash equities. Because SEBI prohibits overnight shorting in cash equities (and only ~180–200 stocks have F&O), focus primarily on the **long side of liquid cash equities**.
            """
        )
        st.dataframe(
            pd.DataFrame([
                {"Style": "Intraday (MIS)", "Holding": "Same Day", "Margin": "5x MIS", "STT": "0.025% Sell", "Tax": "Slab (Speculative)", "Screen Time": "Continuous"},
                {"Style": "Swing (CNC)", "Holding": "2–15 Days", "Margin": "100% CNC", "STT": "0.1% Buy & Sell", "Tax": "Flat 20% STCG (Sec 111A)", "Screen Time": "30–45 min/day"},
                {"Style": "Positional", "Holding": "1–12+ Months", "Margin": "100% CNC", "STT": "0.1% Buy & Sell", "Tax": "12.5% LTCG (>₹1.25L)", "Screen Time": "Weekly"},
                {"Style": "F&O Derivatives", "Holding": "Days–Expiry", "Margin": "SPAN + Exp", "STT": "0.0625% Opt / 0.0125% Fut", "Tax": "Slab (Non-Speculative)", "Screen Time": "Medium–High"},
            ]),
            width="stretch",
            hide_index=True,
        )

    with st.expander("Chapter 2 — Quantitative Screening (Manas Arora 30%/20–25% Rule & SEBI Safety)"):
        st.markdown(
            """
- **Minimum 30% Impulse Surge:** Stock must have rallied **≥ 30%–50%+** from its 3-month (63-bar) low — proves institutional accumulation.
- **Shallow Pullback (≤ 20–25%):** Retracements deeper than 30%–45% cause structural damage and overhead supply.
- **Volume Candle / 'Purple Dot' Liquidity:** Look for single-day surges (`> 5%` move + `> 5,00,000` shares) and shrinking volume (*thin red candles*) during consolidation.
- **SEBI Surveillance Safety:** Strictly avoid **ASM / T2T** stocks (2%–5% circuit traps). Trade only liquid stocks with **Price > ₹100** and **20-day avg turnover > ₹10 Cr**.
- **5-Point Setup Scoring Matrix (/10):** Trend Alignment (2) + Price Structure (2) + Volume > 1.5x–2x Avg (2) + Top 3 Leading Sector RS (2) + R:R ≥ 1:2 (2).
  - **8–10:** Execute · **6–7:** Watchlist only · **< 6:** Reject.
            """
        )

    with st.expander("Chapter 3 & 4 — Technical Indicators, 4-Layer Confluence & Price Action"):
        st.markdown(
            """
#### The 4-Layer Confluence Framework
1. **Layer 1 (Trend Filter):** Price above a rising **50 EMA** on the Daily chart (`20 EMA` = fast momentum, `200 SMA` = macro anchor).
2. **Layer 2 (Momentum Check):** **RSI(14)** holding the **40–50 bullish pullback zone** or **MACD** histogram flipping green.
3. **Layer 3 (Entry Location):** Price reacting at a horizontal **Support/Resistance zone** (draw price ranges, e.g., ₹495–505, not thin lines) or **Fibonacci 50% / 61.8%**.
4. **Layer 4 (Volume Validation):** **OBV** trending higher + breakout/bounce volume **> 1.5× 20-day average**.

#### Core Price Action & Classical Patterns
- **3 S&R Setups:** *Bounce Setup* (rejection wick/engulfing at support), *Breakout & Retest* (old resistance becomes support on low volume), *Fakeout Trap* (failed breach snapping back inside range).
- **Classic Formations:** *Cup & Handle* (Target = Cup Depth projected up), *Ascending Triangle* (flat resistance + rising lows), *Double Bottom 'W'* (neckline breakout), *Head & Shoulders* (bearish reversal).
            """
        )

    with st.expander("Chapter 5 — 6-Phase Trade Execution Lifecycle (Pyramiding, Breakeven & Exits)"):
        st.markdown(
            """
1. **Watchlist & Tight Consolidation:** Narrow range (*Inside Day* / tight activity) above rising 20 EMA.
2. **Initial Trigger (Entry 1):** Enter on breakout/strong start; place structural Stop-Loss immediately (typically 4%–6% or `2 × ATR`).
3. **SL to Breakeven:** Once up **+10% to +12%** (or `+1R`–`+1.5R`), raise your GTT Stop-Loss to entry price — trade is now **risk-free**.
4. **Optional Pyramiding (Entry 2):** Add a smaller tranche only on a tight secondary base above the 10 EMA with its own independent stop-loss.
5. **Selling Into Strength:** If price surges **+25% to +45%** into a massive climax volume candle, book **50%–75%** into strength.
6. **Final Trail Exit:** Exit the remaining **25%–50%** on a daily close below the **10 EMA** or **20 EMA** (or the strategy's exit rule).
            """
        )

    with st.expander("Chapter 6 — Capital Protection, Position Sizing & Drawdown Math"):
        st.markdown(
            """
- **1%–2% Fixed Risk Rule:** Never risk more than 1%–2% of total trading capital on any single trade.
- **Exact Share Formula:** `Share Quantity = (Total Capital × Risk %) ÷ (Entry Price − Stop-Loss Price)`
- **Portfolio Heat Cap:** Keep aggregate open risk across all active trades **below 5%–10%** (this hub warns above **6%**).
- **Sector Correlation Cap:** Never hold more than **2 open positions** in the same sector.
- **Non-Linear Drawdown Math:** A 10% loss needs +11.1% to recover; a 30% loss needs +42.9%; a **50% loss requires +100%**. Keep losses small!
- **Win Rate vs R:R:** At **1:2 R:R**, you only need a **33.3% win rate** to break even; at **1:3 R:R**, just **25%**.
            """
        )

    with st.expander("Chapter 7 & 8 — Indian Taxation (FY 2025-26) & 9-Point Pre-Trade Sanity Check"):
        st.markdown(
            """
#### Statutory Tax & Friction (FY 2025-26 / AY 2026-27)
- **Swing CNC Delivery (≤ 12 months):** Short-Term Capital Gains (**STCG**, Sec 111A) at flat **20% + 4% Cess (20.8%)**. Chapter VI-A deductions (80C–80U) cannot be claimed against STCG. Losses can be carried forward for **8 years** (set off vs STCG/LTCG).
- **Transaction Friction:** Delivery STT = **0.1% on Buy + 0.1% on Sell**; Stamp Duty = **0.015% on Buy**; GST = **18% on brokerage & exchange/SEBI fees**.
- **F&O Audit (Sec 44AB):** Turnover = sum of absolute profits & losses; CA audit required above ₹1 Cr (or ₹10 Cr if 95%+ digital). *Not applicable to CNC delivery swing trading.*

#### 9-Point Pre-Trade Sanity Checklist
Verify all 9 items in **🧮 Size & Score** before every order: *(1) Above rising 50 EMA, (2) >30% impulse & <25% pullback, (3) Turnover >₹10 Cr & Price >₹100, (4) Clean S&R/pattern, (5) Vol >1.5x avg, (6) Exact SL defined, (7) Position sized to 1%–2% risk, (8) R:R ≥ 1:2, (9) Earnings & RBI calendar clear.*
            """
        )

# ===========================================================================
# TAB 5: BEGINNER'S SWING TRADING CHART STUDY GUIDE (WITH HD VECTOR CHARTS)
# ===========================================================================
with tab5:
    st.caption("BEGINNER STUDY GUIDE · INDIAN EQUITIES (NSE)")
    st.markdown("## 📊 How to Read Swing Trading Charts")
    st.markdown(
        "A plain-English visual walkthrough of Moving Averages, **ATR(14)**, **52-Week Range**, and **Trade Levels** "
        "using four real December 2026 chart examples — rendered in interactive HD."
    )
    st.markdown(
        "When you open a stock chart for the first time, the jumble of colored lines and numbers can feel overwhelming. "
        "Think of a stock chart like tracking the weather: the **daily closing price** is today's temperature—it jumps up and down every day and feels noisy. "
        "**Moving Averages** smooth out that noise so you can quickly tell whether the \"season\" is warming up (an uptrend) or cooling down (a downtrend)."
    )
    st.info(
        "**Core Goal of This Guide:** You do not need to memorize dozens of indicators. If you understand the **4 moving average lines**, "
        "the **3 dashed trade-plan lines (Entry, Stop-Loss, Target)**, and **ATR(14)**, you can evaluate any swing setup in under 10 seconds."
    )

    # Section 1
    st.markdown("### 1. Chart Legend & Core KPIs in Plain English")
    st.markdown("Every chart in your dashboard uses the same color-coded lines. Below is what each line means and how to read it as a beginner:")
    st.dataframe(
        pd.DataFrame([
            {"Legend / KPI": "⚫ Close", "Timeframe": "1 day", "Plain-English Meaning": "The stock's final price at the end of the trading session.", "What to Look For": "Removes intraday panic or hype. All end-of-day swing rules use this price."},
            {"Legend / KPI": "🔘 5 SMA", "Timeframe": "~1 week", "Plain-English Meaning": "Average close of the last 5 trading days (Simple Moving Average).", "What to Look For": "Tracks sprint speed. Often toggled off for clarity; used to exit quick bounces."},
            {"Legend / KPI": "🟢 20 EMA", "Timeframe": "~1 month", "Plain-English Meaning": "20-day Exponential Moving Average (weights recent days heavier).", "What to Look For": "Short-term momentum guide. Healthy rallies usually hold near or above this line."},
            {"Legend / KPI": "🟠 50 EMA", "Timeframe": "~2.5 months", "Plain-English Meaning": "50-day Exponential Moving Average.", "What to Look For": "Medium-term trend line. Crossing above the 200 SMA is a bullish Golden Cross."},
            {"Legend / KPI": "🟣 200 SMA", "Timeframe": "~1 year", "Plain-English Meaning": "Average close of the last 200 trading days.", "What to Look For": "Long-term health check. Above = healthy uptrend; below = be cautious."},
            {"Legend / KPI": "🔵 Entry", "Timeframe": "Dashed line", "Plain-English Meaning": "Your planned buy price.", "What to Look For": "Helps you buy with a plan instead of chasing sudden spikes."},
            {"Legend / KPI": "🔴 SL (Stop-Loss)", "Timeframe": "Dashed line", "Plain-English Meaning": "Emergency exit price if the trade goes wrong.", "What to Look For": "Limits your loss before emotions take over. Never move it further down."},
            {"Legend / KPI": "🟢 Target", "Timeframe": "Dashed line", "Plain-English Meaning": "Planned profit-taking level.", "What to Look For": "Aim for at least 2× the distance of your Stop-Loss (1:2 Risk-to-Reward)."},
            {"Legend / KPI": "ATR(14)", "Timeframe": "14 days", "Plain-English Meaning": "Average True Range — the stock's typical daily rupee swing.", "What to Look For": "Helps set fair Stop-Losses: wider stops for jumpy stocks, tighter for calm ones."},
            {"Legend / KPI": "52W Range", "Timeframe": "1 year", "Plain-English Meaning": "Where today's price sits between its 1-year Low (0%) and High (100%).", "What to Look For": "Near 100% = strong momentum breakout; ~50–65% = mid-range recovery."},
        ]),
        width="stretch",
        hide_index=True,
    )

    st.markdown("#### SMA vs. EMA: The One-Line Difference")
    st.markdown(
        "**SMA (Simple Moving Average)** treats every day equally, making it slow and steady for the big-picture trend. "
        "**EMA (Exponential Moving Average)** gives extra weight to the most recent days, so it reacts faster to sudden rallies or pullbacks."
    )
    st.success(
        "**Key Risk-to-Reward & Position Sizing Formulas:**\n\n"
        "- `Stop Distance = 2 × ATR(14)`  |  `Risk-to-Reward (R:R) = (Target − Entry) ÷ (Entry − SL)`\n"
        "- `Share Quantity = (Account Capital × Risk %) ÷ (Entry − SL)`"
    )

    def _render_case_study_card(symbol: str, figure_caption: str) -> None:
        cs_data = screener.get_stock_chart_data(symbol, bars=63)
        if not cs_data:
            st.warning(f"Chart data unavailable for {symbol}.")
            return
        cs_s = cs_data["summary"]
        cs_ind = cs_s["indicators"]
        with st.container(border=True):
            c_left, c_right = st.columns([2.5, 1])
            c_left.markdown(f"#### {cs_s['ticker']} — {cs_s['name']}")
            c_left.caption(f"{cs_s['cap_tier']} · {cs_s['sector']} · Last Close: {cs_s['last_date']} · ATR(14): {fmt_inr(cs_ind['atr14'])}")
            c_right.metric("Close", fmt_inr(cs_s["close"]), f"{cs_s['daily_change_pct']:+.2f}%")
            pos = max(0.0, min(100.0, float(cs_ind["pos_52w_pct"])))
            st.progress(pos / 100.0, text=f"52W Low {fmt_inr(cs_ind['low_52w'])} — {pos:.1f}% — 52W High {fmt_inr(cs_ind['high_52w'])}")
            st.altair_chart(study_charts.render_case_study_hd_chart(cs_data), width="stretch")
            st.caption(figure_caption)

    # Section 2: Case Study A
    st.markdown("### 2. Case Study A — Trend Reversal & Consolidation (ASIANPAINT)")
    _render_case_study_card(
        "ASIANPAINT.NS",
        "Figure 1: ASIANPAINT (Large Cap · Paints) — Close ₹2,559.40 (−0.93%) · ATR(14): ₹55.54 · 52W Range: 59.1% (Low ₹2,091.86 to High ₹2,882.62).",
    )
    st.markdown(
        "**What the story shows:** From late September to late October, ASIANPAINT fell steadily below all moving averages, "
        "bottoming near ₹2,265–₹2,270. In early November, strong buyers pushed price sharply back above both the 50 EMA (orange) "
        "and 200 SMA (purple). By early December, the orange 50 EMA crossed above the purple 200 SMA—a classic **Golden Cross** "
        "confirming a shift toward a bullish medium-term trend.\n\n"
        "- **Bullish alignment:** All three moving averages are now stacked in healthy order (20 EMA > 50 EMA > 200 SMA).\n"
        "- **Current pullback:** The latest close (₹2,559.40) dipped slightly below the teal 20 EMA and sits right on the blue Entry line (~₹2,560).\n"
        "- **Risk protection:** With ATR(14) at ₹55.54, a 2 × ATR(14) stop is roughly ₹111 below entry (~₹2,448–₹2,450), safely tucked underneath the 50 EMA and 200 SMA cushion."
    )

    # Section 3: Case Study B
    st.markdown("### 3. Case Study B — Strong Uptrend Near All-Time Highs (ANANDRATHI)")
    _render_case_study_card(
        "ANANDRATHI.NS",
        "Figure 2: ANANDRATHI (Mid Cap · Asset Management) — Close ₹2,505.00 (+4.03%) · ATR(14): ₹39.38 · 52W Range: 99.2% (Low ₹1,348.65 to High ₹2,514.00).",
    )
    st.markdown(
        "**What the story shows:** Unlike ASIANPAINT, ANANDRATHI never dropped near its 200 SMA. Notice how the purple 200 SMA "
        "slopes cleanly upward far below price (~₹1,750 rising to ~₹2,000), showing a rock-solid long-term uptrend. "
        "After a brief dip in early October, the stock climbed steadily while hugging its rising teal 20 EMA.\n\n"
        "- **High-velocity momentum:** Sitting at **99.2% of its 52-week range** (just ₹9 below its ₹2,514 high), buyers are firmly in control.\n"
        "- **Calm volatility:** ATR(14) is only ₹39.38 (~1.57% of price), which allows a much tighter red Stop-Loss (~₹2,426, roughly 2 × ₹39.38 below entry).\n"
        "- **Why mid caps shine here:** Clean trend legs with low daily noise make it easier to stay in the trade without getting shaken out."
    )

    # Section 4: Case Study C
    st.markdown("### 4. Case Study C — High-Momentum Breakout (INDOMIM)")
    _render_case_study_card(
        "INDOMIM.NS",
        "Figure 3: INDOMIM (Mid Cap · Auto Parts) — Close ₹1,550.40 (+6.61%) · ATR(14): ₹59.10 · 52W Range: 98.1% (Low ₹700.00 to High ₹1,566.80).",
    )
    st.markdown(
        "**What the story shows:** INDOMIM surged from ₹950 in mid-September to ₹1,550.40 in mid-December—nearly a 63% move in 3 months. "
        "Notice the final candle jumped **+6.61%** in a single session, breaking cleanly above its early December range (~₹1,430–₹1,450).\n\n"
        "- **Respect the ATR(14):** Even though INDOMIM trades at ₹1,550, its ATR(14) is ₹59.10 (~3.8% of price)—more than double the percentage volatility of ANANDRATHI.\n"
        "- **Position sizing matters:** Because a 2 × ATR(14) stop is ~₹118 below entry (~₹1,432), you must buy *fewer shares* so your total rupee risk stays identical to calmer trades.\n"
        "- **Key beginner lesson:** Never invest a fixed rupee amount in every stock; size every trade by its Stop-Loss distance."
    )

    # Section 5: Case Study D
    st.markdown("### 5. Case Study D — Sideways Chop & Moving Average Squeeze (TITAN)")
    _render_case_study_card(
        "TITAN.NS",
        "Figure 4: TITAN (Large Cap · Precious Metals, Jewellery & Watches) — Close ₹4,694.60 (−0.83%) · ATR(14): ₹119.07 · 52W Range: 65.4% (Low ₹3,764.65 to High ₹5,186.70).",
    )
    st.markdown(
        "**What the story shows:** TITAN rallied sharply in early November from ~₹4,450 to ~₹5,000, but since mid-November the price "
        "has chopped sideways between roughly ₹4,600 and ₹4,820. Look at the teal 20 EMA and orange 50 EMA: they are nearly flat and intertwined right around ₹4,700.\n\n"
        "- **Wide daily swings:** ATR(14) is ₹119.07 (~2.5% of price), placing the red Stop-Loss (~₹4,456) just underneath the purple 200 SMA support zone (~₹4,535).\n"
        "- **Patience is a strategy:** When price weaves back and forth across flat moving averages, breakouts fail more often. Many beginners lose money by forcing trades in choppy ranges instead of waiting for clear separation."
    )

    # Section 6: Side-by-Side Comparison
    st.markdown("### 6. Side-by-Side Comparison of All 4 Examples")
    st.dataframe(
        pd.DataFrame([
            {"Stock": "ASIANPAINT", "Cap": "Large Cap", "Close": "₹2,559.40", "ATR(14)": "₹55.54", "ATR %": "2.17%", "52W %": "59.1%", "Setup Character": "Golden Cross pullback near Entry"},
            {"Stock": "ANANDRATHI", "Cap": "Mid Cap", "Close": "₹2,505.00", "ATR(14)": "₹39.38", "ATR %": "1.57%", "52W %": "99.2%", "Setup Character": "Calm, steady leader near 52W high"},
            {"Stock": "INDOMIM", "Cap": "Mid Cap", "Close": "₹1,550.40", "ATR(14)": "₹59.10", "ATR %": "3.81%", "52W %": "98.1%", "Setup Character": "Fast, high-volatility breakout"},
            {"Stock": "TITAN", "Cap": "Large Cap", "Close": "₹4,694.60", "ATR(14)": "₹119.07", "ATR %": "2.54%", "52W %": "65.4%", "Setup Character": "Sideways chop / MA squeeze"},
        ]),
        width="stretch",
        hide_index=True,
    )

    # Section 7: 10-Second Beginner Chart Checklist
    st.markdown("### 7. Your 10-Second Beginner Chart Checklist")
    st.markdown("Before placing any manual trade in your broker app, walk through these five quick checks in order:")
    st.dataframe(
        pd.DataFrame([
            {"#": 1, "Question to Ask": "Is the stock in a long-term uptrend?", "What a Healthy Answer Looks Like": "Price is above a flat or rising purple 200 SMA."},
            {"#": 2, "Question to Ask": "Are the moving averages lined up?", "What a Healthy Answer Looks Like": "Ideally 20 EMA (teal) > 50 EMA (orange) > 200 SMA (purple)."},
            {"#": 3, "Question to Ask": "How jumpy is the stock?", "What a Healthy Answer Looks Like": "Check ATR(14) %. High ATR % (like INDOMIM) means buy fewer shares."},
            {"#": 4, "Question to Ask": "Is the Stop-Loss logical?", "What a Healthy Answer Looks Like": "Placed below a recent support line or 2 × ATR(14) below Entry."},
            {"#": 5, "Question to Ask": "Is the math worth the risk?", "What a Healthy Answer Looks Like": "Target is at least 2× farther than Stop-Loss (1:2 R:R) and max loss is ≤ 1% of capital."},
        ]),
        width="stretch",
        hide_index=True,
    )
    st.caption(
        "*Note: All prices, ATR(14) figures, and chart levels are taken directly from the provided dashboard examples (dated 2026-12-17) "
        "for educational illustration only and do not constitute investment advice.*"
    )
