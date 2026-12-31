# PATH_FIX: ensure root imports work when Streamlit executes page scripts from the pages folder
import io
import os
import re
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import altair as alt
import numpy as np
import pandas as pd
import streamlit as st

from utils.page_utils import merged_holdings, render_sidebar, require_auth
from services.mf_disclosure_service import MFDisclosureService
from engines.mf_consensus_engine import MFConsensusEngine
from engines.mf_overlap_engine import MFOverlapEngine
from engines.mutual_fund_funnel import (
    SEBI_CATEGORY_DESCRIPTIONS,
    get_category_description,
)

# ─────────────────────────────────────────────────────────────────────────────
# Page Config
# ─────────────────────────────────────────────────────────────────────────────
st.set_page_config(
    page_title="MF Institutional Engine & Holding Pattern | InvestIQ",
    layout="wide",
    initial_sidebar_state="expanded",
)

require_auth()
render_sidebar()

# Ensure database tables exist once per session (avoid PRAGMA/DDL on every click)
if not st.session_state.get("mf_tables_ensured", False):
    MFDisclosureService.ensure_tables()
    st.session_state["mf_tables_ensured"] = True

# ─────────────────────────────────────────────────────────────────────────────
# Cached Data Loaders (Prevents re-scanning 26,000+ DB rows on every UI click)
# ─────────────────────────────────────────────────────────────────────────────
@st.cache_data(ttl=300, show_spinner=False)
def _cached_snapshots():
    return MFConsensusEngine.get_snapshots()


@st.cache_data(ttl=600, show_spinner=False)
def _cached_amfi_summary():
    return MFDisclosureService.get_amfi_scheme_summary()


@st.cache_data(ttl=300, show_spinner=False)
def _cached_core_datasets(snapshot_month: str, cats_key: tuple):
    cat_filter = list(cats_key) if cats_key else "All"
    cons_df = MFConsensusEngine.get_consensus_metrics(
        snapshot_month=snapshot_month,
        category_filter=cat_filter,
    )
    delt_df = MFConsensusEngine.get_temporal_deltas(
        t0_month=snapshot_month,
        category_filter=cat_filter,
        df_t0=cons_df,
    )
    g_data = MFConsensusEngine.get_portfolio_gap_analysis(
        snapshot_month=snapshot_month,
        category_filter=cat_filter,
        consensus_df=cons_df,
        deltas_df=delt_df,
    )
    actions = MFConsensusEngine.get_next_best_actions(
        snapshot_month=snapshot_month,
        category_filter=cat_filter,
        gap_data=g_data,
    )
    return cons_df, delt_df, g_data, actions


@st.cache_data(ttl=300, show_spinner=False)
def _cached_simulate_rebalance(
    alignment_intensity: float,
    capital_to_deploy: float,
    rebalance_mode: str,
    snapshot_month: str,
    top_n_aum,
    selection_mode: str,
    apply_overlap_guardrail: bool,
    cats_key: tuple,
):
    cat_filter = list(cats_key) if cats_key else "All"
    return MFConsensusEngine.simulate_rebalance(
        alignment_intensity=alignment_intensity,
        capital_to_deploy=capital_to_deploy,
        rebalance_mode=rebalance_mode,
        snapshot_month=snapshot_month,
        top_n_aum=top_n_aum,
        selection_mode=selection_mode,
        apply_overlap_guardrail=apply_overlap_guardrail,
        category_filter=cat_filter,
    )


@st.cache_data(ttl=300, show_spinner=False)
def _cached_funnel_results(
    snapshot_month: str,
    cats_key: tuple,
    top_n: int,
    apply_overlap_guardrail: bool,
):
    cat_filter = list(cats_key) if cats_key else "All"
    return MFConsensusEngine.get_funnel_results(
        snapshot_month=snapshot_month,
        category_filter=cat_filter,
        top_n=top_n,
        apply_overlap_guardrail=apply_overlap_guardrail,
    )


@st.cache_data(ttl=300, show_spinner=False)
def _cached_disclosed_schemes(snapshot_month: str):
    return MFOverlapEngine.get_schemes_with_holdings(snapshot_month=snapshot_month)


@st.cache_data(ttl=300, show_spinner=False)
def _cached_overlap_analysis(scheme_ids_key: tuple, snapshot_month: str):
    return MFOverlapEngine.analyze_scheme_overlap(
        scheme_ids=list(scheme_ids_key),
        snapshot_month=snapshot_month,
    )

# ─────────────────────────────────────────────────────────────────────────────
# Custom CSS Styling (Consistent with InvestIQ Glassmorphic Theme)
# ─────────────────────────────────────────────────────────────────────────────
st.markdown(
    """
    <style>
    .mf-hero {
        background: linear-gradient(135deg, rgba(99,102,241,0.15) 0%, rgba(168,85,247,0.12) 50%, rgba(236,72,153,0.10) 100%);
        border: 1px solid rgba(99,102,241,0.30);
        border-radius: 20px;
        padding: 26px 30px 22px 30px;
        margin-bottom: 22px;
        backdrop-filter: blur(14px);
    }
    .mf-hero h1 { margin: 0 0 6px 0; font-size: 2.0rem; color: #1e1b4b; font-weight: 800; }
    .mf-hero p  { margin: 0; color: #475569; font-size: 0.96rem; line-height: 1.5; }

    .kpi-card {
        background: rgba(255,255,255,0.65);
        border: 1px solid rgba(255,255,255,0.8);
        border-radius: 16px;
        padding: 16px 18px;
        backdrop-filter: blur(14px);
        text-align: center;
        box-shadow: 0 6px 20px rgba(99,102,241,0.06);
        transition: transform 0.2s ease, box-shadow 0.2s ease;
    }
    .kpi-card:hover {
        transform: translateY(-2px);
        box-shadow: 0 10px 24px rgba(99,102,241,0.12);
    }
    .kpi-val  { font-size: 1.85rem; font-weight: 800; color: #4f46e5; line-height: 1.1; }
    .kpi-lbl  { font-size: 0.80rem; color: #1e293b; font-weight: 700; margin-top: 5px; letter-spacing: 0.02em; }
    .kpi-sub  { font-size: 0.70rem; color: #64748b; font-weight: 500; margin-top: 2px; }

    .guide-box {
        background: rgba(255, 255, 255, 0.70);
        border: 1px solid rgba(99,102,241,0.25);
        border-radius: 16px;
        padding: 20px 24px;
        margin-bottom: 20px;
        backdrop-filter: blur(12px);
    }
    .guide-step {
        display: flex;
        align-items: flex-start;
        margin-bottom: 12px;
    }
    .guide-badge {
        background: #6366f1;
        color: #ffffff;
        font-weight: 800;
        border-radius: 50%;
        width: 26px;
        height: 26px;
        display: flex;
        align-items: center;
        justify-content: center;
        font-size: 0.85rem;
        margin-right: 12px;
        flex-shrink: 0;
    }

    .pill-green  { background:rgba(34,197,94,0.15); color:#16a34a; border:1px solid rgba(34,197,94,0.35); border-radius:6px; padding:3px 9px; margin:2px; display:inline-block; font-size:0.80rem; font-weight:700; }
    .pill-red    { background:rgba(239,68,68,0.15);  color:#dc2626; border:1px solid rgba(239,68,68,0.35);  border-radius:6px; padding:3px 9px; margin:2px; display:inline-block; font-size:0.80rem; font-weight:700; }
    .pill-blue   { background:rgba(99,102,241,0.15); color:#4f46e5; border:1px solid rgba(99,102,241,0.35); border-radius:6px; padding:3px 9px; margin:2px; display:inline-block; font-size:0.80rem; font-weight:700; }
    .pill-amber  { background:rgba(245,158,11,0.15); color:#d97706; border:1px solid rgba(245,158,11,0.35); border-radius:6px; padding:3px 9px; margin:2px; display:inline-block; font-size:0.80rem; font-weight:700; }
    .pill-purple { background:rgba(168,85,247,0.15); color:#9333ea; border:1px solid rgba(168,85,247,0.35); border-radius:6px; padding:3px 9px; margin:2px; display:inline-block; font-size:0.80rem; font-weight:700; }
    .pill-gray   { background:rgba(100,116,139,0.12);color:#475569; border:1px solid rgba(100,116,139,0.25);border-radius:6px; padding:3px 9px; margin:2px; display:inline-block; font-size:0.80rem; font-weight:600; }

    .action-card {
        background: rgba(255,255,255,0.7);
        border: 1px solid rgba(226,232,240,0.9);
        border-radius: 14px;
        padding: 16px 20px;
        margin-bottom: 14px;
        box-shadow: 0 4px 14px rgba(0,0,0,0.03);
    }
    .section-hdr {
        font-size: 1.15rem; font-weight: 700; color: #1e293b;
        border-left: 4px solid #6366f1; padding-left: 12px;
        margin: 20px 0 14px 0;
    }
    .mf-funnel-wrap {
        display: flex;
        flex-direction: column;
        align-items: center;
        gap: 8px;
        padding: 16px 14px;
        background: rgba(255, 255, 255, 0.45);
        backdrop-filter: blur(16px);
        -webkit-backdrop-filter: blur(16px);
        border: 1px solid rgba(255, 255, 255, 0.65);
        border-radius: 18px;
        box-shadow: 0 10px 28px rgba(31, 38, 135, 0.05);
        margin-bottom: 14px;
    }
    .mf-funnel-stage {
        border-radius: 14px;
        padding: 12px 18px;
        background: rgba(255, 255, 255, 0.78);
        border: 1px solid rgba(99, 102, 241, 0.22);
        box-shadow: 0 5px 16px rgba(15, 23, 42, 0.04);
        box-sizing: border-box;
    }
    .mf-funnel-hdr {
        display: flex;
        justify-content: space-between;
        align-items: center;
        flex-wrap: wrap;
        gap: 8px;
    }
    .mf-funnel-title {
        font-size: 0.85rem;
        font-weight: 800;
        letter-spacing: 0.02em;
        color: #1e1b4b;
        text-transform: uppercase;
    }
    .mf-funnel-sub {
        font-size: 0.78rem;
        color: #475569;
        margin-top: 4px;
    }
    .mf-funnel-arrow {
        font-size: 1.05rem;
        line-height: 1;
        color: #6366f1;
        font-weight: 800;
    }
    </style>
    """,
    unsafe_allow_html=True,
)

# ─────────────────────────────────────────────────────────────────────────────
# Hero Header
# ─────────────────────────────────────────────────────────────────────────────
st.markdown(
    """
    <div class="mf-hero">
        <h1>📊 Mutual Fund Ingestion, Benchmarking & Recommendation Engine</h1>
        <p>
            An institutional analytics engine for ingestion of official AMC monthly portfolio disclosures, 
            consolidated consensus calculations, temporal month-over-month delta tracking, portfolio gap analysis, 
            and an interactive rebalancing simulator.
        </p>
    </div>
    """,
    unsafe_allow_html=True,
)

# ─────────────────────────────────────────────────────────────────────────────
# USER GUIDE: Interactive Executive Instructions & Methodology
# ─────────────────────────────────────────────────────────────────────────────
with st.expander("📖 User Guide: Architecture, Workflow & Metric Interpretation", expanded=False):
    guide_html = """<div class="guide-box">
<h3 style="margin-top:0; color:#4338ca; font-size:1.25rem;">🚀 How to Use the Mutual Fund Ingestion, Benchmarking & Rebalancing Engine</h3>

<div class="guide-step">
<div class="guide-badge">1</div>
<div>
<strong>Asset Management Companies (AMC) Disclosure Data Ingestion &amp; Google Drive Sync:</strong><br/>
Click <em>"🔄 Sync Live AMFI &amp; Disclosures"</em> to run the unified, non-destructive automated pipeline:
<ul style="margin:6px 0 0 16px; padding:0; line-height:1.5;">
<li><strong>🔄 Live AMFI Direct-Growth Sync:</strong> Pulls and deduplicates all unique Direct-Growth schemes from AMFI's live <code>NAVAll.txt</code> (capturing newly launched funds automatically).</li>
<li><strong>🌐 Automated Monthly Holdings (All 55+ AMCs) &amp; Live MFAPI Metrics:</strong> Dynamically downloads real monthly AMC portfolio disclosures across all available Indian AMCs (zero hardcoded AMC list), computes live scheme AUMs, and fetches live <code>scheme_age_years</code>, <code>sharpe_ratio</code>, <code>sortino_ratio</code>, <code>downside_capture_ratio</code>, <code>information_ratio</code>, 3Y/5Y rolling outperformance vs Nifty 50, and passive <code>tracking_error_pct</code> via <code>api.mfapi.in</code>.</li>
<li><strong>☁️ Append-Only Deduped SQLite DB + Google Drive Sync:</strong> Stores monthly disclosure rows in <code>data/amc_disclosures.db</code> with a row-level <code>UNIQUE(year_month, scheme_code, isin)</code> key (new months append cleanly, duplicates dedupe at row level) and auto-syncs <code>amc_disclosures.db</code> to Google Drive alongside <code>investiq_backup.db</code>.</li>
</ul>
</div>
</div>

<div class="guide-step">
<div class="guide-badge">2</div>
<div>
<strong>Executive KPI Banner &amp; 23 Canonical SEBI Categories:</strong><br/>
Use the global <strong>🎯 Fund Category (Multi-Select)</strong> at the top to filter the KPI Banner and all 4 tabs consistently (keeping <strong>Flexi-Cap</strong>, <strong>Multi-Cap</strong>, <strong>Large &amp; Mid-Cap</strong>, <strong>Value/Contra</strong>, <strong>Focused</strong>, <strong>ELSS</strong>, <strong>Sectoral/Thematic</strong>, <strong>7 Debt</strong>, <strong>5 Hybrid</strong>, and <strong>Index/ETF</strong> distinct with inline one-liner descriptions):
<ul style="margin:6px 0 0 16px; padding:0; line-height:1.5;">
<li><strong>Mutual Funds Analyzed:</strong> Mutual funds with ingested monthly stock portfolios for the active month &amp; category (used as the denominator so schemes lacking holdings never dilute Confidence %).</li>
<li><strong>Stocks Held by MFs:</strong> Total unique equities owned across those mutual funds.</li>
<li><strong>MF Favorites You Don't Own:</strong> High-conviction stocks held by <strong>&ge; 50% of peer funds</strong> where your weight is <strong>0%</strong>.</li>
<li><strong>Your Solo Picks:</strong> Stocks where you hold <strong>&gt; 3%</strong> of your portfolio, but <strong>&lt; 15% of mutual funds</strong> own them.</li>
<li><strong>Top Buy Ideas:</strong> Subset of <em>MF Favorites You Don't Own</em> where mutual funds are also holding steady or increasing weight month-over-month (<strong>&Delta;W &ge; 0%</strong>).</li>
</ul>
</div>
</div>

<div class="guide-step">
<div class="guide-badge">3</div>
<div>
<strong>Tab 1 (Institutional Consensus) &amp; Tab 2 (Monthly Fund Flow):</strong><br/>
Inspect what mutual funds own today and how they are shifting capital month-over-month (<code>T<sub>0</sub></code> vs <code>T<sub>-1</sub></code>):
<ul style="margin:6px 0 0 16px; padding:0; line-height:1.5;">
<li><strong>Tab 1 — Institutional Consensus:</strong> Top 15 Consensus Stocks chart, searchable Consensus Table, <em>Scheme-Level Holding Inspector</em> (Top 10 holding funds per stock), and Sector / SEBI Market Cap Tier macro breakdown.</li>
<li><strong>Tab 2 — Monthly Fund Flow (MoM):</strong> Tracks <span class="pill-green">🚀 Aggressive Accumulation</span> (&Delta;W &gt; +0.5% &amp; &Delta;C &gt; +10%), <span class="pill-green">🟢 Modest Buying</span> (&Delta;W &gt; 0%), <span class="pill-amber">🟡 Profit Booking / Trimming</span> (&Delta;W &lt; 0%), and <span class="pill-red">🔴 Complete Exit</span>.</li>
</ul>
</div>
</div>

<div class="guide-step">
<div class="guide-badge">4</div>
<div>
<strong>Tab 3 — Portfolio Gap &amp; Action Plan:</strong><br/>
Audits your personal holdings against institutional consensus using standard ISIN keys in one unified view:
<ul style="margin:6px 0 0 16px; padding:0; line-height:1.5;">
<li><strong>Active Weight Difference Chart:</strong> Visualizes <code>Your Weight % &minus; MF Consensus Weight %</code> (Overweight &gt; +5%, Aligned -3% to +5%, Underweight &lt; -3%).</li>
<li><strong>Prioritized Action Plan:</strong> Filterable action cards covering <strong>🟢 Buy Gaps</strong>, <strong>🟡 Trim Overweights</strong>, <strong>🔴 Review Unbacked (Solo Picks)</strong>, and <strong>🟣 Sector Rebalances</strong>.</li>
</ul>
</div>
</div>

<div class="guide-step">
<div class="guide-badge">5</div>
<div>
<strong>Tab 4 — 🎛️ Interactive Portfolio Rebalancing Simulator &amp; Capital Engine:</strong><br/>
Follow the 4-step simulator workflow to align your portfolio with institutional consensus:
<ul style="margin:6px 0 0 16px; padding:0; line-height:1.5;">
<li><strong>1️⃣ Fund Category (Multi-Select):</strong> Inherits your global categories (or override for the simulation).</li>
<li><strong>2️⃣ Institutional Benchmark Cohort &amp; Top-N Selector:</strong> Choose between the <strong>Deterministic Screening Funnel (Recommended)</strong> or <strong>Raw AUM Ranking</strong>, pick <strong>Top 10 (Default)</strong> / Top 20 / Top 30 / Top 50 / All, and optionally toggle the <strong>&lt;30% Pairwise Overlap Guardrail</strong>.</li>
<li><strong>3️⃣ Target Alignment Intensity (%):</strong> Slide between <strong>10% to 100% convergence</strong> toward the selected cohort's consensus weights.</li>
<li><strong>4️⃣ Capital Deployment Strategy:</strong> Choose <strong>💰 Fresh Capital Injection (Zero Selling)</strong>, <strong>💼 Self-Funding (Trim Overweights)</strong>, or <strong>⚖️ Hybrid</strong>, then export the Broker-Ready Trade Orders CSV (<code>Current Qty + Qty Change = Target Qty</code>).</li>
</ul>
</div>
</div>

<div class="guide-step">
<div class="guide-badge">6</div>
<div>
<strong>🔻 How Top N Schemes Are Selected (5-Stage Screening Funnel):</strong><br/>
Inspect the visual tapered funnel inside <em>🔻 Inspect Top-N Mutual Fund Screening Funnel</em> (default <code>Top N = 10</code> per SEBI category, with configurable per-category overrides):
<ul style="margin:6px 0 0 16px; padding:0; line-height:1.5;">
<li><strong>1. Plan &amp; Size Hygiene:</strong> Keeps only <code>Direct</code> plans with <code>AUM &ge; ₹100 Cr</code> and <code>Manager Tenure &ge; 3 yrs</code>. Established funds (&ge; 7 yrs) with a documented team/model process pass with a <strong>⚠️ Watch (&lt;3y tenure)</strong> Manager Stability badge instead of <strong>✅ Stable (&ge;3y)</strong>.</li>
<li><strong>2. Category Rules &amp; Vintage:</strong> Enforces SEBI category rules — Core Equity &ge; 5 yrs, Small-Cap AUM &le; ₹25,000 Cr &amp; 50% liquidation &le; 30 days, Large-Cap closet-indexer filter (active share &lt; 50% &amp; TER &gt; 0.80%), Focused top-10 concentration &le; 65%, Debt credit safety (AAA/Sov &ge; 95%), and Passive tracking error &le; 0.25%.</li>
<li><strong>3. Risk &amp; Cost Pruning:</strong> Prunes high downside-capture Equity/Hybrid funds and expensive Debt/Passive funds <em>only</em> when survivors exceed <code>Top N</code> (dynamic survivor floor).</li>
<li><strong>4. Composite Score &amp; Top-N Cut:</strong> Computes 0–100 within-category percentile ranks using category-specific weighted formulas (5Y/3Y rolling outperformance, Information Ratio, Sortino, Downside Capture, TER, YTM, Tracking Error) and selects the Top N. If fewer than N survive, hard safety rules are never relaxed and Target Status flags <strong>⚠️ Shortfall</strong>.</li>
<li><strong>5. Portfolio Overlap Guardrail (&lt;30%):</strong> Optional final stage that greedily keeps equity funds with <strong>&lt; 30% pairwise stock overlap</strong>, promoting the next-highest-scoring candidate when a duplicate is dropped.</li>
</ul>
</div>
</div>

<div class="guide-step">
<div class="guide-badge">7</div>
<div>
<strong>Tab 5 — 🔀 Scheme Overlap Analyzer (Manual Selection or File Upload):</strong><br/>
Compare any 2 or more mutual fund schemes (e.g., X, Y, Z) to uncover hidden stock &amp; sector duplication:
<ul style="margin:6px 0 0 16px; padding:0; line-height:1.5;">
<li><strong>Option A — Manual Multi-Select:</strong> Optionally narrow by Category or AMC, then pick 2+ schemes across any categories.</li>
<li><strong>Option B — Upload Scheme List File:</strong> Upload a <code>.csv</code>, <code>.xlsx</code>/<code>.xls</code>, or <code>.txt</code> list of schemes. <strong>Line 1 is automatically ignored (header row)</strong> and schemes are read from <strong>row 2 onwards</strong>, fuzzy-matched against disclosed schemes with a Match Audit table, and editable before analysis.</li>
<li><strong>Interpreting Overlap:</strong> Pairwise Weight Overlap % = <code>&sum; min(w<sub>A</sub>, w<sub>B</sub>)</code> across shared ISINs. <strong>&lt;15%</strong> = High Diversification, <strong>15–30%</strong> = Moderate, <strong>&gt;30%</strong> = High Overlap (consider swapping one fund using <em>🧩 MF Diversified Picks</em> in the sidebar).</li>
</ul>
</div>
</div>

</div>"""

    if hasattr(st, "html"):
        st.html(guide_html)
    else:
        st.markdown(guide_html, unsafe_allow_html=True)

# ─────────────────────────────────────────────────────────────────────────────
# Section 1: Asset Management Companies (AMC) Disclosure Data Ingestion
# ─────────────────────────────────────────────────────────────────────────────
st.markdown('<div class="section-hdr">📥 Asset Management Companies (AMC) Disclosure Data Ingestion</div>', unsafe_allow_html=True)

ingest_col1, ingest_col2, ingest_col3 = st.columns([2, 1.1, 1.4])

with ingest_col1:
    st.caption(
        "Automated non-destructive sync for live AMFI Direct-Growth schemes, monthly AMC portfolio disclosures, "
        "MFAPI quantitative metrics, append-only deduped SQLite storage (`amc_disclosures.db`), and Google Drive backup."
    )
    btn_col1, btn_col2, btn_col3 = st.columns(3)
    with btn_col1:
        if st.button("🔄 Sync Live AMFI & Disclosures", type="primary", width="stretch",
                     help="Non-destructive sync: pulls live AMFI schemes, automated monthly holdings, live MFAPI metrics, dedupes into amc_disclosures.db, and backs up to Google Drive"):
            with st.spinner("📡 Syncing live AMFI schemes, disclosures, MFAPI metrics & Google Drive backup..."):
                res = MFDisclosureService.sync_live_amfi_and_disclosures()
                st.cache_data.clear()
                st.success(
                    f"✅ Synced **+{res['amfi_added']} new AMFI schemes** (Total DB: **{res['amfi_total_db']}**) | "
                    f"Live holdings: **{res['live_holdings_schemes']} schemes** | "
                    f"MFAPI metrics: **{res['metrics_updated']}** | "
                    f"Deduped DB rows: **{res['amc_db_total_rows']:,}** | "
                    f"GDrive: **{res['gdrive_status']}**"
                )
                st.rerun()

    with btn_col2:
        if st.button("🔄 Sync My Portfolio", width="stretch",
                     help="Synchronize user holdings from Holdings page with ISIN mappings for gap analysis"):
            with st.spinner("Mapping user portfolio holdings to standard ISIN codes..."):
                count = MFDisclosureService.sync_user_portfolio()
                st.cache_data.clear()
                st.success(f"✅ Synced {count} user holdings for gap analysis!")
                st.rerun()

    with btn_col3:
        if st.button("📋 Refresh AMFI Scheme List", width="stretch",
                     help="Fetch fresh AMFI NAVAll.txt to update the complete scheme master (14,500+ rows)"):
            with st.spinner("📡 Fetching AMFI scheme master from amfiindia.com..."):
                cache_path = __import__('pathlib').Path(__file__).resolve().parent.parent / "data" / "amfi_scheme_master.json"
                if cache_path.exists():
                    cache_path.unlink()
                st.cache_data.clear()
                summary = _cached_amfi_summary()
                st.success(
                    f"✅ AMFI Scheme Master refreshed: **{summary.get('total', 0):,} total rows**, "
                    f"**{summary.get('equity_count', 0):,} equity-oriented rows** across all Indian AMCs"
                )
                st.rerun()

with ingest_col2:
    available_snaps = _cached_snapshots()
    # Automatically ensure initial disclosure data exists on first launch
    if not available_snaps:
        MFDisclosureService.seed_default_disclosures(overwrite=False)
        st.cache_data.clear()
        available_snaps = _cached_snapshots()

    latest_3_default = [s[1] for s in MFDisclosureService.get_latest_disclosure_months(3)]
    snap_options = [s["month_str"] for s in available_snaps] if available_snaps else latest_3_default

    def format_snap_label(s_str):
        try:
            dt = datetime.strptime(s_str, "%Y-%m")
            return dt.strftime("%B %Y") + f" ({s_str})"
        except Exception:
            return s_str

    selected_snapshot = st.selectbox(
        "📅 Snapshot Period",
        options=snap_options,
        index=0,
        format_func=format_snap_label,
        help="Select disclosure month (Indian mutual funds disclose holdings monthly)"
    )

with ingest_col3:
    selected_categories = st.multiselect(
        "🎯 Fund Category (Multi-Select)",
        options=list(SEBI_CATEGORY_DESCRIPTIONS.keys()),
        default=[],
        placeholder="All Categories (e.g. Large-Cap, Flexi-Cap...)",
        key="global_fund_category_multiselect",
        help="Filters the KPI Banner and all 4 tabs consistently. Leave empty for All Categories.",
    )
    selected_category_filter = selected_categories if selected_categories else "All"
    selected_category = ", ".join(selected_categories) if selected_categories else "All Categories"
    if selected_categories:
        for gc_cat in selected_categories[:2]:
            st.caption(f"ℹ️ **{gc_cat}:** {get_category_description(gc_cat)}")
        if len(selected_categories) > 2:
            st.caption(f"ℹ️ *+{len(selected_categories) - 2} more categories selected*")

# ─── AMFI Scheme Browser ────────────────────────────────────────────────────
with st.expander("📊 AMFI Scheme Universe Browser (Live — All Indian MF Schemes)", expanded=False):
    st.markdown(
        "Browse the **complete AMFI scheme universe** downloaded live from "
        "`amfiindia.com/spages/NAVAll.txt`. Covers all open-ended & closed-ended schemes "
        "across all Indian AMCs."
    )
    with st.spinner("Loading AMFI scheme master..."):
        amfi_summary = _cached_amfi_summary()

    if amfi_summary.get("total", 0) > 0:
        sm_c1, sm_c2, sm_c3, sm_c4 = st.columns(4)
        sm_c1.metric("Total Schemes", f"{amfi_summary['total']:,}")
        sm_c2.metric("Equity-Oriented", f"{amfi_summary['equity_count']:,}")
        sm_c3.metric("AMCs Tracked", f"{len(amfi_summary['by_amc'])}")
        sm_c4.metric("Categories", f"{len(amfi_summary['by_category'])}")

        st.markdown("**Scheme Count by SEBI Category:**")
        cat_df = pd.DataFrame(list(amfi_summary["by_category"].items()), columns=["Category", "Scheme Count"]).sort_values("Scheme Count", ascending=False)
        st.dataframe(cat_df, width="stretch", hide_index=True,
                     column_config={"Scheme Count": st.column_config.ProgressColumn("Scheme Count", format="%d", min_value=0, max_value=int(cat_df["Scheme Count"].max()))})

        st.markdown("**Top AMCs by Scheme Count:**")
        amc_df = pd.DataFrame(list(amfi_summary["by_amc"].items()), columns=["AMC", "Scheme Count"]).head(20)
        st.dataframe(amc_df, width="stretch", hide_index=True)
    else:
        st.info("Click **'Refresh AMFI Scheme List'** above to fetch the live scheme master from AMFI.")

# Auto-seed if database is currently empty
if not available_snaps:
    st.info("📋 Initializing AMC disclosure data for 45+ Indian equity schemes...")
    MFDisclosureService.seed_default_disclosures(overwrite=False)
    st.rerun()

# ─────────────────────────────────────────────────────────────────────────────
# Fetch Core Engine Datasets (Cached · Unified Global Snapshot + Category Filter)
# ─────────────────────────────────────────────────────────────────────────────
_global_cats_key = tuple(sorted(selected_categories))
with st.spinner("⏳ Loading institutional consensus, monthly fund flows & portfolio analytics..."):
    consensus_df, deltas_df, gap_data, nba_actions = _cached_core_datasets(
        selected_snapshot,
        _global_cats_key,
    )

# ─────────────────────────────────────────────────────────────────────────────
# Executive KPI Banner Strip
# ─────────────────────────────────────────────────────────────────────────────
k1, k2, k3, k4, k5 = st.columns(5)

total_schemes_count = consensus_df["Total Schemes"].iloc[0] if not consensus_df.empty else len(available_snaps)
stocks_in_consensus = len(consensus_df) if not consensus_df.empty else 0
misses_count = len(gap_data.get("misses", []))
unbacked_count = len(gap_data.get("unbacked", []))
buy_candidates_count = len([a for a in nba_actions if a["type"] == "Buy Candidate"])

kpi_strip = [
    (str(total_schemes_count), "Mutual Funds Analyzed", "with monthly portfolios"),
    (str(stocks_in_consensus), "Stocks Held by MFs", "unique equities"),
    (str(misses_count), "MF Favorites You Don't Own", "≥50% funds · 0% yours"),
    (str(unbacked_count), "Your Solo Picks", ">3% yours · <15% funds"),
    (str(buy_candidates_count), "Top Buy Ideas", "MF favorites gaining weight"),
]

for col, (val, lbl, sub) in zip([k1, k2, k3, k4, k5], kpi_strip):
    col.markdown(
        f'<div class="kpi-card"><div class="kpi-val">{val}</div><div class="kpi-lbl">{lbl}</div><div class="kpi-sub">{sub}</div></div>',
        unsafe_allow_html=True,
    )

st.write("")

# ─────────────────────────────────────────────────────────────────────────────
# 5 STREAMLINED INTERACTIVE TABS
# ─────────────────────────────────────────────────────────────────────────────
tab_consensus, tab_delta, tab_gap_action, tab_sim, tab_overlap = st.tabs([
    "🏛️ Institutional Consensus",
    "⏱️ Monthly Fund Flow (MoM)",
    "🎯 Portfolio Gap & Action Plan",
    "🎛️ Rebalancing Simulator",
    "🔀 Scheme Overlap Analyzer",
])

# ─────────────────────────────────────────────────────────────────────────────
# TAB 1: Institutional Consensus & Hierarchy
# ─────────────────────────────────────────────────────────────────────────────
with tab_consensus:
    st.markdown('<div class="section-hdr">Institutional Consensus: Market Cap Tier ➔ Sector ➔ Stock</div>', unsafe_allow_html=True)
    st.caption("Consolidated consensus metrics computed across official AMC disclosures. Filterable by Tier, Sector, and Search query.")

    if consensus_df.empty:
        st.warning("No consensus data available for the selected filter. Click 'Fetch Latest Disclosures' above.")
    else:
        c1, c2, c3 = st.columns([1.5, 1.5, 2])
        with c1:
            tier_filter = st.selectbox("Filter Market Cap Tier", ["All Tiers"] + sorted(consensus_df["Market Cap Tier"].unique().tolist()), index=0)
        with c2:
            all_sec = sorted(consensus_df["Sector"].unique().tolist())
            sec_filter = st.selectbox("Filter Sector", ["All Sectors"] + all_sec, index=0)
        with c3:
            search_stock = st.text_input("🔍 Search Stock or ISIN", placeholder="Type Reliance, HDFC, BEL, INE...", key="cons_search")

        filtered_cons = consensus_df.copy()
        if tier_filter != "All Tiers":
            filtered_cons = filtered_cons[filtered_cons["Market Cap Tier"] == tier_filter]
        if sec_filter != "All Sectors":
            filtered_cons = filtered_cons[filtered_cons["Sector"] == sec_filter]
        if search_stock.strip():
            q = search_stock.strip().upper()
            filtered_cons = filtered_cons[
                filtered_cons["Ticker"].str.contains(q, case=False, na=False) |
                filtered_cons["Stock Name"].str.contains(q, case=False, na=False) |
                filtered_cons["ISIN"].str.contains(q, case=False, na=False)
            ]
            if filtered_cons.empty:
                from database.db import SessionLocal
                from database.models import StockMaster
                db_s = SessionLocal()
                try:
                    matched_stock = db_s.query(StockMaster).filter(
                        (StockMaster.ticker == q) | (StockMaster.name.ilike(f"%{q}%"))
                    ).first()
                finally:
                    db_s.close()
                if matched_stock:
                    st.info(
                        f"ℹ️ **{matched_stock.name} ({matched_stock.ticker})** is tracked in the Stock Universe "
                        f"(Sector: {matched_stock.sub_sector or 'General'}, MCap: ₹{matched_stock.market_cap or 0:,.0f} Cr), "
                        f"but has **0% holding** across tracked mutual fund schemes in the **{selected_category}** category for **{selected_snapshot}**."
                    )
                else:
                    st.info(f"No mutual fund holdings or universe stocks matched: **{search_stock.strip()}**")

        # Top 15 Holdings Chart with explicit rank ordering
        top15_cons = filtered_cons.head(15).copy()
        if not top15_cons.empty:
            sorted_tickers = top15_cons["Ticker"].tolist()
            cons_chart = (
                alt.Chart(top15_cons)
                .mark_bar(cornerRadiusTopRight=5, cornerRadiusBottomRight=5)
                .encode(
                    y=alt.Y("Ticker:N", sort=sorted_tickers, title="Stock Ticker"),
                    x=alt.X("Avg Weight All Funds %:Q", title="Average Allocation Across All Funds (%)"),
                    color=alt.Color(
                        "Peer Confidence %:Q",
                        scale=alt.Scale(scheme="purpleblue", domain=[20, 100]),
                        legend=alt.Legend(title="Peer Confidence %", labelColor="#000", titleColor="#000")
                    ),
                    tooltip=[
                        "Stock Name:N",
                        "Ticker:N",
                        "Sector:N",
                        "Market Cap Tier:N",
                        alt.Tooltip("Peer Confidence %:Q", format=".1f"),
                        alt.Tooltip("Avg Weight All Funds %:Q", format=".2f", title="All Funds Avg %"),
                        alt.Tooltip("Conviction Weight %:Q", format=".2f", title="Conviction Weight %"),
                        "Schemes Holding:Q"
                    ]
                )
                .properties(height=max(380, len(top15_cons) * 26), title=f"Top Institutional Consensus Stocks — {selected_category} ({selected_snapshot})")
            )
            st.altair_chart(cons_chart, width="stretch")

        # Consensus Dataframe with Styled Badges
        st.markdown("**Consolidated Institutional Consensus Table:**")
        display_cons = filtered_cons[[
            "Ticker", "Stock Name", "Market Cap Tier", "Sector", "Peer Confidence %",
            "Schemes Holding", "Total Schemes", "Avg Weight All Funds %", "Conviction Weight %", "ISIN"
        ]].copy()

        st.dataframe(
            display_cons,
            width="stretch",
            hide_index=True,
            column_config={
                "Peer Confidence %": st.column_config.ProgressColumn("Peer Confidence %", format="%.1f%%", min_value=0, max_value=100),
                "Avg Weight All Funds %": st.column_config.NumberColumn("All Funds Avg %", format="%.2f%%"),
                "Conviction Weight %": st.column_config.NumberColumn("Conviction Weight %", format="%.2f%%"),
                "Schemes Holding": st.column_config.NumberColumn("Holding Funds", format="%d"),
            }
        )

        # ─────────────────────────────────────────────────────────────────────
        # SUMMARY DASHBOARD: EXPLORE MORE & INSTITUTIONAL DRILL-DOWN
        # ─────────────────────────────────────────────────────────────────────
        st.write("")
        st.markdown("---")
        st.markdown("### 📊 Institutional Consensus Explorer & Deep-Dive Dashboard")
        st.caption("Inspect individual fund allocations, macro sector concentrations, and high-conviction institutional signals across all tracked schemes.")

        # ─── PART 1: Stock-Specific Scheme Breakdown Explorer ────────────────
        st.markdown("#### 🔍 Scheme-Level Holding Inspector")
        all_consensus_tickers = display_cons["Ticker"].tolist()
        
        if all_consensus_tickers:
            insp_c1, insp_c2 = st.columns([2.5, 1.5])
            with insp_c1:
                selected_inspect_ticker = st.selectbox(
                    "Select a Security to Inspect Scheme Allocations",
                    options=all_consensus_tickers,
                    index=0,
                    key="inspect_stock_selector",
                    help="Choose any stock from the consensus table to inspect every mutual fund scheme holding it."
                )
            
            stock_row = display_cons[display_cons["Ticker"] == selected_inspect_ticker].iloc[0]
            
            with insp_c2:
                st.write("")
                st.markdown(
                    f"<div style='background:rgba(99,102,241,0.08); padding:8px 14px; border-radius:8px; border:1px solid rgba(99,102,241,0.2); margin-top:4px;'>"
                    f"<span style='font-size:0.82rem; color:#6366f1; font-weight:600;'>SEBI TIER & SECTOR</span><br/>"
                    f"<b>{stock_row['Market Cap Tier']}</b> • {stock_row['Sector']}"
                    f"</div>",
                    unsafe_allow_html=True
                )

            # Query database for schemes holding this specific stock
            from database.db import SessionLocal
            from database.models import MFScheme, MFSchemeHolding, MFPortfolioSnapshot

            db_insp = SessionLocal()
            scheme_rows = []
            try:
                target_snap = db_insp.query(MFPortfolioSnapshot).filter(MFPortfolioSnapshot.month_str == selected_snapshot).first()
                if target_snap:
                    q_res = db_insp.query(MFSchemeHolding, MFScheme).join(
                        MFScheme, MFSchemeHolding.scheme_id == MFScheme.id
                    ).filter(
                        (MFSchemeHolding.ticker == selected_inspect_ticker) | (MFSchemeHolding.isin == stock_row["ISIN"]),
                        MFSchemeHolding.snapshot_date == target_snap.snapshot_date
                    ).order_by(MFSchemeHolding.weight_pct.desc()).all()
                    
                    for h, s in q_res:
                        scheme_rows.append({
                            "AMC": s.amc,
                            "Scheme Name": s.scheme_name,
                            "Category": s.category,
                            "Weight in Scheme %": float(h.weight_pct or 0.0),
                            "Shares Quantity": int(h.quantity or 0)
                        })
            finally:
                db_insp.close()

            df_schemes_holding = pd.DataFrame(scheme_rows)

            if not df_schemes_holding.empty:
                max_scheme = df_schemes_holding.iloc[0]
                total_schemes_holding_cnt = len(df_schemes_holding)
                avg_conviction_val = df_schemes_holding["Weight in Scheme %"].mean()
                cats_covered_cnt = df_schemes_holding["Category"].nunique()

                # Top Metrics Strip for Selected Stock
                m1, m2, m3, m4 = st.columns(4)
                m1.metric("Holding Mutual Funds", f"{total_schemes_holding_cnt} schemes", f"{(total_schemes_holding_cnt / stock_row['Total Schemes']) * 100:.0f}% coverage")
                m2.metric("Average Conviction Weight", f"{avg_conviction_val:.2f}%", f"All Funds Avg: {stock_row['Avg Weight All Funds %']:.2f}%")
                m3.metric("Highest Allocator", f"{max_scheme['Weight in Scheme %']:.2f}%", max_scheme['Scheme Name'][:24] + "...")
                m4.metric("Category Spread", f"{cats_covered_cnt} Categories", f"{df_schemes_holding['AMC'].nunique()} AMCs")

                st.write("")

                # Two-column visual layout: Chart on Left, Granular Table on Right
                drill_col1, drill_col2 = st.columns([1.2, 1.8])

                with drill_col1:
                    top_holding_schemes = df_schemes_holding.head(10).copy()
                    sorted_scheme_names = top_holding_schemes["Scheme Name"].tolist()
                    scheme_chart = (
                        alt.Chart(top_holding_schemes)
                        .mark_bar(cornerRadiusTopRight=4, cornerRadiusBottomRight=4)
                        .encode(
                            y=alt.Y("Scheme Name:N", sort=sorted_scheme_names, title="Fund Scheme"),
                            x=alt.X("Weight in Scheme %:Q", title="Weight in Portfolio (%)"),
                            color=alt.Color("Category:N", legend=alt.Legend(title="Category", orient="bottom")),
                            tooltip=[
                                "Scheme Name:N",
                                "AMC:N",
                                "Category:N",
                                alt.Tooltip("Weight in Scheme %:Q", format=".2f", title="Weight %")
                            ]
                        )
                        .properties(height=340, title=f"Top 10 Fund Allocations for {selected_inspect_ticker}")
                    )
                    st.altair_chart(scheme_chart, width="stretch")

                with drill_col2:
                    st.markdown(f"**All Schemes Holding `{selected_inspect_ticker}` ({total_schemes_holding_cnt} Funds):**")
                    st.dataframe(
                        df_schemes_holding,
                        width="stretch",
                        hide_index=True,
                        column_config={
                            "Weight in Scheme %": st.column_config.ProgressColumn(
                                "Weight in Scheme %", format="%.2f%%", min_value=0, max_value=float(max_scheme["Weight in Scheme %"] * 1.1)
                            ),
                            "Shares Quantity": st.column_config.NumberColumn("Shares", format="%,d")
                        }
                    )
            else:
                st.info(f"No granular scheme disclosures recorded for **{selected_inspect_ticker}** in **{selected_snapshot}**.")

        st.write("")
        st.divider()

        # ─── PART 2: Macro Analytics (Sector & Market Cap Breakdown) ─────────
        st.markdown("#### 🌐 Institutional Capital Allocation: Sector & Market Cap Landscape")
        
        sec_col1, sec_col2 = st.columns([1.5, 1])

        with sec_col1:
            # Sector Aggregate Allocation
            sector_agg = (
                display_cons.groupby("Sector")
                .agg({
                    "Avg Weight All Funds %": "sum",
                    "Ticker": "count",
                    "Schemes Holding": "mean"
                })
                .reset_index()
                .rename(columns={"Ticker": "Stock Count", "Schemes Holding": "Avg Schemes Holding"})
                .sort_values(by="Avg Weight All Funds %", ascending=False)
                .head(10)
            )

            sorted_sectors = sector_agg["Sector"].tolist()
            sector_chart = (
                alt.Chart(sector_agg)
                .mark_bar(cornerRadiusTopRight=4, cornerRadiusBottomRight=4, color="#3b82f6")
                .encode(
                    y=alt.Y("Sector:N", sort=sorted_sectors, title="Sector"),
                    x=alt.X("Avg Weight All Funds %:Q", title="Total Cumulative Allocation %"),
                    tooltip=[
                        "Sector:N",
                        alt.Tooltip("Avg Weight All Funds %:Q", format=".2f", title="Total Weight %"),
                        alt.Tooltip("Stock Count:Q", title="Stocks in Sector"),
                        alt.Tooltip("Avg Schemes Holding:Q", format=".1f", title="Avg Schemes Holding")
                    ]
                )
                .properties(height=320, title="Top 10 Sectors by Institutional Capital Deployment")
            )
            st.altair_chart(sector_chart, width="stretch")

        with sec_col2:
            # Market Cap Tier Aggregate Allocation
            tier_agg = (
                display_cons.groupby("Market Cap Tier")
                .agg({
                    "Avg Weight All Funds %": "sum",
                    "Ticker": "count",
                    "Conviction Weight %": "mean"
                })
                .reset_index()
                .rename(columns={"Ticker": "Stock Count", "Conviction Weight %": "Avg Conviction %"})
            )

            tier_chart = (
                alt.Chart(tier_agg)
                .mark_arc(innerRadius=45, outerRadius=95)
                .encode(
                    theta=alt.Theta("Avg Weight All Funds %:Q", title="Weight %"),
                    color=alt.Color(
                        "Market Cap Tier:N",
                        scale=alt.Scale(domain=["Large Cap", "Mid Cap", "Small Cap", "ETF"], range=["#2563eb", "#10b981", "#f59e0b", "#8b5cf6"]),
                        legend=alt.Legend(title="SEBI Tier", orient="bottom")
                    ),
                    tooltip=[
                        "Market Cap Tier:N",
                        alt.Tooltip("Avg Weight All Funds %:Q", format=".2f", title="Total Weight %"),
                        "Stock Count:Q",
                        alt.Tooltip("Avg Conviction %:Q", format=".2f", title="Avg Conviction %")
                    ]
                )
                .properties(height=320, title="Allocation by SEBI Market Cap Tier")
            )
            st.altair_chart(tier_chart, width="stretch")

# ─────────────────────────────────────────────────────────────────────────────
# TAB 2: Monthly Fund Flow (MoM)
# ─────────────────────────────────────────────────────────────────────────────
with tab_delta:
    t0_snap = deltas_df["T0_Month"].iloc[0] if not deltas_df.empty and "T0_Month" in deltas_df.columns else selected_snapshot
    t1_snap = deltas_df["T1_Month"].iloc[0] if not deltas_df.empty and "T1_Month" in deltas_df.columns else "Prior Month"
    t0_display = format_snap_label(t0_snap)
    t1_display = format_snap_label(t1_snap)
    st.markdown(f'<div class="section-hdr">Temporal Sentiment Engine: Month-over-Month Delta ({t0_display} vs {t1_display})</div>', unsafe_allow_html=True)
    st.caption(f"Measures fund manager sentiment shift between {t0_display} and {t1_display} through Weight Delta (ΔW) and Confidence Delta (ΔC).")

    if deltas_df.empty:
        st.info("At least two monthly disclosure snapshots are required for delta tracking. Click 'Fetch Latest Disclosures' to load disclosure data.")
    else:
        d_c1, d_c2 = st.columns([1.5, 2])
        with d_c1:
            sentiment_options = ["All Sentiments", "Aggressive Accumulation", "Modest Buying", "Profit Booking / Trimming", "Complete Exit"]
            selected_sentiment = st.selectbox("Filter Sentiment Classification", sentiment_options, index=0)
        with d_c2:
            search_delta = st.text_input("🔍 Search Stock in Delta Engine", placeholder="Type stock name or ticker...", key="delta_search")

        filtered_deltas = deltas_df.copy()
        if selected_sentiment != "All Sentiments":
            filtered_deltas = filtered_deltas[filtered_deltas["Sentiment"] == selected_sentiment]
        if search_delta.strip():
            q = search_delta.strip().upper()
            filtered_deltas = filtered_deltas[
                filtered_deltas["Ticker"].str.contains(q, case=False, na=False) |
                filtered_deltas["Stock Name"].str.contains(q, case=False, na=False)
            ]

        # Delta Bar Chart (Top accumulation & trimming)
        top_deltas = pd.concat([
            filtered_deltas.nlargest(8, "Delta_Weight"),
            filtered_deltas.nsmallest(8, "Delta_Weight")
        ]).drop_duplicates().sort_values(by="Delta_Weight", ascending=False)

        if not top_deltas.empty:
            top_deltas["Delta_Trend"] = top_deltas["Delta_Weight"].apply(
                lambda x: "Accumulation (Buying)" if x > 0 else "Trimming (Selling)"
            )
            delta_chart = (
                alt.Chart(top_deltas)
                .mark_bar()
                .encode(
                    x=alt.X("Delta_Weight:Q", title="Weight Delta ΔW (pp)"),
                    y=alt.Y("Ticker:N", sort="-x", title="Stock"),
                    color=alt.Color(
                        "Delta_Trend:N",
                        scale=alt.Scale(
                            domain=["Accumulation (Buying)", "Trimming (Selling)"],
                            range=["#16a34a", "#dc2626"]
                        ),
                        legend=alt.Legend(title="Trend", labelColor="#000", titleColor="#000")
                    ),
                    tooltip=[
                        "Ticker:N",
                        "Stock Name:N",
                        "Sentiment:N",
                        "Delta_Trend:N",
                        alt.Tooltip("Delta_Weight:Q", format="+.2f", title="ΔW Weight Change"),
                        alt.Tooltip("Delta_Confidence_Pct:Q", format="+.1f", title="ΔC Confidence Change %"),
                        alt.Tooltip("Weight_T0:Q", format=".2f", title=f"{t0_snap} Wt %"),
                        alt.Tooltip("Weight_T1:Q", format=".2f", title=f"{t1_snap} Wt %")
                    ]
                )
                .properties(height=max(280, len(top_deltas) * 22), title=f"Allocation Shift: {t0_snap} vs {t1_snap} (ΔW)")
            )
            st.altair_chart(delta_chart, width="stretch")

        # Styled Table with Sentiment Icons
        st.markdown(f"**Period-over-Period Delta & Sentiment Table ({t0_snap} vs {t1_snap}):**")
        display_deltas = filtered_deltas[[
            "Sentiment_Icon", "Sentiment", "Ticker", "Stock Name", "Sector",
            "Delta_Weight", "Weight_T0", "Weight_T1", "Delta_Confidence_Pct", "Conf_T0", "Conf_T1"
        ]].copy()

        st.dataframe(
            display_deltas,
            width="stretch",
            hide_index=True,
            column_config={
                "Sentiment_Icon": st.column_config.TextColumn("Signal", width="small"),
                "Delta_Weight": st.column_config.NumberColumn("ΔW (pp)", format="%+.2f"),
                "Delta_Confidence_Pct": st.column_config.NumberColumn("ΔC (%)", format="%+.1f%%"),
                "Weight_T0": st.column_config.NumberColumn(f"{t0_snap} Wt %", format="%.2f%%"),
                "Weight_T1": st.column_config.NumberColumn(f"{t1_snap} Wt %", format="%.2f%%"),
                "Conf_T0": st.column_config.ProgressColumn(f"{t0_snap} Conf", format="%.0f%%", min_value=0, max_value=1),
            }
        )

# ─────────────────────────────────────────────────────────────────────────────
# TAB 3: Portfolio Gap & Action Plan (Unified Gap + Next Best Actions)
# ─────────────────────────────────────────────────────────────────────────────
with tab_gap_action:
    st.markdown('<div class="section-hdr">🎯 Portfolio Gap & Action Plan</div>', unsafe_allow_html=True)
    st.caption(f"Compares your personal holdings against institutional consensus ({selected_category}) with prioritized BUY, TRIM, REVIEW, and REBALANCE actions.")

    matched_full = gap_data.get("matched_df", pd.DataFrame())
    misses_df = gap_data.get("misses", pd.DataFrame())
    unbacked_df = gap_data.get("unbacked", pd.DataFrame())
    overweight_df = gap_data.get("overweight", pd.DataFrame())
    underweight_df = gap_data.get("underweight", pd.DataFrame())

    if matched_full.empty:
        st.warning("No portfolio data found for comparison. Upload holdings in the Holdings page or click 'Sync My Portfolio'.")
    else:
        # 1. Active Weight Difference Chart (At-a-glance portfolio alignment)
        st.markdown("#### ⚖️ Active Weight Difference (Your Weight % − MF Consensus Weight %)")
        owned_stocks = matched_full[matched_full["User Weight %"] > 0.05].copy()
        if not owned_stocks.empty:
            owned_stocks["Status_Group"] = owned_stocks["Active Weight Diff"].apply(
                lambda x: "Overweight (> +5%)" if x > 5.0 else ("Underweight (< -3%)" if x < -3.0 else "Aligned (-3% to +5%)")
            )
            active_chart = (
                alt.Chart(owned_stocks)
                .mark_bar()
                .encode(
                    x=alt.X("Active Weight Diff:Q", title="Active Weight Difference (pp) [Your Wt % - MF Wt %]"),
                    y=alt.Y("Ticker:N", sort="-x", title="Stock"),
                    color=alt.Color(
                        "Status_Group:N",
                        scale=alt.Scale(
                            domain=["Overweight (> +5%)", "Aligned (-3% to +5%)", "Underweight (< -3%)"],
                            range=["#6366f1", "#10b981", "#ef4444"]
                        ),
                        legend=alt.Legend(title="Status", labelColor="#000", titleColor="#000")
                    ),
                    tooltip=[
                        "Ticker:N",
                        "Stock Name:N",
                        "Ownership Category:N",
                        "Status_Group:N",
                        alt.Tooltip("User Weight %:Q", format=".2f", title="Your Wt %"),
                        alt.Tooltip("MF Consensus Weight %:Q", format=".2f", title="MF Consensus Wt %"),
                        alt.Tooltip("Active Weight Diff:Q", format="+.2f", title="Active Diff (pp)")
                    ]
                )
                .properties(height=max(260, len(owned_stocks) * 24), title="Active Concentration vs Institutional Consensus")
            )
            st.altair_chart(active_chart, width="stretch")

        st.divider()

        # 2. Unified Prioritized Action Plan (No duplication between Gap & NBA)
        st.markdown("#### ⚡ Prioritized Action Plan")
        if not nba_actions:
            st.success("🎉 Your portfolio is well-aligned with institutional mutual fund consensus!")
        else:
            buys = [a for a in nba_actions if a["type"] == "Buy Candidate"]
            trims = [a for a in nba_actions if a["type"] == "Trim Candidate"]
            reviews = [a for a in nba_actions if a["type"] == "Review Candidate"]
            rebalances = [a for a in nba_actions if a["type"] == "Sector Rebalance"]

            nba_filter = st.radio(
                "Filter Actions",
                [
                    f"All Actions ({len(nba_actions)})",
                    f"🟢 Buy Gaps ({len(buys)})",
                    f"🟡 Trim Overweights ({len(trims)})",
                    f"🔴 Review Unbacked ({len(reviews)})",
                    f"🟣 Sector Rebalance ({len(rebalances)})",
                ],
                horizontal=True,
                key="unified_action_filter",
            )

            display_actions = nba_actions
            if "Buy Gaps" in nba_filter:
                display_actions = buys
            elif "Trim Overweights" in nba_filter:
                display_actions = trims
            elif "Review Unbacked" in nba_filter:
                display_actions = reviews
            elif "Sector Rebalance" in nba_filter:
                display_actions = rebalances

            for act in display_actions:
                color = act["color"]
                badge_pill = f'<span style="background:{color}22; color:{color}; border:1px solid {color}; border-radius:6px; padding:3px 8px; font-size:0.78rem; font-weight:800; margin-right:8px;">{act["badge"]}</span>'
                st.markdown(
                    f"""
                    <div class="action-card" style="border-left: 5px solid {color};">
                        <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:6px;">
                            <div>
                                {badge_pill}
                                <strong style="font-size:1.02rem; color:#1e293b;">{act['ticker']}</strong>
                                <span style="color:#64748b; font-size:0.88rem;">({act['stock_name']})</span>
                            </div>
                            <div><span class="pill-gray">{act['sector']}</span></div>
                        </div>
                        <div style="color:#334155; font-size:0.9rem; margin-top:4px; line-height:1.45;">
                            {act['reason']}
                        </div>
                        <div style="margin-top:8px; font-size:0.82rem; color:#64748b;">
                            <strong>Your Weight:</strong> {act['user_weight']:.1f}% &nbsp;|&nbsp;
                            <strong>MF Consensus:</strong> {act['mf_weight']:.1f}% &nbsp;|&nbsp;
                            <strong>Confidence:</strong> {act['confidence']:.0f}%
                        </div>
                    </div>
                    """,
                    unsafe_allow_html=True,
                )

# ─────────────────────────────────────────────────────────────────────────────
# TAB 4: Interactive Rebalancing Simulator
# ─────────────────────────────────────────────────────────────────────────────
with tab_sim:
    st.markdown('<div class="section-hdr">🎛️ Interactive Portfolio Rebalancing Simulator</div>', unsafe_allow_html=True)
    st.caption("Simulate aligning your personal portfolio with institutional mutual fund consensus across Top-N cohorts, modeling capital injection, trimming, and actionable trade orders.")

    # ── STEP 1–4: Top Controls Strip ────────────────────────────────────────
    sim_col1, sim_col2 = st.columns([1.8, 2.2])

    with sim_col1:
        st.markdown("**1️⃣ Fund Category (Multi-Select):**")
        sim_categories = st.multiselect(
            "Select Fund Categories",
            options=list(SEBI_CATEGORY_DESCRIPTIONS.keys()),
            default=selected_categories,
            placeholder="All Categories (or select e.g. Large-Cap + ELSS...)",
            key="sim_fund_category_multiselect",
            help="Filter the benchmark mutual fund universe by one or more SEBI categories. Leave empty for All Categories.",
        )
        if sim_categories:
            for sc_cat in sim_categories[:3]:
                st.caption(f"ℹ️ **{sc_cat}:** {get_category_description(sc_cat)}")
            if len(sim_categories) > 3:
                st.caption(f"ℹ️ *+{len(sim_categories) - 3} more categories selected*")

        st.markdown("**2️⃣ Institutional Benchmark Cohort & Top-N Selector:**")
        sel_method_label = st.radio(
            "Top-N Scheme Selection Method",
            options=["Deterministic Screening Funnel (Recommended)", "Raw AUM Ranking"],
            index=0,
            horizontal=True,
            key="sim_selection_method",
            help="Screening Funnel applies Gate 0-4 (Direct-only, vintage, risk/cost pruning, composite score, optional overlap guardrail).",
        )
        selection_mode = "funnel" if "Funnel" in sel_method_label else "aum"

        cohort_options = [
            "Top 10 Schemes (Default)",
            "Top 20 Schemes",
            "Top 30 Schemes",
            "Top 50 Schemes",
            "All Schemes (Full Universe)"
        ]
        chosen_cohort = st.selectbox(
            "Select Top-N Cohort",
            options=cohort_options,
            index=0,
            key="sim_aum_cohort_choice",
            help="Select how many top-ranked mutual fund schemes to benchmark against."
        )

        cohort_map = {
            "Top 10 Schemes (Default)": 10,
            "Top 20 Schemes": 20,
            "Top 30 Schemes": 30,
            "Top 50 Schemes": 50,
            "All Schemes (Full Universe)": None
        }
        selected_top_n = cohort_map[chosen_cohort]

        apply_overlap_gate = False
        if selection_mode == "funnel" and selected_top_n is not None:
            apply_overlap_gate = st.checkbox(
                "Enable Gate 4: <30% Pairwise Stock Overlap Guardrail",
                value=False,
                key="sim_gate4_overlap",
                help="Greedily replaces high-overlap duplicate equity schemes with the next-highest-scoring candidate.",
            )

    sim_cat_filter = sim_categories if sim_categories else "All"
    sim_cat_label = ", ".join(sim_categories) if sim_categories else "All Categories"
    cohort_short_name = chosen_cohort.split('(')[0].strip()

    with sim_col2:
        st.markdown("**3️⃣ Target Institutional Alignment Intensity (%):**")
        alignment_pct = st.slider(
            "Target Alignment with Selected Cohort",
            min_value=10,
            max_value=100,
            value=50,
            step=5,
            format="%d%%",
            key="sim_alignment_intensity_slider",
            help="What percentage of institutional consensus allocation to blend into your portfolio. 100% represents complete convergence."
        )
        alignment_intensity = float(alignment_pct) / 100.0
        st.caption(f"Modeling **{alignment_pct}% convergence** towards **{sim_cat_label} ({cohort_short_name} · {'5-Gate Funnel' if selection_mode == 'funnel' else 'Raw AUM'})**.")

        # Probe baseline fresh capital required for Zero Selling / Pure Buy
        _sim_cats_key = tuple(sorted(sim_categories))
        probe_results = _cached_simulate_rebalance(
            alignment_intensity=alignment_intensity,
            capital_to_deploy=0.0,
            rebalance_mode="fresh_injection",
            snapshot_month=selected_snapshot,
            top_n_aum=selected_top_n,
            selection_mode=selection_mode,
            apply_overlap_guardrail=apply_overlap_gate,
            cats_key=_sim_cats_key,
        )
        rec_min_capital = probe_results.get("min_capital_for_zero_sell", 50000.0)

        st.markdown("**4️⃣ Capital Deployment Strategy:**")
        strat_options = [
            "💰 Fresh Capital Injection (Zero Selling — Pure Buy)",
            "💼 Self-Funding (Trim Overweights to Fund Buys)",
            "⚖️ Hybrid (Inject Fresh Cash + Selective Trimming)"
        ]
        chosen_strat = st.radio(
            "Select Rebalance Execution Mode",
            options=strat_options,
            index=0,
            key="sim_rebalance_strategy_mode",
            help="Fresh Capital Injection preserves 100% of existing holdings and buys institutional consensus using new capital. Self-funding trims overweighted or non-MF stocks to fund buys."
        )

        injected_capital_input = 0.0
        mode_key = "self_funding"

        if "Fresh Capital Injection" in chosen_strat:
            mode_key = "fresh_injection"
            st.info(
                f"💡 **Fresh Capital Needed for {alignment_pct}% Alignment with {cohort_short_name}**: "
                f"**₹{rec_min_capital:,.0f}**\n\n"
                f"*Deploying this amount establishes consensus positions with **zero shares sold**.*"
            )
            injected_capital_input = st.number_input(
                "💵 Fresh Capital to Deploy (₹)",
                min_value=5000.0,
                max_value=25000000.0,
                value=float(rec_min_capital),
                step=5000.0,
                format="%.0f",
                key="sim_fresh_capital_input"
            )
        elif "Hybrid" in chosen_strat:
            mode_key = "hybrid"
            injected_capital_input = 0.0
            st.info(
                f"💡 **Dynamic Hybrid Alignment ({alignment_pct}%)**: "
                f"Existing overweight holdings will be selectively trimmed, and the simulator will automatically calculate "
                f"the exact fresh cash flow needed to meet target investments based on your alignment level with {cohort_short_name}."
            )
        else:
            mode_key = "self_funding"
            injected_capital_input = 0.0
            st.info(
                f"💡 **Self-Funding Strategy**: Overweighted and non-consensus stocks will be trimmed "
                f"to fund high-conviction buys across Large, Mid, and Small Cap."
            )

    # ── Execute Rebalancing Simulation ───────────────────────────────────────
    sim_results = _cached_simulate_rebalance(
        alignment_intensity=alignment_intensity,
        capital_to_deploy=float(injected_capital_input or 0.0),
        rebalance_mode=mode_key,
        snapshot_month=selected_snapshot,
        top_n_aum=selected_top_n,
        selection_mode=selection_mode,
        apply_overlap_guardrail=apply_overlap_gate,
        cats_key=_sim_cats_key,
    )

    # ── Top-N Screening Funnel Audit Expander ────────────────────────────────
    if selection_mode == "funnel":
        with st.expander("🔻 Inspect Top-N Mutual Fund Screening Funnel", expanded=False):
            funnel_top_df, funnel_audit_df, funnel_rej_df = _cached_funnel_results(
                snapshot_month=selected_snapshot,
                cats_key=_sim_cats_key,
                top_n=int(selected_top_n or 10),
                apply_overlap_guardrail=apply_overlap_gate,
            )

            STAGE_NAME_MAP = {
                "Gate 0": "Hygiene Filter",
                "Gate 1": "Category Rules & Vintage",
                "Gate 2": "Risk & Cost Pruning",
                "Gate 3": "Composite Score Rank",
                "Gate 4": "Overlap Guardrail (<30%)",
            }

            if not funnel_audit_df.empty:
                shortfalls = funnel_audit_df[funnel_audit_df["shortfall_warning"]]
                if not shortfalls.empty:
                    st.warning(
                        "⚠️ **Shortfall Warning:** "
                        + " | ".join(shortfalls["shortfall_message"].tolist())
                    )

                # Tapered 5-Stage Visual Funnel Hero (matching Sector-to-Stock Funnel style)
                tot_in = int(funnel_audit_df["input_count"].sum())
                tot_g0 = int(funnel_audit_df["gate0_passed"].sum())
                tot_g1 = int(funnel_audit_df["gate1_passed"].sum())
                tot_g2 = int(funnel_audit_df["gate2_passed"].sum())
                tot_g3 = int(funnel_audit_df["gate3_selected"].sum())
                tot_g4 = int(funnel_audit_df["gate4_selected"].sum())

                def _stage_pill(passed: int, prev: int) -> str:
                    dropped = max(0, prev - passed)
                    drop_html = (
                        f'<span class="pill-red">-{dropped} dropped</span>'
                        if dropped > 0
                        else '<span class="pill-green">0 dropped</span>'
                    )
                    return f'<span class="pill-blue">{passed} / {tot_in} passed</span> {drop_html}'

                overlap_sub = (
                    "Greedily removes duplicate equity funds with ≥30% stock overlap and promotes the next-best candidate"
                    if apply_overlap_gate
                    else "Optional guardrail currently OFF — enable the checkbox above to enforce <30% pairwise overlap"
                )
                overlap_border = "#6366f1" if apply_overlap_gate else "#94a3b8"

                mf_funnel_html = f"""
                <div class="mf-funnel-wrap">
                    <div class="mf-funnel-stage" style="width:100%; border-left:4px solid #1e3a8a;">
                        <div class="mf-funnel-hdr">
                            <span class="mf-funnel-title">1. Plan &amp; Size Hygiene</span>
                            <div>{_stage_pill(tot_g0, tot_in)}</div>
                        </div>
                        <div class="mf-funnel-sub">Direct plans only · AUM &ge; ₹100 Cr · Manager tenure &ge; 3 yrs (or &ge;7 yrs team-managed watch)</div>
                    </div>
                    <div class="mf-funnel-arrow">▼</div>
                    <div class="mf-funnel-stage" style="width:92%; border-left:4px solid #0d9488;">
                        <div class="mf-funnel-hdr">
                            <span class="mf-funnel-title">2. Category Rules &amp; Vintage</span>
                            <div>{_stage_pill(tot_g1, tot_g0)}</div>
                        </div>
                        <div class="mf-funnel-sub">SEBI category age minimums · Small-Cap AUM (&le;₹25k Cr) &amp; liquidity cap · Large-Cap closet-indexer &amp; Debt AAA/Sov (&ge;95%) checks</div>
                    </div>
                    <div class="mf-funnel-arrow">▼</div>
                    <div class="mf-funnel-stage" style="width:84%; border-left:4px solid #d97706;">
                        <div class="mf-funnel-hdr">
                            <span class="mf-funnel-title">3. Risk &amp; Cost Pruning</span>
                            <div>{_stage_pill(tot_g2, tot_g1)}</div>
                        </div>
                        <div class="mf-funnel-sub">Prunes high downside-capture Equity/Hybrid funds &amp; top-half expensive Debt/Passive funds (respects Top-N survivor floor)</div>
                    </div>
                    <div class="mf-funnel-arrow">▼</div>
                    <div class="mf-funnel-stage" style="width:76%; border-left:4px solid #7c3aed;">
                        <div class="mf-funnel-hdr">
                            <span class="mf-funnel-title">4. Composite Score &amp; Top-N Cut</span>
                            <div>{_stage_pill(tot_g3, tot_g2)}</div>
                        </div>
                        <div class="mf-funnel-sub">Within-category 0–100 percentile rank (5Y/3Y outperformance, Information/Sortino Ratio, Downside Capture, TER/YTM) &rarr; Top {int(selected_top_n or 10)}</div>
                    </div>
                    <div class="mf-funnel-arrow">▼</div>
                    <div class="mf-funnel-stage" style="width:68%; border-left:4px solid {overlap_border};">
                        <div class="mf-funnel-hdr">
                            <span class="mf-funnel-title">5. Portfolio Overlap Guardrail (&lt;30%)</span>
                            <div>{_stage_pill(tot_g4, tot_g3)}</div>
                        </div>
                        <div class="mf-funnel-sub">{overlap_sub}</div>
                    </div>
                </div>
                """
                st.markdown(mf_funnel_html, unsafe_allow_html=True)

                st.markdown("**Per-Category Screening Breakdown:**")
                audit_disp = funnel_audit_df.copy()
                audit_disp["shortfall_warning"] = audit_disp["shortfall_warning"].map(
                    lambda v: "⚠️ Shortfall" if bool(v) else "✅ Met"
                )
                st.dataframe(
                    audit_disp,
                    width="stretch",
                    hide_index=True,
                    column_config={
                        "category": st.column_config.TextColumn("SEBI Category"),
                        "target_n": st.column_config.NumberColumn("Target N", format="%d"),
                        "input_count": st.column_config.NumberColumn("Universe", format="%d"),
                        "gate0_passed": st.column_config.NumberColumn("1. Hygiene", format="%d"),
                        "gate1_passed": st.column_config.NumberColumn("2. Category Rules", format="%d"),
                        "gate2_passed": st.column_config.NumberColumn("3. Risk & Cost", format="%d"),
                        "gate3_selected": st.column_config.NumberColumn("4. Score Top-N", format="%d"),
                        "gate4_selected": st.column_config.NumberColumn("5. Final Selected", format="%d"),
                        "shortfall_warning": st.column_config.TextColumn("Target Status"),
                        "shortfall_message": st.column_config.TextColumn("Notes"),
                    },
                )

            if not funnel_top_df.empty:
                st.markdown("**Selected Top-N Schemes (Ranked by Composite Score):**")
                show_cols = [
                    c for c in [
                        "category", "category_rank", "scheme_name", "amc_name",
                        "aum_cr", "ter_pct", "composite_score", "manager_transition_watch",
                    ] if c in funnel_top_df.columns
                ]
                top_disp = funnel_top_df[show_cols].copy()
                if "manager_transition_watch" in top_disp.columns:
                    top_disp["manager_transition_watch"] = top_disp["manager_transition_watch"].map(
                        lambda v: "⚠️ Watch (<3y tenure)" if bool(v) else "✅ Stable (≥3y)"
                    )
                st.dataframe(
                    top_disp,
                    width="stretch",
                    hide_index=True,
                    column_config={
                        "category": st.column_config.TextColumn("SEBI Category"),
                        "category_rank": st.column_config.NumberColumn("Rank", format="#%d"),
                        "scheme_name": st.column_config.TextColumn("Scheme Name"),
                        "amc_name": st.column_config.TextColumn("AMC"),
                        "aum_cr": st.column_config.NumberColumn("AUM (₹ Cr)", format="₹%,.0f"),
                        "ter_pct": st.column_config.NumberColumn("TER %", format="%.2f%%"),
                        "composite_score": st.column_config.NumberColumn("Composite Score", format="%.1f"),
                        "manager_transition_watch": st.column_config.TextColumn(
                            "Manager Stability",
                            help="Flags schemes with <3 yrs manager tenure that passed Hygiene via the ≥7 yr team/model-process exception.",
                        ),
                    },
                )

            if not funnel_rej_df.empty:
                st.markdown(f"**Dropped Schemes ({len(funnel_rej_df)} filtered out):**")
                rej_cols = [
                    c for c in ["category", "scheme_name", "rejected_gate", "rejection_reason"]
                    if c in funnel_rej_df.columns
                ]
                rej_disp = funnel_rej_df[rej_cols].copy()
                if "rejected_gate" in rej_disp.columns:
                    rej_disp["rejected_gate"] = rej_disp["rejected_gate"].map(
                        lambda g: STAGE_NAME_MAP.get(str(g), str(g))
                    )
                st.dataframe(
                    rej_disp,
                    width="stretch",
                    hide_index=True,
                    column_config={
                        "category": st.column_config.TextColumn("SEBI Category"),
                        "scheme_name": st.column_config.TextColumn("Scheme Name"),
                        "rejected_gate": st.column_config.TextColumn("Dropped At Stage"),
                        "rejection_reason": st.column_config.TextColumn("Reason"),
                    },
                )

    if not sim_results or "simulated_df" not in sim_results:
        st.warning("Insufficient portfolio data to execute simulation. Please upload user holdings.")
    else:
        st.write("")
        st.markdown("---")

        # ── Financial Balance Strip (Core 3 Buckets + New Base) ───────────────
        curr_port_val = sim_results.get("total_portfolio_value", 0.0)
        trim_freed = sim_results.get("total_trim_freed", 0.0)
        buy_required = sim_results.get("total_buy_required", 0.0)
        net_cash_needed = sim_results.get("fresh_cash_needed", sim_results.get("net_cash_needed", 0.0))
        new_port_base = sim_results.get("effective_portfolio_base", 0.0)
        orders_df = sim_results.get("trade_orders_df", pd.DataFrame())

        num_trims = len(orders_df[orders_df["Action"].isin(["TRIM", "SELL ALL", "SELL"])]) if not orders_df.empty else 0
        num_buys = len(orders_df[orders_df["Action"].str.startswith("BUY")]) if not orders_df.empty else 0

        st.markdown(f"#### 💳 Portfolio Rebalance Financial Summary ({cohort_short_name})")
        fb1, fb2, fb3, fb4 = st.columns(4)

        with fb1:
            st.metric(
                label="Current Deployed Cash",
                value=f"₹{curr_port_val:,.0f}",
                help="Current Portfolio Value before rebalancing"
            )
            st.caption("*(Current portfolio value)*")

        with fb2:
            st.metric(
                label="Money Recovered",
                value=f"₹{trim_freed:,.0f}",
                delta=f"{num_trims} trimmed" if num_trims > 0 else "0 sold",
                delta_color="normal",
                help="Capital unlocked after trimming existing portfolio holdings"
            )
            st.caption("*(After trimming existing portfolio)*")

        with fb3:
            calc_diff = f"Target ₹{buy_required:,.0f} − Trims ₹{trim_freed:,.0f}" if net_cash_needed > 0 else "Fully covered by trims"
            st.metric(
                label="Fresh Cash Flow Needed",
                value=f"₹{net_cash_needed:,.0f}",
                delta=f"+₹{net_cash_needed:,.0f}" if net_cash_needed > 0 else "Self-Funded",
                delta_color="off",
                help="Target investment minus money recovered after trimming existing portfolio"
            )
            st.caption(f"*({calc_diff})*")

        with fb4:
            st.metric(
                label="New Portfolio Base",
                value=f"₹{new_port_base:,.0f}",
                delta=f"+₹{net_cash_needed:,.0f} added" if net_cash_needed > 0 else "100% Preserved",
                delta_color="normal",
                help="New portfolio base = Current deployed cash + Fresh cash flow needed"
            )
            st.caption("*(Current deployed cash + Fresh cash flow)*")

        st.write("")

        # ── Risk & Concentration KPI Strip ───────────────────────────────────
        hhi_red = sim_results.get("hhi_reduction_pct", 0.0)
        var_red = sim_results.get("variance_reduction_pct", 0.0)
        st.write("")
        rk1, rk2, rk3, rk4 = st.columns(4)
        rk1.metric("Concentration (HHI)", f"{sim_results.get('hhi_after', 0):.0f}", delta=f"-{hhi_red:.1f}%", delta_color="inverse")
        rk2.metric("Top 5 Holdings %", f"{sim_results.get('top5_after', 0):.1f}%", delta=f"{sim_results.get('top5_after', 0) - sim_results.get('top5_before', 0):.1f}%", delta_color="inverse")
        rk3.metric("Active Variance (Tracking Error)", f"{sim_results.get('active_var_after', 0):.0f}", delta=f"-{var_red:.1f}%", delta_color="inverse")
        rk4.metric("Total Trade Turnover", f"₹{buy_required + trim_freed:,.0f}")

        st.divider()

        # ── Before vs After Top Holdings Comparison Chart ────────────────────
        sim_df = sim_results["simulated_df"]
        top_comp = sim_df.head(10).copy()
        melted_comp = pd.melt(
            top_comp,
            id_vars=["Ticker", "Stock Name"],
            value_vars=["User Weight %", "Simulated_Weight %"],
            var_name="Allocation Type",
            value_name="Weight %"
        )
        melted_comp["Allocation Type"] = melted_comp["Allocation Type"].replace({
            "User Weight %": "Current User Weight",
            "Simulated_Weight %": "Simulated Target Weight"
        })

        sim_chart = (
            alt.Chart(melted_comp)
            .mark_bar(cornerRadiusTopRight=4, cornerRadiusBottomRight=4)
            .encode(
                y=alt.Y("Ticker:N", title="Stock"),
                yOffset="Allocation Type:N",
                x=alt.X("Weight %:Q", title="Portfolio Weight (%)"),
                color=alt.Color(
                    "Allocation Type:N",
                    scale=alt.Scale(domain=["Current User Weight", "Simulated Target Weight"], range=["#f59e0b", "#6366f1"]),
                    legend=alt.Legend(title="Portfolio Model", labelColor="#000", titleColor="#000")
                ),
                tooltip=["Ticker:N", "Stock Name:N", "Allocation Type:N", alt.Tooltip("Weight %:Q", format=".2f")]
            )
            .properties(height=360, title=f"Current Portfolio vs {alignment_pct}% {cohort_short_name} Target Allocation")
        )
        st.altair_chart(sim_chart, width="stretch")

        # ── Actionable Trade Orders Table (Exact Specification) ──────────────
        st.markdown("**📋 Actionable Rebalancing Orders & Execution Plan:**")
        st.caption("Detailed trade execution orders specifying stocks to trim and buy across market caps. Note: `Current Qty + Qty Change = Target Qty`.")

        if not orders_df.empty:
            exec_cols = [
                "Security",
                "Stock Name",
                "Market Cap Tier",
                "Action",
                "Current Qty",
                "Qty Change",
                "Target Qty",
                "LTP (₹)",
                "Trade Amount (₹)",
                "Target Weight %"
            ]
            display_exec = orders_df[exec_cols].copy()

            # CSV Download Button
            csv_data = display_exec.to_csv(index=False)
            down_col1, down_col2 = st.columns([2.0, 3.0])
            with down_col1:
                st.download_button(
                    label=f"📥 Download Execution Report ({cohort_short_name}) (CSV)",
                    data=csv_data,
                    file_name=f"investiq_rebalance_orders_{cohort_short_name.lower().replace(' ', '_')}_{datetime.now().strftime('%Y%m%d_%H%M')}.csv",
                    mime="text/csv",
                    width="stretch",
                    type="primary"
                )

            st.dataframe(
                display_exec,
                width="stretch",
                hide_index=True,
                column_config={
                    "Security": st.column_config.TextColumn("Security", width="small"),
                    "Stock Name": st.column_config.TextColumn("Stock Name", width="medium"),
                    "Market Cap Tier": st.column_config.TextColumn("Market Cap Tier", width="small"),
                    "Action": st.column_config.TextColumn("Action", width="small"),
                    "Current Qty": st.column_config.NumberColumn("Current Qty", format="%.2f"),
                    "Qty Change": st.column_config.NumberColumn("Qty Change", format="%+.2f"),
                    "Target Qty": st.column_config.NumberColumn("Target Qty", format="%.2f"),
                    "LTP (₹)": st.column_config.NumberColumn("LTP (₹)", format="₹%.2f"),
                    "Trade Amount (₹)": st.column_config.NumberColumn("Trade Amount (₹)", format="₹%+.2f"),
                    "Target Weight %": st.column_config.NumberColumn("Target Weight %", format="%.2f%%"),
                }
            )


# ─────────────────────────────────────────────────────────────────────────────
# TAB 5: Mutual Fund Scheme Overlap Analyzer (2..N Schemes · Manual or Upload)
# ─────────────────────────────────────────────────────────────────────────────
with tab_overlap:
    st.markdown('<div class="section-hdr">🔀 Mutual Fund Scheme Overlap Analyzer</div>', unsafe_allow_html=True)
    st.caption(
        "Compare 2 or more mutual fund schemes (e.g., X, Y, Z) to inspect exact stock-level overlap, "
        "pairwise portfolio weight overlap %, common vs. unique holdings, and sector duplication."
    )

    with st.expander("📖 Quick Guide: How to Use the Scheme Overlap Analyzer", expanded=False):
        st.markdown(
            """
            **Step 1 — Pick Schemes (2 Ways):**
            - **🔍 Select Schemes Manually:** Optionally filter by SEBI Category or AMC, then pick 2 or more schemes (cross-category comparisons like *Large-Cap + Flexi-Cap + Mid-Cap* are supported).
            - **📤 Upload Scheme List File:** Upload a `.csv`, `.xlsx`/`.xls`, or `.txt` file containing your mutual fund list. **Line 1 is automatically ignored as the header**, and scheme names are read from **row 2 onwards**. Review the Match Audit table and fine-tune matched schemes if needed.

            **Step 2 — Read Your Overlap & Diversification Signals:**
            - **Pairwise Weight Overlap %** = `∑ min(Weight in Fund A, Weight in Fund B)` across shared stock ISINs.
              - 🟢 **< 15%**: High Diversification (distinct portfolios)
              - 🟡 **15% – 30%**: Moderate Overlap (acceptable for core + flexi pairings)
              - 🔴 **> 30%**: High Overlap (redundant holdings — consider swapping one fund via **🧩 MF Diversified Picks**)
            - **Diversification Score (0–100)**: `100 − Avg Pairwise Overlap %` (higher is better).
            - **Overlapping Stocks Table**: Filter by *Common to ALL Schemes* (`X ∩ Y ∩ Z`), *Shared by ≥2*, or *Unique to 1 Scheme*, and export to CSV.
            - **Sector Comparison & Unique Contribution**: Spot hidden sector concentration even when individual stock tickers differ.
            """
        )

    all_disclosed_df = _cached_disclosed_schemes(selected_snapshot)

    if all_disclosed_df.empty:
        st.warning("No mutual fund schemes with disclosed holdings found for this snapshot. Click 'Sync Live AMFI & Disclosures' above.")
    else:
        id_to_label = dict(zip(all_disclosed_df["id"].tolist(), all_disclosed_df["display_label"].tolist()))
        all_scheme_ids = all_disclosed_df["id"].tolist()

        # ── Scheme Selector: Manual Multi-Select OR File Upload ──────────────
        input_mode = st.radio(
            "Choose Scheme Selection Method",
            options=["🔍 Select Schemes Manually", "📤 Upload Scheme List File"],
            horizontal=True,
            key="overlap_input_mode",
        )

        selected_overlap_ids: list[int] = []

        if input_mode == "🔍 Select Schemes Manually":
            ov_f1, ov_f2 = st.columns(2)
            with ov_f1:
                ov_cat_options = sorted(all_disclosed_df["category"].dropna().unique().tolist())
                ov_cat_filter = st.multiselect(
                    "Filter Dropdown by Category (Optional)",
                    options=ov_cat_options,
                    default=[],
                    placeholder="All Categories (recommended for cross-category comparison)",
                    key="overlap_cat_filter",
                )
            with ov_f2:
                ov_amc_options = sorted(all_disclosed_df["amc"].dropna().unique().tolist())
                ov_amc_filter = st.multiselect(
                    "Filter Dropdown by AMC (Optional)",
                    options=ov_amc_options,
                    default=[],
                    placeholder="All AMCs",
                    key="overlap_amc_filter",
                )

            filtered_pool = all_disclosed_df.copy()
            if ov_cat_filter:
                filtered_pool = filtered_pool[filtered_pool["category"].isin(ov_cat_filter)]
            if ov_amc_filter:
                filtered_pool = filtered_pool[filtered_pool["amc"].isin(ov_amc_filter)]

            # Keep any already-selected schemes in options so filtering doesn't wipe selections
            prev_manual = st.session_state.get("overlap_manual_scheme_ids", [])
            pool_ids = filtered_pool["id"].tolist()
            option_ids = list(dict.fromkeys([sid for sid in prev_manual if sid in id_to_label] + pool_ids))

            selected_overlap_ids = st.multiselect(
                "Select 2 or More Mutual Fund Schemes to Compare (X, Y, Z…)",
                options=option_ids,
                format_func=lambda sid: id_to_label.get(sid, str(sid)),
                placeholder="Type scheme name (e.g. Parag Parikh, HDFC Top 100, Nippon Small Cap...)",
                key="overlap_manual_scheme_ids",
            )
        else:
            up_col1, up_col2 = st.columns([2.6, 1.4])
            with up_col1:
                uploaded_scheme_file = st.file_uploader(
                    "Upload Scheme List (.csv, .xlsx, .xls, or .txt)",
                    type=["csv", "xlsx", "xls", "txt"],
                    key="overlap_scheme_list_uploader",
                    help="Line 1 is ignored as header; scheme names are read from row 2 onwards.",
                )
                st.caption("ℹ️ **Format rule:** Line 1 is automatically ignored (header row), and scheme names are read from **row 2 onwards**.")
            with up_col2:
                sample_names = all_disclosed_df["scheme_name"].head(3).tolist()
                sample_csv = "Scheme Name\n" + "\n".join(sample_names) + "\n"
                st.write("")
                st.download_button(
                    label="📥 Download Sample CSV Template",
                    data=sample_csv,
                    file_name="sample_mf_schemes.csv",
                    mime="text/csv",
                    width="stretch",
                )

            if uploaded_scheme_file is not None:
                file_bytes = uploaded_scheme_file.getvalue()
                match_res = MFOverlapEngine.match_uploaded_schemes(
                    file_bytes=file_bytes,
                    filename=uploaded_scheme_file.name,
                    available_schemes_df=all_disclosed_df,
                )
                raw_cnt = len(match_res["raw_names"])
                matched_ids = match_res["matched_ids"]
                unmatched_list = match_res["unmatched_names"]

                if raw_cnt == 0:
                    st.warning("No scheme names found from row 2 onwards in the uploaded file. Please check the file format.")
                else:
                    mc1, mc2, mc3 = st.columns(3)
                    mc1.metric("Rows Read (Row 2+)", f"{raw_cnt}")
                    mc2.metric("Matched Schemes", f"{len(matched_ids)}")
                    mc3.metric("Unmatched", f"{len(unmatched_list)}")

                    with st.expander("📋 Uploaded Scheme Match Audit", expanded=bool(unmatched_list)):
                        st.dataframe(
                            match_res["audit_df"],
                            width="stretch",
                            hide_index=True,
                            column_config={
                                "Match Score %": st.column_config.ProgressColumn(
                                    "Match Score %", format="%.1f%%", min_value=0, max_value=100
                                ),
                            },
                        )

                    # Sync uploaded matches into fine-tune selector when file changes
                    file_sig = f"{uploaded_scheme_file.name}:{len(file_bytes)}:{selected_snapshot}"
                    if st.session_state.get("overlap_last_upload_sig") != file_sig:
                        st.session_state["overlap_last_upload_sig"] = file_sig
                        st.session_state["overlap_uploaded_finetune_ids"] = matched_ids

                    selected_overlap_ids = st.multiselect(
                        "Matched Schemes (Fine-Tune Selection if Needed)",
                        options=all_scheme_ids,
                        format_func=lambda sid: id_to_label.get(sid, str(sid)),
                        key="overlap_uploaded_finetune_ids",
                    )

        # ── Run & Render Overlap Analysis ────────────────────────────────────
        if len(selected_overlap_ids) < 2:
            st.info("👆 Select or upload **at least 2 mutual fund schemes** above to calculate stock & sector overlap.")
        else:
            ov_res = _cached_overlap_analysis(tuple(selected_overlap_ids), selected_snapshot)
            if not ov_res:
                st.warning("Could not compute overlap for the selected schemes on this snapshot.")
            else:
                summ = ov_res["summary"]
                scheme_wt_cols = ov_res["scheme_weight_cols"]
                pairwise_long_df = ov_res["pairwise_long_df"]
                pairwise_summary_df = ov_res["pairwise_summary_df"]
                stocks_df = ov_res["stocks_df"]
                sector_long_df = ov_res["sector_long_df"]
                sector_pivot_df = ov_res["sector_pivot_df"]
                unique_counts = ov_res["unique_counts"]

                st.write("")
                # ── Executive Overlap KPI Strip ──────────────────────────────
                ok1, ok2, ok3, ok4, ok5 = st.columns(5)
                ov_kpis = [
                    (str(summ["schemes_count"]), "Schemes Compared", selected_snapshot),
                    (f"{summ['diversification_score']:.1f}", "Diversification Score", summ["diversification_rating"]),
                    (f"{summ['avg_pairwise_overlap_pct']:.1f}%", "Avg Pairwise Overlap", f"Max: {summ['max_pairwise_overlap_pct']:.1f}%"),
                    (str(summ["common_all_count"]), "Common to ALL Schemes", f"{summ['common_all_weight_pct']:.1f}% min wt · ≥2: {summ['shared_any_count']}"),
                    (str(summ["total_unique_stocks"]), "Total Unique Stocks", "across combined union"),
                ]
                for col, (val, lbl, sub) in zip([ok1, ok2, ok3, ok4, ok5], ov_kpis):
                    col.markdown(
                        f'<div class="kpi-card"><div class="kpi-val">{val}</div><div class="kpi-lbl">{lbl}</div><div class="kpi-sub">{sub}</div></div>',
                        unsafe_allow_html=True,
                    )

                st.write("")
                if summ["max_pairwise_overlap_pct"] > 30.0:
                    st.warning(
                        f"⚠️ **High Overlap Detected ({summ['max_pairwise_overlap_pct']:.1f}%):** "
                        f"Highest duplicate pair is **{summ['max_overlap_pair']}**. "
                        f"Consider swapping one of these funds for better diversification (see *🧩 MF Diversified Picks* in the sidebar)."
                    )
                elif summ["avg_pairwise_overlap_pct"] < 15.0:
                    st.success(
                        f"✅ **Well-Diversified Combination:** Average pairwise portfolio overlap is only "
                        f"**{summ['avg_pairwise_overlap_pct']:.1f}%** across {summ['schemes_count']} schemes."
                    )

                # ── Pairwise Overlap Matrix & Summary ────────────────────────
                st.markdown("#### 🔥 Pairwise Portfolio Overlap Matrix")
                st.caption("Portfolio Weight Overlap % = ∑ min(Weight in Scheme A, Weight in Scheme B) across shared ISINs.")

                hm_col, tbl_col = st.columns([1.25, 1.75])
                with hm_col:
                    if not pairwise_long_df.empty:
                        base_hm = alt.Chart(pairwise_long_df).encode(
                            x=alt.X("Scheme A:N", title="", axis=alt.Axis(labelAngle=-30, labelLimit=140)),
                            y=alt.Y("Scheme B:N", title="", axis=alt.Axis(labelLimit=140)),
                        )
                        rects = base_hm.mark_rect(cornerRadius=4, stroke="#ffffff", strokeWidth=2).encode(
                            color=alt.Color(
                                "Overlap %:Q",
                                scale=alt.Scale(
                                    domain=[0, 15, 30, 60, 100],
                                    range=["#dcfce7", "#fef9c3", "#fed7aa", "#fca5a5", "#ef4444"],
                                ),
                                legend=alt.Legend(title="Overlap %", orient="bottom"),
                            ),
                            tooltip=[
                                "Scheme A:N",
                                "Scheme B:N",
                                alt.Tooltip("Overlap %:Q", format=".2f"),
                            ],
                        )
                        text_marks = base_hm.mark_text(fontWeight="bold", fontSize=12).encode(
                            text=alt.Text("Overlap %:Q", format=".1f"),
                            color=alt.condition(
                                alt.datum["Overlap %"] > 55,
                                alt.value("#ffffff"),
                                alt.value("#0f172a"),
                            ),
                        )
                        hm_height = max(260, min(520, summ["schemes_count"] * 56 + 90))
                        st.altair_chart((rects + text_marks).properties(height=hm_height), width="stretch")

                with tbl_col:
                    if not pairwise_summary_df.empty:
                        st.dataframe(
                            pairwise_summary_df[
                                [
                                    "Scheme A",
                                    "Scheme B",
                                    "Weight Overlap %",
                                    "Shared Stocks",
                                    "Jaccard %",
                                    "Overlap Level",
                                ]
                            ],
                            width="stretch",
                            hide_index=True,
                            column_config={
                                "Weight Overlap %": st.column_config.ProgressColumn(
                                    "Weight Overlap %", format="%.1f%%", min_value=0, max_value=100
                                ),
                                "Shared Stocks": st.column_config.NumberColumn("Shared Stocks", format="%d"),
                                "Jaccard %": st.column_config.NumberColumn("Jaccard %", format="%.1f%%"),
                            },
                        )

                # ── Overlapping Stocks Explorer ──────────────────────────────
                st.divider()
                st.markdown("#### 🧩 Overlapping Stocks Breakdown")

                if not stocks_df.empty:
                    ov_cnt_all = len(stocks_df[stocks_df["Overlap Tier"] == "All Schemes"])
                    ov_cnt_shared = len(stocks_df[stocks_df["Held By Count"] >= 2])
                    ov_cnt_unique = len(stocks_df[stocks_df["Overlap Tier"] == "Unique"])

                    tier_choice = st.radio(
                        "Filter Stocks by Overlap Tier",
                        options=[
                            f"Shared by ≥2 Schemes ({ov_cnt_shared})",
                            f"Common to ALL Schemes ({ov_cnt_all})",
                            f"Unique to 1 Scheme ({ov_cnt_unique})",
                            f"All Union Stocks ({len(stocks_df)})",
                        ],
                        horizontal=True,
                        key="overlap_stock_tier_filter",
                    )

                    sf1, sf2 = st.columns([1.4, 2.0])
                    with sf1:
                        ov_sec_opts = ["All Sectors"] + sorted(stocks_df["Sector"].dropna().unique().tolist())
                        ov_sec_sel = st.selectbox("Filter by Sector", ov_sec_opts, index=0, key="overlap_sec_filter")
                    with sf2:
                        ov_stock_q = st.text_input(
                            "🔍 Search Overlapping Stock or ISIN",
                            placeholder="Type HDFCBANK, ICICI, Reliance, INE...",
                            key="overlap_stock_search",
                        )

                    disp_stocks = stocks_df.copy()
                    if tier_choice.startswith("Shared by ≥2"):
                        disp_stocks = disp_stocks[disp_stocks["Held By Count"] >= 2]
                    elif tier_choice.startswith("Common to ALL"):
                        disp_stocks = disp_stocks[disp_stocks["Overlap Tier"] == "All Schemes"]
                    elif tier_choice.startswith("Unique to 1"):
                        disp_stocks = disp_stocks[disp_stocks["Overlap Tier"] == "Unique"]

                    if ov_sec_sel != "All Sectors":
                        disp_stocks = disp_stocks[disp_stocks["Sector"] == ov_sec_sel]
                    if ov_stock_q.strip():
                        q = ov_stock_q.strip().upper()
                        disp_stocks = disp_stocks[
                            disp_stocks["Ticker"].str.contains(q, case=False, na=False)
                            | disp_stocks["Stock Name"].str.contains(q, case=False, na=False)
                            | disp_stocks["ISIN"].str.contains(q, case=False, na=False)
                        ]

                    # Top 15 Overlapping Stocks Bar Chart
                    top_ov_stocks = disp_stocks.head(15).copy()
                    if not top_ov_stocks.empty:
                        melted_ov = top_ov_stocks.melt(
                            id_vars=["Ticker", "Stock Name", "Held By"],
                            value_vars=scheme_wt_cols,
                            var_name="Scheme",
                            value_name="Weight %",
                        )
                        melted_ov = melted_ov[melted_ov["Weight %"] > 0]
                        if not melted_ov.empty:
                            sorted_ov_tickers = top_ov_stocks["Ticker"].tolist()
                            ov_bar = (
                                alt.Chart(melted_ov)
                                .mark_bar(cornerRadiusTopRight=3, cornerRadiusBottomRight=3)
                                .encode(
                                    y=alt.Y("Ticker:N", sort=sorted_ov_tickers, title="Stock"),
                                    x=alt.X("Weight %:Q", title="Scheme Weight (%)"),
                                    color=alt.Color(
                                        "Scheme:N",
                                        legend=alt.Legend(title="Scheme", orient="bottom", columns=3),
                                    ),
                                    tooltip=[
                                        "Ticker:N",
                                        "Stock Name:N",
                                        "Scheme:N",
                                        "Held By:N",
                                        alt.Tooltip("Weight %:Q", format=".2f"),
                                    ],
                                )
                                .properties(
                                    height=max(260, len(sorted_ov_tickers) * 24),
                                    title="Top Overlapping Stocks — Weight Contribution by Scheme",
                                )
                            )
                            st.altair_chart(ov_bar, width="stretch")

                    table_cols = [
                        "Ticker",
                        "Stock Name",
                        "Sector",
                        "Market Cap Tier",
                        "Held By",
                        "Common Weight %",
                        "Avg Weight %",
                    ] + scheme_wt_cols
                    col_cfg = {
                        "Common Weight %": st.column_config.NumberColumn("Common Wt %", format="%.2f%%"),
                        "Avg Weight %": st.column_config.NumberColumn("Avg Wt %", format="%.2f%%"),
                    }
                    for swc in scheme_wt_cols:
                        col_cfg[swc] = st.column_config.NumberColumn(swc, format="%.2f%%")

                    st.dataframe(
                        disp_stocks[table_cols],
                        width="stretch",
                        hide_index=True,
                        column_config=col_cfg,
                    )

                    dl_c1, _ = st.columns([1.6, 2.4])
                    with dl_c1:
                        st.download_button(
                            label="📥 Download Stock Overlap Report (CSV)",
                            data=disp_stocks[table_cols + ["ISIN"]].to_csv(index=False),
                            file_name=f"investiq_mf_overlap_{selected_snapshot}.csv",
                            mime="text/csv",
                            width="stretch",
                        )

                # ── Sector Overlap & Unique Contributions ────────────────────
                st.divider()
                sec_ov_c1, sec_ov_c2 = st.columns([1.6, 1.0])
                with sec_ov_c1:
                    st.markdown("#### 🏭 Sector Allocation Comparison (Top 10 Sectors)")
                    if not sector_pivot_df.empty and not sector_long_df.empty:
                        top10_secs = sector_pivot_df["Sector"].head(10).tolist()
                        sec_plot_df = sector_long_df[sector_long_df["Sector"].isin(top10_secs)]
                        sec_ov_chart = (
                            alt.Chart(sec_plot_df)
                            .mark_bar(cornerRadiusTopRight=3, cornerRadiusBottomRight=3)
                            .encode(
                                y=alt.Y("Sector:N", sort=top10_secs, title="Sector"),
                                yOffset="Scheme:N",
                                x=alt.X("Weight %:Q", title="Sector Weight (%)"),
                                color=alt.Color(
                                    "Scheme:N",
                                    legend=alt.Legend(title="Scheme", orient="bottom", columns=2),
                                ),
                                tooltip=["Sector:N", "Scheme:N", alt.Tooltip("Weight %:Q", format=".2f")],
                            )
                            .properties(height=360)
                        )
                        st.altair_chart(sec_ov_chart, width="stretch")

                with sec_ov_c2:
                    st.markdown("#### ✨ Unique Stock Contribution")
                    st.caption("Stocks held **exclusively** by each scheme (not owned by any other selected scheme).")
                    uniq_df = pd.DataFrame(
                        [
                            {
                                "Scheme": lbl,
                                "Unique-Only Stocks": cnt,
                            }
                            for lbl, cnt in unique_counts.items()
                        ]
                    ).sort_values("Unique-Only Stocks", ascending=False)
                    st.dataframe(
                        uniq_df,
                        width="stretch",
                        hide_index=True,
                        column_config={
                            "Unique-Only Stocks": st.column_config.ProgressColumn(
                                "Unique-Only Stocks",
                                format="%d",
                                min_value=0,
                                max_value=max(1, int(uniq_df["Unique-Only Stocks"].max())),
                            )
                        },
                    )
