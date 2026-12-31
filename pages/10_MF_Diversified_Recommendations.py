# PATH_FIX: ensure root imports work when Streamlit executes page scripts from the pages folder
import os
import sys
from datetime import datetime

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import altair as alt
import pandas as pd
import streamlit as st

from engines.mf_consensus_engine import MFConsensusEngine
from engines.mf_overlap_engine import (
    DEFAULT_DIVERSIFIED_CATEGORIES,
    EQUITY_OVERLAP_CATEGORIES,
    MFOverlapEngine,
)
from engines.mutual_fund_funnel import get_category_description
from services.mf_disclosure_service import MFDisclosureService
from utils.page_utils import render_sidebar, require_auth

# ─────────────────────────────────────────────────────────────────────────────
# Page Config
# ─────────────────────────────────────────────────────────────────────────────
st.set_page_config(
    page_title="Diversified MF Recommendations | InvestIQ",
    layout="wide",
    initial_sidebar_state="expanded",
)

require_auth()
render_sidebar()

if not st.session_state.get("mf_tables_ensured", False):
    MFDisclosureService.ensure_tables()
    st.session_state["mf_tables_ensured"] = True


# ─────────────────────────────────────────────────────────────────────────────
# Cached Loaders
# ─────────────────────────────────────────────────────────────────────────────
@st.cache_data(ttl=300, show_spinner=False)
def _cached_snapshots():
    return MFConsensusEngine.get_snapshots()


@st.cache_data(ttl=300, show_spinner=False)
def _cached_available_categories(snapshot_month: str) -> list[str]:
    df = MFOverlapEngine.get_schemes_with_holdings(snapshot_month=snapshot_month)
    if df.empty:
        return []
    present = set(df["category"].dropna().unique().tolist())
    ordered = [c for c in EQUITY_OVERLAP_CATEGORIES if c in present]
    return ordered


@st.cache_data(ttl=300, show_spinner=False)
def _cached_recommendations(
    snapshot_month: str,
    cats_key: tuple,
    schemes_per_category: int,
    max_pairwise_overlap_pct: float,
    diversification_weight: float,
    prefer_distinct_amc: bool,
):
    return MFOverlapEngine.build_diversified_recommendations(
        snapshot_month=snapshot_month,
        selected_categories=list(cats_key),
        schemes_per_category=schemes_per_category,
        max_pairwise_overlap_pct=max_pairwise_overlap_pct,
        diversification_weight=diversification_weight,
        prefer_distinct_amc=prefer_distinct_amc,
    )


# ─────────────────────────────────────────────────────────────────────────────
# Custom Glassmorphic Styling (Consistent with MF Holding Pattern Page)
# ─────────────────────────────────────────────────────────────────────────────
st.markdown(
    """
    <style>
    .mf-rec-hero {
        background: linear-gradient(135deg, rgba(16,185,129,0.14) 0%, rgba(99,102,241,0.14) 55%, rgba(168,85,247,0.12) 100%);
        border: 1px solid rgba(99,102,241,0.30);
        border-radius: 20px;
        padding: 24px 28px 20px 28px;
        margin-bottom: 20px;
        backdrop-filter: blur(14px);
    }
    .mf-rec-hero h1 { margin: 0 0 6px 0; font-size: 1.95rem; color: #1e1b4b; font-weight: 800; }
    .mf-rec-hero p  { margin: 0; color: #475569; font-size: 0.96rem; line-height: 1.5; }

    .kpi-card {
        background: rgba(255,255,255,0.68);
        border: 1px solid rgba(255,255,255,0.85);
        border-radius: 16px;
        padding: 16px 18px;
        backdrop-filter: blur(14px);
        text-align: center;
        box-shadow: 0 6px 20px rgba(99,102,241,0.06);
    }
    .kpi-val  { font-size: 1.8rem; font-weight: 800; color: #4f46e5; line-height: 1.1; }
    .kpi-lbl  { font-size: 0.80rem; color: #1e293b; font-weight: 700; margin-top: 5px; }
    .kpi-sub  { font-size: 0.72rem; color: #64748b; font-weight: 500; margin-top: 2px; }

    .section-hdr {
        font-size: 1.15rem; font-weight: 700; color: #1e293b;
        border-left: 4px solid #10b981; padding-left: 12px;
        margin: 18px 0 12px 0;
    }
    .guide-box {
        background: rgba(255, 255, 255, 0.72);
        border: 1px solid rgba(99,102,241,0.25);
        border-radius: 16px;
        padding: 20px 24px;
        margin-bottom: 12px;
        backdrop-filter: blur(12px);
    }
    .guide-step {
        display: flex;
        align-items: flex-start;
        margin-bottom: 12px;
    }
    .guide-badge {
        background: #10b981;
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
    </style>
    """,
    unsafe_allow_html=True,
)

# ─────────────────────────────────────────────────────────────────────────────
# Hero Header
# ─────────────────────────────────────────────────────────────────────────────
st.markdown(
    """
    <div class="mf-rec-hero">
        <h1>🧩 Diversified Mutual Fund Recommendations</h1>
        <p>
            Selects top-scoring Direct-plan mutual fund schemes across SEBI categories from the 5-stage institutional
            screening funnel while actively <strong>minimizing cross-scheme stock holding overlap</strong> to maximize
            true portfolio diversification.
        </p>
    </div>
    """,
    unsafe_allow_html=True,
)

# ─────────────────────────────────────────────────────────────────────────────
# User Guide Expander
# ─────────────────────────────────────────────────────────────────────────────
with st.expander("📖 User Guide: How Diversified MF Recommendations Work", expanded=False):
    rec_guide_html = """<div class="guide-box">
<h3 style="margin-top:0; color:#047857; font-size:1.2rem;">🧩 Step-by-Step Guide to Building a Low-Overlap Mutual Fund Portfolio</h3>

<div class="guide-step">
<div class="guide-badge">1</div>
<div>
<strong>Choose Your Target Categories &amp; Portfolio Size:</strong><br/>
Select the SEBI categories you want in your mutual fund basket (default: <strong>Large-Cap, Mid-Cap, Small-Cap, Flexi-Cap, Value/Contra</strong>) and how many schemes per category (<code>1</code> is ideal for maximum diversification). Optionally keep <strong>Avoid Duplicate AMCs</strong> checked to spread fund-house risk.
</div>
</div>

<div class="guide-step">
<div class="guide-badge">2</div>
<div>
<strong>Tune Your Diversification Controls:</strong>
<ul style="margin:6px 0 0 16px; padding:0; line-height:1.5;">
<li><strong>Max Allowed Pairwise Overlap Ceiling (%):</strong> Any candidate scheme whose portfolio weight overlap (<code>&sum; min(w<sub>A</sub>, w<sub>B</sub>)</code>) exceeds this limit against any already-selected fund is skipped in favor of a lower-overlap alternative. (Default: <code>20%</code>; tighten to <code>10–15%</code> for strict diversification.)</li>
<li><strong>Diversification vs. Score Priority:</strong> Balances each fund's 5-stage institutional Funnel Score against its low-overlap score: <code>(1 &minus; &lambda;) &times; Funnel Score + &lambda; &times; (100 &minus; Avg Overlap %)</code>. Default <code>60%</code> prioritizes diversification while keeping top-tier quality.</li>
</ul>
</div>
</div>

<div class="guide-step">
<div class="guide-badge">3</div>
<div>
<strong>Review Your Recommended Basket &amp; Overlap Reduction Proof:</strong><br/>
Inspect the <strong>Recommended Top Diversified Schemes</strong> table (with Category Rank, Funnel Score, AUM, TER %, Avg/Max Overlap %, and Selection Rationale). The green impact banner compares your optimized basket against a <em>Naive Top-1 by Score</em> basket to show the exact overlap percentage points eliminated.
</div>
</div>

<div class="guide-step">
<div class="guide-badge">4</div>
<div>
<strong>Verify Using the 3 Audit Tabs:</strong>
<ul style="margin:6px 0 0 16px; padding:0; line-height:1.5;">
<li><strong>🔥 Pairwise Overlap Matrix &amp; Proof:</strong> Heatmap confirming every fund pair stays green/low-overlap.</li>
<li><strong>🧩 Combined Portfolio Exposure:</strong> Inspect combined sector allocation, SEBI Market Cap Tier split, and any remaining overlapping stocks across the basket.</li>
<li><strong>🔍 Optimization Audit (Swapped-Out Funds):</strong> Full transparency into every #1-ranked fund that was skipped due to heavy stock overlap or duplicate AMC, and which lower-overlap scheme replaced it.</li>
</ul>
</div>
</div>
</div>"""
    if hasattr(st, "html"):
        st.html(rec_guide_html)
    else:
        st.markdown(rec_guide_html, unsafe_allow_html=True)

available_snaps = _cached_snapshots()
if not available_snaps:
    st.warning("No AMC disclosure snapshots found yet. Please sync disclosures in the MF Holding Pattern page.")
    st.page_link("pages/5_MF_Holding_Pattern.py", label="Go to MF Holding Pattern", icon="📊")
    st.stop()


def _format_snap(s_str: str) -> str:
    try:
        return datetime.strptime(s_str, "%Y-%m").strftime("%B %Y") + f" ({s_str})"
    except Exception:
        return s_str


# ─────────────────────────────────────────────────────────────────────────────
# Portfolio Builder Controls
# ─────────────────────────────────────────────────────────────────────────────
st.markdown('<div class="section-hdr">🎛️ Diversification Portfolio Builder</div>', unsafe_allow_html=True)

ctrl1, ctrl2 = st.columns([1.6, 1.4])

with ctrl1:
    snap_options = [s["month_str"] for s in available_snaps]
    selected_snapshot = st.selectbox(
        "📅 Disclosure Snapshot Period",
        options=snap_options,
        index=0,
        format_func=_format_snap,
        key="rec_snapshot_select",
    )

    avail_cats = _cached_available_categories(selected_snapshot)
    default_cats = [c for c in DEFAULT_DIVERSIFIED_CATEGORIES if c in avail_cats]
    if not default_cats:
        default_cats = avail_cats[:4]

    selected_categories = st.multiselect(
        "🎯 Target SEBI Categories to Diversify Across",
        options=avail_cats,
        default=default_cats,
        key="rec_categories_multiselect",
        help="Choose 2 or more SEBI categories. The optimizer picks top-ranked funds in each category with minimal stock overlap across the entire basket.",
    )
    if selected_categories:
        for cat_preview in selected_categories[:2]:
            st.caption(f"ℹ️ **{cat_preview}:** {get_category_description(cat_preview)}")
        if len(selected_categories) > 2:
            st.caption(f"ℹ️ *+{len(selected_categories) - 2} more categories selected*")

with ctrl2:
    c2_a, c2_b = st.columns(2)
    with c2_a:
        schemes_per_cat = st.selectbox(
            "Schemes per Category",
            options=[1, 2, 3],
            index=0,
            key="rec_schemes_per_cat",
            help="How many schemes to recommend in each selected category.",
        )
    with c2_b:
        st.write("")
        st.write("")
        prefer_distinct_amc = st.checkbox(
            "Avoid Duplicate AMCs",
            value=True,
            key="rec_distinct_amc",
            help="Prefer distinct fund houses (max 1 scheme per AMC) whenever possible for AMC-level diversification.",
        )

    max_overlap_pct = st.slider(
        "🛡️ Max Allowed Pairwise Overlap Ceiling (%)",
        min_value=5,
        max_value=50,
        value=20,
        step=5,
        format="%d%%",
        key="rec_max_overlap_slider",
        help="Candidates exceeding this pairwise weight overlap % with any already-selected scheme are skipped in favor of lower-overlap funds.",
    )

    div_priority_pct = st.slider(
        "⚖️ Diversification vs. Score Priority",
        min_value=0,
        max_value=100,
        value=60,
        step=10,
        format="%d%% Diversification",
        key="rec_div_priority_slider",
        help="0% = Pure Top Funnel Score · 60% (Default) = Prioritize low overlap while preserving quality · 100% = Minimum Overlap First.",
    )

if not selected_categories:
    st.info("👆 Select at least 1 SEBI category above to generate diversified recommendations.")
    st.stop()

# ─────────────────────────────────────────────────────────────────────────────
# Execute Cross-Category Diversification Optimizer
# ─────────────────────────────────────────────────────────────────────────────
with st.spinner("Computing cross-category minimum-overlap portfolio..."):
    rec_res = _cached_recommendations(
        snapshot_month=selected_snapshot,
        cats_key=tuple(selected_categories),
        schemes_per_category=int(schemes_per_cat),
        max_pairwise_overlap_pct=float(max_overlap_pct),
        diversification_weight=float(div_priority_pct) / 100.0,
        prefer_distinct_amc=bool(prefer_distinct_amc),
    )

if not rec_res or rec_res.get("recommended_df", pd.DataFrame()).empty:
    st.warning("No eligible schemes with disclosed holdings were found for the chosen categories and snapshot.")
    st.stop()

rec_df = rec_res["recommended_df"]
ov_analysis = rec_res.get("overlap_analysis", {})
baseline_cmp = rec_res.get("baseline_comparison", {})
swapped_df = rec_res.get("swapped_out_df", pd.DataFrame())
summ = ov_analysis.get("summary", {})

# ─────────────────────────────────────────────────────────────────────────────
# Executive KPI Strip
# ─────────────────────────────────────────────────────────────────────────────
st.write("")
k1, k2, k3, k4, k5 = st.columns(5)

avg_ov_val = summ.get("avg_pairwise_overlap_pct", 0.0)
max_ov_val = summ.get("max_pairwise_overlap_pct", 0.0)
div_score_val = summ.get("diversification_score", 100.0)
div_rating = summ.get("diversification_rating", "🟢 High Diversification")
unique_stocks_cnt = summ.get("total_unique_stocks", int(rec_df["holdings_count"].sum()))

kpis = [
    (str(len(rec_df)), "Recommended Schemes", f"{rec_df['category'].nunique()} categories · {rec_df['amc'].nunique()} AMCs"),
    (f"{div_score_val:.1f}", "Diversification Score", div_rating),
    (f"{avg_ov_val:.1f}%", "Avg Pairwise Overlap", f"Max pair: {max_ov_val:.1f}%"),
    (str(unique_stocks_cnt), "Unique Stocks Covered", f"Common to all: {summ.get('common_all_count', 0)}"),
    (f"{rec_df['composite_score'].mean():.1f}", "Avg Funnel Score", "0–100 institutional rank"),
]
for col, (val, lbl, sub) in zip([k1, k2, k3, k4, k5], kpis):
    col.markdown(
        f'<div class="kpi-card"><div class="kpi-val">{val}</div><div class="kpi-lbl">{lbl}</div><div class="kpi-sub">{sub}</div></div>',
        unsafe_allow_html=True,
    )

st.write("")

# Impact Banner comparing against Naive Top-Score Baseline
if len(rec_df) >= 2:
    avg_red = baseline_cmp.get("avg_overlap_reduction_pp", 0.0)
    max_red = baseline_cmp.get("max_overlap_reduction_pp", 0.0)
    base_avg = baseline_cmp.get("baseline_avg_overlap_pct", avg_ov_val)
    base_max = baseline_cmp.get("baseline_max_overlap_pct", max_ov_val)
    if avg_red > 0.1 or max_red > 0.1:
        st.success(
            f"🎯 **Diversification Gain vs. Naive Top-Score Picks:** "
            f"Average pairwise overlap reduced from **{base_avg:.1f}% → {avg_ov_val:.1f}%** "
            f"(`-{avg_red:.1f} pp`), and worst-pair overlap reduced from **{base_max:.1f}% → {max_ov_val:.1f}%** "
            f"(`-{max_red:.1f} pp`)."
        )
    else:
        st.info(
            f"✅ **Naturally Diversified:** The top-ranked funnel schemes across your selected categories already achieve "
            f"**{avg_ov_val:.1f}%** average pairwise overlap (max **{max_ov_val:.1f}%**)."
        )

# ─────────────────────────────────────────────────────────────────────────────
# Recommended Schemes Table
# ─────────────────────────────────────────────────────────────────────────────
st.markdown('<div class="section-hdr">🏆 Recommended Top Diversified Schemes</div>', unsafe_allow_html=True)

disp_cols = [
    "category",
    "scheme_name",
    "amc",
    "category_rank",
    "composite_score",
    "aum_cr",
    "ter_pct",
    "final_avg_overlap_pct",
    "final_max_overlap_pct",
    "holdings_count",
    "unique_stocks_added",
    "selection_note",
]
rec_disp = rec_df[disp_cols].copy()

st.dataframe(
    rec_disp,
    width="stretch",
    hide_index=True,
    column_config={
        "category": st.column_config.TextColumn("SEBI Category"),
        "scheme_name": st.column_config.TextColumn("Recommended Scheme"),
        "amc": st.column_config.TextColumn("AMC"),
        "category_rank": st.column_config.NumberColumn("Cat Rank", format="#%d"),
        "composite_score": st.column_config.ProgressColumn(
            "Funnel Score", format="%.1f", min_value=0, max_value=100
        ),
        "aum_cr": st.column_config.NumberColumn("AUM (₹ Cr)", format="₹%,.0f"),
        "ter_pct": st.column_config.NumberColumn("TER %", format="%.2f%%"),
        "final_avg_overlap_pct": st.column_config.NumberColumn("Avg Overlap %", format="%.1f%%"),
        "final_max_overlap_pct": st.column_config.NumberColumn("Max Overlap %", format="%.1f%%"),
        "holdings_count": st.column_config.NumberColumn("Stocks", format="%d"),
        "unique_stocks_added": st.column_config.NumberColumn("New Unique Stocks", format="+%d"),
        "selection_note": st.column_config.TextColumn("Selection Rationale"),
    },
)

dl_c1, link_c2, _ = st.columns([1.6, 1.6, 1.8])
with dl_c1:
    st.download_button(
        label="📥 Download Diversified Picks (CSV)",
        data=rec_disp.to_csv(index=False),
        file_name=f"investiq_diversified_mf_picks_{selected_snapshot}.csv",
        mime="text/csv",
        type="primary",
        width="stretch",
    )
with link_c2:
    st.page_link(
        "pages/5_MF_Holding_Pattern.py",
        label="Open Custom Scheme Overlap Analyzer",
        icon="🔀",
    )

st.write("")

# ─────────────────────────────────────────────────────────────────────────────
# Verification Tabs
# ─────────────────────────────────────────────────────────────────────────────
tab_matrix, tab_exposure, tab_audit = st.tabs([
    "🔥 Pairwise Overlap Matrix & Proof",
    "🧩 Combined Portfolio Exposure",
    "🔍 Optimization Audit (Swapped-Out Funds)",
])

with tab_matrix:
    if len(rec_df) < 2 or not ov_analysis:
        st.info("Select at least 2 total schemes (2+ categories or 2+ schemes per category) to view the pairwise overlap matrix.")
    else:
        pairwise_long_df = ov_analysis["pairwise_long_df"]
        pairwise_summary_df = ov_analysis["pairwise_summary_df"]

        m_col1, m_col2 = st.columns([1.25, 1.75])
        with m_col1:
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
                tooltip=["Scheme A:N", "Scheme B:N", alt.Tooltip("Overlap %:Q", format=".2f")],
            )
            txt = base_hm.mark_text(fontWeight="bold", fontSize=12).encode(
                text=alt.Text("Overlap %:Q", format=".1f"),
                color=alt.condition(
                    alt.datum["Overlap %"] > 55,
                    alt.value("#ffffff"),
                    alt.value("#0f172a"),
                ),
            )
            hm_h = max(280, min(520, len(rec_df) * 56 + 90))
            st.altair_chart((rects + txt).properties(height=hm_h), width="stretch")

        with m_col2:
            st.markdown("**Pairwise Overlap Breakdown:**")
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

            # Side-by-side Naive vs Optimized summary
            st.markdown("**Optimized Basket vs. Naive Top-1 by Score:**")
            cmp_df = pd.DataFrame(
                [
                    {
                        "Portfolio Strategy": "Naive Top-Score Picks (No Overlap Filter)",
                        "Avg Pairwise Overlap %": baseline_cmp.get("baseline_avg_overlap_pct", 0.0),
                        "Max Pairwise Overlap %": baseline_cmp.get("baseline_max_overlap_pct", 0.0),
                        "Unique Stocks": baseline_cmp.get("baseline_unique_stocks", 0),
                    },
                    {
                        "Portfolio Strategy": "Diversified Recommended Basket",
                        "Avg Pairwise Overlap %": baseline_cmp.get("optimized_avg_overlap_pct", 0.0),
                        "Max Pairwise Overlap %": baseline_cmp.get("optimized_max_overlap_pct", 0.0),
                        "Unique Stocks": baseline_cmp.get("optimized_unique_stocks", 0),
                    },
                ]
            )
            st.dataframe(
                cmp_df,
                width="stretch",
                hide_index=True,
                column_config={
                    "Avg Pairwise Overlap %": st.column_config.NumberColumn("Avg Overlap %", format="%.1f%%"),
                    "Max Pairwise Overlap %": st.column_config.NumberColumn("Max Overlap %", format="%.1f%%"),
                },
            )

with tab_exposure:
    stocks_df = ov_analysis.get("stocks_df", pd.DataFrame())
    sector_pivot_df = ov_analysis.get("sector_pivot_df", pd.DataFrame())
    scheme_wt_cols = ov_analysis.get("scheme_weight_cols", [])

    if stocks_df.empty:
        st.info("Select at least 2 schemes to inspect combined stock & sector exposure.")
    else:
        exp_c1, exp_c2 = st.columns([1.4, 1.0])
        with exp_c1:
            st.markdown("#### 🏭 Combined Sector Exposure (Top 10 Sectors)")
            if not sector_pivot_df.empty:
                top_sec = sector_pivot_df.head(10).copy()
                sec_chart = (
                    alt.Chart(top_sec)
                    .mark_bar(cornerRadiusTopRight=4, cornerRadiusBottomRight=4, color="#6366f1")
                    .encode(
                        y=alt.Y("Sector:N", sort="-x", title="Sector"),
                        x=alt.X("Avg Weight %:Q", title="Avg Basket Weight (%)"),
                        tooltip=["Sector:N", alt.Tooltip("Avg Weight %:Q", format=".2f")],
                    )
                    .properties(height=320)
                )
                st.altair_chart(sec_chart, width="stretch")

        with exp_c2:
            st.markdown("#### 🎯 SEBI Market Cap Tier Split")
            tier_agg = (
                stocks_df.groupby("Market Cap Tier", as_index=False)
                .agg({"Avg Weight %": "sum", "Ticker": "count"})
                .rename(columns={"Ticker": "Stock Count"})
            )
            tier_chart = (
                alt.Chart(tier_agg)
                .mark_arc(innerRadius=45, outerRadius=95)
                .encode(
                    theta=alt.Theta("Avg Weight %:Q"),
                    color=alt.Color(
                        "Market Cap Tier:N",
                        scale=alt.Scale(
                            domain=["Large Cap", "Mid Cap", "Small Cap", "ETF"],
                            range=["#2563eb", "#10b981", "#f59e0b", "#8b5cf6"],
                        ),
                        legend=alt.Legend(title="SEBI Tier", orient="bottom"),
                    ),
                    tooltip=[
                        "Market Cap Tier:N",
                        alt.Tooltip("Avg Weight %:Q", format=".2f", title="Avg Weight %"),
                        "Stock Count:Q",
                    ],
                )
                .properties(height=320)
            )
            st.altair_chart(tier_chart, width="stretch")

        st.divider()
        shared_only = stocks_df[stocks_df["Held By Count"] >= 2]
        st.markdown(f"#### 📋 Remaining Overlapping Stocks Across Basket ({len(shared_only)} stocks held by ≥2 schemes)")
        if shared_only.empty:
            st.success("🎉 Zero overlapping stocks across the recommended schemes!")
        else:
            show_cols = [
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
            st.dataframe(shared_only[show_cols], width="stretch", hide_index=True, column_config=col_cfg)

with tab_audit:
    st.markdown("#### 🔍 Higher-Ranked Candidates Skipped for Better Diversification")
    st.caption(
        "Whenever a #1-ranked scheme in a category had excessive stock overlap with an already-selected category (or repeated the same AMC), "
        "the optimizer promoted a lower-overlap alternative. Every swap is logged below."
    )
    if swapped_df.empty:
        st.success("✅ No swaps were required — the highest-ranked funnel picks already satisfied your overlap & AMC constraints.")
    else:
        st.dataframe(
            swapped_df,
            width="stretch",
            hide_index=True,
            column_config={
                "Skipped Rank": st.column_config.NumberColumn("Skipped Rank", format="#%d"),
                "Skipped Score": st.column_config.NumberColumn("Skipped Score", format="%.1f"),
                "Skipped Max Overlap %": st.column_config.NumberColumn("Skipped Overlap %", format="%.1f%%"),
                "Selected Max Overlap %": st.column_config.NumberColumn("Selected Overlap %", format="%.1f%%"),
            },
        )
