"""
Parameterized Deterministic Mutual Fund Screening Funnel (Top N Selector)
=========================================================================
Modular, deterministic screening pipeline that ingests a mutual fund scheme dataset
(DataFrame / CSV / SQLite query) and outputs the Top N schemes per SEBI category
using a 5-stage sequential elimination funnel (Gate 0 through Gate 4).
"""

from __future__ import annotations

import copy
from typing import Any

import numpy as np
import pandas as pd

# ---------------------------------------------------------------------------
# Canonical SEBI Categories & One-Liner Descriptions (23 Categories)
# ---------------------------------------------------------------------------
SEBI_CATEGORY_DESCRIPTIONS: dict[str, str] = {
    # Equity
    "Large-Cap": "Invests >=80% in the top 100 companies by market cap for steady, blue-chip growth.",
    "Mid-Cap": "Invests >=65% in companies ranked 101-250 by market cap, balancing growth potential with moderate-high volatility.",
    "Small-Cap": "Invests >=65% in companies ranked 251 and below for high long-term growth with higher volatility and liquidity risk.",
    "Large & Mid-Cap": "Invests at least 35% each in Large-Cap and Mid-Cap stocks for a blend of stability and growth.",
    "Flexi-Cap": "Invests >=65% in equities with full freedom to shift dynamically across Large, Mid, and Small-Cap stocks.",
    "Multi-Cap": "Invests >=75% in equities with a mandatory minimum of 25% each in Large-Cap, Mid-Cap, and Small-Cap stocks.",
    "ELSS": "Equity Linked Savings Scheme (>=80% equity) with a 3-year lock-in and tax deduction benefits under Section 80C.",
    "Value/Contra": "Follows a value or contrarian strategy (>=65% equity), buying undervalued or out-of-favor stocks for long-term re-rating.",
    "Focused": "Holds a concentrated portfolio of at most 30 high-conviction stocks (>=65% equity) across market caps.",
    "Sectoral/Thematic": "Invests >=80% in a single sector (e.g., IT, Pharma, Banking) or theme (e.g., Infra, PSU), carrying high concentration risk.",
    # Debt
    "Liquid": "Invests in debt and money-market instruments maturing within 91 days for high liquidity and minimal risk.",
    "Ultra-Short": "Invests in debt/money-market securities with a Macaulay duration of 3-6 months for short-term parking.",
    "Short-Duration": "Invests in debt/money-market instruments with a Macaulay duration of 1-3 years for moderate yield and low rate sensitivity.",
    "Corporate Bond": "Invests >=80% in highest-rated (AA+ and above) corporate bonds for relatively safe accrual income.",
    "Banking & PSU": "Invests >=80% in debt instruments issued by banks, public sector undertakings (PSUs), and public financial institutions.",
    "Gilt": "Invests >=80% in central and state government securities (zero credit risk, sensitive to interest rate movements).",
    "Dynamic Bond": "Actively adjusts portfolio duration across maturities based on the fund manager's interest rate outlook.",
    # Hybrid
    "Balanced Advantage": "Dynamically shifts allocation between equity and debt based on market valuations and models.",
    "Aggressive Hybrid": "Invests 65-80% in equities and 20-35% in debt for equity-oriented growth with a debt cushion.",
    "Multi-Asset": "Invests at least 10% each across a minimum of three asset classes (typically equity, debt, and gold).",
    "Arbitrage": "Captures low-risk price spreads between cash and futures markets (>=65% equity) with equity-like taxation.",
    "Equity Savings": "Combines equity, arbitrage, and debt (>=65% gross equity) for lower volatility and moderate returns.",
    # Passive
    "Index/ETF": "Passively replicates a target market index (e.g., Nifty 50, Sensex) with low expense ratios and minimal tracking error.",
}

CORE_EQUITY_CATEGORIES = {"Large-Cap", "Mid-Cap", "Small-Cap", "Large & Mid-Cap"}
DYNAMIC_EQUITY_CATEGORIES = {"Flexi-Cap", "Multi-Cap", "ELSS"}
SPECIALIZED_EQUITY_CATEGORIES = {"Value/Contra", "Focused", "Sectoral/Thematic"}
ALL_EQUITY_CATEGORIES = CORE_EQUITY_CATEGORIES | DYNAMIC_EQUITY_CATEGORIES | SPECIALIZED_EQUITY_CATEGORIES
DEBT_CATEGORIES = {
    "Liquid",
    "Ultra-Short",
    "Short-Duration",
    "Corporate Bond",
    "Banking & PSU",
    "Gilt",
    "Dynamic Bond",
}
DEBT_CREDIT_SAFE_CATEGORIES = {"Liquid", "Ultra-Short", "Corporate Bond", "Banking & PSU"}
HYBRID_CATEGORIES = {
    "Balanced Advantage",
    "Aggressive Hybrid",
    "Multi-Asset",
    "Arbitrage",
    "Equity Savings",
}
PASSIVE_CATEGORIES = {"Index/ETF"}

# ---------------------------------------------------------------------------
# Config-Driven Thresholds (FUNNEL_CONFIG)
# ---------------------------------------------------------------------------
FUNNEL_CONFIG: dict[str, Any] = {
    "default_top_n": 10,
    "category_top_n": {},  # Optional per-category overrides e.g. {"Flexi-Cap": 10, "Small-Cap": 5}
    "missing_value_policy": "fallback",  # "fallback" (neutral/skip optional gate) or "exclude"
    # Gate 0: Universal Hygiene
    "allowed_plan_types": ["Direct"],
    "min_aum_cr": 100.0,
    "exempt_new_passive_from_min_aum": False,
    "min_manager_tenure_years": 3.0,
    "team_process_min_scheme_age_years": 7.0,
    # Gate 1: Category-Specific Eligibility & Vintage
    "core_equity_min_age_years": 5.0,
    "mid_cap_min_age_years": 5.0,
    "small_cap_min_age_years": 5.0,
    "small_cap_max_aum_cr": 25000.0,
    "small_cap_max_liquidation_days_50pct": 30.0,
    "large_cap_closet_indexer_max_active_share_pct": 50.0,
    "large_cap_closet_indexer_min_ter_pct": 0.80,
    "dynamic_equity_min_age_years": 3.0,
    "dynamic_equity_young_min_manager_tenure_years": 3.0,
    "value_contra_min_age_years": 5.0,
    "focused_min_age_years": 5.0,
    "focused_max_top_10_concentration_pct": 65.0,
    "sectoral_thematic_min_age_years": 3.0,
    "debt_min_age_years": 3.0,
    "debt_min_aaa_sov_pct": 95.0,
    "hybrid_min_age_years": 3.0,
    "passive_min_age_years": 1.0,
    "passive_max_tracking_error_pct": 0.25,
    # Gate 2: Risk & Cost Pruning
    "equity_hybrid_max_downside_capture": 100.0,
    "debt_ter_max_percentile": 0.50,
    "passive_ter_max_percentile": 0.50,
    "passive_te_max_percentile": 0.50,
    # Gate 3: Composite Score Weights (metric -> (weight, higher_is_better))
    "score_weights": {
        "core_dynamic_elss": {
            "rolling_5y_outperf_pct": (0.35, True),
            "rolling_3y_outperf_pct": (0.25, True),
            "information_ratio": (0.20, True),
            "downside_capture_ratio": (0.20, False),
        },
        "Value/Contra": {
            "rolling_5y_outperf_pct": (0.35, True),
            "sortino_ratio": (0.25, True),
            "portfolio_pe_ratio": (0.20, False),
            "downside_capture_ratio": (0.20, False),
        },
        "Focused": {
            "sortino_ratio": (0.35, True),
            "rolling_5y_outperf_pct": (0.35, True),
            "downside_capture_ratio": (0.30, False),
        },
        "Sectoral/Thematic": {
            "information_ratio": (0.40, True),
            "rolling_3y_outperf_pct": (0.35, True),
            "ter_pct": (0.25, False),
        },
        "debt": {
            "ter_pct": (0.40, False),
            "ytm_pct": (0.30, True),
            "sharpe_ratio": (0.30, True),
        },
        "hybrid": {
            "sortino_ratio": (0.35, True),
            "rolling_3y_outperf_pct": (0.35, True),
            "downside_capture_ratio": (0.30, False),
        },
        "passive": {
            "tracking_error_pct": (0.50, False),
            "abs_tracking_difference_pct": (0.30, False),
            "ter_pct": (0.20, False),
        },
    },
    # Gate 4: Portfolio-Level Overlap Guardrail
    "max_pairwise_overlap_pct": 30.0,
}

# Legacy -> Canonical SEBI Category Mapping
_CATEGORY_ALIAS_MAP: dict[str, str] = {
    "large cap": "Large-Cap",
    "large-cap": "Large-Cap",
    "mid cap": "Mid-Cap",
    "mid-cap": "Mid-Cap",
    "small cap": "Small-Cap",
    "small-cap": "Small-Cap",
    "large & mid cap": "Large & Mid-Cap",
    "large & mid-cap": "Large & Mid-Cap",
    "large and mid cap": "Large & Mid-Cap",
    "flexi cap": "Flexi-Cap",
    "flexi-cap": "Flexi-Cap",
    "flexicap": "Flexi-Cap",
    "multi cap": "Multi-Cap",
    "multi-cap": "Multi-Cap",
    "multicap": "Multi-Cap",
    "elss": "ELSS",
    "value": "Value/Contra",
    "contra": "Value/Contra",
    "value/contra": "Value/Contra",
    "focused": "Focused",
    "sectoral/thematic": "Sectoral/Thematic",
    "thematic/sectoral": "Sectoral/Thematic",
    "liquid": "Liquid",
    "ultra-short": "Ultra-Short",
    "ultra short": "Ultra-Short",
    "short-duration": "Short-Duration",
    "short duration": "Short-Duration",
    "corporate bond": "Corporate Bond",
    "banking & psu": "Banking & PSU",
    "gilt": "Gilt",
    "dynamic bond": "Dynamic Bond",
    "balanced advantage": "Balanced Advantage",
    "aggressive hybrid": "Aggressive Hybrid",
    "multi-asset": "Multi-Asset",
    "multi asset": "Multi-Asset",
    "arbitrage": "Arbitrage",
    "equity savings": "Equity Savings",
    "index/etf": "Index/ETF",
    "index / etf": "Index/ETF",
    "index": "Index/ETF",
    "etf": "Index/ETF",
}


def normalize_sebi_category(category: Any, scheme_name: str = "") -> str:
    """Normalizes legacy/variant category labels into canonical SEBI categories."""
    raw = str(category or "").strip()
    low = raw.lower()
    if low in ("flexi/multi cap", "flexi/multi-cap"):
        sname = str(scheme_name or "").lower()
        if "value" in sname or "contra" in sname:
            return "Value/Contra"
        if "multi cap" in sname or "multicap" in sname or "multi-cap" in sname:
            return "Multi-Cap"
        return "Flexi-Cap"
    if low in _CATEGORY_ALIAS_MAP:
        return _CATEGORY_ALIAS_MAP[low]
    return raw or "Other"


def get_category_description(category: str) -> str:
    """Returns a concise one-liner SEBI description for a fund category."""
    canon = normalize_sebi_category(category)
    return SEBI_CATEGORY_DESCRIPTIONS.get(
        canon, "Mutual fund category tracked for institutional portfolio benchmarking."
    )


def _merge_config(
    top_n: int,
    category_top_n: dict[str, int] | None,
    config: dict | None,
) -> dict[str, Any]:
    cfg = copy.deepcopy(FUNNEL_CONFIG)
    if config:
        for k, v in config.items():
            if k == "score_weights" and isinstance(v, dict):
                cfg["score_weights"].update(v)
            elif k == "category_top_n" and isinstance(v, dict):
                cfg["category_top_n"].update(v)
            else:
                cfg[k] = v
    cfg["default_top_n"] = int(top_n)
    if category_top_n:
        for cat, n_val in category_top_n.items():
            cfg["category_top_n"][normalize_sebi_category(cat)] = int(n_val)
    return cfg


def _is_missing(val: Any) -> bool:
    if val is None:
        return True
    try:
        return bool(pd.isna(val))
    except Exception:
        return False


def _percentile_rank(series: pd.Series, higher_is_better: bool = True) -> pd.Series:
    """Computes deterministic 0..100 percentile rank within a category."""
    valid = pd.to_numeric(series, errors="coerce")
    if valid.notna().sum() == 0:
        return pd.Series(50.0, index=series.index)
    if valid.notna().sum() == 1:
        return valid.notna().map(lambda ok: 100.0 if ok else 50.0)
    ranks = valid.rank(pct=True, ascending=higher_is_better, method="average") * 100.0
    return ranks.fillna(50.0)


def _compute_pairwise_overlap(weights_a: dict[str, float], weights_b: dict[str, float]) -> float:
    """Computes portfolio overlap % = sum(min(w_a, w_b)) across shared stock ISINs."""
    if not weights_a or not weights_b:
        return 0.0
    common = weights_a.keys() & weights_b.keys()
    return float(sum(min(weights_a[k], weights_b[k]) for k in common))


def _build_holdings_map(holdings_df: pd.DataFrame | None) -> dict[str, dict[str, float]]:
    """Builds {scheme_code: {stock_isin: weight_pct}} from long or wide holdings_df."""
    if holdings_df is None or holdings_df.empty:
        return {}

    cols_lower = {c.lower(): c for c in holdings_df.columns}
    if "scheme_code" in cols_lower and ("stock_isin" in cols_lower or "isin" in cols_lower):
        sc_col = cols_lower["scheme_code"]
        isin_col = cols_lower.get("stock_isin", cols_lower.get("isin"))
        wt_col = cols_lower.get("weight_pct", cols_lower.get("weight"))
        if not wt_col:
            return {}
        hmap: dict[str, dict[str, float]] = {}
        for _, r in holdings_df.iterrows():
            sc = str(r[sc_col])
            isin = str(r[isin_col])
            wt = float(r[wt_col] or 0.0)
            if wt > 0:
                hmap.setdefault(sc, {})[isin] = hmap.get(sc, {}).get(isin, 0.0) + wt
        return hmap

    # Wide format: index = scheme_code, columns = stock_isin
    hmap = {}
    for sc, row in holdings_df.iterrows():
        sc_str = str(sc)
        hmap[sc_str] = {
            str(isin): float(val)
            for isin, val in row.items()
            if not _is_missing(val) and float(val) > 0
        }
    return hmap


def _score_category_group(group: pd.DataFrame, category: str, cfg: dict[str, Any]) -> pd.DataFrame:
    """Gate 3: Computes normalized 0-100 percentile ranks and weighted composite_score."""
    df = group.copy()
    weights_map = cfg["score_weights"]

    if category in (CORE_EQUITY_CATEGORIES | DYNAMIC_EQUITY_CATEGORIES):
        w_spec = weights_map["core_dynamic_elss"]
        # Fallback: rolling_5y_outperf_pct -> rolling_3y_outperf_pct if scheme_age_years < 5.0
        eff_5y = df["rolling_5y_outperf_pct"].copy() if "rolling_5y_outperf_pct" in df.columns else pd.Series(np.nan, index=df.index)
        r3y = df["rolling_3y_outperf_pct"] if "rolling_3y_outperf_pct" in df.columns else pd.Series(np.nan, index=df.index)
        age = pd.to_numeric(df["scheme_age_years"], errors="coerce") if "scheme_age_years" in df.columns else pd.Series(np.nan, index=df.index)
        use_3y_mask = (age < 5.0) | eff_5y.isna()
        eff_5y = eff_5y.where(~use_3y_mask, r3y)
        df["_eff_rolling_5y"] = eff_5y
        metric_cols = {
            "_eff_rolling_5y": w_spec["rolling_5y_outperf_pct"],
            "rolling_3y_outperf_pct": w_spec["rolling_3y_outperf_pct"],
            "information_ratio": w_spec["information_ratio"],
            "downside_capture_ratio": w_spec["downside_capture_ratio"],
        }
    elif category in SPECIALIZED_EQUITY_CATEGORIES:
        metric_cols = weights_map[category]
    elif category in DEBT_CATEGORIES:
        metric_cols = weights_map["debt"]
    elif category in HYBRID_CATEGORIES:
        metric_cols = weights_map["hybrid"]
    elif category in PASSIVE_CATEGORIES:
        td = pd.to_numeric(df["tracking_difference_pct"], errors="coerce").abs() if "tracking_difference_pct" in df.columns else pd.Series(np.nan, index=df.index)
        df["abs_tracking_difference_pct"] = td
        metric_cols = weights_map["passive"]
    else:
        # Fallback generic equity scoring
        metric_cols = weights_map["core_dynamic_elss"]

    composite = pd.Series(0.0, index=df.index)
    for col, (weight, higher_is_better) in metric_cols.items():
        if col in df.columns:
            pct_rank = _percentile_rank(df[col], higher_is_better=higher_is_better)
        else:
            pct_rank = pd.Series(50.0, index=df.index)
        composite += weight * pct_rank

    df["composite_score"] = composite.round(2)
    # Deterministic tie-breaking: composite_score desc, aum_cr desc, scheme_code asc
    df["_sort_aum"] = pd.to_numeric(df.get("aum_cr", 0.0), errors="coerce").fillna(0.0)
    df = df.sort_values(
        by=["composite_score", "_sort_aum", "scheme_code"],
        ascending=[False, False, True],
    ).drop(columns=["_sort_aum", "_eff_rolling_5y", "abs_tracking_difference_pct"], errors="ignore")
    df["category_rank"] = range(1, len(df) + 1)
    return df


def run_screening_funnel(
    schemes_df: pd.DataFrame,
    top_n: int = 10,
    category_top_n: dict[str, int] | None = None,
    holdings_df: pd.DataFrame | None = None,
    config: dict | None = None,
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """
    Executes the 5-stage deterministic mutual fund screening funnel (Gate 0 -> Gate 4).

    Parameters
    ----------
    schemes_df : pd.DataFrame
        Input mutual fund schemes dataset.
    top_n : int, default 10
        Global default Top N cutoff per SEBI category.
    category_top_n : dict[str, int] | None
        Optional per-category Top N overrides (e.g. {"Small-Cap": 5, "Liquid": 3}).
    holdings_df : pd.DataFrame | None
        Optional holdings matrix (long: scheme_code, stock_isin/isin, weight_pct; or wide)
        for Gate 4 pairwise stock overlap guardrail.
    config : dict | None
        Optional overrides for FUNNEL_CONFIG thresholds and weights.

    Returns
    -------
    tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]
        (top_n_df, funnel_audit_df, rejected_schemes_df)
    """
    cfg = _merge_config(top_n=top_n, category_top_n=category_top_n, config=config)

    if schemes_df is None or schemes_df.empty:
        return pd.DataFrame(), pd.DataFrame(), pd.DataFrame()

    df = schemes_df.copy()
    if "scheme_name" not in df.columns:
        df["scheme_name"] = df.get("scheme_code", "")
    if "amc_name" not in df.columns and "amc" in df.columns:
        df["amc_name"] = df["amc"]

    df["original_category"] = df["category"]
    df["category"] = [
        normalize_sebi_category(c, n) for c, n in zip(df["category"], df["scheme_name"])
    ]
    df["manager_transition_watch"] = False

    rejected_records: list[dict[str, Any]] = []
    audit_records: list[dict[str, Any]] = []
    top_n_frames: list[pd.DataFrame] = []

    holdings_map = _build_holdings_map(holdings_df)
    strict_nan = cfg.get("missing_value_policy", "fallback") == "exclude"

    def _reject(row: pd.Series, gate: str, reason: str):
        rec = row.to_dict()
        rec["rejected_gate"] = gate
        rec["rejection_reason"] = reason
        rejected_records.append(rec)

    # Process category-by-category for clean per-category audit & dynamic Top N
    for category, cat_df in df.groupby("category", sort=True):
        target_n = cfg["category_top_n"].get(category, cfg["default_top_n"])
        n_input = len(cat_df)

        # ── GATE 0: Universal Hygiene Gate ───────────────────────────────────
        g0_pass_idx = []
        watch_flags: dict[Any, bool] = {}
        for idx, row in cat_df.iterrows():
            plan = str(row.get("plan_type", "Direct") or "").strip()
            aum = row.get("aum_cr")
            mgr_ten = row.get("manager_tenure_years")
            age = row.get("scheme_age_years")
            team_proc = bool(row.get("team_managed_process", False)) if not _is_missing(row.get("team_managed_process")) else False

            if plan not in cfg["allowed_plan_types"]:
                _reject(row, "Gate 0", f"Non-Direct plan ({plan or 'Missing'})")
                continue

            # Min AUM check
            exempt_passive = (
                cfg.get("exempt_new_passive_from_min_aum", False)
                and category in PASSIVE_CATEGORIES
            )
            if not exempt_passive:
                if _is_missing(aum):
                    if strict_nan:
                        _reject(row, "Gate 0", "Missing aum_cr")
                        continue
                elif float(aum) < cfg["min_aum_cr"]:
                    _reject(row, "Gate 0", f"AUM ₹{float(aum):,.1f} Cr < min ₹{cfg['min_aum_cr']:,.1f} Cr")
                    continue

            # Manager tenure check (with 7Y + team/model process exception)
            is_watch = False
            if _is_missing(mgr_ten):
                if strict_nan:
                    _reject(row, "Gate 0", "Missing manager_tenure_years")
                    continue
            elif float(mgr_ten) < cfg["min_manager_tenure_years"]:
                age_ok = (not _is_missing(age)) and (float(age) >= cfg["team_process_min_scheme_age_years"])
                if age_ok and team_proc:
                    is_watch = True
                else:
                    _reject(
                        row,
                        "Gate 0",
                        f"Manager tenure {float(mgr_ten):.1f}y < {cfg['min_manager_tenure_years']:.1f}y",
                    )
                    continue

            g0_pass_idx.append(idx)
            watch_flags[idx] = is_watch

        g0_df = cat_df.loc[g0_pass_idx].copy()
        for idx, flg in watch_flags.items():
            g0_df.loc[idx, "manager_transition_watch"] = flg
        n_g0 = len(g0_df)

        # ── GATE 1: Category-Specific Eligibility & Vintage Gate ─────────────
        g1_pass_idx = []
        for idx, row in g0_df.iterrows():
            age = row.get("scheme_age_years")
            aum = row.get("aum_cr")
            ter = row.get("ter_pct")
            mgr_ten = row.get("manager_tenure_years")
            drop_reason = None

            if category in CORE_EQUITY_CATEGORIES:
                min_age = cfg["core_equity_min_age_years"]
                if category == "Small-Cap":
                    min_age = cfg.get("small_cap_min_age_years", min_age)
                elif category == "Mid-Cap":
                    min_age = cfg.get("mid_cap_min_age_years", min_age)

                if _is_missing(age):
                    if strict_nan:
                        drop_reason = "Missing scheme_age_years"
                elif float(age) < min_age:
                    drop_reason = f"Scheme age {float(age):.1f}y < {min_age:.1f}y ({category})"

                if not drop_reason and category == "Small-Cap":
                    liq = row.get("liquidation_days_50pct")
                    if not _is_missing(aum) and float(aum) > cfg["small_cap_max_aum_cr"]:
                        drop_reason = f"Small-Cap AUM ₹{float(aum):,.0f} Cr > cap ₹{cfg['small_cap_max_aum_cr']:,.0f} Cr"
                    elif not _is_missing(liq) and float(liq) > cfg["small_cap_max_liquidation_days_50pct"]:
                        drop_reason = f"Small-Cap 50% liquidation {float(liq):.1f}d > {cfg['small_cap_max_liquidation_days_50pct']:.0f}d"

                if not drop_reason and category == "Large-Cap":
                    act_share = row.get("active_share_pct")
                    if (
                        not _is_missing(act_share)
                        and not _is_missing(ter)
                        and float(act_share) < cfg["large_cap_closet_indexer_max_active_share_pct"]
                        and float(ter) > cfg["large_cap_closet_indexer_min_ter_pct"]
                    ):
                        drop_reason = (
                            f"Large-Cap closet indexer (active_share={float(act_share):.1f}% < "
                            f"{cfg['large_cap_closet_indexer_max_active_share_pct']}%, TER={float(ter):.2f}%)"
                        )

            elif category in DYNAMIC_EQUITY_CATEGORIES:
                min_age = cfg["dynamic_equity_min_age_years"]
                if _is_missing(age):
                    if strict_nan:
                        drop_reason = "Missing scheme_age_years"
                elif float(age) < min_age:
                    drop_reason = f"Scheme age {float(age):.1f}y < {min_age:.1f}y ({category})"
                elif float(age) < 5.0:
                    if _is_missing(mgr_ten) or float(mgr_ten) < cfg["dynamic_equity_young_min_manager_tenure_years"]:
                        drop_reason = (
                            f"Young {category} ({float(age):.1f}y) requires manager tenure >= "
                            f"{cfg['dynamic_equity_young_min_manager_tenure_years']:.1f}y"
                        )

            elif category in SPECIALIZED_EQUITY_CATEGORIES:
                if category == "Value/Contra":
                    min_age = cfg["value_contra_min_age_years"]
                elif category == "Focused":
                    min_age = cfg["focused_min_age_years"]
                else:
                    min_age = cfg["sectoral_thematic_min_age_years"]

                if _is_missing(age):
                    if strict_nan:
                        drop_reason = "Missing scheme_age_years"
                elif float(age) < min_age:
                    drop_reason = f"Scheme age {float(age):.1f}y < {min_age:.1f}y ({category})"

                if not drop_reason and category == "Focused":
                    top10_conc = row.get("top_10_stock_concentration_pct")
                    if not _is_missing(top10_conc) and float(top10_conc) > cfg["focused_max_top_10_concentration_pct"]:
                        drop_reason = (
                            f"Focused top-10 concentration {float(top10_conc):.1f}% > "
                            f"{cfg['focused_max_top_10_concentration_pct']:.1f}%"
                        )

            elif category in DEBT_CATEGORIES:
                min_age = cfg["debt_min_age_years"]
                if _is_missing(age):
                    if strict_nan:
                        drop_reason = "Missing scheme_age_years"
                elif float(age) < min_age:
                    drop_reason = f"Debt scheme age {float(age):.1f}y < {min_age:.1f}y"

                if not drop_reason and category in DEBT_CREDIT_SAFE_CATEGORIES:
                    aaa_sov = row.get("aaa_sov_allocation_pct")
                    if _is_missing(aaa_sov):
                        if strict_nan:
                            drop_reason = "Missing aaa_sov_allocation_pct"
                    elif float(aaa_sov) < cfg["debt_min_aaa_sov_pct"]:
                        drop_reason = (
                            f"Credit safety fail: AAA/Sov {float(aaa_sov):.1f}% < "
                            f"{cfg['debt_min_aaa_sov_pct']:.1f}%"
                        )

            elif category in HYBRID_CATEGORIES:
                min_age = cfg["hybrid_min_age_years"]
                if _is_missing(age):
                    if strict_nan:
                        drop_reason = "Missing scheme_age_years"
                elif float(age) < min_age:
                    drop_reason = f"Hybrid scheme age {float(age):.1f}y < {min_age:.1f}y"

            elif category in PASSIVE_CATEGORIES:
                min_age = cfg["passive_min_age_years"]
                if _is_missing(age):
                    if strict_nan:
                        drop_reason = "Missing scheme_age_years"
                elif float(age) < min_age:
                    drop_reason = f"Passive scheme age {float(age):.1f}y < {min_age:.1f}y"

                if not drop_reason:
                    te = row.get("tracking_error_pct")
                    if _is_missing(te):
                        if strict_nan:
                            drop_reason = "Missing tracking_error_pct"
                    elif float(te) > cfg["passive_max_tracking_error_pct"]:
                        drop_reason = (
                            f"Tracking error {float(te):.3f}% > "
                            f"{cfg['passive_max_tracking_error_pct']:.3f}%"
                        )

            if drop_reason:
                _reject(row, "Gate 1", drop_reason)
            else:
                g1_pass_idx.append(idx)

        g1_df = g0_df.loc[g1_pass_idx].copy()
        n_g1 = len(g1_df)

        # ── GATE 2: Risk & Cost Pruning Gate (Dynamic Survivor Floor) ────────
        g2_df = g1_df.copy()
        if len(g2_df) > target_n:
            drop_mask = pd.Series(False, index=g2_df.index)
            drop_reasons: dict[Any, str] = {}

            if category in (ALL_EQUITY_CATEGORIES | HYBRID_CATEGORIES):
                if "downside_capture_ratio" in g2_df.columns:
                    dc = pd.to_numeric(g2_df["downside_capture_ratio"], errors="coerce")
                    med_dc = dc.median()
                    cutoff_dc = min(med_dc, cfg["equity_hybrid_max_downside_capture"]) if pd.notna(med_dc) else cfg["equity_hybrid_max_downside_capture"]
                    bad = dc > cutoff_dc
                    for idx in g2_df.index[bad]:
                        drop_mask.loc[idx] = True
                        drop_reasons[idx] = f"Downside capture {dc.loc[idx]:.1f} > cutoff {cutoff_dc:.1f}"

            elif category in DEBT_CATEGORIES:
                if "ter_pct" in g2_df.columns:
                    ter_s = pd.to_numeric(g2_df["ter_pct"], errors="coerce")
                    ter_cut = ter_s.quantile(cfg["debt_ter_max_percentile"])
                    if pd.notna(ter_cut):
                        bad = ter_s > ter_cut
                        for idx in g2_df.index[bad]:
                            drop_mask.loc[idx] = True
                            drop_reasons[idx] = f"Debt TER {ter_s.loc[idx]:.2f}% > median {ter_cut:.2f}%"

            elif category in PASSIVE_CATEGORIES:
                te_s = pd.to_numeric(g2_df.get("tracking_error_pct", pd.Series(np.nan, index=g2_df.index)), errors="coerce")
                ter_s = pd.to_numeric(g2_df.get("ter_pct", pd.Series(np.nan, index=g2_df.index)), errors="coerce")
                te_cut = te_s.quantile(cfg["passive_te_max_percentile"]) if te_s.notna().any() else np.nan
                ter_cut = ter_s.quantile(cfg["passive_ter_max_percentile"]) if ter_s.notna().any() else np.nan
                for idx in g2_df.index:
                    reasons = []
                    if pd.notna(te_cut) and pd.notna(te_s.loc[idx]) and te_s.loc[idx] > te_cut:
                        reasons.append(f"TE {te_s.loc[idx]:.3f}% > {te_cut:.3f}%")
                    if pd.notna(ter_cut) and pd.notna(ter_s.loc[idx]) and ter_s.loc[idx] > ter_cut:
                        reasons.append(f"TER {ter_s.loc[idx]:.2f}% > {ter_cut:.2f}%")
                    if reasons:
                        drop_mask.loc[idx] = True
                        drop_reasons[idx] = "Passive pruning: " + "; ".join(reasons)

            # Enforce dynamic survivor floor: never prune below target_n
            max_droppable = max(0, len(g2_df) - target_n)
            flagged_indices = list(g2_df.index[drop_mask])
            if len(flagged_indices) > max_droppable:
                # Drop the worst offenders first (highest downside capture / TER / TE)
                sort_col = (
                    "downside_capture_ratio"
                    if category in (ALL_EQUITY_CATEGORIES | HYBRID_CATEGORIES)
                    else ("ter_pct" if category in DEBT_CATEGORIES else "tracking_error_pct")
                )
                if sort_col in g2_df.columns:
                    flagged_indices = (
                        g2_df.loc[flagged_indices]
                        .sort_values(by=sort_col, ascending=False)
                        .index.tolist()[:max_droppable]
                    )
                else:
                    flagged_indices = flagged_indices[:max_droppable]

            for idx in flagged_indices:
                _reject(g2_df.loc[idx], "Gate 2", drop_reasons.get(idx, "Pruned at Gate 2"))
            g2_df = g2_df.drop(index=flagged_indices)

        n_g2 = len(g2_df)

        # ── GATE 3: Composite Scoring & Dynamic Top N Selection ──────────────
        if n_g2 == 0:
            audit_records.append(
                {
                    "category": category,
                    "target_n": target_n,
                    "input_count": n_input,
                    "gate0_passed": n_g0,
                    "gate1_passed": n_g1,
                    "gate2_passed": n_g2,
                    "gate3_selected": 0,
                    "gate4_selected": 0,
                    "shortfall_warning": True,
                    "shortfall_message": f"Only 0/{target_n} schemes survived quality gates in {category}.",
                }
            )
            continue

        scored_df = _score_category_group(g2_df, category=category, cfg=cfg)
        g3_selected = scored_df.head(target_n).copy()
        n_g3 = len(g3_selected)

        # ── GATE 4: Portfolio-Level Overlap Guardrail (Optional) ─────────────
        if holdings_map and category in ALL_EQUITY_CATEGORIES:
            selected_indices = []
            selected_codes: list[str] = []
            max_ov = float(cfg["max_pairwise_overlap_pct"])

            for idx, row in scored_df.iterrows():
                if len(selected_indices) >= target_n:
                    break
                sc = str(row["scheme_code"])
                w_cand = holdings_map.get(sc, {})

                conflict_with = None
                conflict_ov = 0.0
                for prev_sc in selected_codes:
                    ov = _compute_pairwise_overlap(w_cand, holdings_map.get(prev_sc, {}))
                    if ov >= max_ov:
                        conflict_with = prev_sc
                        conflict_ov = ov
                        break

                if conflict_with is not None:
                    _reject(
                        row,
                        "Gate 4",
                        f"Pairwise overlap {conflict_ov:.1f}% >= {max_ov:.1f}% with {conflict_with}",
                    )
                else:
                    selected_indices.append(idx)
                    selected_codes.append(sc)

            final_df = scored_df.loc[selected_indices].copy()
            final_df["category_rank"] = range(1, len(final_df) + 1)
        else:
            final_df = g3_selected

        n_g4 = len(final_df)
        shortfall = n_g4 < target_n
        final_df["shortfall_warning"] = shortfall

        top_n_frames.append(final_df)
        audit_records.append(
            {
                "category": category,
                "target_n": target_n,
                "input_count": n_input,
                "gate0_passed": n_g0,
                "gate1_passed": n_g1,
                "gate2_passed": n_g2,
                "gate3_selected": n_g3,
                "gate4_selected": n_g4,
                "shortfall_warning": shortfall,
                "shortfall_message": (
                    f"Shortfall: {n_g4}/{target_n} schemes survived in {category} (hard rules preserved)."
                    if shortfall
                    else ""
                ),
            }
        )

    top_n_df = pd.concat(top_n_frames, ignore_index=True) if top_n_frames else pd.DataFrame()
    funnel_audit_df = pd.DataFrame(audit_records)
    rejected_schemes_df = pd.DataFrame(rejected_records)
    return top_n_df, funnel_audit_df, rejected_schemes_df
