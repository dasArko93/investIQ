# PATH_FIX: ensure root imports work when Streamlit executes page scripts from the pages folder
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from html import escape
import json
import pandas as pd
import plotly.graph_objects as go
import streamlit as st
import streamlit.components.v1 as components

from services.diversification_benchmark_service import DiversificationBenchmarkService
from services.funnel_service import FunnelService
from services.health_service import HealthService
from utils.page_utils import load_holdings, load_universe, merged_holdings, render_sidebar, require_auth


st.set_page_config(
    page_title="InvestIQ - Sector to Stock Funnel",
    layout="wide",
    initial_sidebar_state="expanded",
)
require_auth()
render_sidebar()

# ─────────────────────────────────────────────────────────────────────────────
# Custom Glassmorphic Funnel Styling
# ─────────────────────────────────────────────────────────────────────────────
st.markdown(
    """
    <style>
    .funnel-pill-row {
        display: flex;
        flex-wrap: wrap;
        gap: 10px;
        margin: 6px 0 18px 0;
    }
    .funnel-pill {
        background: rgba(255, 255, 255, 0.62);
        border: 1px solid rgba(99, 102, 241, 0.25);
        border-radius: 999px;
        padding: 6px 14px;
        font-size: 0.82rem;
        font-weight: 700;
        color: #0f172a;
        box-shadow: 0 4px 12px rgba(31, 38, 135, 0.05);
    }
    .funnel-pill.accent {
        background: linear-gradient(135deg, rgba(99, 102, 241, 0.16), rgba(168, 85, 247, 0.16));
        border-color: rgba(99, 102, 241, 0.4);
        color: #3730a3;
    }
    .funnel-wrap {
        display: flex;
        flex-direction: column;
        align-items: center;
        gap: 10px;
        padding: 18px 14px;
        background: rgba(255, 255, 255, 0.45);
        backdrop-filter: blur(16px);
        -webkit-backdrop-filter: blur(16px);
        border: 1px solid rgba(255, 255, 255, 0.6);
        border-radius: 20px;
        box-shadow: 0 10px 30px rgba(31, 38, 135, 0.05);
    }
    .funnel-stage-card {
        border-radius: 16px;
        padding: 14px 18px;
        background: rgba(255, 255, 255, 0.72);
        border: 1px solid rgba(99, 102, 241, 0.22);
        box-shadow: 0 6px 18px rgba(15, 23, 42, 0.05);
        box-sizing: border-box;
    }
    .funnel-stage-hdr {
        display: flex;
        justify-content: space-between;
        align-items: center;
        flex-wrap: wrap;
        gap: 8px;
        margin-bottom: 10px;
    }
    .funnel-stage-title {
        font-size: 0.86rem;
        font-weight: 800;
        letter-spacing: 0.02em;
        color: #1e1b4b;
        text-transform: uppercase;
    }
    .funnel-stage-sub {
        font-size: 0.78rem;
        font-weight: 600;
        color: #475569;
    }
    .funnel-arrow {
        font-size: 1.15rem;
        line-height: 1;
        color: #6366f1;
        font-weight: 800;
    }
    .sector-strip {
        display: flex;
        width: 100%;
        border-radius: 10px;
        overflow: hidden;
        min-height: 54px;
        border: 1px solid rgba(15, 23, 42, 0.08);
    }
    .sector-seg {
        display: flex;
        flex-direction: column;
        justify-content: center;
        align-items: center;
        padding: 4px 5px;
        text-align: center;
        color: #ffffff;
        font-size: 0.7rem;
        line-height: 1.2;
        overflow: hidden;
        border-right: 1px solid rgba(255, 255, 255, 0.28);
    }
    .sector-seg:last-child { border-right: none; }
    .cap-grid {
        display: grid;
        grid-template-columns: repeat(4, minmax(0, 1fr));
        gap: 8px;
    }
    .cap-tile {
        border-radius: 10px;
        padding: 9px 10px;
        background: rgba(248, 250, 252, 0.9);
        border: 1px solid rgba(148, 163, 184, 0.25);
        font-size: 0.76rem;
    }
    .cap-tile-lbl {
        font-weight: 700;
        color: #0f172a;
        margin-bottom: 3px;
    }
    .gate-grid {
        display: grid;
        grid-template-columns: repeat(4, minmax(0, 1fr));
        gap: 8px;
    }
    .gate-tile {
        border-radius: 10px;
        padding: 9px 10px;
        background: rgba(238, 242, 255, 0.75);
        border: 1px solid rgba(99, 102, 241, 0.2);
        font-size: 0.76rem;
        text-align: center;
    }
    .cyl-grid {
        display: grid;
        grid-template-columns: repeat(4, minmax(0, 1fr));
        gap: 8px;
    }
    .guardrail-card {
        border-radius: 14px;
        padding: 13px 16px;
        background: rgba(255, 255, 255, 0.62);
        backdrop-filter: blur(12px);
        border: 1px solid rgba(255, 255, 255, 0.7);
        box-shadow: 0 6px 18px rgba(31, 38, 135, 0.04);
    }
    .guardrail-card.ok {
        border-left: 5px solid #16a34a;
    }
    .guardrail-card.warn {
        border-left: 5px solid #dc2626;
    }
    @media (max-width: 900px) {
        .cap-grid, .gate-grid, .cyl-grid {
            grid-template-columns: repeat(2, minmax(0, 1fr));
        }
    }
    </style>
    """,
    unsafe_allow_html=True,
)

# ─────────────────────────────────────────────────────────────────────────────
# Load Live Portfolio, Universe, Benchmark & Funnel Config
# ─────────────────────────────────────────────────────────────────────────────
holdings = load_holdings()
universe = load_universe()
merged = merged_holdings()
benchmark_rows = DiversificationBenchmarkService.get_benchmark()
bench_analysis = DiversificationBenchmarkService.analyze_portfolio(holdings, merged, universe, benchmark_rows=benchmark_rows)
config = FunnelService.get_config()
qual_overrides = FunnelService.get_qual_overrides()

overview = FunnelService.compute_funnel_overview(benchmark_rows, bench_analysis, config)
comp_df = overview["comparison_df"]
mapped_df = bench_analysis["mapped_holdings_df"]
total_value = float(bench_analysis["total_portfolio_value"])

avg_quality = float(merged["QUALITY_SCORE"].fillna(0).mean()) if not merged.empty else 0.0
sector_count = int(merged["Sub-Sector"].nunique()) if not merged.empty and "Sub-Sector" in merged.columns else 0
health_parts = HealthService.breakdown(
    holdings,
    avg_quality,
    sector_count,
    diversification_alignment=bench_analysis["alignment_score"],
    hedge_score=bench_analysis["hedge_score"],
)
health_score = health_parts["total"]

holdings_audit_df = FunnelService.evaluate_holdings_gates(merged, mapped_df, config, qual_overrides=qual_overrides)
universe_funnel = FunnelService.evaluate_universe_funnel(universe, benchmark_rows, config)
sizing_audit_df = FunnelService.audit_position_sizing(mapped_df, total_value, config, benchmark_rows)
guardrails = FunnelService.evaluate_guardrails(bench_analysis, benchmark_rows, config)

# Compute Stage 3 summary counts
if not holdings_audit_df.empty:
    equity_audit = holdings_audit_df[holdings_audit_df["Status"] != "Passive / Hedge Anchor"]
    eq_total_cnt = len(equity_audit)
    eq_pass_cnt = int((equity_audit["Gates Passed"] == 4).sum())
    eq_watch_cnt = int((equity_audit["Gates Passed"] == 3).sum())
    g1_pass = int(equity_audit["Financial Health"].str.contains("Pass", na=False).sum())
    g2_pass = int(equity_audit["Competitive Moat"].str.contains("Pass", na=False).sum())
    g3_pass = int(equity_audit["Governance"].str.contains("Pass", na=False).sum())
    g4_pass = int(equity_audit["Valuation"].str.contains("Pass", na=False).sum())
else:
    eq_total_cnt = eq_pass_cnt = eq_watch_cnt = 0
    g1_pass = g2_pass = g3_pass = g4_pass = 0

univ_stages = universe_funnel["funnel_stages"]
univ_final_cnt = univ_stages[-1]["Stocks"] if univ_stages else 0

# ─────────────────────────────────────────────────────────────────────────────
# Flash Messages
# ─────────────────────────────────────────────────────────────────────────────
if st.session_state.get("funnel_msg"):
    st.success(st.session_state.pop("funnel_msg"))
if st.session_state.get("funnel_err"):
    st.error(st.session_state.pop("funnel_err"))

# ─────────────────────────────────────────────────────────────────────────────
# Page Header & Dynamic Framework Pills
# ─────────────────────────────────────────────────────────────────────────────
hdr_left, hdr_right = st.columns([3.2, 1])
with hdr_left:
    st.title("🔻 Sector to Stock Funnel")
    st.caption(
        "Investment Guideline & Portfolio Allocation Framework — dynamically synced with your live holdings, "
        "Stock Universe, and editable Diversification Benchmark."
    )
with hdr_right:
    st.write("")
    st.page_link("pages/1_holding.py", label="💼 Back to Holdings & Benchmarking", width="stretch")

st.markdown(
    f"""
    <div class="funnel-pill-row">
        <div class="funnel-pill accent">🎯 IDEAL GUIDELINE | {overview['ideal_total_pct']:g}% TOTAL ALLOCATION</div>
        <div class="funnel-pill">📐 IDEAL SPLIT: {overview['ideal_direct_equity_pct']:g}% DIRECT EQUITIES &nbsp;|&nbsp; {overview['ideal_etf_gold_pct']:g}% ETFs &amp; GOLD</div>
        <div class="funnel-pill">💼 YOUR LIVE SPLIT: {overview['current_direct_equity_pct']:g}% DIRECT EQUITIES &nbsp;|&nbsp; {overview['current_etf_gold_pct']:g}% ETFs &amp; GOLD</div>
    </div>
    """,
    unsafe_allow_html=True,
)

# Top 4 KPI Summary Cards
k1, k2, k3, k4 = st.columns(4)
k1.metric(
    "Funnel Alignment",
    f"{bench_analysis['alignment_score']:.1f}/100",
    delta=f"Sector {bench_analysis['sector_alignment_score']:.0f}% · Cap {bench_analysis['cap_alignment_score']:.0f}%",
)
k2.metric(
    "Portfolio Health",
    f"{health_score:.1f}/100",
    delta=f"{health_parts['benchmark_alignment'] + health_parts['hedge_buffer']:.1f}/45 Funnel Pts",
)
k3.metric(
    "Holdings Count",
    f"{overview['current_total_holdings']} stocks",
    delta=f"Ideal: {overview['target_min_holdings']}–{overview['target_max_holdings']}",
)
k4.metric(
    "Stage 3 Quality Pass",
    f"{eq_pass_cnt}/{eq_total_cnt} Equities",
    delta=f"{univ_final_cnt:,} Universe Matches",
)

# ─────────────────────────────────────────────────────────────────────────────
# TOP VISUAL INTERACTIVE 4-STAGE FUNNEL HERO
# ─────────────────────────────────────────────────────────────────────────────
st.write("")
hero_hdr_c1, hero_hdr_c2 = st.columns([2.2, 1.8])
with hero_hdr_c1:
    st.markdown("### 🔻 Live 4-Stage Sector-to-Stock Funnel")
with hero_hdr_c2:
    funnel_view_mode = st.radio(
        "Visual Mode",
        options=["Compare (Ideal vs Current)", "Interactive Sankey Flow"],
        horizontal=True,
        label_visibility="collapsed",
        key="funnel_hero_view_mode",
    )

SECTOR_COLORS = [
    "#1e3a8a", "#2563eb", "#0284c7", "#0d9488", "#059669",
    "#6366f1", "#7c3aed", "#d97706", "#ca8a04", "#64748b",
    "#e11d48", "#4f46e5",
]

if funnel_view_mode == "Compare (Ideal vs Current)":
    # Build Stage 1 proportional segments from benchmark rows (reflecting additions/deletions dynamically!)
    bench_only = comp_df[comp_df["In Benchmark"]].copy() if not comp_df.empty else pd.DataFrame()
    seg_html_parts = []
    if not bench_only.empty:
        for idx, (_, r) in enumerate(bench_only.iterrows()):
            tgt_p = float(r["Target %"])
            cur_p = float(r["Current %"])
            diff_p = float(r["Diff %"])
            flex_w = max(tgt_p, 4.0)
            color = SECTOR_COLORS[idx % len(SECTOR_COLORS)]
            short_name = escape(str(r["Category / Sector"]))
            diff_badge = f"{diff_p:+.1f}%"
            seg_html_parts.append(
                f'<div class="sector-seg" style="flex:{flex_w};background:{color};" '
                f'title="{short_name}: Target {tgt_p:.1f}% | Current {cur_p:.1f}% ({diff_badge})">'
                f'<div style="font-weight:800;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;max-width:100%;">{short_name}</div>'
                f'<div>Tgt {tgt_p:g}%</div>'
                f'<div style="opacity:0.92;font-weight:700;">Cur {cur_p:.1f}%</div>'
                f"</div>"
            )
    sector_strip_html = "".join(seg_html_parts) if seg_html_parts else "<div style='padding:12px;'>No benchmark sectors configured.</div>"

    # Helper for colored diff pill
    def _diff_span(cur_v: float, tgt_v: float) -> str:
        d = cur_v - tgt_v
        col = "#15803d" if abs(d) <= 2.5 else ("#b45309" if d > 2.5 else "#b91c1c")
        return f'<span style="color:{col};font-weight:800;">{cur_v:.1f}%</span> / Tgt {tgt_v:g}% ({d:+.1f}%)'

    # Stage 4 tier tiles
    tier_tiles_html = ""
    tier_accents = ["#1e3a8a", "#0d9488", "#6366f1", "#ca8a04"]
    for idx, t in enumerate(overview["tier_targets"]):
        acc = tier_accents[idx % len(tier_accents)]
        tier_tiles_html += (
            f'<div class="cap-tile" style="border-top:3px solid {acc};">'
            f'<div class="cap-tile-lbl">{escape(t["Tier"])}</div>'
            f'<div>Wt: <b>{t["Current Weight %"]:.1f}%</b> / {t["Ideal Weight %"]:g}%</div>'
            f'<div>Stocks: <b>{t["Current Count"]}</b> (Ideal {escape(t["Ideal Count"])})</div>'
            f'</div>'
        )

    funnel_html = f"""
    <div class="funnel-wrap">
        <div class="funnel-stage-card" style="width:100%;">
            <div class="funnel-stage-hdr">
                <span class="funnel-stage-title">Stage 1 · Sector Allocation ({overview['ideal_total_pct']:g}% Blueprint)</span>
                <span class="funnel-stage-sub">{len(benchmark_rows)} Benchmark Categories · Sector Match: {bench_analysis['sector_alignment_score']:.1f}%</span>
            </div>
            <div class="sector-strip">{sector_strip_html}</div>
        </div>
        <div class="funnel-arrow">▼</div>
        <div class="funnel-stage-card" style="width:88%;">
            <div class="funnel-stage-hdr">
                <span class="funnel-stage-title">Stage 2 · Market Cap Stratification</span>
                <span class="funnel-stage-sub">Cap-Tier Match: {bench_analysis['cap_alignment_score']:.1f}%</span>
            </div>
            <div class="cap-grid">
                <div class="cap-tile" style="border-left:4px solid #1e3a8a;">
                    <div class="cap-tile-lbl">🏛️ Large Cap (Core Anchors)</div>
                    <div>{_diff_span(overview['current_large_total_pct'], overview['ideal_large_total_pct'])}</div>
                    <div style="font-size:0.7rem;color:#475569;margin-top:2px;">Direct {overview['ideal_large_direct_pct']:g}% + Index {overview['ideal_large_etf_pct']:g}%</div>
                </div>
                <div class="cap-tile" style="border-left:4px solid #0d9488;">
                    <div class="cap-tile-lbl">🚀 Mid Cap (Growth Engine)</div>
                    <div>{_diff_span(overview['current_mid_pct'], overview['ideal_mid_pct'])}</div>
                    <div style="font-size:0.7rem;color:#475569;margin-top:2px;">Earnings acceleration</div>
                </div>
                <div class="cap-tile" style="border-left:4px solid #6366f1;">
                    <div class="cap-tile-lbl">⚡ Small Cap (Alpha Satellites)</div>
                    <div>{_diff_span(overview['current_small_pct'], overview['ideal_small_pct'])}</div>
                    <div style="font-size:0.7rem;color:#475569;margin-top:2px;">Strict max {config['small_cap_max_stock_pct']:g}%/stock</div>
                </div>
                <div class="cap-tile" style="border-left:4px solid #ca8a04;">
                    <div class="cap-tile-lbl">🪙 Gold / Hedge Buffer</div>
                    <div>{_diff_span(overview['current_hedge_pct'], overview['ideal_gold_hedge_pct'])}</div>
                    <div style="font-size:0.7rem;color:#475569;margin-top:2px;">Macro drawdown hedge</div>
                </div>
            </div>
        </div>
        <div class="funnel-arrow">▼</div>
        <div class="funnel-stage-card" style="width:74%;">
            <div class="funnel-stage-hdr">
                <span class="funnel-stage-title">Stage 3 · Quantitative &amp; Qualitative Stock Filters</span>
                <span class="funnel-stage-sub">Portfolio: {eq_pass_cnt}/{eq_total_cnt} Pass All 4 · Universe: {univ_final_cnt:,} Qualify</span>
            </div>
            <div class="gate-grid">
                <div class="gate-tile"><b>💪 Financial Health</b><br/>ROCE &gt; {config['min_roce']:g}% · D/E &lt; {config['max_de']:g}<br/><span style="color:#4f46e5;font-weight:800;">{g1_pass}/{eq_total_cnt} Owned Pass</span></div>
                <div class="gate-tile"><b>🏰 Competitive Moat</b><br/>5Y Rev Gr ≥ {config.get('min_moat_rev_growth', 10.0):g}% · High ROCE/ROE<br/><span style="color:#4f46e5;font-weight:800;">{g2_pass}/{eq_total_cnt} Owned Pass</span></div>
                <div class="gate-tile"><b>🛡️ Governance</b><br/>Qual ≥ {config['min_gov_quality']:g} · +Alpha/Sharpe<br/><span style="color:#4f46e5;font-weight:800;">{g3_pass}/{eq_total_cnt} Owned Pass</span></div>
                <div class="gate-tile"><b>💎 Valuation Check</b><br/>PEG &lt; {config['max_peg']:g} or P/E ≤ Sec P/E<br/><span style="color:#4f46e5;font-weight:800;">{g4_pass}/{eq_total_cnt} Owned Pass</span></div>
            </div>
        </div>
        <div class="funnel-arrow">▼</div>
        <div class="funnel-stage-card" style="width:62%;">
            <div class="funnel-stage-hdr">
                <span class="funnel-stage-title">Stage 4 · Portfolio Construction &amp; Position Sizing</span>
                <span class="funnel-stage-sub">Current: {overview['current_total_holdings']} Holdings | Ideal: {overview['target_min_holdings']}–{overview['target_max_holdings']} Holdings</span>
            </div>
            <div class="cyl-grid">{tier_tiles_html}</div>
        </div>
    </div>
    """
    st.markdown(funnel_html, unsafe_allow_html=True)
else:
    # Interactive Expandable / Collapsible Plotly Sankey Diagram:
    # Ideal mode:   Total Portfolio -> Sectors -> Market Cap Tiers
    # Current mode: Total Portfolio -> Sectors -> Market Cap Tiers -> Actual Company (Weight %)
    # Clicking ANY parent node (Total Portfolio, Sector, or Cap Tier) expands/collapses its children instantly!
    sankey_mode = st.radio(
        "Capital Flow Basis",
        options=["Ideal Funnel Blueprint (%)", "My Current Portfolio (%)"],
        horizontal=True,
        key="sankey_basis_radio",
    )
    use_ideal = sankey_mode.startswith("Ideal")

    tier_display_map = {
        "Large Cap": "Large Cap (L)",
        "Mid Cap": "Mid Cap (M)",
        "Small Cap": "Small Cap (S)",
        "Hedge": "Hedge / Gold",
    }

    sectors_payload = []
    for i, (_, r) in enumerate(comp_df.iterrows()):
        cat = str(r["Category / Sector"])
        tot_w = float(r["Target %"] if use_ideal else r["Current %"])
        if tot_w <= 0.05:
            continue
        sec_col = SECTOR_COLORS[i % len(SECTOR_COLORS)]
        tiers_list = []
        for t_name, col_key in [
            ("Large Cap (L)", "Target L %" if use_ideal else "Current L %"),
            ("Mid Cap (M)", "Target M %" if use_ideal else "Current M %"),
            ("Small Cap (S)", "Target S %" if use_ideal else "Current S %"),
            ("Hedge / Gold", "Target Hedge %" if use_ideal else "Current Hedge %"),
        ]:
            t_v = float(r[col_key])
            if t_v > 0.05:
                tiers_list.append({"tier": t_name, "weight": round(t_v, 2)})
        sectors_payload.append({
            "name": cat,
            "weight": round(tot_w, 2),
            "color": sec_col,
            "tiers": tiers_list,
        })

    holdings_payload = []
    if use_ideal:
        # Ideal mode: populate Layer 4 with top Stage-3 qualifying stocks per (Sector, Cap Tier)
        cand_df = universe_funnel.get("candidates_df", pd.DataFrame())
        rev_tier_map = {v: k for k, v in tier_display_map.items()}
        for sec_item in sectors_payload:
            sec_name = sec_item["name"]
            sec_low = sec_name.lower()
            for t_item in sec_item["tiers"]:
                t_disp = t_item["tier"]
                t_wt = float(t_item["weight"])
                raw_tier = rev_tier_map.get(t_disp, "Large Cap")
                if t_wt <= 0.05:
                    continue

                # Direct ETF / Hedge blueprint nodes
                if "nifty bees" in sec_low or "nifty 50" in sec_low:
                    holdings_payload.append({
                        "ticker": "NIFTYBEES",
                        "name": "Nippon India ETF Nifty 50 BeES",
                        "short_name": "NIFTYBEES (Index ETF)",
                        "sector": sec_name,
                        "tier": t_disp,
                        "weight": round(t_wt, 2),
                        "value_rs": 0.0,
                    })
                    continue
                if "gold" in sec_low or raw_tier == "Hedge":
                    holdings_payload.append({
                        "ticker": "GOLDBEES",
                        "name": "Nippon India ETF Gold BeES",
                        "short_name": "GOLDBEES (Gold Hedge)",
                        "sector": sec_name,
                        "tier": t_disp,
                        "weight": round(t_wt, 2),
                        "value_rs": 0.0,
                    })
                    continue

                picks = []
                if cand_df is not None and not cand_df.empty:
                    sub = cand_df[
                        (cand_df["Benchmark Category"] == sec_name)
                        & (cand_df["Cap Tier"] == raw_tier)
                    ].head(3)
                    for _, cr in sub.iterrows():
                        tk = str(cr.get("Ticker", "")).strip()
                        nm = str(cr.get("Name", tk) or tk).strip()
                        if tk:
                            picks.append((tk, nm))

                # Fallback to currently owned stocks in that (Sector, Cap Tier)
                if not picks and mapped_df is not None and not mapped_df.empty:
                    sub_m = mapped_df[
                        (mapped_df["Benchmark Category"] == sec_name)
                        & (mapped_df["Cap Tier"] == raw_tier)
                    ].sort_values("Portfolio Weight %", ascending=False).head(3)
                    for _, mr in sub_m.iterrows():
                        tk = str(mr.get("Security", "")).strip()
                        if tk:
                            picks.append((tk, tk))

                if picks:
                    per_wt = round(t_wt / len(picks), 2)
                    for tk, nm in picks:
                        short_nm = (nm[:24] + "…") if len(nm) > 25 else nm
                        holdings_payload.append({
                            "ticker": tk,
                            "name": nm,
                            "short_name": f"{tk} · {short_nm}" if tk.upper() not in short_nm.upper() else short_nm,
                            "sector": sec_name,
                            "tier": t_disp,
                            "weight": per_wt,
                            "value_rs": 0.0,
                        })
    elif mapped_df is not None and not mapped_df.empty:
        name_lookup: dict[str, str] = {}
        if merged is not None and not merged.empty and "Name" in merged.columns:
            for _, mr in merged.iterrows():
                sec_k = str(mr.get("Security", "")).upper().strip()
                cname = mr.get("Name", "")
                if pd.notna(cname) and str(cname).strip() and str(cname).strip().lower() != "nan":
                    name_lookup[sec_k] = str(cname).strip()

        tier_order = {"Large Cap": 0, "Mid Cap": 1, "Small Cap": 2, "Hedge": 3}
        comp_work = mapped_df.copy()
        comp_work["_tier_ord"] = comp_work["Cap Tier"].map(lambda x: tier_order.get(x, 9))
        comp_work = comp_work.sort_values(["_tier_ord", "Portfolio Weight %"], ascending=[True, False])

        for _, hr in comp_work.iterrows():
            w_pct = float(hr["Portfolio Weight %"])
            if w_pct <= 0.01:
                continue
            ticker = str(hr["Security"]).strip()
            full_name = name_lookup.get(ticker.upper(), ticker)
            short_name = (full_name[:26] + "…") if len(full_name) > 27 else full_name
            holdings_payload.append({
                "ticker": ticker,
                "name": full_name,
                "short_name": short_name,
                "sector": str(hr["Benchmark Category"]),
                "tier": tier_display_map.get(hr["Cap Tier"], "Small Cap (S)"),
                "weight": round(w_pct, 2),
                "value_rs": round(float(hr.get("Current Value (₹)", 0.0)), 0),
            })

    sankey_title = f"Capital Flow: Total Portfolio → Sectors → Market Cap Tiers → Companies ({sankey_mode})"
    plot_height = max(560, 29 * len(holdings_payload)) if holdings_payload else 460
    sankey_data_json = json.dumps({
        "use_ideal": use_ideal,
        "title": sankey_title,
        "plot_height": plot_height,
        "sectors": sectors_payload,
        "holdings": holdings_payload,
    }).replace("</", "<\\/")

    sankey_html = f"""
    <!DOCTYPE html>
    <html>
    <head>
      <meta charset="utf-8" />
      <script src="https://cdn.plot.ly/plotly-2.35.2.min.js"></script>
      <style>
        * {{ box-sizing: border-box; font-family: 'Plus Jakarta Sans', 'Inter', -apple-system, BlinkMacSystemFont, sans-serif; }}
        html, body {{ margin: 0; padding: 0; background: transparent; overflow: hidden; }}
        .sk-card {{
          background: rgba(255, 255, 255, 0.62);
          border: 1px solid rgba(99, 102, 241, 0.22);
          border-radius: 16px;
          padding: 10px 14px 8px 14px;
          box-shadow: 0 8px 24px rgba(31, 38, 135, 0.05);
        }}
        .sk-hdr {{
          display: flex;
          justify-content: space-between;
          align-items: center;
          gap: 10px;
          margin-bottom: 4px;
        }}
        .sk-hint {{
          font-size: 12px;
          color: #334155;
          font-weight: 600;
        }}
        .sk-hint b {{ color: #4338ca; }}
        .sk-reset-btn {{
          border: 1px solid rgba(99, 102, 241, 0.35);
          background: rgba(255, 255, 255, 0.9);
          color: #1e1b4b;
          border-radius: 999px;
          padding: 4px 12px;
          font-size: 11.5px;
          font-weight: 700;
          cursor: pointer;
          white-space: nowrap;
          transition: all 0.15s ease;
        }}
        .sk-reset-btn:hover {{
          background: linear-gradient(135deg, #6366f1, #8b5cf6);
          color: #ffffff;
          border-color: transparent;
        }}
        /* Make both node bars AND text labels directly clickable inside the Sankey SVG */
        #sankey-plot g.sankey-node,
        #sankey-plot g.sankey-node * {{
          pointer-events: all !important;
          cursor: pointer !important;
        }}
        #sankey-plot g.sankey-node:hover rect.node-rect {{
          filter: brightness(1.16);
          stroke: #0f172a !important;
          stroke-width: 2px !important;
        }}
      </style>
    </head>
    <body>
      <div class="sk-card">
        <div class="sk-hdr">
          <div class="sk-hint">
            💡 <b>Click any parent node</b> to collapse <b>[−]</b> / expand <b>[+]</b> · <b>Drag any node</b> freely to reposition it
          </div>
          <button id="btn-reset-view" class="sk-reset-btn" type="button">🔄 Reset View</button>
        </div>
        <div id="sankey-plot" style="width:100%;height:{plot_height}px;"></div>
      </div>

      <script>
        const DATA = {sankey_data_json};
        const TIER_COLORS = {{
          "Large Cap (L)": ["#1e3a8a", "rgba(30, 58, 138, 0.28)"],
          "Mid Cap (M)": ["#0d9488", "rgba(13, 148, 136, 0.28)"],
          "Small Cap (S)": ["#6366f1", "rgba(99, 102, 241, 0.28)"],
          "Hedge / Gold": ["#ca8a04", "rgba(202, 138, 4, 0.30)"]
        }};

        const collapsedSectors = new Set();
        const collapsedTiers = new Set();
        let currentNodeKeys = [];
        let labelToKey = {{}};
        let lastToggleTs = 0;
        let lastDragTs = 0;

        function buildAndRender(forceReset = false) {{
          const nodes = [];
          const nodeColors = [];
          const nodeKeys = [];
          const nodeIdx = {{}};
          const nextLabelToKey = {{}};

          function addNode(keyId, label, color) {{
            if (!(keyId in nodeIdx)) {{
              nodeIdx[keyId] = nodes.length;
              nodes.push(label);
              nodeColors.push(color);
              nodeKeys.push(keyId);
              nextLabelToKey[label.trim()] = keyId;
            }}
            return nodeIdx[keyId];
          }}

          const allSectorsCollapsed = DATA.sectors.length > 0 && DATA.sectors.every(s => collapsedSectors.has(s.name));
          const rootMarker = allSectorsCollapsed ? " [+]" : " [−]";
          const rootId = addNode("ROOT", "Total Portfolio" + rootMarker, "#4f46e5");

          const sources = [];
          const targets = [];
          const values = [];
          const linkColors = [];
          const linkCustom = [];

          // Layer 1 -> Layer 2 (Sectors) -> Layer 3 (Cap Tiers)
          DATA.sectors.forEach(sec => {{
            const isSecCollapsed = collapsedSectors.has(sec.name);
            const hasChildren = sec.tiers && sec.tiers.length > 0;
            const secMarker = hasChildren ? (isSecCollapsed ? " [+]" : " [−]") : "";
            const catId = addNode("CAT::" + sec.name, `${{sec.name}} (${{sec.weight.toFixed(1)}}%)${{secMarker}}`, sec.color);

            sources.push(rootId);
            targets.push(catId);
            values.push(sec.weight);
            linkColors.push("rgba(99, 102, 241, 0.24)");
            linkCustom.push(`Total Portfolio → ${{sec.name}}`);

            if (!isSecCollapsed && hasChildren) {{
              sec.tiers.forEach(t => {{
                const [tNodeCol, tLinkCol] = TIER_COLORS[t.tier] || ["#475569", "rgba(71,85,105,0.28)"];
                const tierHasCompanies = DATA.holdings && DATA.holdings.some(
                  h => h.tier === t.tier && !collapsedSectors.has(h.sector)
                );
                const isTierCollapsed = collapsedTiers.has(t.tier);
                const tierMarker = tierHasCompanies ? (isTierCollapsed ? " [+]" : " [−]") : "";
                const tId = addNode("TIER::" + t.tier, `${{t.tier}}${{tierMarker}}`, tNodeCol);

                sources.push(catId);
                targets.push(tId);
                values.push(t.weight);
                linkColors.push(tLinkCol);
                linkCustom.push(`${{sec.name}} → ${{t.tier}}`);
              }});
            }}
          }});

          // Layer 3 -> Layer 4 (Individual Companies / ETFs in both Ideal & Current modes)
          if (DATA.holdings && DATA.holdings.length > 0) {{
            DATA.holdings.forEach(h => {{
              if (collapsedSectors.has(h.sector)) return;
              if (collapsedTiers.has(h.tier)) return;
              const tierKey = "TIER::" + h.tier;
              if (!(tierKey in nodeIdx)) return;

              const [tNodeCol, tLinkCol] = TIER_COLORS[h.tier] || ["#475569", "rgba(71,85,105,0.28)"];
              const cId = addNode("COMP::" + h.ticker, `${{h.short_name}} (${{h.weight.toFixed(1)}}%)`, tNodeCol);

              sources.push(nodeIdx[tierKey]);
              targets.push(cId);
              values.push(h.weight);
              linkColors.push(tLinkCol);
              const rsFormatted = Number(h.value_rs || 0).toLocaleString("en-IN");
              linkCustom.push(`${{h.tier}} → ${{h.name}} [${{h.ticker}}] (₹${{rsFormatted}})`);
            }});
          }}

          currentNodeKeys = nodeKeys;
          labelToKey = nextLabelToKey;

          const trace = {{
            type: "sankey",
            arrangement: "freeform",
            node: {{
              pad: DATA.use_ideal ? 14 : 12,
              thickness: 20,
              line: {{ color: "rgba(255,255,255,0.75)", width: 1.2 }},
              label: nodes,
              color: nodeColors,
              customdata: nodeKeys,
              hovertemplate: "%{{label}}<br>Total Flow: <b>%{{value:.1f}}%</b><extra></extra>"
            }},
            link: {{
              source: sources,
              target: targets,
              value: values,
              color: linkColors,
              customdata: linkCustom,
              hovertemplate: "%{{customdata}}<br>Portfolio Weight: <b>%{{value:.2f}}%</b><extra></extra>"
            }}
          }};

          const layout = {{
            title: {{ text: DATA.title, font: {{ size: 14, color: "#0f172a" }}, x: 0.01 }},
            height: DATA.plot_height,
            margin: {{ l: 10, r: 18, t: 38, b: 12 }},
            paper_bgcolor: "rgba(0,0,0,0)",
            plot_bgcolor: "rgba(0,0,0,0)",
            font: {{ color: "#0f172a", size: DATA.use_ideal ? 12 : 11 }}
          }};

          const gd = document.getElementById("sankey-plot");
          if (forceReset) {{
            Plotly.newPlot(gd, [trace], layout, {{ displayModeBar: true, responsive: true }});
          }} else {{
            Plotly.react(gd, [trace], layout, {{ displayModeBar: true, responsive: true }});
          }}
        }}

        function handleNodeToggle(nodeKey) {{
          if (!nodeKey || nodeKey.startsWith("COMP::")) return;
          const now = Date.now();
          if (now - lastToggleTs < 180) return;
          lastToggleTs = now;

          if (nodeKey === "ROOT") {{
            const allCollapsed = DATA.sectors.every(s => collapsedSectors.has(s.name));
            if (allCollapsed) {{
              collapsedSectors.clear();
              collapsedTiers.clear();
            }} else {{
              DATA.sectors.forEach(s => collapsedSectors.add(s.name));
            }}
            buildAndRender();
          }} else if (nodeKey.startsWith("CAT::")) {{
            const secName = nodeKey.slice(5);
            if (collapsedSectors.has(secName)) {{
              collapsedSectors.delete(secName);
            }} else {{
              collapsedSectors.add(secName);
            }}
            buildAndRender();
          }} else if (nodeKey.startsWith("TIER::")) {{
            const tierName = nodeKey.slice(6);
            if (collapsedTiers.has(tierName)) {{
              collapsedTiers.delete(tierName);
            }} else {{
              collapsedTiers.add(tierName);
            }}
            buildAndRender();
          }}
        }}

        buildAndRender();

        document.getElementById("btn-reset-view").addEventListener("click", function() {{
          collapsedSectors.clear();
          collapsedTiers.clear();
          buildAndRender(true);
        }});

        // Primary capture-phase direct SVG node click detector (works reliably on BOTH node rect AND label text!)
        const plotEl = document.getElementById("sankey-plot");
        let downX = 0, downY = 0, downNodeGroup = null;

        plotEl.addEventListener("pointerdown", function(e) {{
          const g = e.target && e.target.closest ? e.target.closest("g.sankey-node") : null;
          if (g) {{
            downNodeGroup = g;
            downX = e.clientX;
            downY = e.clientY;
          }} else {{
            downNodeGroup = null;
          }}
        }}, true);

        plotEl.addEventListener("pointerup", function(e) {{
          if (!downNodeGroup) return;
          const dist = Math.hypot(e.clientX - downX, e.clientY - downY);
          const targetGroup = downNodeGroup;
          downNodeGroup = null;
          if (dist > 6) {{
            lastDragTs = Date.now();
            return; // user dragged the node — keep its new position and do not toggle!
          }}

          const labelEl = targetGroup.querySelector("text.node-label");
          const labelTxt = labelEl ? (labelEl.textContent || "").trim() : "";
          let key = labelToKey[labelTxt];
          if (!key && labelTxt) {{
            // Fallback prefix match in case of SVG whitespace/tspan formatting
            const found = Object.keys(labelToKey).find(k => labelTxt.includes(k) || k.includes(labelTxt));
            if (found) key = labelToKey[found];
          }}
          if (key) {{
            e.preventDefault();
            e.stopPropagation();
            handleNodeToggle(key);
          }}
        }}, true);

        // Secondary fallback via Plotly's native plotly_click event (ignored right after a drag)
        plotEl.on("plotly_click", function(ev) {{
          if (Date.now() - lastDragTs < 350) return;
          if (!ev || !ev.points || !ev.points.length) return;
          const pt = ev.points[0];
          if (pt.source !== undefined && pt.target !== undefined) return;
          const key = (pt.label && labelToKey[String(pt.label).trim()]) || currentNodeKeys[pt.pointNumber];
          handleNodeToggle(key);
        }});
      </script>
    </body>
    </html>
    """
    if hasattr(st, "iframe"):
        st.iframe(sankey_html, height=plot_height + 58, width="stretch")
    else:
        components.html(sankey_html, height=plot_height + 58, scrolling=False)

# ─────────────────────────────────────────────────────────────────────────────
# LIVE RISK GUARDRAILS STRIP
# ─────────────────────────────────────────────────────────────────────────────
st.write("")
gr_c1, gr_c2, gr_c3 = st.columns(3)

with gr_c1:
    b_cnt = len(guardrails["drift_breaches"])
    cls = "ok" if b_cnt == 0 else "warn"
    badge = "🟢 All Within Band" if b_cnt == 0 else f"🔴 {b_cnt} Sector(s) Need Rebalance"
    detail = (
        "All benchmark sectors are within drift tolerance."
        if b_cnt == 0
        else ", ".join(f"{b['Category']} ({b['Relative Drift %']:+.0f}%)" for b in guardrails["drift_breaches"][:4])
        + (" …" if b_cnt > 4 else "")
    )
    st.markdown(
        f"""
        <div class="guardrail-card {cls}">
            <div style="font-weight:800;font-size:0.86rem;">🔄 Rebalance Threshold: ±{guardrails['drift_limit']:g}% Drift</div>
            <div style="font-weight:700;font-size:0.8rem;margin:4px 0;">{badge}</div>
            <div style="font-size:0.75rem;color:#334155;">{escape(detail)}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )

with gr_c2:
    sc_cnt = len(guardrails["small_cap_breaches"])
    cls = "ok" if sc_cnt == 0 else "warn"
    badge = "🟢 Compliant" if sc_cnt == 0 else f"🔴 {sc_cnt} Small Cap(s) Over Cap"
    detail = (
        f"No Small Cap holding exceeds {guardrails['small_cap_limit']:g}% weight."
        if sc_cnt == 0
        else ", ".join(f"{b['Security']} ({b['Weight %']:.1f}%)" for b in guardrails["small_cap_breaches"])
    )
    st.markdown(
        f"""
        <div class="guardrail-card {cls}">
            <div style="font-weight:800;font-size:0.86rem;">⚖️ Small Cap Cap: Max {guardrails['small_cap_limit']:g}% / Stock</div>
            <div style="font-weight:700;font-size:0.8rem;margin:4px 0;">{badge}</div>
            <div style="font-size:0.75rem;color:#334155;">{escape(detail)}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )

with gr_c3:
    sec_cnt = len(guardrails["sector_cap_breaches"])
    cls = "ok" if sec_cnt == 0 else "warn"
    badge = "🟢 Compliant" if sec_cnt == 0 else f"🔴 {sec_cnt} Sector(s) Over Cap"
    detail = (
        f"No sector exceeds the {guardrails['sector_cap_limit']:g}% maximum cap."
        if sec_cnt == 0
        else ", ".join(f"{b['Category']} ({b['Current %']:.1f}%)" for b in guardrails["sector_cap_breaches"])
    )
    st.markdown(
        f"""
        <div class="guardrail-card {cls}">
            <div style="font-weight:800;font-size:0.86rem;">🥧 Sector Cap: Max {guardrails['sector_cap_limit']:g}% ({escape(guardrails['sector_cap_anchor_name'])})</div>
            <div style="font-weight:700;font-size:0.8rem;margin:4px 0;">{badge}</div>
            <div style="font-size:0.75rem;color:#334155;">{escape(detail)}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )

st.write("")
st.divider()

# ─────────────────────────────────────────────────────────────────────────────
# 6 INTERACTIVE DEEP-DIVE STAGE TABS
# ─────────────────────────────────────────────────────────────────────────────
tab_s1, tab_s2, tab_s3, tab_s4, tab_edit, tab_guide = st.tabs(
    [
        "1️⃣ Stage 1 · Sector Allocation",
        "2️⃣ Stage 2 · Cap Stratification",
        "3️⃣ Stage 3 · Stock Filters & Candidates",
        "4️⃣ Stage 4 · Position Sizing & Cash Simulator",
        "⚙️ Edit Benchmark & Guardrails",
        "📘 User Guide & Study",
    ]
)

# ═════════════════════════════════════════════════════════════════════════════
# TAB 1: STAGE 1 — SECTOR ALLOCATION
# ═════════════════════════════════════════════════════════════════════════════
with tab_s1:
    st.subheader("Stage 1: Sector Allocation — Ideal Funnel vs Your Current Portfolio")

    if comp_df.empty:
        st.info("Upload your portfolio holdings and configure your benchmark to view Stage 1 analytics.")
    else:
        # Grouped Comparison Bar Chart
        fig_s1 = go.Figure()
        fig_s1.add_trace(
            go.Bar(
                name="Ideal Target %",
                x=comp_df["Category / Sector"],
                y=comp_df["Target %"],
                marker_color="#6366f1",
                text=comp_df["Target %"].map(lambda v: f"{v:.1f}%"),
                textposition="outside",
            )
        )
        fig_s1.add_trace(
            go.Bar(
                name="Your Current %",
                x=comp_df["Category / Sector"],
                y=comp_df["Current %"],
                marker_color="#10b981",
                text=comp_df["Current %"].map(lambda v: f"{v:.1f}%"),
                textposition="outside",
            )
        )
        fig_s1.update_layout(
            barmode="group",
            title="Ideal Sector Allocation vs Live Portfolio Allocation (%)",
            height=380,
            margin=dict(l=20, r=20, t=48, b=70),
            paper_bgcolor="rgba(0,0,0,0)",
            plot_bgcolor="rgba(0,0,0,0)",
            font=dict(color="#0f172a"),
            xaxis_tickangle=-22,
            yaxis_title="Portfolio Share (%)",
            legend=dict(orientation="h", y=1.12, x=0.0),
        )
        st.plotly_chart(fig_s1, width="stretch")

        # Interactive Sector Drill-Down
        st.markdown("#### 🔍 Interactive Sector Drill-Down")
        selected_sector = st.selectbox(
            "Select a Category / Sector to inspect holdings, L/M/S breakdown & gap-filling ideas:",
            options=comp_df["Category / Sector"].tolist(),
            index=0,
            key="funnel_s1_sector_drill",
        )

        sec_row = comp_df[comp_df["Category / Sector"] == selected_sector].iloc[0]
        sd1, sd2, sd3, sd4 = st.columns(4)
        sd1.metric("Ideal Target", f"{sec_row['Target %']:.1f}%", delta=str(sec_row.get("Sleeve", "")))
        sd2.metric("Your Current", f"{sec_row['Current %']:.1f}%", delta=f"{sec_row['Diff %']:+.1f}% vs Target")
        sd3.metric("Current Value", f"₹{sec_row['Current Value (₹)']:,.0f}", delta=f"Target ₹{sec_row['Target Value (₹)']:,.0f}")
        reb_rs = float(sec_row["Rebalance (₹)"])
        sd4.metric("Rebalance Action", f"₹{abs(reb_rs):,.0f}", delta=("Buy / Add" if reb_rs > 0 else ("Trim" if reb_rs < 0 else "On Target")))

        if sec_row.get("Sub-Notes"):
            st.caption(f"📝 **Guideline Note:** {sec_row['Sub-Notes']}")

        drill_left, drill_right = st.columns([1.2, 1])
        with drill_left:
            st.markdown(f"**Your Current Holdings in {selected_sector}**")
            if not mapped_df.empty:
                sec_holdings = mapped_df[mapped_df["Benchmark Category"] == selected_sector].sort_values(
                    "Current Value (₹)", ascending=False
                )
                if not sec_holdings.empty:
                    st.dataframe(
                        sec_holdings[["Security", "Sub-Sector", "Cap Tier", "Current Value (₹)", "Portfolio Weight %"]],
                        width="stretch",
                        hide_index=True,
                        column_config={
                            "Current Value (₹)": st.column_config.NumberColumn("Value (₹)", format="₹%,.0f"),
                            "Portfolio Weight %": st.column_config.NumberColumn("Weight %", format="%.2f%%"),
                        },
                    )
                else:
                    st.warning(f"You currently have **0% exposure** in **{selected_sector}** (Target: {sec_row['Target %']:.1f}%).")
            else:
                st.info("No holdings loaded yet.")

        with drill_right:
            st.markdown(f"**{selected_sector}: Target vs Current Cap Split**")
            tier_labels = ["Large Cap", "Mid Cap", "Small Cap", "Hedge"]
            tgt_tier_vals = [sec_row["Target L %"], sec_row["Target M %"], sec_row["Target S %"], sec_row["Target Hedge %"]]
            cur_tier_vals = [sec_row["Current L %"], sec_row["Current M %"], sec_row["Current S %"], sec_row["Current Hedge %"]]
            fig_drill = go.Figure()
            fig_drill.add_trace(go.Bar(name="Target %", x=tier_labels, y=tgt_tier_vals, marker_color="#6366f1"))
            fig_drill.add_trace(go.Bar(name="Current %", x=tier_labels, y=cur_tier_vals, marker_color="#14b8a6"))
            fig_drill.update_layout(
                barmode="group",
                height=260,
                margin=dict(l=12, r=12, t=24, b=30),
                paper_bgcolor="rgba(0,0,0,0)",
                plot_bgcolor="rgba(0,0,0,0)",
                font=dict(color="#0f172a"),
                legend=dict(orientation="h", y=1.18, x=0.0),
            )
            st.plotly_chart(fig_drill, width="stretch")

        # Top Stage 3 candidates for this sector
        cand_df = universe_funnel["candidates_df"]
        if not cand_df.empty:
            sec_cands = cand_df[cand_df["Benchmark Category"] == selected_sector].head(8)
            if not sec_cands.empty:
                st.markdown(f"**✨ Top Stage-3 Passing Stock Ideas for {selected_sector}**")
                show_cols = [
                    c for c in ["Ticker", "Name", "Sub-Sector", "Cap Tier", "Market Cap", "ROCE", "PE Ratio", "Debt to Equity", "QUALITY_SCORE"]
                    if c in sec_cands.columns
                ]
                st.dataframe(sec_cands[show_cols], width="stretch", hide_index=True)

        # Full Sector Table
        with st.expander("📋 Full Stage 1 Sector Allocation Table", expanded=False):
            st.dataframe(
                comp_df[["Category / Sector", "Sleeve", "Target %", "Current %", "Diff %", "Current Value (₹)", "Target Value (₹)", "Rebalance (₹)", "Status", "Sub-Notes"]],
                width="stretch",
                hide_index=True,
                column_config={
                    "Target %": st.column_config.NumberColumn(format="%.1f%%"),
                    "Current %": st.column_config.NumberColumn(format="%.1f%%"),
                    "Diff %": st.column_config.NumberColumn(format="%+.1f%%"),
                    "Current Value (₹)": st.column_config.NumberColumn(format="₹%,.0f"),
                    "Target Value (₹)": st.column_config.NumberColumn(format="₹%,.0f"),
                    "Rebalance (₹)": st.column_config.NumberColumn(format="₹%+,.0f"),
                },
            )

# ═════════════════════════════════════════════════════════════════════════════
# TAB 2: STAGE 2 — MARKET CAP STRATIFICATION
# ═════════════════════════════════════════════════════════════════════════════
with tab_s2:
    st.subheader("Stage 2: Market Cap Stratification (Large / Mid / Small / Gold Hedge)")
    st.caption("All breakdowns below auto-update whenever you edit L / M / S / Hedge weights in Benchmarking.")

    c_l, c_m, c_s, c_h = st.columns(4)
    c_l.metric(
        "🏛️ Large Cap (Core Anchors)",
        f"{overview['current_large_total_pct']:.1f}%",
        delta=f"{overview['current_large_total_pct'] - overview['ideal_large_total_pct']:+.1f}% vs {overview['ideal_large_total_pct']:g}% Ideal",
    )
    c_m.metric(
        "🚀 Mid Cap (Growth Engine)",
        f"{overview['current_mid_pct']:.1f}%",
        delta=f"{overview['current_mid_pct'] - overview['ideal_mid_pct']:+.1f}% vs {overview['ideal_mid_pct']:g}% Ideal",
    )
    c_s.metric(
        "⚡ Small Cap (Alpha Satellites)",
        f"{overview['current_small_pct']:.1f}%",
        delta=f"{overview['current_small_pct'] - overview['ideal_small_pct']:+.1f}% vs {overview['ideal_small_pct']:g}% Ideal",
    )
    c_h.metric(
        "🪙 Gold / Hedge ETF",
        f"{overview['current_hedge_pct']:.1f}%",
        delta=f"{overview['current_hedge_pct'] - overview['ideal_gold_hedge_pct']:+.1f}% vs {overview['ideal_gold_hedge_pct']:g}% Ideal",
    )

    st.info(
        f"**Dynamic Stratification Blueprint:**\n"
        f"- **Large Cap ({overview['ideal_large_total_pct']:g}%):** {overview['ideal_large_direct_pct']:g}% Direct Equities + {overview['ideal_large_etf_pct']:g}% Index ETF — *Blue-chips, high liquidity, steady compounders*\n"
        f"- **Mid Cap ({overview['ideal_mid_pct']:g}%):** {overview['mid_cap_breakdown_text']} — *Earnings acceleration, market-share gainers*\n"
        f"- **Small Cap ({overview['ideal_small_pct']:g}%):** {overview['small_cap_breakdown_text']} — *Niche leaders, strict {config['small_cap_max_stock_pct']:g}% per-stock limit*\n"
        f"- **Gold / Hedge ({overview['ideal_gold_hedge_pct']:g}%):** Macro / currency / drawdown hedge"
    )

    # Sector x Cap Tier Heatmap Matrix
    matrix = FunnelService.build_sector_cap_matrix(comp_df)
    if matrix["categories"]:
        st.markdown("#### 🗺️ Sector × Cap-Tier Gap Matrix (`Current % / Target %`)")
        fig_hm = go.Figure(
            data=go.Heatmap(
                z=matrix["gap_z"],
                x=matrix["tiers"],
                y=matrix["categories"],
                text=matrix["text"],
                texttemplate="%{text}",
                textfont=dict(size=11, color="#0f172a"),
                colorscale=[
                    [0.0, "#fecaca"],
                    [0.35, "#fef3c7"],
                    [0.5, "#f8fafc"],
                    [0.65, "#dcfce7"],
                    [1.0, "#fca5a5"],
                ],
                zmid=0.0,
                zmin=-15.0,
                zmax=15.0,
                colorbar=dict(title="Gap %<br>(Cur-Tgt)"),
                hovertemplate="<b>%{y} · %{x}</b><br>%{text}<extra></extra>",
            )
        )
        fig_hm.update_layout(
            height=max(380, 44 * len(matrix["categories"])),
            margin=dict(l=20, r=20, t=20, b=20),
            paper_bgcolor="rgba(0,0,0,0)",
            plot_bgcolor="rgba(0,0,0,0)",
            font=dict(color="#0f172a"),
            yaxis=dict(autorange="reversed"),
        )
        st.plotly_chart(fig_hm, width="stretch")

    # Interactive Cap-Tier Holdings Explorer
    st.markdown("#### 🔎 Inspect Your Holdings by Cap Tier")
    chosen_tier = st.radio(
        "Filter Cap Tier",
        options=["All", "Large Cap", "Mid Cap", "Small Cap", "Hedge"],
        horizontal=True,
        key="funnel_s2_tier_filter",
    )
    if not mapped_df.empty:
        tier_view = mapped_df if chosen_tier == "All" else mapped_df[mapped_df["Cap Tier"] == chosen_tier]
        if tier_view.empty:
            st.warning(f"No current holdings in **{chosen_tier}**.")
        else:
            st.dataframe(
                tier_view.sort_values("Current Value (₹)", ascending=False),
                width="stretch",
                hide_index=True,
                column_config={
                    "Current Value (₹)": st.column_config.NumberColumn("Current Value (₹)", format="₹%,.0f"),
                    "Portfolio Weight %": st.column_config.NumberColumn("Weight %", format="%.2f%%"),
                },
            )

# ═════════════════════════════════════════════════════════════════════════════
# TAB 3: STAGE 3 — QUANTITATIVE & QUALITATIVE STOCK FILTERS
# ═════════════════════════════════════════════════════════════════════════════
with tab_s3:
    st.subheader("Stage 3: Quantitative & Qualitative Stock Filters (4-Gate Screener)")
    st.caption("Audits your current holdings AND screens the Stock Universe through all 4 quality & valuation gates.")

    with st.expander("🎛️ Tune Stage 3 Filter Thresholds (Saved to Database)", expanded=False):
        fc1, fc2, fc3, fc4 = st.columns(4)
        with fc1:
            st.markdown("**1. Financial Health**")
            in_min_roce = st.number_input("Min ROCE (%)", 0.0, 60.0, float(config["min_roce"]), 1.0, key="f_roce")
            in_max_de = st.number_input("Max Debt/Equity", 0.0, 5.0, float(config["max_de"]), 0.1, key="f_de")
            in_exempt_fin = st.checkbox(
                "Exempt Financials from D/E & FCF",
                value=bool(config.get("exempt_financials_de", True)),
                help="Banks & NBFCs carry structural lending leverage; exempts them from D/E < max and FCF > 0.",
                key="f_exempt_fin",
            )
            in_pos_fcf = st.checkbox("Require Positive Free Cash Flow", value=bool(config["require_positive_fcf"]), key="f_fcf")
        with fc2:
            st.markdown("**2. Competitive Moat**")
            in_moat_rev = st.number_input("Min 5Y Revenue Growth (%)", 0.0, 60.0, float(config.get("min_moat_rev_growth", 10.0)), 1.0, key="f_mrev")
            in_moat_roe = st.number_input("Min 5Y Avg ROE (%)", 0.0, 60.0, float(config["min_moat_roe_5y"]), 1.0, key="f_mroe")
            in_moat_npm = st.number_input("Min 5Y Avg Net Margin (%)", 0.0, 50.0, float(config["min_moat_npm_5y"]), 1.0, key="f_mnpm")
            in_moat_fs = st.number_input("Or Fundamental Score ≥", 0.0, 100.0, float(config["min_moat_fund_score"]), 5.0, key="f_mfs")
        with fc3:
            st.markdown("**3. Corporate Governance**")
            in_gov_eq = st.number_input("Min Earnings Quality Rank", 0.0, 100.0, float(config["min_gov_eq_rank"]), 5.0, key="f_geq")
            in_gov_q = st.number_input("Or Quality Score ≥", 0.0, 100.0, float(config["min_gov_quality"]), 5.0, key="f_gq")
        with fc4:
            st.markdown("**4. Valuation Check**")
            in_max_peg = st.number_input("Max PEG Ratio", 0.2, 10.0, float(config["max_peg"]), 0.1, key="f_peg")
            in_pe_sec = st.checkbox(
                "Allow P/E ≤ 1.15× Sector P/E",
                value=bool(config["require_pe_below_sector"]),
                key="f_pesec",
            )

        sb1, sb2, _ = st.columns([1.3, 1.3, 2.4])
        with sb1:
            if st.button("💾 Save Filter Rules", type="primary", width="stretch", key="save_s3_filters_btn"):
                new_cfg = dict(config)
                new_cfg.update({
                    "min_roce": in_min_roce,
                    "max_de": in_max_de,
                    "exempt_financials_de": in_exempt_fin,
                    "require_positive_fcf": in_pos_fcf,
                    "min_moat_rev_growth": in_moat_rev,
                    "min_moat_roe_5y": in_moat_roe,
                    "min_moat_npm_5y": in_moat_npm,
                    "min_moat_fund_score": in_moat_fs,
                    "min_gov_eq_rank": in_gov_eq,
                    "min_gov_quality": in_gov_q,
                    "max_peg": in_max_peg,
                    "require_pe_below_sector": in_pe_sec,
                })
                FunnelService.save_config(new_cfg)
                st.session_state["funnel_msg"] = "✅ Stage 3 filter rules saved and applied!"
                st.rerun()
        with sb2:
            if st.button("🔄 Reset Filter Defaults", width="stretch", key="reset_s3_filters_btn"):
                FunnelService.reset_config()
                st.session_state["funnel_msg"] = "✅ Funnel filter & guardrail defaults restored!"
                st.rerun()

    # Funnel Drop-off Chart + Holdings Gate Breakdown
    f_col1, f_col2 = st.columns([1.3, 1])
    with f_col1:
        if univ_stages:
            fig_drop = go.Figure(
                go.Funnel(
                    y=[s["Stage"] for s in univ_stages],
                    x=[s["Stocks"] for s in univ_stages],
                    textinfo="value+percent initial",
                    marker=dict(color=["#1e3a8a", "#2563eb", "#0d9488", "#6366f1", "#16a34a"]),
                )
            )
            fig_drop.update_layout(
                title="Stock Universe 4-Gate Funnel Drop-Off",
                height=340,
                margin=dict(l=20, r=20, t=44, b=16),
                paper_bgcolor="rgba(0,0,0,0)",
                font=dict(color="#0f172a"),
            )
            st.plotly_chart(fig_drop, width="stretch")
        else:
            st.info("Upload the Stock Universe CSV to see live 4-gate universe filtering.")

    with f_col2:
        if not holdings_audit_df.empty:
            status_counts = holdings_audit_df["Status"].value_counts()
            fig_hstat = go.Figure(
                go.Pie(
                    labels=status_counts.index.tolist(),
                    values=status_counts.values.tolist(),
                    hole=0.52,
                    marker=dict(colors=["#16a34a", "#f59e0b", "#ef4444", "#6366f1", "#94a3b8"]),
                )
            )
            fig_hstat.update_layout(
                title="Your Holdings 4-Gate Audit Status",
                height=340,
                margin=dict(l=16, r=16, t=44, b=16),
                paper_bgcolor="rgba(0,0,0,0)",
                font=dict(color="#0f172a"),
                legend=dict(orientation="h", y=-0.12, x=0.5, xanchor="center"),
            )
            st.plotly_chart(fig_hstat, width="stretch")

    # Holdings 4-Gate Scorecard Table
    st.markdown("#### 📋 Your Current Portfolio — 4-Gate Quality Scorecard")
    if not holdings_audit_df.empty:
        st.dataframe(
            holdings_audit_df.sort_values(["Gates Passed", "Weight %"], ascending=[True, False]),
            width="stretch",
            hide_index=True,
            column_config={
                "Weight %": st.column_config.NumberColumn(format="%.2f%%"),
                "Current Value (₹)": st.column_config.NumberColumn(format="₹%,.0f"),
                "Gates Passed": st.column_config.NumberColumn("Score (/4)", format="%d / 4"),
            },
        )

        # Manual Qualitative Moat & Governance Override
        with st.expander("✍️ Qualitative Moat & Corporate Governance Overrides (Per Holding)", expanded=False):
            st.caption("Override quant proxies with your own qualitative thesis (e.g., Promoter track record, pricing power, moat).")
            eq_tickers = sorted(holdings_audit_df["Security"].unique().tolist())
            sel_tick = st.selectbox("Select Holding", options=eq_tickers, key="qual_ov_ticker")
            cur_ov = qual_overrides.get(sel_tick.upper(), {"moat_override": "Auto", "gov_override": "Auto", "note": ""})
            q1, q2, q3 = st.columns([1, 1, 2])
            with q1:
                moat_choice = st.selectbox(
                    "Competitive Moat",
                    options=["Auto", "Pass", "Fail"],
                    index=["Auto", "Pass", "Fail"].index(cur_ov.get("moat_override", "Auto")),
                    key="qual_ov_moat",
                )
            with q2:
                gov_choice = st.selectbox(
                    "Corporate Governance",
                    options=["Auto", "Pass", "Fail"],
                    index=["Auto", "Pass", "Fail"].index(cur_ov.get("gov_override", "Auto")),
                    key="qual_ov_gov",
                )
            with q3:
                qual_note = st.text_input("Thesis / Governance Note", value=cur_ov.get("note", ""), key="qual_ov_note")

            if st.button("💾 Save Qualitative Review", type="primary", key="save_qual_ov_btn"):
                updated_ov = dict(qual_overrides)
                updated_ov[sel_tick.upper()] = {
                    "moat_override": moat_choice,
                    "gov_override": gov_choice,
                    "note": qual_note.strip(),
                }
                FunnelService.save_qual_overrides(updated_ov)
                st.session_state["funnel_msg"] = f"✅ Saved qualitative override for {sel_tick}!"
                st.rerun()

    # Gap-Filling Stock Finder
    st.markdown("#### 🎯 Gap-Filling Candidate Finder (Universe Stocks Passing All 4 Gates)")
    cand_df = universe_funnel["candidates_df"]
    if cand_df.empty:
        st.info("No universe stocks match the current Stage 3 filter thresholds. Try loosening thresholds above.")
    else:
        underweight_cats = comp_df[comp_df["Status"].isin(["Missing", "Underweight"])]["Category / Sector"].tolist()
        gf1, gf2, gf3 = st.columns([1.6, 1.2, 1.2])
        with gf1:
            all_cand_cats = sorted(cand_df["Benchmark Category"].dropna().unique().tolist())
            default_cats = [c for c in underweight_cats if c in all_cand_cats]
            sel_cand_cats = st.multiselect(
                "Filter by Benchmark Sector (defaults to Underweight/Missing)",
                options=all_cand_cats,
                default=default_cats,
                key="s3_cand_sector_filter",
            )
        with gf2:
            sel_cand_tiers = st.multiselect(
                "Filter by Cap Tier",
                options=["Large Cap", "Mid Cap", "Small Cap"],
                default=[],
                placeholder="All Cap Tiers",
                key="s3_cand_tier_filter",
            )
        with gf3:
            hide_owned = st.checkbox("Hide stocks I already own", value=True, key="s3_hide_owned")

        filtered_cands = cand_df.copy()
        if sel_cand_cats:
            filtered_cands = filtered_cands[filtered_cands["Benchmark Category"].isin(sel_cand_cats)]
        if sel_cand_tiers:
            filtered_cands = filtered_cands[filtered_cands["Cap Tier"].isin(sel_cand_tiers)]
        if hide_owned and not mapped_df.empty:
            owned_set = {str(s).upper().strip() for s in mapped_df["Security"].tolist()}
            filtered_cands = filtered_cands[~filtered_cands["Ticker"].astype(str).str.upper().str.strip().isin(owned_set)]

        st.caption(f"Showing **{len(filtered_cands)}** qualifying candidate(s) sorted by Quality Score.")
        cand_cols = [
            c for c in [
                "Ticker", "Name", "Benchmark Category", "Cap Tier", "Sub-Sector",
                "Market Cap", "Close Price", "ROCE", "Debt to Equity", "PE Ratio",
                "Sector PE", "PEG Ratio (Forward)", "QUALITY_SCORE", "Fundamental Score",
            ]
            if c in filtered_cands.columns
        ]
        st.dataframe(filtered_cands[cand_cols].head(50), width="stretch", hide_index=True)

# ═════════════════════════════════════════════════════════════════════════════
# TAB 4: STAGE 4 — PORTFOLIO CONSTRUCTION, POSITION SIZING & CASH SIMULATOR
# ═════════════════════════════════════════════════════════════════════════════
with tab_s4:
    st.subheader("Stage 4: Portfolio Construction, Position Sizing & Smart Cash Deployment")

    # Ideal Cylinder vs Current Portfolio Construction
    tier_df = pd.DataFrame(overview["tier_targets"])
    s4_left, s4_right = st.columns([1.15, 1.35])
    with s4_left:
        fig_cyl = go.Figure()
        cyl_colors = ["#1e3a8a", "#0d9488", "#6366f1", "#ca8a04"]
        for idx, row in tier_df.iterrows():
            fig_cyl.add_trace(
                go.Bar(
                    name=row["Tier"],
                    x=["Ideal Blueprint", "Your Portfolio"],
                    y=[row["Ideal Weight %"], row["Current Weight %"]],
                    marker_color=cyl_colors[idx % len(cyl_colors)],
                    text=[f"{row['Ideal Weight %']:.0f}%", f"{row['Current Weight %']:.1f}%"],
                    textposition="inside",
                )
            )
        fig_cyl.update_layout(
            barmode="stack",
            title="Ideal Portfolio Cylinder vs Your Current Construction (%)",
            height=360,
            margin=dict(l=20, r=20, t=44, b=20),
            paper_bgcolor="rgba(0,0,0,0)",
            plot_bgcolor="rgba(0,0,0,0)",
            font=dict(color="#0f172a"),
            yaxis_title="Allocation (%)",
            legend=dict(orientation="h", y=-0.18, x=0.5, xanchor="center"),
        )
        st.plotly_chart(fig_cyl, width="stretch")

    with s4_right:
        st.markdown("#### 📐 Tier Allocation & Target Holdings Structure")
        st.dataframe(
            tier_df[["Tier", "Ideal Weight %", "Current Weight %", "Ideal Count", "Current Count", "Per-Stock Band"]],
            width="stretch",
            hide_index=True,
            column_config={
                "Ideal Weight %": st.column_config.NumberColumn(format="%.1f%%"),
                "Current Weight %": st.column_config.NumberColumn(format="%.1f%%"),
            },
        )
        st.caption(
            f"🎯 **Target Portfolio Size:** `{overview['target_min_holdings']}–{overview['target_max_holdings']} Holdings` "
            f"| **Your Current Size:** `{overview['current_total_holdings']} Holdings`."
        )

    # Individual Stock Position-Sizing Audit
    st.markdown("#### ⚖️ Individual Stock Position-Sizing Audit")
    if not sizing_audit_df.empty:
        over_cnt = int(sizing_audit_df["Sizing Status"].str.contains("Oversized").sum())
        under_cnt = int(sizing_audit_df["Sizing Status"].str.contains("Undersized").sum())
        opt_cnt = int(sizing_audit_df["Sizing Status"].str.contains("Optimal").sum())
        ps1, ps2, ps3 = st.columns(3)
        ps1.metric("✅ Right-Sized", f"{opt_cnt} holdings")
        ps2.metric("🔴 Oversized (Above Band)", f"{over_cnt} holdings")
        ps3.metric("🟡 Undersized (Below Band)", f"{under_cnt} holdings")

        st.dataframe(
            sizing_audit_df,
            width="stretch",
            hide_index=True,
            column_config={
                "Current Value (₹)": st.column_config.NumberColumn(format="₹%,.0f"),
                "Current Weight %": st.column_config.NumberColumn(format="%.2f%%"),
                "Action to Band (₹)": st.column_config.NumberColumn("Add(+) / Trim(-) ₹", format="₹%+,.0f"),
            },
        )

    st.divider()

    # Interactive Smart Fresh Cash Deployment Simulator
    st.markdown("### 💰 Smart Fresh Capital Deployment Simulator")
    st.caption(
        "Enter fresh capital you plan to invest — InvestIQ allocates it across your underweight/missing sectors and cap tiers "
        "to move your portfolio straight toward your Ideal Funnel without selling existing holdings."
    )
    sim_in1, sim_in2, sim_in3 = st.columns([1.4, 1, 1])
    with sim_in1:
        fresh_cash = st.number_input(
            "Fresh Capital to Deploy (₹)",
            min_value=1000.0,
            max_value=50_000_000.0,
            value=50_000.0,
            step=5000.0,
            key="funnel_fresh_cash_input",
        )

    sim_res = FunnelService.simulate_fresh_cash_deployment(
        bench_analysis=bench_analysis,
        benchmark_rows=benchmark_rows,
        fresh_cash=fresh_cash,
        holdings_df=holdings,
        avg_quality=avg_quality,
        sector_count=sector_count,
    )
    with sim_in2:
        align_delta = sim_res["new_alignment"] - bench_analysis["alignment_score"]
        st.metric("Projected Alignment", f"{sim_res['new_alignment']:.1f}/100", delta=f"{align_delta:+.1f} pts")
    with sim_in3:
        health_delta = sim_res["new_health"] - health_score
        st.metric("Projected Health Score", f"{sim_res['new_health']:.1f}/100", delta=f"{health_delta:+.1f} pts")

    plan_df = sim_res["plan_df"]
    if not plan_df.empty:
        dep_c1, dep_c2 = st.columns([1.15, 1.35])
        with dep_c1:
            fig_dep = go.Figure(
                go.Bar(
                    x=plan_df["Deploy Amount (₹)"],
                    y=plan_df["Category / Sector"],
                    orientation="h",
                    marker_color="#6366f1",
                    text=plan_df["Deploy Amount (₹)"].map(lambda v: f"₹{v:,.0f}"),
                    textposition="outside",
                )
            )
            fig_dep.update_layout(
                title=f"Optimal Allocation of ₹{fresh_cash:,.0f}",
                height=340,
                margin=dict(l=20, r=60, t=40, b=20),
                paper_bgcolor="rgba(0,0,0,0)",
                plot_bgcolor="rgba(0,0,0,0)",
                font=dict(color="#0f172a"),
                yaxis=dict(autorange="reversed"),
            )
            st.plotly_chart(fig_dep, width="stretch")
        with dep_c2:
            st.dataframe(
                plan_df,
                width="stretch",
                hide_index=True,
                column_config={
                    "Deploy Amount (₹)": st.column_config.NumberColumn(format="₹%,.0f"),
                    "Current %": st.column_config.NumberColumn(format="%.1f%%"),
                    "Post-Deploy %": st.column_config.NumberColumn(format="%.1f%%"),
                    "Target %": st.column_config.NumberColumn(format="%.1f%%"),
                    "Remaining Gap %": st.column_config.NumberColumn(format="%+.1f%%"),
                },
            )
    else:
        st.info("Upload your portfolio holdings to simulate capital deployment.")

# ═════════════════════════════════════════════════════════════════════════════
# TAB 5: EDIT BENCHMARK, SIZING BANDS & GUARDRAILS (LIVE SYNCED)
# ═════════════════════════════════════════════════════════════════════════════
with tab_edit:
    st.subheader("⚙️ Edit Diversification Benchmark & Guardrails (Live Sync)")
    st.caption(
        "Changes made here sync instantly with **Home**, **Portfolio Health**, "
        "and all 4 stages of this Funnel. Total allocation cannot exceed **100%**."
    )

    if "funnel_bench_editor_ver" not in st.session_state:
        st.session_state["funnel_bench_editor_ver"] = 0

    base_bench_df = DiversificationBenchmarkService.benchmark_dataframe(benchmark_rows)
    editor_df = base_bench_df[
        ["Category / Sector", "Large Cap (L) %", "Mid Cap (M) %", "Small Cap (S) %", "Hedge / Non-Equity %", "Sub-Notes"]
    ].copy()

    edited_bench = st.data_editor(
        editor_df,
        num_rows="dynamic",
        width="stretch",
        hide_index=True,
        key=f"funnel_bench_editor_{st.session_state['funnel_bench_editor_ver']}",
        column_config={
            "Category / Sector": st.column_config.TextColumn("Category / Sector", required=True),
            "Large Cap (L) %": st.column_config.NumberColumn("Large Cap (L) %", min_value=0.0, max_value=100.0, step=1.0, format="%.1f%%", default=0.0),
            "Mid Cap (M) %": st.column_config.NumberColumn("Mid Cap (M) %", min_value=0.0, max_value=100.0, step=1.0, format="%.1f%%", default=0.0),
            "Small Cap (S) %": st.column_config.NumberColumn("Small Cap (S) %", min_value=0.0, max_value=100.0, step=1.0, format="%.1f%%", default=0.0),
            "Hedge / Non-Equity %": st.column_config.NumberColumn("Hedge / Gold %", min_value=0.0, max_value=100.0, step=1.0, format="%.1f%%", default=0.0),
            "Sub-Notes": st.column_config.TextColumn("Sub-Notes", default=""),
        },
    )

    l_sum = float(pd.to_numeric(edited_bench["Large Cap (L) %"], errors="coerce").fillna(0.0).sum())
    m_sum = float(pd.to_numeric(edited_bench["Mid Cap (M) %"], errors="coerce").fillna(0.0).sum())
    s_sum = float(pd.to_numeric(edited_bench["Small Cap (S) %"], errors="coerce").fillna(0.0).sum())
    h_sum = float(pd.to_numeric(edited_bench["Hedge / Non-Equity %"], errors="coerce").fillna(0.0).sum())
    grand_tot = round(l_sum + m_sum + s_sum + h_sum, 2)

    if grand_tot > 100.0 + 1e-6:
        st.error(f"⚠️ Total is **{grand_tot:.1f}%** (exceeds 100% by {grand_tot - 100.0:.1f}%). Reduce weights before saving.")
    elif grand_tot < 100.0 - 1e-6:
        st.info(f"ℹ️ Total: **{grand_tot:.1f}%** (L: {l_sum:.1f}% | M: {m_sum:.1f}% | S: {s_sum:.1f}% | Hedge: {h_sum:.1f}%) — **{100.0 - grand_tot:.1f}%** unallocated.")
    else:
        st.success(f"✅ Total: **100.0%** (L: {l_sum:.1f}% | M: {m_sum:.1f}% | S: {s_sum:.1f}% | Hedge: {h_sum:.1f}%)")

    eb1, eb2, _ = st.columns([1.4, 1.4, 2.2])
    with eb1:
        if st.button(
            "💾 Save Benchmark & Refresh Funnel",
            type="primary",
            width="stretch",
            disabled=(grand_tot > 100.0 + 1e-6),
            key="funnel_save_bench_btn",
        ):
            payload = []
            for _, r in edited_bench.iterrows():
                payload.append({
                    "category": "" if pd.isna(r.get("Category / Sector")) else str(r.get("Category / Sector")).strip(),
                    "large_cap": 0.0 if pd.isna(r.get("Large Cap (L) %")) else float(r.get("Large Cap (L) %")),
                    "mid_cap": 0.0 if pd.isna(r.get("Mid Cap (M) %")) else float(r.get("Mid Cap (M) %")),
                    "small_cap": 0.0 if pd.isna(r.get("Small Cap (S) %")) else float(r.get("Small Cap (S) %")),
                    "hedge": 0.0 if pd.isna(r.get("Hedge / Non-Equity %")) else float(r.get("Hedge / Non-Equity %")),
                    "notes": "" if pd.isna(r.get("Sub-Notes")) else str(r.get("Sub-Notes")).strip(),
                })
            ok, msg = DiversificationBenchmarkService.save_benchmark(payload)
            if ok:
                st.session_state["funnel_msg"] = f"✅ {msg} All funnel stages updated!"
                st.session_state["funnel_bench_editor_ver"] += 1
                st.rerun()
            else:
                st.error(f"❌ {msg}")
    with eb2:
        if st.button("🔄 Reset Benchmark to Default", width="stretch", key="funnel_reset_bench_btn"):
            DiversificationBenchmarkService.reset_benchmark()
            st.session_state["funnel_msg"] = "✅ Benchmark reset to default 100% blueprint."
            st.session_state["funnel_bench_editor_ver"] += 1
            st.rerun()

    st.divider()
    st.markdown("#### 🛡️ Position Sizing Bands & Risk Guardrails")
    g_col1, g_col2 = st.columns(2)
    with g_col1:
        st.markdown("**Per-Stock Ideal Weight Bands (%)**")
        lc_min, lc_max = st.slider("Large Cap Band (%)", 1.0, 12.0, (float(config["large_cap_min"]), float(config["large_cap_max"])), 0.5, key="g_lc_band")
        mc_min, mc_max = st.slider("Mid Cap Band (%)", 0.5, 8.0, (float(config["mid_cap_min"]), float(config["mid_cap_max"])), 0.5, key="g_mc_band")
        sc_min, sc_max = st.slider("Small Cap Band (%)", 0.5, 5.0, (float(config["small_cap_min"]), float(config["small_cap_max"])), 0.5, key="g_sc_band")
    with g_col2:
        st.markdown("**Risk Guardrail Limits**")
        in_drift = st.number_input("Rebalance Relative Drift Threshold (±%)", 5.0, 100.0, float(config["rebalance_drift_pct"]), 5.0, key="g_drift")
        in_sc_cap = st.number_input("Small Cap Max Single-Stock Weight (%)", 0.5, 10.0, float(config["small_cap_max_stock_pct"]), 0.5, key="g_sc_cap")
        in_sec_cap = st.number_input(
            "Max Single-Sector Cap (%) — 0 = Auto (Top Benchmark Sector)",
            0.0,
            60.0,
            float(config["sector_cap_override"]),
            1.0,
            key="g_sec_cap",
        )

    if st.button("💾 Save Sizing & Guardrail Rules", type="primary", key="save_guardrails_btn"):
        updated_cfg = dict(config)
        updated_cfg.update({
            "large_cap_min": lc_min,
            "large_cap_max": lc_max,
            "mid_cap_min": mc_min,
            "mid_cap_max": mc_max,
            "small_cap_min": sc_min,
            "small_cap_max": sc_max,
            "rebalance_drift_pct": in_drift,
            "small_cap_max_stock_pct": in_sc_cap,
            "sector_cap_override": in_sec_cap,
        })
        FunnelService.save_config(updated_cfg)
        st.session_state["funnel_msg"] = "✅ Position sizing bands and risk guardrails updated!"
        st.rerun()

# ═════════════════════════════════════════════════════════════════════════════
# TAB 6: USER GUIDE & STUDY REFERENCE
# ═════════════════════════════════════════════════════════════════════════════
with tab_guide:
    st.subheader("📘 Sector to Stock Funnel — User Guide & Study Reference")
    st.caption(
        "Use this visual blueprint and study guide to master the 4-stage portfolio framework, understand every metric, "
        "and build disciplined long-term investing habits."
    )

    guide_img_path = os.path.abspath(
        os.path.join(os.path.dirname(__file__), "..", "assets", "sector_to_stock_funnel_guide.jpg")
    )

    g_left, g_right = st.columns([1.05, 1.25], gap="large")

    with g_left:
        st.markdown("#### 🖼️ Visual Framework Blueprint")
        if os.path.exists(guide_img_path):
            st.image(
                guide_img_path,
                caption="Sector to Stock Funnel — Investment Guideline & Portfolio Allocation Framework",
                width="stretch",
            )
            with open(guide_img_path, "rb") as img_f:
                st.download_button(
                    label="📥 Download Framework Poster (.jpg)",
                    data=img_f.read(),
                    file_name="Sector_to_Stock_Funnel_Guide.jpg",
                    mime="image/jpeg",
                    width="stretch",
                    key="download_funnel_poster_btn",
                )
        else:
            st.warning("Reference poster image not found at `assets/sector_to_stock_funnel_guide.jpg`.")

    with g_right:
        st.markdown("#### 📖 Interactive Study Modules")

        with st.expander("1️⃣ Stage 1 · Sector Allocation & Strategic Sleeves (100% Portfolio)", expanded=True):
            st.markdown(
                """
                **Core Philosophy:** Never pick random stocks first—decide *how much capital each economic engine deserves* first.

                - **80% Direct Equities | 20% ETFs & Gold:** Combines high-conviction compounding in direct stocks with a 10% broad-market index core (`Nifty BeES`) and a 10% non-correlated macro/currency drawdown hedge (`Nifty Gold / Gold BeES`).
                - **Defensive Sleeve (Financials 30%, Pharma 10%, Consumer Staples 10%):** Resilient cash flows and economic anchors that hold up across cycles.
                - **Cyclical Sleeve (Industrials 10%, Materials 7%):** Captures capex, infrastructure, and commodity upcycles without dominating portfolio risk.
                - **Growth Sleeve (Energy 8% [6% Oil & Gas + 2% Renewables], Communication 5%):** Structural energy transition and digital/telecom compounding.
                - **How InvestIQ helps:** Edit weights or add/remove sectors anytime in **⚙️ Edit Benchmark & Guardrails** (strictly capped at 100%); every stage and your Portfolio Health score automatically adapt.
                """
            )

        with st.expander("2️⃣ Stage 2 · Market Cap Stratification (67% L / 15% M / 8% S / 10% Gold)", expanded=False):
            st.markdown(
                """
                **Core Philosophy:** Balance stability, growth acceleration, and asymmetric upside using AMFI market-cap tiers (Top 100 = Large, 101–250 = Mid, 251+ = Small).

                - **Large Cap — 67% Total (57% Direct + 10% Nifty BeES) · *Core Anchors*:** Blue-chip leaders with deep liquidity, institutional backing, and steady compounding.
                - **Mid Cap — 15% · *Growth Engine*:** Emerging market-share gainers with accelerating earnings across Financials (4%), Pharma (2%), Staples (2%), Industrials (2%), Energy (2%), Materials (2%), and Communication (1%).
                - **Small Cap — 8% · *Alpha Satellites*:** High-growth niche leaders capped strictly to prevent permanent capital loss during drawdowns.
                - **Gold ETF — 10% · *Safety Buffer*:** Hedges inflation, rupee depreciation, and equity bear markets.
                - **How InvestIQ helps:** Check the **Sector × Cap-Tier Gap Matrix** in Stage 2 to spot exact missing pockets (e.g., underweight Mid Cap Financials or missing Gold ETF).
                """
            )

        with st.expander("3️⃣ Stage 3 · Quantitative & Qualitative Stock Filters (The 4 Gates)", expanded=False):
            st.markdown(
                """
                **Core Philosophy:** Only businesses that survive *both* hard financial proof and qualitative business strength enter the portfolio.

                1. **Financial Health:** `ROCE > 15%`, `Debt/Equity < 0.5`, and consistent positive Operating/Free Cash Flow. *(Note: Banks & NBFCs are structurally leveraged via deposits/lending, so InvestIQ lets you auto-exempt Financials from the D/E < 0.5 rule.)*
                2. **Competitive Moat:** High pricing power, market-share leadership, durable entry barriers, and strong 5-year revenue & return compounding.
                3. **Corporate Governance:** Clean promoter track record, disciplined capital allocation, and strong earnings quality. *(Use the **Qualitative Overrides** panel in Stage 3 to record your own promoter/moat conviction notes!)*
                4. **Valuation Check:** Compare P/E against historical & Sector P/E bands and prefer `PEG < 1.5` to maintain a margin of safety—never overpay even for a great business.
                """
            )

        with st.expander("4️⃣ Stage 4 · Portfolio Construction & Position Sizing (~22–26 Holdings)", expanded=False):
            st.markdown(
                """
                **Core Philosophy:** Great stock selection fails without disciplined sizing. Too many stocks dilute returns; too few magnify blowup risk.

                - **12 to 16 Core Large Caps (~3% to 6% each) = 57%**
                - **5 to 7 Growth Mid Caps (~1.5% to 3% each) = 15%**
                - **4 to 6 Niche Small Caps (~1% to 2% each) = 8%**
                - **2 Passive Anchors (`Nifty BeES 10%` + `Nifty Gold 10%`) = 20%**
                - **Best Practice:** Use **Fresh Cash Deployment** (in Stage 4) to direct new monthly SIP/savings into underweight sectors first—this rebalances your portfolio tax-efficiently without triggering unnecessary capital gains taxes.
                """
            )

        with st.expander("🛡️ Risk Guardrails Playbook (Non-Negotiable Rules)", expanded=False):
            st.markdown(
                """
                1. **Rebalance Threshold (`±20%` Relative Drift):**
                   - Triggered when a sector drifts more than 20% *relative* to its target weight.
                   - *Example:* If Pharma has a **10%** target, the tolerance band is **8% to 12%**. At 15% (+50% relative drift), trim excess or halt buying Pharma until other sleeves catch up.
                2. **Small Cap Cap (`Max 2%` per Stock):**
                   - Even if a small-cap doubles, trimming back toward 2% locks in gains and prevents a single small-cap crash from hurting total wealth.
                3. **Sector Cap (`Max 30%`, anchored to Financials):**
                   - No single sector—even your core Financials anchor—should exceed 30% of the total portfolio.
                """
            )

        with st.expander("✅ Monthly Portfolio Review Checklist in InvestIQ", expanded=False):
            st.markdown(
                """
                1. Upload your latest broker holdings on the **💼 holding** page and latest screener file on **🌐 Stock Universe & Screening**.
                2. Open **🔻 Sector to Stock Funnel** and scan the **Top 4-Stage Visual Funnel** + **Risk Guardrails Strip**.
                3. Inspect any red guardrail breaches in **Stage 1** and **Stage 2 Heatmap**.
                4. Review failing/watch holdings in **Stage 3 Scorecard** and discover replacements via the **Gap-Filling Candidate Finder**.
                5. Enter your next investment amount into the **Stage 4 Fresh Capital Simulator** to execute your buys with discipline.
                """
            )
