import json
from copy import deepcopy
from typing import Any, Dict, List, Tuple

import pandas as pd

from database.repositories.metadata_repository import MetadataRepository


METADATA_KEY = "DIVERSIFICATION_BENCHMARK_JSON"

DEFAULT_BENCHMARK: List[Dict[str, Any]] = [
    {
        "category": "Financials",
        "large_cap": 24.0,
        "mid_cap": 4.0,
        "small_cap": 2.0,
        "hedge": 0.0,
        "notes": "Core anchor (80% Large Cap tilt)",
    },
    {
        "category": "Pharma",
        "large_cap": 7.0,
        "mid_cap": 2.0,
        "small_cap": 1.0,
        "hedge": 0.0,
        "notes": "Defensive + specialty growth",
    },
    {
        "category": "Consumer Staples",
        "large_cap": 6.0,
        "mid_cap": 2.0,
        "small_cap": 2.0,
        "hedge": 0.0,
        "notes": "Defensive cash-flow stability",
    },
    {
        "category": "Industrials",
        "large_cap": 6.0,
        "mid_cap": 2.0,
        "small_cap": 2.0,
        "hedge": 0.0,
        "notes": "Capex & infrastructure cycle",
    },
    {
        "category": "Energy",
        "large_cap": 6.0,
        "mid_cap": 2.0,
        "small_cap": 0.0,
        "hedge": 0.0,
        "notes": "L: Oil & Gas (6%), M: Renewable (2%)",
    },
    {
        "category": "Materials",
        "large_cap": 4.0,
        "mid_cap": 2.0,
        "small_cap": 1.0,
        "hedge": 0.0,
        "notes": "Cyclical commodities / specialty chemicals",
    },
    {
        "category": "Communication",
        "large_cap": 4.0,
        "mid_cap": 1.0,
        "small_cap": 0.0,
        "hedge": 0.0,
        "notes": "Telecom / digital platforms",
    },
    {
        "category": "Nifty BeES",
        "large_cap": 10.0,
        "mid_cap": 0.0,
        "small_cap": 0.0,
        "hedge": 0.0,
        "notes": "Broad large-cap market index core",
    },
    {
        "category": "Nifty Gold (Gold BeES)",
        "large_cap": 0.0,
        "mid_cap": 0.0,
        "small_cap": 0.0,
        "hedge": 10.0,
        "notes": "Macro / currency / drawdown hedge",
    },
]

# Ticker-level overrides for ETFs / index funds / gold funds
NIFTY_INDEX_TICKERS = {
    "NIFTYBEES", "NIFTYIETF", "SETFNIF50", "HDFCNIFTY", "ICICINIFTY",
    "UTINIFTETF", "KOTAKNIFTY", "ABSLNN50ET", "NIFTYETF", "NIFTY50",
    "JUNIORBEES", "NIFTY100", "MON100",
}

GOLD_HEDGE_TICKERS = {
    "GOLDBEES", "GOLDCASE", "GOLDIETF", "SETFGOLD", "HDFCGOLD",
    "SBIGOLD", "KOTAKGOLD", "AXISGOLD", "BSLGOLDETF", "QGOLDHALF",
    "GOLDETF", "GOLDSHARE", "SILVERBEES", "SILVERIETF",
}

# Keyword rules mapping Universe Sub-Sector / Broker Sector to standard benchmark categories
CATEGORY_KEYWORDS: Dict[str, List[str]] = {
    "Financials": [
        "bank", "finance", "financial", "nbfc", "insurance", "brokerage",
        "asset management", "stock exchange", "rating", "payment", "credit",
        "microfinance", "housing finance", "capital market", "wealth",
    ],
    "Pharma": [
        "pharma", "hospital", "diagnostic", "healthcare", "health care",
        "biotech", "life science", "medical", "drug", "wellness", "labs",
    ],
    "Consumer Staples": [
        "fmcg", "staple", "food", "beverage", "tobacco", "personal product",
        "household product", "tea", "coffee", "dairy", "packaged", "sugar",
        "edible oil", "grocery", "consumer non-durable",
    ],
    "Industrials": [
        "industrial", "construction", "engineering", "infrastructure", "port",
        "logistics", "aerospace", "defense", "defence", "electrical", "cable",
        "heavy electrical", "machinery", "shipbuilding", "airline", "rail",
        "capital goods", "conglomerate", "pipe", "building product", "power transmission",
        "power infrastructure", "electronic equipment",
    ],
    "Energy": [
        "oil", "gas", "energy", "renewable", "power generation", "refin",
        "petroleum", "coal", "solar", "wind", "utility", "utilities", "fuel",
    ],
    "Materials": [
        "material", "chemical", "metal", "steel", "iron", "aluminium", "aluminum",
        "copper", "mining", "cement", "paint", "fertilizer", "agro chemical",
        "plastic", "paper", "commodity", "commodities", "glass", "packaging",
        "mineral", "zinc",
    ],
    "Communication": [
        "telecom", "communication", "media", "broadcast", "digital",
        "online service", "internet", "entertainment", "publishing", "advertising",
        "network",
    ],
    "IT": [
        "it ", "software", "information technology", "tech", "consulting",
        "bpo", "kpo", "saas", "semiconductor", "computer",
    ],
    "Consumer Discretionary": [
        "retail", "apparel", "jewellery", "jewelry", "precious metal", "watch",
        "auto", "wheeler", "truck", "bus", "tire", "tyre", "hotel", "resort",
        "restaurant", "appliance", "consumer durable", "footwear", "textile",
        "cycle", "leisure", "tourism",
    ],
    "Real Estate": [
        "real estate", "realty", "reit", "housing", "property",
    ],
}


class DiversificationBenchmarkService:
    """Manages editable sector + L/M/S diversification targets and portfolio benchmarking."""

    @staticmethod
    def default_benchmark() -> List[Dict[str, Any]]:
        return deepcopy(DEFAULT_BENCHMARK)

    @staticmethod
    def get_benchmark() -> List[Dict[str, Any]]:
        raw = MetadataRepository.get(METADATA_KEY)
        if not raw:
            return DiversificationBenchmarkService.default_benchmark()
        try:
            data = json.loads(raw)
            if isinstance(data, list) and len(data) > 0:
                cleaned = []
                for row in data:
                    cat = str(row.get("category", "")).strip()
                    if not cat:
                        continue
                    cleaned.append({
                        "category": cat,
                        "large_cap": max(0.0, float(row.get("large_cap", 0.0) or 0.0)),
                        "mid_cap": max(0.0, float(row.get("mid_cap", 0.0) or 0.0)),
                        "small_cap": max(0.0, float(row.get("small_cap", 0.0) or 0.0)),
                        "hedge": max(0.0, float(row.get("hedge", 0.0) or 0.0)),
                        "notes": str(row.get("notes", "") or "").strip(),
                    })
                if cleaned:
                    return cleaned
        except Exception:
            pass
        return DiversificationBenchmarkService.default_benchmark()

    @staticmethod
    def validate_benchmark(rows: List[Dict[str, Any]]) -> Tuple[bool, str, List[Dict[str, Any]]]:
        if not rows:
            return False, "Benchmark must contain at least one category / sector.", []

        cleaned: List[Dict[str, Any]] = []
        seen_names = set()
        total_weight = 0.0

        for idx, row in enumerate(rows, start=1):
            cat = str(row.get("category", "") or "").strip()
            if not cat:
                return False, f"Row {idx} is missing a Category / Sector name.", []
            cat_key = cat.lower()
            if cat_key in seen_names:
                return False, f"Duplicate category '{cat}'. Each category must be unique.", []
            seen_names.add(cat_key)

            try:
                l_val = round(float(row.get("large_cap", 0.0) or 0.0), 2)
                m_val = round(float(row.get("mid_cap", 0.0) or 0.0), 2)
                s_val = round(float(row.get("small_cap", 0.0) or 0.0), 2)
                h_val = round(float(row.get("hedge", 0.0) or 0.0), 2)
            except (TypeError, ValueError):
                return False, f"Row '{cat}' contains non-numeric allocation values.", []

            if min(l_val, m_val, s_val, h_val) < 0:
                return False, f"Row '{cat}' cannot have negative percentages.", []

            row_total = round(l_val + m_val + s_val + h_val, 2)
            if row_total <= 0:
                return False, f"Row '{cat}' has 0% total weight. Set L/M/S/Hedge % or delete the row.", []

            total_weight = round(total_weight + row_total, 2)
            cleaned.append({
                "category": cat,
                "large_cap": l_val,
                "mid_cap": m_val,
                "small_cap": s_val,
                "hedge": h_val,
                "notes": str(row.get("notes", "") or "").strip(),
            })

        if total_weight > 100.0 + 1e-6:
            return (
                False,
                f"Total target allocation is {total_weight:.1f}%, which exceeds the 100% limit by {total_weight - 100.0:.1f}%. Please reduce weights so the total does not cross 100%.",
                [],
            )

        return True, f"Valid benchmark totaling {total_weight:.1f}%.", cleaned

    @staticmethod
    def save_benchmark(rows: List[Dict[str, Any]]) -> Tuple[bool, str]:
        ok, msg, cleaned = DiversificationBenchmarkService.validate_benchmark(rows)
        if not ok:
            return False, msg
        MetadataRepository.set(METADATA_KEY, json.dumps(cleaned))
        try:
            from services.google_drive_service import GoogleDriveService
            if GoogleDriveService.is_configured():
                GoogleDriveService.auto_backup_db()
        except Exception:
            pass
        return True, f"Benchmark saved successfully ({sum(r['large_cap'] + r['mid_cap'] + r['small_cap'] + r['hedge'] for r in cleaned):.1f}% allocated)."

    @staticmethod
    def reset_benchmark() -> List[Dict[str, Any]]:
        defaults = DiversificationBenchmarkService.default_benchmark()
        MetadataRepository.set(METADATA_KEY, json.dumps(defaults))
        return defaults

    @staticmethod
    def benchmark_dataframe(rows: List[Dict[str, Any]] | None = None) -> pd.DataFrame:
        data = rows if rows is not None else DiversificationBenchmarkService.get_benchmark()
        records = []
        for r in data:
            total = round(r["large_cap"] + r["mid_cap"] + r["small_cap"] + r["hedge"], 2)
            records.append({
                "Category / Sector": r["category"],
                "Total Weight %": total,
                "Large Cap (L) %": r["large_cap"],
                "Mid Cap (M) %": r["mid_cap"],
                "Small Cap (S) %": r["small_cap"],
                "Hedge / Non-Equity %": r["hedge"],
                "Sub-Notes": r.get("notes", ""),
            })
        return pd.DataFrame(records)

    @staticmethod
    def _cap_boundaries(universe_df: pd.DataFrame) -> Tuple[float, float]:
        """Return (mid_large_boundary, small_mid_boundary) in Crores using AMFI top-100 / top-250 ranks."""
        mid_large = 20000.0
        small_mid = 5000.0
        if universe_df is not None and not universe_df.empty and "Market Cap" in universe_df.columns:
            mcaps = pd.to_numeric(universe_df["Market Cap"], errors="coerce").dropna()
            mcaps = mcaps[mcaps > 0].sort_values(ascending=False).tolist()
            if len(mcaps) >= 250:
                mid_large = float(mcaps[99])
                small_mid = float(mcaps[249])
            elif len(mcaps) >= 100:
                mid_large = float(mcaps[99])
        return mid_large, small_mid

    @staticmethod
    def _classify_holding(
        ticker: str,
        sub_sector: str,
        broker_sector: str,
        asset_class: str,
        market_cap: float,
        benchmark_categories: List[str],
        mid_large_boundary: float,
        small_mid_boundary: float,
    ) -> Tuple[str, str]:
        """Map a single holding to (benchmark_category, cap_tier)."""
        clean_ticker = str(ticker or "").upper().replace(".NS", "").replace(".BO", "").strip()
        sub_l = str(sub_sector or "").strip().lower()
        broker_l = str(broker_sector or "").strip().lower()
        asset_l = str(asset_class or "").strip().lower()
        combined_text = f"{sub_l} {broker_l}".strip()

        cat_lookup = {c.lower(): c for c in benchmark_categories}

        def find_bench_cat(*candidates: str) -> str | None:
            for cand in candidates:
                c_low = cand.lower()
                if c_low in cat_lookup:
                    return cat_lookup[c_low]
                for bc_low, bc_orig in cat_lookup.items():
                    if c_low in bc_low or bc_low in c_low:
                        return bc_orig
            return None

        # 1. Gold / Commodity Hedge ETFs
        if (
            clean_ticker in GOLD_HEDGE_TICKERS
            or "gold" in clean_ticker.lower()
            or "silver" in clean_ticker.lower()
            or "gold" in asset_l
            or "commodity" in asset_l
        ):
            matched = find_bench_cat("Nifty Gold (Gold BeES)", "Gold", "Gold BeES")
            return (matched or "Nifty Gold (Gold BeES)"), "Hedge"

        # 2. Nifty Index ETFs (Nifty BeES etc.)
        if (
            clean_ticker in NIFTY_INDEX_TICKERS
            or ("nifty" in clean_ticker.lower() and "gold" not in clean_ticker.lower())
        ):
            matched = find_bench_cat("Nifty BeES", "Nifty", "Index")
            return (matched or "Nifty BeES"), "Large Cap"

        # 3. Determine market-cap tier for equities
        mcap_val = float(market_cap) if pd.notna(market_cap) and market_cap else 0.0
        if mcap_val > 10_000_000:  # raw rupees -> Crores
            mcap_val = mcap_val / 10_000_000.0
        if mcap_val >= mid_large_boundary:
            cap_tier = "Large Cap"
        elif mcap_val >= small_mid_boundary:
            cap_tier = "Mid Cap"
        elif mcap_val > 0:
            cap_tier = "Small Cap"
        else:
            cap_tier = "Small Cap"

        # 4. Direct match against user-defined benchmark category names
        for bc in benchmark_categories:
            bc_low = bc.lower()
            if bc_low in ("nifty bees", "nifty gold (gold bees)"):
                continue
            if bc_low and (bc_low in combined_text or (sub_l and sub_l in bc_low)):
                return bc, cap_tier

        # 5. Keyword matching to standard categories
        for std_cat, keywords in CATEGORY_KEYWORDS.items():
            if any(kw in combined_text for kw in keywords):
                matched = find_bench_cat(std_cat)
                if matched:
                    return matched, cap_tier
                return f"Other ({std_cat})", cap_tier

        # 6. Fallback
        if sub_sector and str(sub_sector).strip() not in ("", "nan", "None", "Unknown", "Equity"):
            return f"Other ({str(sub_sector).strip()})", cap_tier
        return "Other / Unclassified", cap_tier

    @staticmethod
    def analyze_portfolio(
        holdings_df: pd.DataFrame,
        merged_df: pd.DataFrame,
        universe_df: pd.DataFrame,
        benchmark_rows: List[Dict[str, Any]] | None = None,
    ) -> Dict[str, Any]:
        """Compare current holdings allocation against the target benchmark across sectors & L/M/S."""
        benchmark = benchmark_rows if benchmark_rows is not None else DiversificationBenchmarkService.get_benchmark()
        bench_categories = [r["category"] for r in benchmark]
        mid_large_b, small_mid_b = DiversificationBenchmarkService._cap_boundaries(universe_df)

        # Build working holdings frame with universe metadata
        if holdings_df is None or holdings_df.empty:
            empty_rows = []
            for r in benchmark:
                t_w = round(r["large_cap"] + r["mid_cap"] + r["small_cap"] + r["hedge"], 2)
                empty_rows.append({
                    "Category / Sector": r["category"],
                    "Target %": t_w,
                    "Current %": 0.0,
                    "Diff %": round(-t_w, 2),
                    "Target L %": r["large_cap"],
                    "Current L %": 0.0,
                    "Target M %": r["mid_cap"],
                    "Current M %": 0.0,
                    "Target S %": r["small_cap"],
                    "Current S %": 0.0,
                    "Target Hedge %": r["hedge"],
                    "Current Hedge %": 0.0,
                    "Current Value (₹)": 0.0,
                    "Target Value (₹)": 0.0,
                    "Rebalance (₹)": 0.0,
                    "Status": "Missing",
                    "Sub-Notes": r.get("notes", ""),
                    "In Benchmark": True,
                })
            return {
                "comparison_df": pd.DataFrame(empty_rows),
                "cap_summary_df": pd.DataFrame([
                    {"Cap Tier": "Large Cap (L)", "Target %": sum(r["large_cap"] for r in benchmark), "Current %": 0.0, "Diff %": -sum(r["large_cap"] for r in benchmark)},
                    {"Cap Tier": "Mid Cap (M)", "Target %": sum(r["mid_cap"] for r in benchmark), "Current %": 0.0, "Diff %": -sum(r["mid_cap"] for r in benchmark)},
                    {"Cap Tier": "Small Cap (S)", "Target %": sum(r["small_cap"] for r in benchmark), "Current %": 0.0, "Diff %": -sum(r["small_cap"] for r in benchmark)},
                    {"Cap Tier": "Hedge / Non-Equity", "Target %": sum(r["hedge"] for r in benchmark), "Current %": 0.0, "Diff %": -sum(r["hedge"] for r in benchmark)},
                ]),
                "mapped_holdings_df": pd.DataFrame(),
                "alignment_score": 0.0,
                "sector_alignment_score": 0.0,
                "cap_alignment_score": 0.0,
                "hedge_score": 0.0,
                "total_target_pct": round(sum(r["large_cap"] + r["mid_cap"] + r["small_cap"] + r["hedge"] for r in benchmark), 2),
                "total_portfolio_value": 0.0,
            }

        work = merged_df.copy() if (merged_df is not None and not merged_df.empty) else holdings_df.copy()
        work["Current Value Rs"] = pd.to_numeric(work["Current Value Rs"], errors="coerce").fillna(0.0)
        work = work[work["Current Value Rs"] > 0].copy()
        total_value = float(work["Current Value Rs"].sum())

        mapped_records = []
        for _, row in work.iterrows():
            ticker = row.get("Security", "")
            sub_sec = row.get("Sub-Sector", "") if "Sub-Sector" in work.columns else ""
            broker_sec = row.get("Broker Sector", "") if "Broker Sector" in work.columns else ""
            asset_cls = row.get("Asset Class", "") if "Asset Class" in work.columns else ""
            mcap = row.get("Market Cap", 0.0) if "Market Cap" in work.columns else 0.0
            val = float(row.get("Current Value Rs", 0.0))
            weight_pct = (val / total_value * 100.0) if total_value > 0 else 0.0

            cat, cap_tier = DiversificationBenchmarkService._classify_holding(
                ticker=ticker,
                sub_sector=sub_sec,
                broker_sector=broker_sec,
                asset_class=asset_cls,
                market_cap=mcap,
                benchmark_categories=bench_categories,
                mid_large_boundary=mid_large_b,
                small_mid_boundary=small_mid_b,
            )
            mapped_records.append({
                "Security": ticker,
                "Sub-Sector": str(sub_sec) if pd.notna(sub_sec) and str(sub_sec).strip() else "Unmapped",
                "Benchmark Category": cat,
                "Cap Tier": cap_tier,
                "Current Value (₹)": val,
                "Portfolio Weight %": round(weight_pct, 2),
            })

        mapped_df = pd.DataFrame(mapped_records)

        # Aggregate current allocations by (Benchmark Category, Cap Tier)
        bench_map = {r["category"]: r for r in benchmark}
        all_categories = list(bench_categories)
        extra_categories = sorted(
            c for c in mapped_df["Benchmark Category"].unique().tolist() if c not in bench_map
        )
        all_categories.extend(extra_categories)

        comparison_rows = []
        sector_abs_diff_sum = 0.0

        for cat in all_categories:
            in_bench = cat in bench_map
            b_row = bench_map.get(cat, {"large_cap": 0.0, "mid_cap": 0.0, "small_cap": 0.0, "hedge": 0.0, "notes": "Outside defined benchmark"})
            t_l = float(b_row["large_cap"])
            t_m = float(b_row["mid_cap"])
            t_s = float(b_row["small_cap"])
            t_h = float(b_row["hedge"])
            t_total = round(t_l + t_m + t_s + t_h, 2)

            cat_slice = mapped_df[mapped_df["Benchmark Category"] == cat]
            cur_val = float(cat_slice["Current Value (₹)"].sum()) if not cat_slice.empty else 0.0
            cur_pct = (cur_val / total_value * 100.0) if total_value > 0 else 0.0

            def tier_pct(tier_name: str) -> float:
                if cat_slice.empty or total_value <= 0:
                    return 0.0
                return float(cat_slice[cat_slice["Cap Tier"] == tier_name]["Current Value (₹)"].sum()) / total_value * 100.0

            c_l = tier_pct("Large Cap")
            c_m = tier_pct("Mid Cap")
            c_s = tier_pct("Small Cap")
            c_h = tier_pct("Hedge")

            diff_pct = cur_pct - t_total
            sector_abs_diff_sum += abs(diff_pct)

            target_val = total_value * (t_total / 100.0)
            rebalance_rs = target_val - cur_val  # positive = Buy, negative = Trim

            if not in_bench:
                status = "Outside Benchmark"
            elif cur_pct <= 0.05 and t_total > 0:
                status = "Missing"
            elif abs(diff_pct) <= 2.0:
                status = "On Target"
            elif diff_pct > 2.0:
                status = "Overweight"
            else:
                status = "Underweight"

            comparison_rows.append({
                "Category / Sector": cat,
                "Target %": round(t_total, 2),
                "Current %": round(cur_pct, 2),
                "Diff %": round(diff_pct, 2),
                "Target L %": round(t_l, 2),
                "Current L %": round(c_l, 2),
                "Target M %": round(t_m, 2),
                "Current M %": round(c_m, 2),
                "Target S %": round(t_s, 2),
                "Current S %": round(c_s, 2),
                "Target Hedge %": round(t_h, 2),
                "Current Hedge %": round(c_h, 2),
                "Current Value (₹)": round(cur_val, 0),
                "Target Value (₹)": round(target_val, 0),
                "Rebalance (₹)": round(rebalance_rs, 0),
                "Status": status,
                "Sub-Notes": b_row.get("notes", ""),
                "In Benchmark": in_bench,
            })

        comparison_df = pd.DataFrame(comparison_rows)

        # Cap-Tier summary
        target_l = round(sum(r["large_cap"] for r in benchmark), 2)
        target_m = round(sum(r["mid_cap"] for r in benchmark), 2)
        target_s = round(sum(r["small_cap"] for r in benchmark), 2)
        target_h = round(sum(r["hedge"] for r in benchmark), 2)

        cur_l_tot = round(float(comparison_df["Current L %"].sum()), 2)
        cur_m_tot = round(float(comparison_df["Current M %"].sum()), 2)
        cur_s_tot = round(float(comparison_df["Current S %"].sum()), 2)
        cur_h_tot = round(float(comparison_df["Current Hedge %"].sum()), 2)

        cap_summary_df = pd.DataFrame([
            {"Cap Tier": "Large Cap (L)", "Target %": target_l, "Current %": cur_l_tot, "Diff %": round(cur_l_tot - target_l, 2)},
            {"Cap Tier": "Mid Cap (M)", "Target %": target_m, "Current %": cur_m_tot, "Diff %": round(cur_m_tot - target_m, 2)},
            {"Cap Tier": "Small Cap (S)", "Target %": target_s, "Current %": cur_s_tot, "Diff %": round(cur_s_tot - target_s, 2)},
            {"Cap Tier": "Hedge / Non-Equity", "Target %": target_h, "Current %": cur_h_tot, "Diff %": round(cur_h_tot - target_h, 2)},
        ])

        # Compute Alignment Scores (0 - 100)
        # 0.5 * L1 distance equals total % of portfolio that needs to be rebalanced (0% to 100%)
        sector_drift = 0.5 * sector_abs_diff_sum
        sector_alignment = max(0.0, min(100.0, 100.0 - sector_drift))

        cap_abs_diff = (
            abs(cur_l_tot - target_l)
            + abs(cur_m_tot - target_m)
            + abs(cur_s_tot - target_s)
            + abs(cur_h_tot - target_h)
        )
        cap_drift = 0.5 * cap_abs_diff
        cap_alignment = max(0.0, min(100.0, 100.0 - cap_drift))

        alignment_score = round(0.65 * sector_alignment + 0.35 * cap_alignment, 1)

        # Hedge buffer score (0 - 10 pts) for Portfolio Health
        if target_h > 0:
            hedge_ratio = min(1.0, cur_h_tot / target_h)
            hedge_score = round(hedge_ratio * 10.0, 2)
        else:
            hedge_score = 10.0

        return {
            "comparison_df": comparison_df,
            "cap_summary_df": cap_summary_df,
            "mapped_holdings_df": mapped_df,
            "alignment_score": alignment_score,
            "sector_alignment_score": round(sector_alignment, 1),
            "cap_alignment_score": round(cap_alignment, 1),
            "hedge_score": hedge_score,
            "total_target_pct": round(target_l + target_m + target_s + target_h, 2),
            "total_portfolio_value": round(total_value, 2),
        }
