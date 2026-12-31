"""
Unit & Integration Tests for MFOverlapEngine:
  - Pairwise & multi-scheme (X, Y, Z) overlap computation
  - Uploaded scheme list parsing (ignores line 1 header, reads row 2+) & fuzzy matching
  - Cross-category diversified recommendation optimizer (swap logic, AMC diversity, fallback)
  - Live SQLite DB smoke test against data/investiq.db
"""

import io
import os
import sys
import unittest
from pathlib import Path

import pandas as pd

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from engines.mf_overlap_engine import MFOverlapEngine


def _sample_three_scheme_data():
    schemes_meta = [
        {"id": 1, "scheme_code": "S1", "scheme_name": "Alpha Large Cap Fund - Direct Plan - Growth", "amc": "AMC A", "category": "Large-Cap", "aum_cr": 15000},
        {"id": 2, "scheme_code": "S2", "scheme_name": "Beta Flexi Cap Fund - Direct Plan - Growth", "amc": "AMC B", "category": "Flexi-Cap", "aum_cr": 20000},
        {"id": 3, "scheme_code": "S3", "scheme_name": "Gamma Mid Cap Fund - Direct Plan - Growth", "amc": "AMC C", "category": "Mid-Cap", "aum_cr": 8000},
    ]
    holdings = {
        1: [
            {"isin": "INE001", "ticker": "HDFCBANK", "stock_name": "HDFC Bank", "sector": "Banking", "market_cap_category": "Large Cap", "weight_pct": 10.0},
            {"isin": "INE002", "ticker": "RELIANCE", "stock_name": "Reliance Ind", "sector": "Energy", "market_cap_category": "Large Cap", "weight_pct": 8.0},
            {"isin": "INE003", "ticker": "TCS", "stock_name": "TCS", "sector": "IT", "market_cap_category": "Large Cap", "weight_pct": 6.0},
        ],
        2: [
            {"isin": "INE001", "ticker": "HDFCBANK", "stock_name": "HDFC Bank", "sector": "Banking", "market_cap_category": "Large Cap", "weight_pct": 7.0},
            {"isin": "INE002", "ticker": "RELIANCE", "stock_name": "Reliance Ind", "sector": "Energy", "market_cap_category": "Large Cap", "weight_pct": 5.0},
            {"isin": "INE004", "ticker": "PERSISTENT", "stock_name": "Persistent Sys", "sector": "IT", "market_cap_category": "Mid Cap", "weight_pct": 4.0},
        ],
        3: [
            {"isin": "INE001", "ticker": "HDFCBANK", "stock_name": "HDFC Bank", "sector": "Banking", "market_cap_category": "Large Cap", "weight_pct": 3.0},
            {"isin": "INE004", "ticker": "PERSISTENT", "stock_name": "Persistent Sys", "sector": "IT", "market_cap_category": "Mid Cap", "weight_pct": 6.0},
            {"isin": "INE005", "ticker": "COFORGE", "stock_name": "Coforge", "sector": "IT", "market_cap_category": "Mid Cap", "weight_pct": 5.0},
        ],
    }
    return schemes_meta, holdings


class TestMFOverlapEngine(unittest.TestCase):
    def test_three_scheme_overlap_math(self):
        schemes_meta, holdings = _sample_three_scheme_data()
        res = MFOverlapEngine.compute_overlap_from_holdings(schemes_meta, holdings)

        summ = res["summary"]
        self.assertEqual(summ["schemes_count"], 3)
        self.assertEqual(summ["total_unique_stocks"], 5)
        # Only HDFCBANK is held by all 3 schemes (min(10, 7, 3) = 3.0%)
        self.assertEqual(summ["common_all_count"], 1)
        self.assertAlmostEqual(summ["common_all_weight_pct"], 3.0, places=2)
        # Shared by >=2: HDFCBANK (3), RELIANCE (2), PERSISTENT (2)
        self.assertEqual(summ["shared_any_count"], 3)

        # Pairwise overlaps: (1,2)=12.0%, (1,3)=3.0%, (2,3)=7.0% -> avg=7.33%
        self.assertAlmostEqual(summ["max_pairwise_overlap_pct"], 12.0, places=2)
        self.assertAlmostEqual(summ["min_pairwise_overlap_pct"], 3.0, places=2)
        self.assertAlmostEqual(summ["avg_pairwise_overlap_pct"], 7.33, places=2)
        self.assertAlmostEqual(summ["diversification_score"], 92.7, places=1)

        stocks_df = res["stocks_df"]
        hdfc = stocks_df[stocks_df["Ticker"] == "HDFCBANK"].iloc[0]
        self.assertEqual(hdfc["Overlap Tier"], "All Schemes")
        self.assertEqual(hdfc["Held By"], "3 / 3")
        self.assertAlmostEqual(hdfc["Common Weight %"], 3.0, places=2)

        # Unique-only counts: S1 has TCS (1), S2 has 0, S3 has COFORGE (1)
        self.assertEqual(sum(res["unique_counts"].values()), 2)

    def test_disjoint_and_identical_edge_cases(self):
        meta = [
            {"id": 10, "scheme_code": "A", "scheme_name": "Fund A", "amc": "X", "category": "Small-Cap"},
            {"id": 11, "scheme_code": "B", "scheme_name": "Fund B", "amc": "Y", "category": "Large-Cap"},
        ]
        disjoint_res = MFOverlapEngine.compute_overlap_from_holdings(
            meta,
            {
                10: [{"isin": "", "ticker": "STK1", "stock_name": "Stock 1", "sector": "Auto", "market_cap_category": "Small Cap", "weight_pct": 50.0}],
                11: [{"isin": "", "ticker": "STK2", "stock_name": "Stock 2", "sector": "IT", "market_cap_category": "Large Cap", "weight_pct": 50.0}],
            },
        )
        self.assertEqual(disjoint_res["summary"]["avg_pairwise_overlap_pct"], 0.0)
        self.assertEqual(disjoint_res["summary"]["diversification_score"], 100.0)
        self.assertEqual(disjoint_res["summary"]["common_all_count"], 0)

        same_holdings = [
            {"isin": "INE100", "ticker": "INFY", "stock_name": "Infosys", "sector": "IT", "market_cap_category": "Large Cap", "weight_pct": 60.0},
            {"isin": "INE200", "ticker": "TCS", "stock_name": "TCS", "sector": "IT", "market_cap_category": "Large Cap", "weight_pct": 40.0},
        ]
        ident_res = MFOverlapEngine.compute_overlap_from_holdings(meta, {10: same_holdings, 11: same_holdings})
        self.assertEqual(ident_res["summary"]["avg_pairwise_overlap_pct"], 100.0)
        self.assertEqual(ident_res["summary"]["diversification_score"], 0.0)

    def test_uploaded_file_parser_ignores_line1_header_csv_txt_xlsx(self):
        csv_bytes = (
            "Scheme Name,Notes\n"
            "Parag Parikh Flexi Cap Fund,Core\n"
            "HDFC Top 100 Fund,Large\n"
            "Nippon India Small Cap Fund,Small\n"
        ).encode("utf-8")
        parsed_csv = MFOverlapEngine.parse_uploaded_scheme_names(csv_bytes, "my_funds.csv")
        self.assertEqual(
            parsed_csv,
            [
                "Parag Parikh Flexi Cap Fund",
                "HDFC Top 100 Fund",
                "Nippon India Small Cap Fund",
            ],
        )
        self.assertNotIn("Scheme Name", parsed_csv)

        txt_bytes = (
            "My Mutual Fund Watchlist\n"
            "Alpha Large Cap Fund\n"
            "Beta Flexi Cap Fund\n"
        ).encode("utf-8")
        parsed_txt = MFOverlapEngine.parse_uploaded_scheme_names(txt_bytes, "watchlist.txt")
        self.assertEqual(parsed_txt, ["Alpha Large Cap Fund", "Beta Flexi Cap Fund"])
        self.assertNotIn("My Mutual Fund Watchlist", parsed_txt)

        buf = io.BytesIO()
        pd.DataFrame({"Fund Name": ["Alpha Large Cap Fund", "Gamma Mid Cap Fund"]}).to_excel(
            buf, index=False
        )
        parsed_xlsx = MFOverlapEngine.parse_uploaded_scheme_names(buf.getvalue(), "schemes.xlsx")
        self.assertEqual(parsed_xlsx, ["Alpha Large Cap Fund", "Gamma Mid Cap Fund"])

    def test_match_uploaded_schemes_fuzzy_and_unmatched(self):
        avail = pd.DataFrame(
            [
                {"id": 1, "scheme_name": "Parag Parikh Flexi Cap Fund - Direct Plan - Growth", "category": "Flexi-Cap", "amc": "PPFAS", "aum_cr": 75000},
                {"id": 2, "scheme_name": "Nippon India Small Cap Fund - Direct Plan - Growth", "category": "Small-Cap", "amc": "Nippon", "aum_cr": 55000},
            ]
        )
        csv_bytes = (
            "Scheme Name\n"
            "Parag Parikh Flexi Cap Fund\n"
            "Nippon India Small Cap\n"
            "Completely Unknown Imaginary Fund XYZ\n"
        ).encode("utf-8")

        res = MFOverlapEngine.match_uploaded_schemes(csv_bytes, "upload.csv", avail)
        self.assertEqual(res["matched_ids"], [1, 2])
        self.assertEqual(res["unmatched_names"], ["Completely Unknown Imaginary Fund XYZ"])
        self.assertEqual(len(res["audit_df"]), 3)

    def test_diversified_optimizer_swaps_high_overlap_rank1(self):
        candidates = pd.DataFrame(
            [
                {"id": 1, "scheme_code": "LC1", "scheme_name": "Anchor Large Cap", "amc_name": "AMC1", "category": "Large-Cap", "composite_score": 92.0, "aum_cr": 20000, "ter_pct": 0.5},
                {"id": 2, "scheme_code": "FC1", "scheme_name": "Cloned Flexi Cap", "amc_name": "AMC2", "category": "Flexi-Cap", "composite_score": 95.0, "aum_cr": 18000, "ter_pct": 0.6},
                {"id": 3, "scheme_code": "FC2", "scheme_name": "True Diversified Flexi Cap", "amc_name": "AMC3", "category": "Flexi-Cap", "composite_score": 88.0, "aum_cr": 12000, "ter_pct": 0.7},
            ]
        )
        holdings = {
            1: [
                {"isin": "INE1", "ticker": "HDFCBANK", "stock_name": "HDFC Bank", "sector": "Banking", "market_cap_category": "Large Cap", "weight_pct": 50.0},
                {"isin": "INE2", "ticker": "RELIANCE", "stock_name": "Reliance", "sector": "Energy", "market_cap_category": "Large Cap", "weight_pct": 50.0},
            ],
            2: [
                {"isin": "INE1", "ticker": "HDFCBANK", "stock_name": "HDFC Bank", "sector": "Banking", "market_cap_category": "Large Cap", "weight_pct": 45.0},
                {"isin": "INE2", "ticker": "RELIANCE", "stock_name": "Reliance", "sector": "Energy", "market_cap_category": "Large Cap", "weight_pct": 45.0},
                {"isin": "INE3", "ticker": "TCS", "stock_name": "TCS", "sector": "IT", "market_cap_category": "Large Cap", "weight_pct": 10.0},
            ],
            3: [
                {"isin": "INE4", "ticker": "INFY", "stock_name": "Infosys", "sector": "IT", "market_cap_category": "Large Cap", "weight_pct": 50.0},
                {"isin": "INE5", "ticker": "ITC", "stock_name": "ITC", "sector": "FMCG", "market_cap_category": "Large Cap", "weight_pct": 50.0},
            ],
        }

        res = MFOverlapEngine.optimize_diversified_basket(
            candidates_df=candidates,
            holdings_by_scheme=holdings,
            selected_categories=["Large-Cap", "Flexi-Cap"],
            schemes_per_category=1,
            max_pairwise_overlap_pct=20.0,
            diversification_weight=0.6,
            prefer_distinct_amc=True,
        )

        rec_ids = set(res["recommended_df"]["id"].tolist())
        self.assertEqual(rec_ids, {1, 3})
        self.assertEqual(res["overlap_analysis"]["summary"]["avg_pairwise_overlap_pct"], 0.0)
        self.assertAlmostEqual(res["baseline_comparison"]["baseline_avg_overlap_pct"], 90.0, places=1)
        self.assertAlmostEqual(res["baseline_comparison"]["avg_overlap_reduction_pp"], 90.0, places=1)
        self.assertEqual(len(res["swapped_out_df"]), 1)
        self.assertEqual(res["swapped_out_df"].iloc[0]["Skipped Scheme"], "Cloned Flexi Cap")

    @unittest.skipUnless(Path("data/investiq.db").exists(), "Local investiq.db not present")
    def test_live_db_smoke_overlap_and_recommendations(self):
        schemes_df = MFOverlapEngine.get_schemes_with_holdings()
        self.assertFalse(schemes_df.empty)
        sample_ids = schemes_df["id"].head(3).tolist()
        ov = MFOverlapEngine.analyze_scheme_overlap(sample_ids)
        self.assertEqual(ov["summary"]["schemes_count"], 3)
        self.assertFalse(ov["stocks_df"].empty)

        recs = MFOverlapEngine.build_diversified_recommendations(
            selected_categories=["Large-Cap", "Mid-Cap", "Small-Cap", "Flexi-Cap", "Value/Contra"],
            schemes_per_category=1,
            max_pairwise_overlap_pct=20.0,
            diversification_weight=0.6,
            prefer_distinct_amc=True,
        )
        self.assertFalse(recs["recommended_df"].empty)
        self.assertEqual(len(recs["recommended_df"]), 5)
        self.assertEqual(recs["overlap_analysis"]["summary"]["schemes_count"], 5)


if __name__ == "__main__":
    unittest.main()
