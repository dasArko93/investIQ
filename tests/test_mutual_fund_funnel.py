import os
import sys
import pandas as pd

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from engines.mutual_fund_funnel import (
    SEBI_CATEGORY_DESCRIPTIONS,
    get_category_description,
    normalize_sebi_category,
    run_screening_funnel,
)


def _base_scheme(**overrides):
    row = {
        "scheme_code": "S1",
        "scheme_name": "Sample Fund",
        "amc_name": "Sample AMC",
        "plan_type": "Direct",
        "category": "Large-Cap",
        "team_managed_process": False,
        "scheme_age_years": 8.0,
        "manager_tenure_years": 5.0,
        "aum_cr": 5000.0,
        "ter_pct": 0.55,
        "rolling_3y_outperf_pct": 75.0,
        "rolling_5y_outperf_pct": 80.0,
        "downside_capture_ratio": 85.0,
        "information_ratio": 0.65,
        "sharpe_ratio": 1.10,
        "sortino_ratio": 1.45,
        "portfolio_pe_ratio": 22.0,
        "portfolio_pb_ratio": 3.1,
        "top_10_stock_concentration_pct": 48.0,
        "active_share_pct": 65.0,
        "liquidation_days_50pct": 12.0,
        "aaa_sov_allocation_pct": 98.0,
        "modified_duration_years": 2.1,
        "ytm_pct": 7.4,
        "tracking_error_pct": 0.08,
        "tracking_difference_pct": 0.15,
    }
    row.update(overrides)
    return row


def test_category_normalization_and_descriptions():
    assert normalize_sebi_category("Flexi/Multi Cap", "Motilal Oswal Multi Cap Fund") == "Multi-Cap"
    assert normalize_sebi_category("Flexi/Multi Cap", "Parag Parikh Flexi Cap Fund") == "Flexi-Cap"
    assert normalize_sebi_category("Flexi/Multi Cap", "SBI Contra Fund") == "Value/Contra"
    assert normalize_sebi_category("Large Cap") == "Large-Cap"
    assert len(SEBI_CATEGORY_DESCRIPTIONS) == 23
    assert "25%" in get_category_description("Multi-Cap")


def test_gate0_hygiene_and_team_watch_flag():
    df = pd.DataFrame([
        _base_scheme(scheme_code="OK_DIRECT"),
        _base_scheme(scheme_code="BAD_REGULAR", plan_type="Regular"),
        _base_scheme(scheme_code="BAD_AUM", aum_cr=50.0),
        _base_scheme(scheme_code="BAD_TENURE", manager_tenure_years=1.5, scheme_age_years=6.0, team_managed_process=False),
        _base_scheme(scheme_code="WATCH_TEAM", manager_tenure_years=1.5, scheme_age_years=8.0, team_managed_process=True),
    ])
    top_df, audit_df, rej_df = run_screening_funnel(df, top_n=10)
    assert set(top_df["scheme_code"]) == {"OK_DIRECT", "WATCH_TEAM"}
    watch_row = top_df[top_df["scheme_code"] == "WATCH_TEAM"].iloc[0]
    assert bool(watch_row["manager_transition_watch"]) is True
    assert set(rej_df["scheme_code"]) == {"BAD_REGULAR", "BAD_AUM", "BAD_TENURE"}
    assert bool(audit_df.iloc[0]["shortfall_warning"]) is True  # 2 < 10


def test_gate1_category_rules_and_per_category_top_n():
    df = pd.DataFrame([
        # Small-Cap: 1 valid, 1 bloated AUM, 1 illiquid
        _base_scheme(scheme_code="SC_OK", category="Small-Cap", aum_cr=12000.0, liquidation_days_50pct=18.0),
        _base_scheme(scheme_code="SC_BLOAT", category="Small-Cap", aum_cr=30000.0, liquidation_days_50pct=18.0),
        _base_scheme(scheme_code="SC_ILLIQ", category="Small-Cap", aum_cr=10000.0, liquidation_days_50pct=35.0),
        # Large-Cap closet indexer
        _base_scheme(scheme_code="LC_OK", category="Large-Cap", active_share_pct=62.0, ter_pct=0.90),
        _base_scheme(scheme_code="LC_CLOSET", category="Large-Cap", active_share_pct=42.0, ter_pct=0.95),
        # Focused concentration cap
        _base_scheme(scheme_code="FOC_OK", category="Focused", top_10_stock_concentration_pct=58.0),
        _base_scheme(scheme_code="FOC_CONC", category="Focused", top_10_stock_concentration_pct=72.0),
        # Debt credit safety
        _base_scheme(scheme_code="LIQ_OK", category="Liquid", aaa_sov_allocation_pct=99.0),
        _base_scheme(scheme_code="LIQ_LOW_CREDIT", category="Liquid", aaa_sov_allocation_pct=88.0),
        # Passive tracking error
        _base_scheme(scheme_code="IDX_OK", category="Index/ETF", scheme_age_years=2.0, tracking_error_pct=0.10),
        _base_scheme(scheme_code="IDX_BAD_TE", category="Index/ETF", scheme_age_years=2.0, tracking_error_pct=0.45),
    ])
    top_df, audit_df, rej_df = run_screening_funnel(
        df,
        top_n=10,
        category_top_n={"Small-Cap": 1, "Liquid": 1},
    )
    assert set(top_df["scheme_code"]) == {"SC_OK", "LC_OK", "FOC_OK", "LIQ_OK", "IDX_OK"}
    assert set(rej_df["scheme_code"]) == {"SC_BLOAT", "SC_ILLIQ", "LC_CLOSET", "FOC_CONC", "LIQ_LOW_CREDIT", "IDX_BAD_TE"}
    sc_audit = audit_df[audit_df["category"] == "Small-Cap"].iloc[0]
    assert sc_audit["target_n"] == 1
    assert bool(sc_audit["shortfall_warning"]) is False


def test_gate2_survivor_floor_and_gate4_overlap_guardrail():
    # 5 Flexi-Cap funds, target_n=2:
    # Downside capture: 75, 76, 77, 105, 108 -> median=77.0 -> F1, F2, F3 pass Gate 2; F4, F5 dropped at Gate 2.
    # At Gate 4: F1 (top score) and F2 (2nd score) have 80% overlap -> F2 replaced by F3 (0% overlap).
    df = pd.DataFrame([
        _base_scheme(scheme_code="F1", category="Flexi-Cap", rolling_5y_outperf_pct=95.0, rolling_3y_outperf_pct=95.0, information_ratio=1.2, downside_capture_ratio=75.0),
        _base_scheme(scheme_code="F2", category="Flexi-Cap", rolling_5y_outperf_pct=90.0, rolling_3y_outperf_pct=90.0, information_ratio=1.1, downside_capture_ratio=76.0),
        _base_scheme(scheme_code="F3", category="Flexi-Cap", rolling_5y_outperf_pct=85.0, rolling_3y_outperf_pct=85.0, information_ratio=1.0, downside_capture_ratio=77.0),
        _base_scheme(scheme_code="F4", category="Flexi-Cap", rolling_5y_outperf_pct=60.0, rolling_3y_outperf_pct=60.0, information_ratio=0.4, downside_capture_ratio=105.0),
        _base_scheme(scheme_code="F5", category="Flexi-Cap", rolling_5y_outperf_pct=55.0, rolling_3y_outperf_pct=55.0, information_ratio=0.3, downside_capture_ratio=108.0),
    ])
    holdings_df = pd.DataFrame([
        {"scheme_code": "F1", "stock_isin": "INE001", "weight_pct": 40.0},
        {"scheme_code": "F1", "stock_isin": "INE002", "weight_pct": 40.0},
        {"scheme_code": "F2", "stock_isin": "INE001", "weight_pct": 40.0},
        {"scheme_code": "F2", "stock_isin": "INE002", "weight_pct": 40.0},
        {"scheme_code": "F3", "stock_isin": "INE003", "weight_pct": 50.0},
        {"scheme_code": "F3", "stock_isin": "INE004", "weight_pct": 50.0},
    ])
    top_df, audit_df, rej_df = run_screening_funnel(df, top_n=2, holdings_df=holdings_df)
    assert list(top_df["scheme_code"]) == ["F1", "F3"]
    assert "F2" in set(rej_df[rej_df["rejected_gate"] == "Gate 4"]["scheme_code"])
    assert "F4" in set(rej_df[rej_df["rejected_gate"] == "Gate 2"]["scheme_code"])


if __name__ == "__main__":
    test_category_normalization_and_descriptions()
    test_gate0_hygiene_and_team_watch_flag()
    test_gate1_category_rules_and_per_category_top_n()
    test_gate2_survivor_floor_and_gate4_overlap_guardrail()
    print("ALL MUTUAL FUND FUNNEL TESTS PASSED!")
