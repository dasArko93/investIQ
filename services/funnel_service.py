import json
import math
from copy import deepcopy
from typing import Any, Dict, List, Tuple

import numpy as np
import pandas as pd

from database.repositories.metadata_repository import MetadataRepository
from services.diversification_benchmark_service import (
    DiversificationBenchmarkService,
    GOLD_HEDGE_TICKERS,
    NIFTY_INDEX_TICKERS,
)
from services.health_service import HealthService


FUNNEL_CONFIG_KEY = "SECTOR_FUNNEL_CONFIG_JSON"
FUNNEL_QUAL_KEY = "SECTOR_FUNNEL_QUAL_OVERRIDES_JSON"

DEFAULT_FUNNEL_CONFIG: Dict[str, Any] = {
    # Stage 3 Quantitative & Qualitative Gate Thresholds
    "min_roce": 15.0,
    "max_de": 0.5,
    "exempt_financials_de": True,
    "require_positive_fcf": True,
    "min_moat_roe_5y": 15.0,
    "min_moat_npm_5y": 10.0,
    "min_moat_rev_growth": 10.0,
    "min_moat_fund_score": 55.0,
    "min_gov_eq_rank": 50.0,
    "min_gov_quality": 35.5,
    "max_peg": 1.5,
    "require_pe_below_sector": True,
    # Stage 4 Position Sizing Bands (% of total portfolio per stock)
    "large_cap_min": 3.0,
    "large_cap_max": 6.0,
    "mid_cap_min": 1.5,
    "mid_cap_max": 3.0,
    "small_cap_min": 1.0,
    "small_cap_max": 2.0,
    # Live Risk Guardrails
    "rebalance_drift_pct": 20.0,
    "small_cap_max_stock_pct": 2.0,
    "sector_cap_override": 0.0,  # 0.0 => auto-sync to max benchmark sector weight (e.g., 30%)
}


def is_passive_or_hedge_category(row: Dict[str, Any]) -> Tuple[bool, str]:
    """Identify whether a benchmark row is an Index ETF, Gold/Hedge ETF, or Direct Equity sector."""
    cat_l = str(row.get("category", "")).lower()
    hedge_w = float(row.get("hedge", 0.0) or 0.0)
    l_w = float(row.get("large_cap", 0.0) or 0.0)
    m_w = float(row.get("mid_cap", 0.0) or 0.0)
    s_w = float(row.get("small_cap", 0.0) or 0.0)

    if hedge_w > 0 and (l_w + m_w + s_w) == 0:
        return True, "Gold / Hedge"
    if any(k in cat_l for k in ("gold", "silver", "commodity", "hedge", "debt", "liquid", "gilt")):
        return True, "Gold / Hedge"
    if any(k in cat_l for k in ("nifty", "bees", "etf", "index", "sensex", "passive")):
        return True, "Index ETF"
    return False, "Direct Equity"


def classify_sleeve(category: str, row: Dict[str, Any] | None = None) -> str:
    """Assign each benchmark category to a strategic sleeve matching the funnel framework."""
    if row is not None:
        is_ph, kind = is_passive_or_hedge_category(row)
        if is_ph:
            return "Passive / Commodity"
    cat_l = str(category or "").lower()
    if any(k in cat_l for k in ("nifty", "gold", "bees", "etf", "index", "hedge", "commodity")):
        return "Passive / Commodity"
    if any(k in cat_l for k in ("financial", "bank", "pharma", "health", "staple", "fmcg", "utility")):
        return "Defensive Sleeve"
    if any(k in cat_l for k in ("industrial", "material", "auto", "cement", "metal", "real estate", "discretionary")):
        return "Cyclical Sleeve"
    if any(k in cat_l for k in ("energy", "comm", "telecom", "it", "tech", "digital", "software")):
        return "Growth Sleeve"
    return "Custom Sleeve"


class FunnelService:
    """Dynamic engine backing the 4-stage Sector to Stock Funnel page."""

    # ─────────────────────────────────────────────────────────────────────────
    # Config & Qualitative Override Persistence
    # ─────────────────────────────────────────────────────────────────────────
    @staticmethod
    def get_config() -> Dict[str, Any]:
        cfg = deepcopy(DEFAULT_FUNNEL_CONFIG)
        raw = MetadataRepository.get(FUNNEL_CONFIG_KEY)
        if raw:
            try:
                stored = json.loads(raw)
                if isinstance(stored, dict):
                    for k, v in stored.items():
                        if k in cfg:
                            cfg[k] = v
            except Exception:
                pass
        return cfg

    @staticmethod
    def save_config(cfg: Dict[str, Any]) -> None:
        merged = deepcopy(DEFAULT_FUNNEL_CONFIG)
        for k in merged:
            if k in cfg:
                merged[k] = cfg[k]
        MetadataRepository.set(FUNNEL_CONFIG_KEY, json.dumps(merged))

    @staticmethod
    def reset_config() -> Dict[str, Any]:
        defaults = deepcopy(DEFAULT_FUNNEL_CONFIG)
        MetadataRepository.set(FUNNEL_CONFIG_KEY, json.dumps(defaults))
        return defaults

    @staticmethod
    def get_qual_overrides() -> Dict[str, Dict[str, str]]:
        raw = MetadataRepository.get(FUNNEL_QUAL_KEY)
        if raw:
            try:
                data = json.loads(raw)
                if isinstance(data, dict):
                    return data
            except Exception:
                pass
        return {}

    @staticmethod
    def save_qual_overrides(overrides: Dict[str, Dict[str, str]]) -> None:
        MetadataRepository.set(FUNNEL_QUAL_KEY, json.dumps(overrides))

    # ─────────────────────────────────────────────────────────────────────────
    # Stages 1 & 2: Dynamic Ideal vs Current Overview & Stratification
    # ─────────────────────────────────────────────────────────────────────────
    @staticmethod
    def compute_funnel_overview(
        benchmark_rows: List[Dict[str, Any]],
        bench_analysis: Dict[str, Any],
        config: Dict[str, Any],
    ) -> Dict[str, Any]:
        comp_df = bench_analysis["comparison_df"]
        mapped_df = bench_analysis["mapped_holdings_df"]

        ideal_direct_eq = 0.0
        ideal_index_etf = 0.0
        ideal_gold_hedge = 0.0
        ideal_large_direct = 0.0
        ideal_large_etf = 0.0
        ideal_mid = 0.0
        ideal_small = 0.0
        passive_anchor_names = []
        mid_parts = []
        small_parts = []

        sleeve_map: Dict[str, str] = {}
        for r in benchmark_rows:
            cat = r["category"]
            l_w = float(r.get("large_cap", 0.0) or 0.0)
            m_w = float(r.get("mid_cap", 0.0) or 0.0)
            s_w = float(r.get("small_cap", 0.0) or 0.0)
            h_w = float(r.get("hedge", 0.0) or 0.0)
            row_tot = round(l_w + m_w + s_w + h_w, 2)

            sleeve_map[cat] = classify_sleeve(cat, r)
            is_ph, kind = is_passive_or_hedge_category(r)

            if kind == "Gold / Hedge":
                ideal_gold_hedge += row_tot
                passive_anchor_names.append(f"{cat} ({row_tot:.0f}%)")
            elif kind == "Index ETF":
                ideal_index_etf += row_tot
                ideal_large_etf += l_w
                passive_anchor_names.append(f"{cat} ({row_tot:.0f}%)")
            else:
                ideal_direct_eq += row_tot
                ideal_large_direct += l_w

            ideal_mid += m_w
            ideal_small += s_w
            if m_w > 0:
                mid_parts.append(f"{m_w:g}% {cat}")
            if s_w > 0:
                small_parts.append(f"{s_w:g}% {cat}")

        ideal_etf_gold = round(ideal_index_etf + ideal_gold_hedge, 2)
        ideal_total = round(ideal_direct_eq + ideal_etf_gold, 2)
        ideal_large_total = round(ideal_large_direct + ideal_large_etf, 2)

        # Compute current Direct Equity vs ETFs & Gold split
        cur_direct_eq = 0.0
        cur_etf_gold = 0.0
        cur_large_direct = 0.0
        cur_large_etf = 0.0
        cur_mid = 0.0
        cur_small = 0.0
        cur_hedge = 0.0

        bench_lookup = {r["category"]: r for r in benchmark_rows}
        if not comp_df.empty:
            for _, cr in comp_df.iterrows():
                cat = cr["Category / Sector"]
                cur_p = float(cr["Current %"])
                b_row = bench_lookup.get(cat)
                is_ph, kind = is_passive_or_hedge_category(b_row) if b_row else (False, "Direct Equity")
                if not b_row and any(k in str(cat).lower() for k in ("nifty", "gold", "bees", "etf")):
                    is_ph, kind = True, ("Gold / Hedge" if "gold" in str(cat).lower() else "Index ETF")

                if is_ph:
                    cur_etf_gold += cur_p
                    if kind == "Index ETF":
                        cur_large_etf += float(cr["Current L %"])
                    else:
                        cur_hedge += float(cr["Current Hedge %"]) + float(cr["Current L %"]) + float(cr["Current M %"]) + float(cr["Current S %"])
                else:
                    cur_direct_eq += cur_p
                    cur_large_direct += float(cr["Current L %"])
                cur_mid += float(cr["Current M %"])
                cur_small += float(cr["Current S %"])

        # Dynamic Stage 4 Target Stock Counts from weights & per-stock sizing bands
        def count_range(weight_pct: float, min_per_stock: float, max_per_stock: float) -> Tuple[int, int]:
            if weight_pct <= 0:
                return (0, 0)
            lo = max(1, int(math.ceil(weight_pct / max(max_per_stock, 0.5))))
            hi = max(lo, int(math.floor(weight_pct / max(min_per_stock, 0.5))))
            return (lo, hi)

        lc_range = count_range(ideal_large_direct, float(config["large_cap_min"]), float(config["large_cap_max"]))
        mc_range = count_range(ideal_mid, float(config["mid_cap_min"]), float(config["mid_cap_max"]))
        sc_range = count_range(ideal_small, float(config["small_cap_min"]), float(config["small_cap_max"]))
        passive_count = len(passive_anchor_names)

        target_min_holdings = lc_range[0] + mc_range[0] + sc_range[0] + passive_count
        target_max_holdings = lc_range[1] + mc_range[1] + sc_range[1] + passive_count

        # Current holdings count per bucket
        cur_lc_direct_cnt = 0
        cur_mc_cnt = 0
        cur_sc_cnt = 0
        cur_passive_cnt = 0
        if mapped_df is not None and not mapped_df.empty:
            for _, hr in mapped_df.iterrows():
                sec = str(hr["Security"]).upper().replace(".NS", "").strip()
                tier = hr["Cap Tier"]
                if sec in NIFTY_INDEX_TICKERS or sec in GOLD_HEDGE_TICKERS or tier == "Hedge" or "nifty" in sec.lower() or "gold" in sec.lower():
                    cur_passive_cnt += 1
                elif tier == "Large Cap":
                    cur_lc_direct_cnt += 1
                elif tier == "Mid Cap":
                    cur_mc_cnt += 1
                else:
                    cur_sc_cnt += 1

        # Enrich comparison_df with Sleeve column
        comp_enriched = comp_df.copy()
        if not comp_enriched.empty:
            comp_enriched["Sleeve"] = comp_enriched["Category / Sector"].apply(
                lambda c: sleeve_map.get(c, classify_sleeve(c))
            )

        return {
            "comparison_df": comp_enriched,
            "ideal_total_pct": ideal_total,
            "ideal_direct_equity_pct": round(ideal_direct_eq, 1),
            "ideal_etf_gold_pct": round(ideal_etf_gold, 1),
            "ideal_index_etf_pct": round(ideal_index_etf, 1),
            "ideal_gold_hedge_pct": round(ideal_gold_hedge, 1),
            "ideal_large_total_pct": round(ideal_large_total, 1),
            "ideal_large_direct_pct": round(ideal_large_direct, 1),
            "ideal_large_etf_pct": round(ideal_large_etf, 1),
            "ideal_mid_pct": round(ideal_mid, 1),
            "ideal_small_pct": round(ideal_small, 1),
            "current_direct_equity_pct": round(cur_direct_eq, 1),
            "current_etf_gold_pct": round(cur_etf_gold, 1),
            "current_large_direct_pct": round(cur_large_direct, 1),
            "current_large_etf_pct": round(cur_large_etf, 1),
            "current_large_total_pct": round(cur_large_direct + cur_large_etf, 1),
            "current_mid_pct": round(cur_mid, 1),
            "current_small_pct": round(cur_small, 1),
            "current_hedge_pct": round(cur_hedge, 1),
            "mid_cap_breakdown_text": ", ".join(mid_parts) if mid_parts else "None configured",
            "small_cap_breakdown_text": ", ".join(small_parts) if small_parts else "None configured",
            "passive_anchor_names": passive_anchor_names,
            "tier_targets": [
                {
                    "Tier": "Core Large Caps (Direct)",
                    "Ideal Weight %": round(ideal_large_direct, 1),
                    "Current Weight %": round(cur_large_direct, 1),
                    "Ideal Count": f"{lc_range[0]}–{lc_range[1]}" if lc_range[1] > 0 else "0",
                    "Ideal Min": lc_range[0],
                    "Ideal Max": lc_range[1],
                    "Current Count": cur_lc_direct_cnt,
                    "Per-Stock Band": f"{config['large_cap_min']:g}%–{config['large_cap_max']:g}%",
                },
                {
                    "Tier": "Growth Mid Caps",
                    "Ideal Weight %": round(ideal_mid, 1),
                    "Current Weight %": round(cur_mid, 1),
                    "Ideal Count": f"{mc_range[0]}–{mc_range[1]}" if mc_range[1] > 0 else "0",
                    "Ideal Min": mc_range[0],
                    "Ideal Max": mc_range[1],
                    "Current Count": cur_mc_cnt,
                    "Per-Stock Band": f"{config['mid_cap_min']:g}%–{config['mid_cap_max']:g}%",
                },
                {
                    "Tier": "Niche Small Caps",
                    "Ideal Weight %": round(ideal_small, 1),
                    "Current Weight %": round(cur_small, 1),
                    "Ideal Count": f"{sc_range[0]}–{sc_range[1]}" if sc_range[1] > 0 else "0",
                    "Ideal Min": sc_range[0],
                    "Ideal Max": sc_range[1],
                    "Current Count": cur_sc_cnt,
                    "Per-Stock Band": f"{config['small_cap_min']:g}%–{config['small_cap_max']:g}%",
                },
                {
                    "Tier": "Passive & Hedge Anchors",
                    "Ideal Weight %": round(ideal_etf_gold, 1),
                    "Current Weight %": round(cur_etf_gold, 1),
                    "Ideal Count": str(passive_count),
                    "Ideal Min": passive_count,
                    "Ideal Max": passive_count,
                    "Current Count": cur_passive_cnt,
                    "Per-Stock Band": " + ".join(passive_anchor_names) if passive_anchor_names else "None",
                },
            ],
            "target_min_holdings": target_min_holdings,
            "target_max_holdings": target_max_holdings,
            "current_total_holdings": int(len(mapped_df)) if mapped_df is not None else 0,
        }

    @staticmethod
    def build_sector_cap_matrix(comparison_df: pd.DataFrame) -> Dict[str, Any]:
        """Return Current, Target, Gap matrices and formatted display annotations for Sector x Cap Tier heatmap."""
        if comparison_df.empty:
            return {"categories": [], "tiers": [], "gap_z": [], "text": []}

        tiers = ["Large Cap (L)", "Mid Cap (M)", "Small Cap (S)", "Hedge / Gold"]
        categories = comparison_df["Category / Sector"].tolist()
        gap_z = []
        text = []

        for _, r in comparison_df.iterrows():
            pairs = [
                (float(r["Current L %"]), float(r["Target L %"])),
                (float(r["Current M %"]), float(r["Target M %"])),
                (float(r["Current S %"]), float(r["Target S %"])),
                (float(r["Current Hedge %"]), float(r["Target Hedge %"])),
            ]
            row_z = []
            row_txt = []
            for cur, tgt in pairs:
                diff = round(cur - tgt, 1)
                row_z.append(diff)
                if cur == 0 and tgt == 0:
                    row_txt.append("—")
                else:
                    row_txt.append(f"{cur:.1f}% / {tgt:.1f}%<br>({diff:+.1f}%)")
            gap_z.append(row_z)
            text.append(row_txt)

        return {"categories": categories, "tiers": tiers, "gap_z": gap_z, "text": text}

    # ─────────────────────────────────────────────────────────────────────────
    # Stage 3: Quantitative & Qualitative 4-Gate Evaluator (Holdings + Universe)
    # ─────────────────────────────────────────────────────────────────────────
    @staticmethod
    def _is_financial_category(cat: str, sub_sector: str = "") -> bool:
        txt = f"{cat} {sub_sector}".lower()
        return any(k in txt for k in ("financial", "bank", "nbfc", "insurance", "finance", "brokerage"))

    @staticmethod
    def evaluate_holdings_gates(
        merged_df: pd.DataFrame,
        mapped_holdings_df: pd.DataFrame,
        config: Dict[str, Any],
        qual_overrides: Dict[str, Dict[str, str]] | None = None,
    ) -> pd.DataFrame:
        """Audit every held security against the 4 Stage-3 gates."""
        if mapped_holdings_df is None or mapped_holdings_df.empty:
            return pd.DataFrame()

        overrides = qual_overrides if qual_overrides is not None else FunnelService.get_qual_overrides()
        univ_lookup = {}
        if merged_df is not None and not merged_df.empty:
            for _, row in merged_df.iterrows():
                univ_lookup[str(row["Security"]).upper().strip()] = row

        audit_rows = []
        for _, hr in mapped_holdings_df.iterrows():
            sec = str(hr["Security"]).strip()
            sec_key = sec.upper()
            cat = hr["Benchmark Category"]
            cap_tier = hr["Cap Tier"]
            weight_pct = float(hr["Portfolio Weight %"])
            val_rs = float(hr["Current Value (₹)"])

            # Exempt Passive ETFs / Gold Hedges from stock-specific fundamental filters
            is_etf = (
                sec_key in NIFTY_INDEX_TICKERS
                or sec_key in GOLD_HEDGE_TICKERS
                or cap_tier == "Hedge"
                or "bees" in sec_key.lower()
                or "etf" in sec_key.lower()
            )
            if is_etf:
                audit_rows.append({
                    "Security": sec,
                    "Benchmark Category": cat,
                    "Cap Tier": cap_tier,
                    "Weight %": weight_pct,
                    "Current Value (₹)": val_rs,
                    "Financial Health": "🛡️ Anchor",
                    "Competitive Moat": "🛡️ Anchor",
                    "Governance": "🛡️ Anchor",
                    "Valuation": "🛡️ Anchor",
                    "Gates Passed": 4,
                    "Status": "Passive / Hedge Anchor",
                    "ROCE %": np.nan,
                    "D/E": np.nan,
                    "FCF": np.nan,
                    "5Y ROE %": np.nan,
                    "P/E": np.nan,
                    "Sector P/E": np.nan,
                    "PEG": np.nan,
                    "Quality Score": np.nan,
                    "Notes": "Index / Macro Hedge Core",
                })
                continue

            u_row = univ_lookup.get(sec_key)
            if u_row is None or pd.isna(u_row.get("Ticker", np.nan)):
                audit_rows.append({
                    "Security": sec,
                    "Benchmark Category": cat,
                    "Cap Tier": cap_tier,
                    "Weight %": weight_pct,
                    "Current Value (₹)": val_rs,
                    "Financial Health": "⚠️ No Data",
                    "Competitive Moat": "⚠️ No Data",
                    "Governance": "⚠️ No Data",
                    "Valuation": "⚠️ No Data",
                    "Gates Passed": 0,
                    "Status": "Unmatched in Universe",
                    "ROCE %": np.nan,
                    "D/E": np.nan,
                    "FCF": np.nan,
                    "5Y ROE %": np.nan,
                    "P/E": np.nan,
                    "Sector P/E": np.nan,
                    "PEG": np.nan,
                    "Quality Score": np.nan,
                    "Notes": overrides.get(sec_key, {}).get("note", "Not found in Stock Universe CSV"),
                })
                continue

            roce = float(u_row.get("ROCE", 0.0) or 0.0)
            de = float(u_row.get("Debt to Equity", 0.0) or 0.0)
            fcf = float(u_row.get("Free Cash Flow", 0.0) or 0.0)
            cagr_5y = float(u_row.get("5Y CAGR", 0.0) or 0.0)
            rev_g_5y = float(u_row.get("5Y Historical Revenue Growth", 0.0) or 0.0)
            roe_5y = float(u_row.get("5Y Avg Return on Equity", 0.0) or u_row.get("Return on Equity", 0.0) or 0.0)
            npm_5y = float(u_row.get("5Y Avg Net Profit Margin", 0.0) or 0.0)
            fund_score = float(u_row.get("Fundamental Score", 0.0) or 0.0)
            eq_rank = float(u_row.get("Earnings Quality Rank", 0.0) or 0.0)
            q_score = float(u_row.get("QUALITY_SCORE", 0.0) or 0.0)
            alpha_v = float(u_row.get("Alpha", 0.0) or 0.0)
            sharpe_v = float(u_row.get("Sharpe Ratio", 0.0) or 0.0)
            pe = float(u_row.get("PE Ratio", 0.0) or 0.0)
            sec_pe = float(u_row.get("Sector PE", 0.0) or 0.0)
            peg_fwd = float(u_row.get("PEG Ratio (Forward)", 0.0) or 0.0)
            peg_hist = float(u_row.get("PEG Ratio (Historical)", 0.0) or 0.0)
            if peg_fwd > 0:
                peg = peg_fwd
            elif peg_hist > 0:
                peg = peg_hist
            else:
                g_proxy = max(cagr_5y, rev_g_5y)
                peg = round(pe / g_proxy, 2) if (pe > 0 and g_proxy > 0) else 0.0
            sub_sec = str(u_row.get("Sub-Sector", "") or "")

            is_fin = FunnelService._is_financial_category(cat, sub_sec)
            ov = overrides.get(sec_key, {})

            # Gate 1: Financial Health
            roce_ok = (roce >= float(config["min_roce"])) or (
                is_fin and (roe_5y >= float(config["min_roce"]) * 0.8 or roce >= float(config["min_roce"]) * 0.65 or cagr_5y >= 10.0)
            )
            de_ok = True if (is_fin and config.get("exempt_financials_de", True)) else (de <= float(config["max_de"]))
            fcf_ok = True if (not config.get("require_positive_fcf", True) or is_fin) else (fcf > 0)
            g1 = roce_ok and de_ok and fcf_ok

            # Gate 2: Competitive Moat (Quant proxy + smart fallback + optional manual override)
            moat_ov = ov.get("moat_override", "Auto")
            if moat_ov == "Pass":
                g2 = True
            elif moat_ov == "Fail":
                g2 = False
            else:
                has_rich_moat = (roe_5y > 0) or (npm_5y > 0) or (fund_score > 0)
                if has_rich_moat:
                    g2 = (
                        (roe_5y >= float(config["min_moat_roe_5y"]) and npm_5y >= float(config["min_moat_npm_5y"]))
                        or (fund_score >= float(config["min_moat_fund_score"]))
                    )
                else:
                    min_rev = float(config.get("min_moat_rev_growth", 10.0))
                    g2 = (rev_g_5y >= min_rev) and ((roce >= float(config["min_roce"]) + 3.0) or (cagr_5y >= 12.0))

            # Gate 3: Corporate Governance & Capital Allocation (Quant proxy + smart fallback + manual override)
            gov_ov = ov.get("gov_override", "Auto")
            if gov_ov == "Pass":
                g3 = True
            elif gov_ov == "Fail":
                g3 = False
            else:
                if eq_rank > 0:
                    g3 = (eq_rank >= float(config["min_gov_eq_rank"])) or (q_score >= float(config["min_gov_quality"]))
                else:
                    g3 = (q_score >= float(config["min_gov_quality"])) or ((alpha_v > 0) and (sharpe_v > 0))

            # Gate 4: Valuation Check
            peg_ok = (0 < peg <= float(config["max_peg"])) if peg > 0 else False
            pe_ok = (0 < pe <= sec_pe * 1.15) if (pe > 0 and sec_pe > 0) else False
            if config.get("require_pe_below_sector", True):
                g4 = peg_ok or pe_ok
            else:
                g4 = peg_ok or (0 < pe <= 35.0)

            passed = int(g1) + int(g2) + int(g3) + int(g4)
            status = "Pass (4/4)" if passed == 4 else ("Watch (3/4)" if passed == 3 else "Review (<=2/4)")

            audit_rows.append({
                "Security": sec,
                "Benchmark Category": cat,
                "Cap Tier": cap_tier,
                "Weight %": weight_pct,
                "Current Value (₹)": val_rs,
                "Financial Health": "✅ Pass" if g1 else "❌ Fail",
                "Competitive Moat": ("✅ Pass*" if moat_ov == "Pass" else ("❌ Fail*" if moat_ov == "Fail" else ("✅ Pass" if g2 else "❌ Fail"))),
                "Governance": ("✅ Pass*" if gov_ov == "Pass" else ("❌ Fail*" if gov_ov == "Fail" else ("✅ Pass" if g3 else "❌ Fail"))),
                "Valuation": "✅ Pass" if g4 else "❌ Fail",
                "Gates Passed": passed,
                "Status": status,
                "ROCE %": round(roce, 1),
                "D/E": round(de, 2),
                "FCF": round(fcf, 1),
                "5Y ROE %": round(roe_5y, 1),
                "P/E": round(pe, 1),
                "Sector P/E": round(sec_pe, 1),
                "PEG": round(peg, 2),
                "Quality Score": round(q_score, 1),
                "Notes": ov.get("note", "D/E exempt (Financials)" if (is_fin and config.get("exempt_financials_de", True)) else ""),
            })

        return pd.DataFrame(audit_rows)

    @staticmethod
    def evaluate_universe_funnel(
        universe_df: pd.DataFrame,
        benchmark_rows: List[Dict[str, Any]],
        config: Dict[str, Any],
    ) -> Dict[str, Any]:
        """Vectorized 4-stage filtering of the full Stock Universe to show funnel drop-off & gap-filler candidates."""
        if universe_df is None or universe_df.empty:
            return {"funnel_stages": [], "candidates_df": pd.DataFrame()}

        df = universe_df.copy()
        n0 = len(df)

        roce = pd.to_numeric(df.get("ROCE", 0), errors="coerce").fillna(0.0)
        de = pd.to_numeric(df.get("Debt to Equity", 0), errors="coerce").fillna(99.0)
        fcf = pd.to_numeric(df.get("Free Cash Flow", 0), errors="coerce").fillna(0.0)
        cagr_5y = pd.to_numeric(df.get("5Y CAGR", 0), errors="coerce").fillna(0.0)
        rev_g_5y = pd.to_numeric(df.get("5Y Historical Revenue Growth", 0), errors="coerce").fillna(0.0)
        roe_5y = pd.to_numeric(df.get("5Y Avg Return on Equity", df.get("Return on Equity", 0)), errors="coerce").fillna(0.0)
        npm_5y = pd.to_numeric(df.get("5Y Avg Net Profit Margin", 0), errors="coerce").fillna(0.0)
        fund_score = pd.to_numeric(df.get("Fundamental Score", 0), errors="coerce").fillna(0.0)
        eq_rank = pd.to_numeric(df.get("Earnings Quality Rank", 0), errors="coerce").fillna(0.0)
        q_score = pd.to_numeric(df.get("QUALITY_SCORE", 0), errors="coerce").fillna(0.0)
        alpha_v = pd.to_numeric(df.get("Alpha", 0), errors="coerce").fillna(0.0)
        sharpe_v = pd.to_numeric(df.get("Sharpe Ratio", 0), errors="coerce").fillna(0.0)
        pe = pd.to_numeric(df.get("PE Ratio", 0), errors="coerce").fillna(0.0)
        sec_pe = pd.to_numeric(df.get("Sector PE", 0), errors="coerce").fillna(0.0)
        peg_fwd = pd.to_numeric(df.get("PEG Ratio (Forward)", 0), errors="coerce").fillna(0.0)
        peg_hist = pd.to_numeric(df.get("PEG Ratio (Historical)", 0), errors="coerce").fillna(0.0)
        g_proxy = np.maximum(cagr_5y.to_numpy(), rev_g_5y.to_numpy())
        implied_peg = np.where((pe.to_numpy() > 0) & (g_proxy > 0), pe.to_numpy() / np.where(g_proxy > 0, g_proxy, 1.0), 0.0)
        peg = np.where(peg_fwd > 0, peg_fwd, np.where(peg_hist > 0, peg_hist, implied_peg))

        sub_sec_str = df.get("Sub-Sector", pd.Series("", index=df.index)).fillna("").astype(str).str.lower()
        is_fin = sub_sec_str.str.contains("bank|finance|financial|nbfc|insurance|brokerage", regex=True)

        # Gate 1: Financial Health
        roce_ok = (roce >= float(config["min_roce"])) | (
            is_fin & ((roe_5y >= float(config["min_roce"]) * 0.8) | (roce >= float(config["min_roce"]) * 0.65) | (cagr_5y >= 10.0))
        )
        if config.get("exempt_financials_de", True):
            de_ok = is_fin | (de <= float(config["max_de"]))
        else:
            de_ok = de <= float(config["max_de"])
        if config.get("require_positive_fcf", True):
            fcf_ok = is_fin | (fcf > 0)
        else:
            fcf_ok = pd.Series(True, index=df.index)
        m1 = roce_ok & de_ok & fcf_ok

        # Gate 2: Competitive Moat (uses 5Y ROE/NPM/Fundamental Score when present, else Revenue Growth + ROCE/CAGR compounding)
        has_rich_moat = (roe_5y > 0) | (npm_5y > 0) | (fund_score > 0)
        rich_moat_ok = (
            ((roe_5y >= float(config["min_moat_roe_5y"])) & (npm_5y >= float(config["min_moat_npm_5y"])))
            | (fund_score >= float(config["min_moat_fund_score"]))
        )
        min_rev = float(config.get("min_moat_rev_growth", 10.0))
        fallback_moat_ok = (rev_g_5y >= min_rev) & ((roce >= float(config["min_roce"]) + 3.0) | (cagr_5y >= 12.0))
        m2 = m1 & np.where(has_rich_moat, rich_moat_ok, fallback_moat_ok)

        # Gate 3: Corporate Governance & Capital Allocation
        has_eq_rank = eq_rank > 0
        gov_rich_ok = (eq_rank >= float(config["min_gov_eq_rank"])) | (q_score >= float(config["min_gov_quality"]))
        gov_fallback_ok = (q_score >= float(config["min_gov_quality"])) | ((alpha_v > 0) & (sharpe_v > 0))
        m3 = m2 & np.where(has_eq_rank, gov_rich_ok, gov_fallback_ok)

        # Gate 4: Valuation Check
        peg_ok = (peg > 0) & (peg <= float(config["max_peg"]))
        pe_ok = (pe > 0) & (sec_pe > 0) & (pe <= sec_pe * 1.15)
        if config.get("require_pe_below_sector", True):
            m4 = m3 & (peg_ok | pe_ok)
        else:
            m4 = m3 & (peg_ok | ((pe > 0) & (pe <= 35.0)))

        funnel_stages = [
            {"Stage": "Total Stock Universe", "Stocks": int(n0)},
            {"Stage": "Gate 1: Financial Health", "Stocks": int(m1.sum())},
            {"Stage": "Gate 2: Competitive Moat", "Stocks": int(m2.sum())},
            {"Stage": "Gate 3: Governance & Quality", "Stocks": int(m3.sum())},
            {"Stage": "Gate 4: Valuation Check", "Stocks": int(m4.sum())},
        ]

        candidates = df[m4].copy()
        if not candidates.empty:
            bench_cats = [r["category"] for r in benchmark_rows]
            mid_large_b, small_mid_b = DiversificationBenchmarkService._cap_boundaries(universe_df)
            cats = []
            tiers = []
            for _, r in candidates.iterrows():
                cat, tier = DiversificationBenchmarkService._classify_holding(
                    ticker=r.get("Ticker", ""),
                    sub_sector=r.get("Sub-Sector", ""),
                    broker_sector="",
                    asset_class="Equity",
                    market_cap=r.get("Market Cap", 0.0),
                    benchmark_categories=bench_cats,
                    mid_large_boundary=mid_large_b,
                    small_mid_boundary=small_mid_b,
                )
                cats.append(cat)
                tiers.append(tier)
            candidates["Benchmark Category"] = cats
            candidates["Cap Tier"] = tiers
            candidates = candidates.sort_values(by="QUALITY_SCORE", ascending=False)

        return {"funnel_stages": funnel_stages, "candidates_df": candidates}

    # ─────────────────────────────────────────────────────────────────────────
    # Stage 4: Position Sizing Audit & Smart Capital Deployment Simulator
    # ─────────────────────────────────────────────────────────────────────────
    @staticmethod
    def audit_position_sizing(
        mapped_holdings_df: pd.DataFrame,
        total_value: float,
        config: Dict[str, Any],
        benchmark_rows: List[Dict[str, Any]],
    ) -> pd.DataFrame:
        if mapped_holdings_df is None or mapped_holdings_df.empty:
            return pd.DataFrame()

        bench_target_map = {
            r["category"]: round(r["large_cap"] + r["mid_cap"] + r["small_cap"] + r["hedge"], 2)
            for r in benchmark_rows
        }

        rows = []
        for _, hr in mapped_holdings_df.iterrows():
            sec = str(hr["Security"]).strip()
            sec_u = sec.upper()
            cat = hr["Benchmark Category"]
            tier = hr["Cap Tier"]
            cur_w = float(hr["Portfolio Weight %"])
            cur_val = float(hr["Current Value (₹)"])

            is_anchor = (
                sec_u in NIFTY_INDEX_TICKERS
                or sec_u in GOLD_HEDGE_TICKERS
                or tier == "Hedge"
                or "bees" in sec_u.lower()
            )
            if is_anchor:
                tgt_w = bench_target_map.get(cat, 10.0)
                lo, hi = max(0.0, tgt_w - 2.0), tgt_w + 2.0
                band_lbl = f"~{tgt_w:.0f}% (Anchor)"
            elif tier == "Large Cap":
                lo, hi = float(config["large_cap_min"]), float(config["large_cap_max"])
                band_lbl = f"{lo:g}%–{hi:g}%"
            elif tier == "Mid Cap":
                lo, hi = float(config["mid_cap_min"]), float(config["mid_cap_max"])
                band_lbl = f"{lo:g}%–{hi:g}%"
            else:
                lo, hi = float(config["small_cap_min"]), float(config["small_cap_max"])
                band_lbl = f"{lo:g}%–{hi:g}%"

            if cur_w > hi + 0.05:
                status = "🔴 Oversized"
                action_rs = (hi - cur_w) / 100.0 * total_value  # negative = Trim
            elif cur_w < lo - 0.05:
                status = "🟡 Undersized"
                action_rs = (lo - cur_w) / 100.0 * total_value  # positive = Add
            else:
                status = "✅ Optimal"
                action_rs = 0.0

            rows.append({
                "Security": sec,
                "Benchmark Category": cat,
                "Cap Tier": "Anchor / ETF" if is_anchor else tier,
                "Current Value (₹)": round(cur_val, 0),
                "Current Weight %": round(cur_w, 2),
                "Ideal Weight Band": band_lbl,
                "Sizing Status": status,
                "Action to Band (₹)": round(action_rs, 0),
            })

        return pd.DataFrame(rows).sort_values("Current Weight %", ascending=False)

    @staticmethod
    def simulate_fresh_cash_deployment(
        bench_analysis: Dict[str, Any],
        benchmark_rows: List[Dict[str, Any]],
        fresh_cash: float,
        holdings_df: pd.DataFrame,
        avg_quality: float,
        sector_count: int,
    ) -> Dict[str, Any]:
        """Compute optimal buy-only allocation of fresh_cash to move portfolio closest to Ideal Benchmark."""
        comp_df = bench_analysis["comparison_df"]
        total_cur = float(bench_analysis["total_portfolio_value"])
        if comp_df.empty or fresh_cash <= 0:
            return {"plan_df": pd.DataFrame(), "new_alignment": bench_analysis["alignment_score"], "new_health": 0.0}

        new_total = total_cur + fresh_cash
        # Compute positive deficit (Target Value at new_total - Current Value) for every benchmark category
        deficits = []
        for _, r in comp_df.iterrows():
            tgt_p = float(r["Target %"])
            cur_v = float(r["Current Value (₹)"])
            tgt_v_new = new_total * (tgt_p / 100.0)
            deficit = max(0.0, tgt_v_new - cur_v)
            deficits.append({
                "Category / Sector": r["Category / Sector"],
                "Target %": tgt_p,
                "Current Value (₹)": cur_v,
                "Current %": float(r["Current %"]),
                "Deficit (₹)": deficit,
                "Target L %": float(r["Target L %"]),
                "Target M %": float(r["Target M %"]),
                "Target S %": float(r["Target S %"]),
                "Target Hedge %": float(r["Target Hedge %"]),
                "Current L %": float(r["Current L %"]),
                "Current M %": float(r["Current M %"]),
                "Current S %": float(r["Current S %"]),
                "Current Hedge %": float(r["Current Hedge %"]),
            })

        tot_deficit = sum(d["Deficit (₹)"] for d in deficits)
        plan_rows = []
        abs_diff_sum = 0.0
        new_l_sum = 0.0
        new_m_sum = 0.0
        new_s_sum = 0.0
        new_h_sum = 0.0

        for d in deficits:
            if tot_deficit > 0:
                alloc = fresh_cash * (d["Deficit (₹)"] / tot_deficit)
            else:
                alloc = fresh_cash * (d["Target %"] / 100.0)
            post_val = d["Current Value (₹)"] + alloc
            post_pct = (post_val / new_total * 100.0) if new_total > 0 else 0.0
            abs_diff_sum += abs(post_pct - d["Target %"])

            # Distribute deployed cash into L/M/S/Hedge according to category's cap-tier deficits
            cur_l_v = total_cur * d["Current L %"] / 100.0
            cur_m_v = total_cur * d["Current M %"] / 100.0
            cur_s_v = total_cur * d["Current S %"] / 100.0
            cur_h_v = total_cur * d["Current Hedge %"] / 100.0

            sub_defs = [
                max(0.0, new_total * d["Target L %"] / 100.0 - cur_l_v),
                max(0.0, new_total * d["Target M %"] / 100.0 - cur_m_v),
                max(0.0, new_total * d["Target S %"] / 100.0 - cur_s_v),
                max(0.0, new_total * d["Target Hedge %"] / 100.0 - cur_h_v),
            ]
            sd_tot = sum(sub_defs)
            if sd_tot > 0:
                al_l, al_m, al_s, al_h = [alloc * (x / sd_tot) for x in sub_defs]
            else:
                al_l, al_m, al_s, al_h = alloc, 0.0, 0.0, 0.0

            new_l_sum += (cur_l_v + al_l) / new_total * 100.0
            new_m_sum += (cur_m_v + al_m) / new_total * 100.0
            new_s_sum += (cur_s_v + al_s) / new_total * 100.0
            new_h_sum += (cur_h_v + al_h) / new_total * 100.0

            if alloc >= 1.0:
                focus_tier = max(
                    [("Large Cap", al_l), ("Mid Cap", al_m), ("Small Cap", al_s), ("Hedge / Gold", al_h)],
                    key=lambda x: x[1],
                )[0]
                plan_rows.append({
                    "Category / Sector": d["Category / Sector"],
                    "Deploy Amount (₹)": round(alloc, 0),
                    "Primary Cap Tier": focus_tier,
                    "Current %": round(d["Current %"], 1),
                    "Post-Deploy %": round(post_pct, 1),
                    "Target %": round(d["Target %"], 1),
                    "Remaining Gap %": round(post_pct - d["Target %"], 1),
                })

        # Compute Projected Alignment & Health
        new_sec_align = max(0.0, min(100.0, 100.0 - 0.5 * abs_diff_sum))
        t_l = sum(r["large_cap"] for r in benchmark_rows)
        t_m = sum(r["mid_cap"] for r in benchmark_rows)
        t_s = sum(r["small_cap"] for r in benchmark_rows)
        t_h = sum(r["hedge"] for r in benchmark_rows)
        cap_drift = 0.5 * (abs(new_l_sum - t_l) + abs(new_m_sum - t_m) + abs(new_s_sum - t_s) + abs(new_h_sum - t_h))
        new_cap_align = max(0.0, min(100.0, 100.0 - cap_drift))
        new_alignment = round(0.65 * new_sec_align + 0.35 * new_cap_align, 1)
        new_hedge_score = round(min(1.0, new_h_sum / t_h) * 10.0, 2) if t_h > 0 else 10.0

        new_health = HealthService.evaluate(
            holdings_df,
            avg_quality,
            sector_count,
            diversification_alignment=new_alignment,
            hedge_score=new_hedge_score,
        )

        plan_df = pd.DataFrame(plan_rows)
        if not plan_df.empty:
            plan_df = plan_df.sort_values("Deploy Amount (₹)", ascending=False)

        return {
            "plan_df": plan_df,
            "new_alignment": new_alignment,
            "new_health": new_health,
        }

    # ─────────────────────────────────────────────────────────────────────────
    # Live Guardrail Evaluator
    # ─────────────────────────────────────────────────────────────────────────
    @staticmethod
    def evaluate_guardrails(
        bench_analysis: Dict[str, Any],
        benchmark_rows: List[Dict[str, Any]],
        config: Dict[str, Any],
    ) -> Dict[str, Any]:
        comp_df = bench_analysis["comparison_df"]
        mapped_df = bench_analysis["mapped_holdings_df"]

        drift_limit = float(config.get("rebalance_drift_pct", 20.0))
        small_cap_limit = float(config.get("small_cap_max_stock_pct", 2.0))
        max_bench_sector = max(
            (round(r["large_cap"] + r["mid_cap"] + r["small_cap"] + r["hedge"], 2) for r in benchmark_rows),
            default=30.0,
        )
        max_bench_sector_name = max(
            benchmark_rows,
            key=lambda r: r["large_cap"] + r["mid_cap"] + r["small_cap"] + r["hedge"],
            default={"category": "Top Sector"},
        )["category"]
        sector_cap_limit = float(config.get("sector_cap_override", 0.0)) or max_bench_sector

        # 1. Rebalance Drift Breaches (±20% relative drift from target)
        drift_breaches = []
        if not comp_df.empty:
            for _, r in comp_df.iterrows():
                tgt = float(r["Target %"])
                cur = float(r["Current %"])
                if tgt > 0:
                    rel_drift = ((cur - tgt) / tgt) * 100.0
                    if abs(rel_drift) > drift_limit:
                        drift_breaches.append({
                            "Category": r["Category / Sector"],
                            "Current %": cur,
                            "Target %": tgt,
                            "Relative Drift %": round(rel_drift, 1),
                        })

        # 2. Small Cap Single-Stock Cap Breaches
        small_cap_breaches = []
        if mapped_df is not None and not mapped_df.empty:
            sc_df = mapped_df[mapped_df["Cap Tier"] == "Small Cap"]
            for _, r in sc_df.iterrows():
                w = float(r["Portfolio Weight %"])
                if w > small_cap_limit:
                    small_cap_breaches.append({
                        "Security": r["Security"],
                        "Weight %": w,
                        "Excess %": round(w - small_cap_limit, 2),
                    })

        # 3. Single-Sector Cap Breaches
        sector_cap_breaches = []
        if not comp_df.empty:
            for _, r in comp_df.iterrows():
                cur = float(r["Current %"])
                if cur > sector_cap_limit:
                    sector_cap_breaches.append({
                        "Category": r["Category / Sector"],
                        "Current %": cur,
                        "Excess %": round(cur - sector_cap_limit, 2),
                    })

        return {
            "drift_limit": drift_limit,
            "drift_breaches": drift_breaches,
            "small_cap_limit": small_cap_limit,
            "small_cap_breaches": small_cap_breaches,
            "sector_cap_limit": sector_cap_limit,
            "sector_cap_anchor_name": max_bench_sector_name,
            "sector_cap_breaches": sector_cap_breaches,
        }
