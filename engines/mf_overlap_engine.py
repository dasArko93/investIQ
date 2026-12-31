"""
Mutual Fund Scheme Overlap & Cross-Category Diversification Engine
==================================================================
Provides:
  1. Disclosed-scheme lookup for a given monthly snapshot.
  2. File-upload scheme list parsing (ignoring line 1 header, reading row 2+)
     and normalized/fuzzy matching against disclosed schemes.
  3. Multi-scheme (2..N) stock & sector overlap analysis:
       - Exact pairwise portfolio weight overlap: sum(min(w_A, w_B))
       - Shared stock counts & Jaccard similarity %
       - Strict multi-scheme intersection (X ∩ Y ∩ Z) & union breakdown
       - Diversification Score (0-100) & sector-level overlap comparison
  4. Cross-category diversified recommendation optimizer:
       - Pulls top-scoring schemes per SEBI category from the 5-stage funnel
       - Greedily selects high-scoring schemes with minimal cross-category overlap
       - Compares against a naive top-score baseline to quantify overlap reduction
"""

from __future__ import annotations

import difflib
import io
import re
from typing import Any

import numpy as np
import pandas as pd
from sqlalchemy import func

from database.db import SessionLocal
from database.models import MFPortfolioSnapshot, MFScheme, MFSchemeHolding
from engines.mf_consensus_engine import MFConsensusEngine
from engines.mutual_fund_funnel import (
    ALL_EQUITY_CATEGORIES,
    HYBRID_CATEGORIES,
    PASSIVE_CATEGORIES,
    normalize_sebi_category,
)

# Default core equity categories prioritized for cross-category diversification
DEFAULT_DIVERSIFIED_CATEGORIES: list[str] = [
    "Large-Cap",
    "Mid-Cap",
    "Small-Cap",
    "Flexi-Cap",
    "Value/Contra",
]

# Categories eligible for stock-holding overlap optimization
EQUITY_OVERLAP_CATEGORIES: list[str] = sorted(
    ALL_EQUITY_CATEGORIES | HYBRID_CATEGORIES | PASSIVE_CATEGORIES
)

_BOILERPLATE_TOKENS = {
    "direct",
    "regular",
    "plan",
    "growth",
    "option",
    "idcw",
    "dividend",
    "payout",
    "reinvestment",
    "fund",
    "scheme",
    "mutual",
    "mf",
    "gr",
    "dir",
    "reg",
}


def _normalize_text(text: str) -> str:
    """Lowercases and collapses punctuation/whitespace."""
    s = str(text or "").lower().strip()
    s = re.sub(r"[^a-z0-9\s&]", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s


def _core_scheme_name(text: str) -> str:
    """Strips plan/option boilerplate tokens for resilient scheme matching."""
    norm = _normalize_text(text)
    tokens = [t for t in norm.split() if t not in _BOILERPLATE_TOKENS]
    return " ".join(tokens) if tokens else norm


def _short_scheme_label(scheme_name: str, existing: set[str], max_len: int = 34) -> str:
    """Creates a concise, unique column/axis label for a scheme."""
    clean = re.sub(
        r"\s*[-–]\s*(Direct|Regular)\s*(Plan)?.*$",
        "",
        str(scheme_name or "").strip(),
        flags=re.IGNORECASE,
    ).strip()
    if not clean:
        clean = str(scheme_name or "Scheme").strip()
    label = clean if len(clean) <= max_len else clean[: max_len - 1].rstrip() + "…"
    if label not in existing:
        existing.add(label)
        return label
    idx = 2
    while f"{label} ({idx})" in existing:
        idx += 1
    unique_lbl = f"{label} ({idx})"
    existing.add(unique_lbl)
    return unique_lbl


def _overlap_level_badge(overlap_pct: float) -> str:
    if overlap_pct < 15.0:
        return "🟢 Low (<15%)"
    if overlap_pct <= 30.0:
        return "🟡 Moderate (15–30%)"
    return "🔴 High (>30%)"


def _diversification_rating(avg_overlap_pct: float) -> tuple[float, str]:
    div_score = round(max(0.0, min(100.0, 100.0 - float(avg_overlap_pct))), 1)
    if avg_overlap_pct < 15.0:
        return div_score, "🟢 High Diversification"
    if avg_overlap_pct <= 30.0:
        return div_score, "🟡 Moderate Diversification"
    return div_score, "🔴 High Overlap"


class MFOverlapEngine:
    """Overlap analyzer and cross-category diversification recommender for mutual funds."""

    # ─────────────────────────────────────────────────────────────────────────
    # 1. Disclosed Schemes Lookup
    # ─────────────────────────────────────────────────────────────────────────
    @classmethod
    def get_schemes_with_holdings(
        cls,
        snapshot_month: str | None = None,
        category_filter=None,
    ) -> pd.DataFrame:
        """
        Returns all MF schemes that have at least 1 holding row in `snapshot_month`.
        """
        allowed_cats = MFConsensusEngine._normalize_category_filter(category_filter)
        db = SessionLocal()
        try:
            if not snapshot_month:
                snap = (
                    db.query(MFPortfolioSnapshot)
                    .order_by(MFPortfolioSnapshot.snapshot_date.desc())
                    .first()
                )
            else:
                snap = (
                    db.query(MFPortfolioSnapshot)
                    .filter(MFPortfolioSnapshot.month_str == snapshot_month)
                    .first()
                )
            if not snap:
                return pd.DataFrame()

            counts_q = (
                db.query(
                    MFSchemeHolding.scheme_id,
                    func.count(MFSchemeHolding.id).label("holdings_count"),
                )
                .filter(MFSchemeHolding.snapshot_date == snap.snapshot_date)
                .group_by(MFSchemeHolding.scheme_id)
                .all()
            )
            counts_map = {int(sid): int(cnt) for sid, cnt in counts_q if cnt and cnt > 0}
            if not counts_map:
                return pd.DataFrame()

            schemes = (
                db.query(MFScheme)
                .filter(MFScheme.id.in_(list(counts_map.keys())))
                .order_by(MFScheme.aum_cr.desc(), MFScheme.scheme_name.asc())
                .all()
            )

            rows = []
            for s in schemes:
                canon_cat = normalize_sebi_category(s.category, s.scheme_name)
                if allowed_cats is not None and canon_cat not in allowed_cats:
                    continue
                h_cnt = counts_map.get(s.id, 0)
                amc_label = s.amc or "Unknown AMC"
                rows.append(
                    {
                        "id": int(s.id),
                        "scheme_code": str(s.scheme_code or s.id),
                        "scheme_name": str(s.scheme_name or ""),
                        "amc": amc_label,
                        "category": canon_cat,
                        "aum_cr": float(s.aum_cr or 0.0),
                        "ter_pct": float(s.ter_pct) if s.ter_pct is not None else np.nan,
                        "holdings_count": h_cnt,
                        "display_label": f"{s.scheme_name} [{canon_cat} · {amc_label}]",
                    }
                )

            return pd.DataFrame(rows)
        finally:
            db.close()

    # ─────────────────────────────────────────────────────────────────────────
    # 2. Uploaded Scheme List Parsing & Fuzzy Matching (Ignores Line 1 Header)
    # ─────────────────────────────────────────────────────────────────────────
    @staticmethod
    def parse_uploaded_scheme_names(file_bytes: bytes, filename: str) -> list[str]:
        """
        Parses an uploaded .csv, .xlsx/.xls, or .txt file containing mutual fund scheme names.
        Always ignores the 1st line (header) and reads scheme names from row 2 onwards.
        """
        if not file_bytes:
            return []

        ext = (filename or "").lower().rsplit(".", 1)[-1] if "." in (filename or "") else ""
        names: list[str] = []

        if ext in ("xlsx", "xls"):
            # header=0 treats line 1 as header and reads data from row 2 onwards
            df = pd.read_excel(io.BytesIO(file_bytes), header=0, dtype=str)
            names = MFOverlapEngine._extract_scheme_col_from_df(df)
        elif ext == "csv":
            # header=0 treats line 1 as header and reads data from row 2 onwards
            try:
                df = pd.read_csv(io.BytesIO(file_bytes), header=0, dtype=str)
            except UnicodeDecodeError:
                df = pd.read_csv(
                    io.BytesIO(file_bytes), header=0, dtype=str, encoding="latin-1"
                )
            names = MFOverlapEngine._extract_scheme_col_from_df(df)
        else:
            # Plain text / TSV / fallback: explicitly ignore line 1 (index 0), read row 2+
            try:
                text = file_bytes.decode("utf-8-sig")
            except UnicodeDecodeError:
                text = file_bytes.decode("latin-1", errors="ignore")
            raw_lines = [ln.strip() for ln in text.splitlines()]
            if len(raw_lines) <= 1:
                return []
            header_line = raw_lines[0]
            data_lines = raw_lines[1:]
            sep = "\t" if "\t" in header_line else ("," if "," in header_line else None)
            col_idx = 0
            if sep:
                headers = [h.strip().lower() for h in header_line.split(sep)]
                for i, h in enumerate(headers):
                    if any(k in h for k in ("scheme", "fund", "name", "mutual")):
                        col_idx = i
                        break
            for ln in data_lines:
                if not ln:
                    continue
                if sep:
                    parts = [p.strip().strip('"').strip("'") for p in ln.split(sep)]
                    val = parts[col_idx] if col_idx < len(parts) else parts[0]
                else:
                    val = ln.strip('"').strip("'")
                if val:
                    names.append(val)

        # Deduplicate while preserving upload order
        seen: set[str] = set()
        deduped: list[str] = []
        for n in names:
            cleaned = str(n).strip()
            if not cleaned or cleaned.lower() in ("nan", "none", "null"):
                continue
            key = cleaned.lower()
            if key not in seen:
                seen.add(key)
                deduped.append(cleaned)
        return deduped

    @staticmethod
    def _extract_scheme_col_from_df(df: pd.DataFrame) -> list[str]:
        if df is None or df.empty:
            return []
        target_col = None
        for col in df.columns:
            low = str(col).strip().lower()
            if any(k in low for k in ("scheme", "fund", "mutual", "name")):
                target_col = col
                break
        if target_col is None:
            # Fall back to first column with non-null string values
            for col in df.columns:
                if df[col].dropna().astype(str).str.strip().ne("").any():
                    target_col = col
                    break
        if target_col is None:
            return []
        return [
            str(v).strip()
            for v in df[target_col].dropna().tolist()
            if str(v).strip()
        ]

    @classmethod
    def match_uploaded_schemes(
        cls,
        file_bytes: bytes,
        filename: str,
        available_schemes_df: pd.DataFrame,
        min_score: float = 0.58,
    ) -> dict[str, Any]:
        """
        Parses an uploaded scheme list (ignoring line 1 header) and matches each
        scheme name against `available_schemes_df`.
        """
        raw_names = cls.parse_uploaded_scheme_names(file_bytes, filename)
        if not raw_names or available_schemes_df is None or available_schemes_df.empty:
            return {
                "raw_names": raw_names,
                "matched_ids": [],
                "audit_df": pd.DataFrame(
                    columns=[
                        "Uploaded Name",
                        "Status",
                        "Matched Scheme",
                        "Category",
                        "AMC",
                        "Match Score %",
                        "Match Method",
                    ]
                ),
                "unmatched_names": list(raw_names),
            }

        # Precompute lookup indices
        candidates = []
        exact_norm_map: dict[str, dict] = {}
        exact_core_map: dict[str, dict] = {}
        for _, row in available_schemes_df.iterrows():
            rec = {
                "id": int(row["id"]),
                "scheme_name": str(row["scheme_name"]),
                "category": str(row.get("category", "")),
                "amc": str(row.get("amc", "")),
                "aum_cr": float(row.get("aum_cr", 0.0) or 0.0),
                "norm": _normalize_text(row["scheme_name"]),
                "core": _core_scheme_name(row["scheme_name"]),
            }
            rec["core_tokens"] = set(rec["core"].split())
            candidates.append(rec)
            # Prefer higher AUM scheme on exact normalized collision
            if rec["norm"] not in exact_norm_map or rec["aum_cr"] > exact_norm_map[rec["norm"]]["aum_cr"]:
                exact_norm_map[rec["norm"]] = rec
            if rec["core"] not in exact_core_map or rec["aum_cr"] > exact_core_map[rec["core"]]["aum_cr"]:
                exact_core_map[rec["core"]] = rec

        matched_ids: list[int] = []
        seen_ids: set[int] = set()
        audit_rows: list[dict[str, Any]] = []
        unmatched_names: list[str] = []

        for raw in raw_names:
            q_norm = _normalize_text(raw)
            q_core = _core_scheme_name(raw)
            q_tokens = set(q_core.split())

            best_rec = None
            best_score = 0.0
            method = "Unmatched"

            if q_norm in exact_norm_map:
                best_rec = exact_norm_map[q_norm]
                best_score = 1.0
                method = "Exact"
            elif q_core and q_core in exact_core_map:
                best_rec = exact_core_map[q_core]
                best_score = 0.96
                method = "Normalized"
            else:
                for cand in candidates:
                    # Token containment bonus if query tokens are a subset of candidate
                    if q_tokens and q_tokens.issubset(cand["core_tokens"]):
                        coverage = len(q_tokens) / max(1, len(cand["core_tokens"]))
                        score = 0.78 + 0.17 * coverage
                        cand_method = "Token Match"
                    else:
                        r_core = difflib.SequenceMatcher(None, q_core, cand["core"]).ratio()
                        r_norm = difflib.SequenceMatcher(None, q_norm, cand["norm"]).ratio()
                        score = max(r_core, r_norm)
                        cand_method = "Fuzzy Match"

                    if score > best_score or (
                        abs(score - best_score) < 1e-6
                        and best_rec is not None
                        and cand["aum_cr"] > best_rec["aum_cr"]
                    ):
                        best_score = score
                        best_rec = cand
                        method = cand_method

            if best_rec is not None and best_score >= min_score:
                if best_rec["id"] not in seen_ids:
                    seen_ids.add(best_rec["id"])
                    matched_ids.append(best_rec["id"])
                audit_rows.append(
                    {
                        "Uploaded Name": raw,
                        "Status": "✅ Matched",
                        "Matched Scheme": best_rec["scheme_name"],
                        "Category": best_rec["category"],
                        "AMC": best_rec["amc"],
                        "Match Score %": round(best_score * 100.0, 1),
                        "Match Method": method,
                    }
                )
            else:
                unmatched_names.append(raw)
                audit_rows.append(
                    {
                        "Uploaded Name": raw,
                        "Status": "⚠️ Unmatched",
                        "Matched Scheme": "—",
                        "Category": "—",
                        "AMC": "—",
                        "Match Score %": round(best_score * 100.0, 1),
                        "Match Method": "No Close Match",
                    }
                )

        return {
            "raw_names": raw_names,
            "matched_ids": matched_ids,
            "audit_df": pd.DataFrame(audit_rows),
            "unmatched_names": unmatched_names,
        }

    # ─────────────────────────────────────────────────────────────────────────
    # 3. Core Multi-Scheme Overlap Analysis (2..N Schemes)
    # ─────────────────────────────────────────────────────────────────────────
    @staticmethod
    def compute_overlap_from_holdings(
        schemes_meta: list[dict[str, Any]],
        holdings_by_scheme: dict[int, list[dict[str, Any]]],
    ) -> dict[str, Any]:
        """
        Pure in-memory overlap computation across 2+ schemes.

        Parameters
        ----------
        schemes_meta : list[dict]
            Each dict must contain: id, scheme_name, amc, category (optional aum_cr).
        holdings_by_scheme : dict[int, list[dict]]
            Mapping scheme_id -> list of {isin, ticker, stock_name, sector, market_cap_category, weight_pct}.
        """
        if not schemes_meta or len(schemes_meta) < 2:
            return {}

        used_labels: set[str] = set()
        ordered_schemes: list[dict[str, Any]] = []
        scheme_weight_maps: dict[int, dict[str, float]] = {}
        scheme_sector_maps: dict[int, dict[str, float]] = {}
        stock_info: dict[str, dict[str, str]] = {}

        for sm in schemes_meta:
            sid = int(sm["id"])
            lbl = _short_scheme_label(sm.get("scheme_name", f"Scheme {sid}"), used_labels)
            entry = dict(sm)
            entry["id"] = sid
            entry["short_label"] = lbl
            ordered_schemes.append(entry)

            w_map: dict[str, float] = {}
            sec_map: dict[str, float] = {}
            for h in holdings_by_scheme.get(sid, []):
                wt = float(h.get("weight_pct") or 0.0)
                if wt <= 0:
                    continue
                isin = str(h.get("isin") or "").strip()
                ticker = str(h.get("ticker") or "").strip()
                key = isin if isin else ticker
                if not key:
                    continue
                w_map[key] = w_map.get(key, 0.0) + wt
                sector = str(h.get("sector") or "Diversified").strip() or "Diversified"
                sec_map[sector] = sec_map.get(sector, 0.0) + wt

                if key not in stock_info:
                    stock_info[key] = {
                        "isin": isin or key,
                        "ticker": ticker or key,
                        "stock_name": str(h.get("stock_name") or ticker or key),
                        "sector": sector,
                        "market_cap_category": str(h.get("market_cap_category") or "Mid Cap"),
                    }
            scheme_weight_maps[sid] = w_map
            scheme_sector_maps[sid] = sec_map

        n = len(ordered_schemes)
        labels = [s["short_label"] for s in ordered_schemes]

        # ── Pairwise Overlap Matrix & Summary ────────────────────────────────
        matrix = np.zeros((n, n), dtype=float)
        pairwise_long_rows: list[dict[str, Any]] = []
        pairwise_summary_rows: list[dict[str, Any]] = []

        for i in range(n):
            si = ordered_schemes[i]
            wi = scheme_weight_maps[si["id"]]
            keys_i = set(wi.keys())
            for j in range(n):
                sj = ordered_schemes[j]
                wj = scheme_weight_maps[sj["id"]]
                keys_j = set(wj.keys())
                if i == j:
                    ov = 100.0
                else:
                    common_ij = keys_i & keys_j
                    ov = float(sum(min(wi[k], wj[k]) for k in common_ij))
                    ov = round(min(100.0, ov), 2)
                matrix[i, j] = ov
                pairwise_long_rows.append(
                    {
                        "Scheme A": si["short_label"],
                        "Scheme B": sj["short_label"],
                        "Overlap %": ov,
                    }
                )
                if i < j:
                    common_ij = keys_i & keys_j
                    union_ij = keys_i | keys_j
                    jaccard_pct = (
                        round((len(common_ij) / len(union_ij)) * 100.0, 1)
                        if union_ij
                        else 0.0
                    )
                    pairwise_summary_rows.append(
                        {
                            "Scheme A": si["scheme_name"],
                            "Scheme B": sj["scheme_name"],
                            "Category A": si.get("category", ""),
                            "Category B": sj.get("category", ""),
                            "Weight Overlap %": ov,
                            "Shared Stocks": len(common_ij),
                            "Union Stocks": len(union_ij),
                            "Jaccard %": jaccard_pct,
                            "Overlap Level": _overlap_level_badge(ov),
                        }
                    )

        pairwise_matrix_df = pd.DataFrame(matrix, index=labels, columns=labels)
        pairwise_long_df = pd.DataFrame(pairwise_long_rows)
        pairwise_summary_df = (
            pd.DataFrame(pairwise_summary_rows).sort_values(
                by=["Weight Overlap %", "Shared Stocks"], ascending=[False, False]
            )
            if pairwise_summary_rows
            else pd.DataFrame()
        )

        # ── Stock-Level Union & Intersection Breakdown ───────────────────────
        all_stock_keys = set(stock_info.keys())
        stock_rows: list[dict[str, Any]] = []
        unique_counts: dict[str, int] = {lbl: 0 for lbl in labels}

        for key in all_stock_keys:
            info = stock_info[key]
            weights_all = [scheme_weight_maps[s["id"]].get(key, 0.0) for s in ordered_schemes]
            holding_weights = [w for w in weights_all if w > 0.0]
            held_cnt = len(holding_weights)
            if held_cnt == 0:
                continue

            if held_cnt == n:
                tier = "All Schemes"
                common_wt = round(min(weights_all), 2)
            elif held_cnt >= 2:
                tier = "Partial Overlap"
                common_wt = round(min(holding_weights), 2)
            else:
                tier = "Unique"
                common_wt = 0.0
                for s, w in zip(ordered_schemes, weights_all):
                    if w > 0:
                        unique_counts[s["short_label"]] += 1

            row_dict: dict[str, Any] = {
                "Ticker": info["ticker"],
                "Stock Name": info["stock_name"],
                "Sector": info["sector"],
                "Market Cap Tier": info["market_cap_category"],
                "ISIN": info["isin"],
                "Held By Count": held_cnt,
                "Held By": f"{held_cnt} / {n}",
                "Overlap Tier": tier,
                "Common Weight %": common_wt,
                "Avg Weight %": round(float(np.mean(weights_all)), 2),
            }
            for s, w in zip(ordered_schemes, weights_all):
                row_dict[f"{s['short_label']} %"] = round(w, 2)
            stock_rows.append(row_dict)

        stocks_df = pd.DataFrame(stock_rows)
        if not stocks_df.empty:
            stocks_df = stocks_df.sort_values(
                by=["Held By Count", "Common Weight %", "Avg Weight %"],
                ascending=[False, False, False],
            ).reset_index(drop=True)

        # ── Sector Overlap Breakdown ─────────────────────────────────────────
        all_sectors = sorted(
            {sec for smap in scheme_sector_maps.values() for sec in smap.keys()}
        )
        sector_long_rows: list[dict[str, Any]] = []
        sector_pivot_rows: list[dict[str, Any]] = []
        for sec in all_sectors:
            p_row: dict[str, Any] = {"Sector": sec}
            sec_wts = []
            for s in ordered_schemes:
                wt = round(scheme_sector_maps[s["id"]].get(sec, 0.0), 2)
                p_row[f"{s['short_label']} %"] = wt
                sec_wts.append(wt)
                sector_long_rows.append(
                    {
                        "Sector": sec,
                        "Scheme": s["short_label"],
                        "Weight %": wt,
                    }
                )
            p_row["Avg Weight %"] = round(float(np.mean(sec_wts)), 2) if sec_wts else 0.0
            sector_pivot_rows.append(p_row)

        sector_long_df = pd.DataFrame(sector_long_rows)
        sector_pivot_df = (
            pd.DataFrame(sector_pivot_rows)
            .sort_values(by="Avg Weight %", ascending=False)
            .reset_index(drop=True)
            if sector_pivot_rows
            else pd.DataFrame()
        )

        # ── Executive Summary Metrics ────────────────────────────────────────
        pair_ovs = (
            pairwise_summary_df["Weight Overlap %"].tolist()
            if not pairwise_summary_df.empty
            else [0.0]
        )
        avg_ov = round(float(np.mean(pair_ovs)), 2)
        max_ov = round(float(np.max(pair_ovs)), 2)
        min_ov = round(float(np.min(pair_ovs)), 2)
        max_pair_label = (
            f"{pairwise_summary_df.iloc[0]['Scheme A']} ↔ {pairwise_summary_df.iloc[0]['Scheme B']}"
            if not pairwise_summary_df.empty
            else "—"
        )

        common_all_df = (
            stocks_df[stocks_df["Overlap Tier"] == "All Schemes"]
            if not stocks_df.empty
            else pd.DataFrame()
        )
        shared_any_df = (
            stocks_df[stocks_df["Held By Count"] >= 2]
            if not stocks_df.empty
            else pd.DataFrame()
        )
        common_all_weight = (
            round(float(common_all_df["Common Weight %"].sum()), 2)
            if not common_all_df.empty
            else 0.0
        )
        div_score, div_rating = _diversification_rating(avg_ov)

        summary = {
            "schemes_count": n,
            "total_unique_stocks": len(stocks_df),
            "common_all_count": len(common_all_df),
            "common_all_weight_pct": common_all_weight,
            "shared_any_count": len(shared_any_df),
            "avg_pairwise_overlap_pct": avg_ov,
            "max_pairwise_overlap_pct": max_ov,
            "min_pairwise_overlap_pct": min_ov,
            "max_overlap_pair": max_pair_label,
            "diversification_score": div_score,
            "diversification_rating": div_rating,
        }

        return {
            "schemes_meta": ordered_schemes,
            "scheme_weight_cols": [f"{s['short_label']} %" for s in ordered_schemes],
            "summary": summary,
            "pairwise_matrix_df": pairwise_matrix_df,
            "pairwise_long_df": pairwise_long_df,
            "pairwise_summary_df": pairwise_summary_df,
            "stocks_df": stocks_df,
            "sector_long_df": sector_long_df,
            "sector_pivot_df": sector_pivot_df,
            "unique_counts": unique_counts,
        }

    @classmethod
    def analyze_scheme_overlap(
        cls,
        scheme_ids: list[int],
        snapshot_month: str | None = None,
    ) -> dict[str, Any]:
        """
        Loads holdings for `scheme_ids` on `snapshot_month` from SQLite and runs
        `compute_overlap_from_holdings`.
        """
        clean_ids = list(dict.fromkeys(int(x) for x in (scheme_ids or [])))
        if len(clean_ids) < 2:
            return {}

        db = SessionLocal()
        try:
            if not snapshot_month:
                snap = (
                    db.query(MFPortfolioSnapshot)
                    .order_by(MFPortfolioSnapshot.snapshot_date.desc())
                    .first()
                )
            else:
                snap = (
                    db.query(MFPortfolioSnapshot)
                    .filter(MFPortfolioSnapshot.month_str == snapshot_month)
                    .first()
                )
            if not snap:
                return {}

            schemes = db.query(MFScheme).filter(MFScheme.id.in_(clean_ids)).all()
            scheme_by_id = {int(s.id): s for s in schemes}
            schemes_meta = []
            for sid in clean_ids:
                s = scheme_by_id.get(sid)
                if not s:
                    continue
                schemes_meta.append(
                    {
                        "id": int(s.id),
                        "scheme_code": str(s.scheme_code or s.id),
                        "scheme_name": str(s.scheme_name or ""),
                        "amc": str(s.amc or "Unknown AMC"),
                        "category": normalize_sebi_category(s.category, s.scheme_name),
                        "aum_cr": float(s.aum_cr or 0.0),
                        "ter_pct": float(s.ter_pct) if s.ter_pct is not None else np.nan,
                    }
                )
            if len(schemes_meta) < 2:
                return {}

            holdings_rows = (
                db.query(MFSchemeHolding)
                .filter(
                    MFSchemeHolding.snapshot_date == snap.snapshot_date,
                    MFSchemeHolding.scheme_id.in_([s["id"] for s in schemes_meta]),
                )
                .all()
            )
            holdings_by_scheme: dict[int, list[dict[str, Any]]] = {
                s["id"]: [] for s in schemes_meta
            }
            for h in holdings_rows:
                holdings_by_scheme.setdefault(int(h.scheme_id), []).append(
                    {
                        "isin": h.isin,
                        "ticker": h.ticker,
                        "stock_name": h.stock_name,
                        "sector": h.sector,
                        "market_cap_category": h.market_cap_category,
                        "weight_pct": float(h.weight_pct or 0.0),
                    }
                )

            return cls.compute_overlap_from_holdings(schemes_meta, holdings_by_scheme)
        finally:
            db.close()

    # ─────────────────────────────────────────────────────────────────────────
    # 4. Cross-Category Diversified Recommendation Optimizer
    # ─────────────────────────────────────────────────────────────────────────
    @classmethod
    def optimize_diversified_basket(
        cls,
        candidates_df: pd.DataFrame,
        holdings_by_scheme: dict[int, list[dict[str, Any]]],
        selected_categories: list[str],
        schemes_per_category: int = 1,
        max_pairwise_overlap_pct: float = 20.0,
        diversification_weight: float = 0.6,
        prefer_distinct_amc: bool = False,
    ) -> dict[str, Any]:
        """
        Pure in-memory cross-category optimizer that selects top schemes across
        `selected_categories` while minimizing stock holding overlap across the
        entire basket.
        """
        if candidates_df is None or candidates_df.empty or not selected_categories:
            return {}

        lam = max(0.0, min(1.0, float(diversification_weight)))
        max_ov_ceiling = max(0.0, min(100.0, float(max_pairwise_overlap_pct)))
        per_cat = max(1, int(schemes_per_category))

        # Build fast weight maps per candidate scheme id
        weight_maps: dict[int, dict[str, float]] = {}
        for sid, h_list in holdings_by_scheme.items():
            w_map: dict[str, float] = {}
            for h in h_list:
                wt = float(h.get("weight_pct") or 0.0)
                if wt <= 0:
                    continue
                key = str(h.get("isin") or h.get("ticker") or "").strip()
                if key:
                    w_map[key] = w_map.get(key, 0.0) + wt
            weight_maps[int(sid)] = w_map

        def _pair_ov(sid_a: int, sid_b: int) -> float:
            wa = weight_maps.get(sid_a, {})
            wb = weight_maps.get(sid_b, {})
            if not wa or not wb:
                return 0.0
            common = wa.keys() & wb.keys()
            return float(sum(min(wa[k], wb[k]) for k in common))

        # Group candidates by category, sorted by composite_score desc, aum_cr desc
        cat_pools: dict[str, pd.DataFrame] = {}
        for cat in selected_categories:
            sub = candidates_df[candidates_df["category"] == cat].copy()
            if sub.empty:
                continue
            sub["_score"] = pd.to_numeric(sub.get("composite_score", 50.0), errors="coerce").fillna(50.0)
            sub["_aum"] = pd.to_numeric(sub.get("aum_cr", 0.0), errors="coerce").fillna(0.0)
            sub = sub.sort_values(
                by=["_score", "_aum", "scheme_name"], ascending=[False, False, True]
            ).reset_index(drop=True)
            sub["category_rank"] = range(1, len(sub) + 1)
            cat_pools[cat] = sub

        active_cats = [c for c in selected_categories if c in cat_pools]
        if not active_cats:
            return {}

        # Order categories from smallest pool to largest (ties preserve user order)
        cat_order_idx = {c: idx for idx, c in enumerate(active_cats)}
        ordered_cats = sorted(active_cats, key=lambda c: (len(cat_pools[c]), cat_order_idx[c]))

        selected_records: list[dict[str, Any]] = []
        selected_ids: list[int] = []
        selected_amcs: set[str] = set()
        basket_union_stocks: set[str] = set()
        swapped_out_records: list[dict[str, Any]] = []

        # Round-robin across schemes_per_category
        for round_num in range(1, per_cat + 1):
            for cat in ordered_cats:
                pool = cat_pools[cat]
                remaining = pool[~pool["id"].isin(selected_ids)]
                if remaining.empty:
                    continue

                eval_rows: list[dict[str, Any]] = []
                for _, row in remaining.iterrows():
                    sid = int(row["id"])
                    score = float(row["_score"])
                    amc = str(row.get("amc_name", row.get("amc", "Unknown AMC")) or "Unknown AMC")
                    w_cand = weight_maps.get(sid, {})
                    cand_stocks = set(w_cand.keys())
                    unique_added = len(cand_stocks - basket_union_stocks)

                    if not selected_ids:
                        avg_ov = 0.0
                        max_ov = 0.0
                        conflict_name = ""
                    else:
                        ovs = [
                            (_pair_ov(sid, prev["id"]), prev["scheme_name"])
                            for prev in selected_records
                        ]
                        avg_ov = float(np.mean([o[0] for o in ovs]))
                        max_pair = max(ovs, key=lambda x: x[0])
                        max_ov = float(max_pair[0])
                        conflict_name = max_pair[1]

                    amc_dup = prefer_distinct_amc and (amc in selected_amcs)
                    div_adj_score = (1.0 - lam) * score + lam * max(0.0, 100.0 - avg_ov)
                    eval_rows.append(
                        {
                            "row": row,
                            "id": sid,
                            "amc": amc,
                            "score": score,
                            "rank": int(row["category_rank"]),
                            "avg_ov": round(avg_ov, 2),
                            "max_ov": round(max_ov, 2),
                            "conflict_name": conflict_name,
                            "unique_added": unique_added,
                            "amc_dup": amc_dup,
                            "passes_ceiling": max_ov <= max_ov_ceiling,
                            "div_adj_score": round(div_adj_score, 2),
                        }
                    )

                # Priority tiers:
                # 1) Passes overlap ceiling + distinct AMC (if requested)
                # 2) Passes overlap ceiling (even if AMC repeats)
                # 3) Fallback: lowest max_ov overall
                tier1 = [e for e in eval_rows if e["passes_ceiling"] and not e["amc_dup"]]
                tier2 = [e for e in eval_rows if e["passes_ceiling"]]

                fallback_used = False
                if tier1:
                    chosen = max(
                        tier1,
                        key=lambda e: (e["div_adj_score"], -e["avg_ov"], e["score"]),
                    )
                elif tier2:
                    chosen = max(
                        tier2,
                        key=lambda e: (e["div_adj_score"], -e["avg_ov"], e["score"]),
                    )
                else:
                    fallback_used = True
                    chosen = min(
                        eval_rows,
                        key=lambda e: (e["max_ov"], e["avg_ov"], -e["score"]),
                    )

                # Record higher-ranked candidates that were skipped in favor of `chosen`
                for cand in eval_rows:
                    if cand["id"] == chosen["id"]:
                        continue
                    if cand["rank"] < chosen["rank"]:
                        if not cand["passes_ceiling"]:
                            reason = (
                                f"Overlap {cand['max_ov']:.1f}% with {cand['conflict_name']} "
                                f"exceeded {max_ov_ceiling:.0f}% ceiling"
                            )
                        elif cand["amc_dup"]:
                            reason = f"Duplicate AMC ({cand['amc']}) avoided for fund-house diversification"
                        else:
                            reason = (
                                f"Higher avg overlap ({cand['avg_ov']:.1f}% vs {chosen['avg_ov']:.1f}%) "
                                f"→ lower diversification-adjusted score ({cand['div_adj_score']:.1f} vs {chosen['div_adj_score']:.1f})"
                            )
                        swapped_out_records.append(
                            {
                                "Category": cat,
                                "Skipped Scheme": str(cand["row"]["scheme_name"]),
                                "Skipped Rank": cand["rank"],
                                "Skipped Score": round(cand["score"], 1),
                                "Skipped Max Overlap %": cand["max_ov"],
                                "Selected Instead": str(chosen["row"]["scheme_name"]),
                                "Selected Max Overlap %": chosen["max_ov"],
                                "Reason": reason,
                            }
                        )

                # Build transparent rationale string
                if not selected_ids:
                    rationale = f"Anchor pick (Rank #{chosen['rank']} in {cat})"
                elif fallback_used:
                    rationale = (
                        f"⚠️ Least overlapping available ({chosen['max_ov']:.1f}% max overlap > "
                        f"{max_ov_ceiling:.0f}% ceiling)"
                    )
                elif chosen["rank"] == 1:
                    rationale = (
                        f"✅ Rank #1 in {cat} · {chosen['max_ov']:.1f}% max overlap"
                    )
                else:
                    rationale = (
                        f"🔀 Promoted Rank #{chosen['rank']} for lower overlap "
                        f"({chosen['max_ov']:.1f}% max vs basket)"
                    )

                r = chosen["row"]
                rec_entry = {
                    "id": chosen["id"],
                    "scheme_code": str(r.get("scheme_code", chosen["id"])),
                    "scheme_name": str(r["scheme_name"]),
                    "amc": chosen["amc"],
                    "category": cat,
                    "category_rank": chosen["rank"],
                    "composite_score": round(chosen["score"], 1),
                    "aum_cr": float(r.get("aum_cr", 0.0) or 0.0),
                    "ter_pct": float(r["ter_pct"]) if pd.notna(r.get("ter_pct")) else np.nan,
                    "holdings_count": len(weight_maps.get(chosen["id"], {})),
                    "unique_stocks_added": chosen["unique_added"],
                    "max_overlap_pct": chosen["max_ov"],
                    "avg_overlap_pct": chosen["avg_ov"],
                    "div_adj_score": chosen["div_adj_score"],
                    "fallback_used": fallback_used,
                    "selection_note": rationale,
                }
                selected_records.append(rec_entry)
                selected_ids.append(chosen["id"])
                selected_amcs.add(chosen["amc"])
                basket_union_stocks |= set(weight_maps.get(chosen["id"], {}).keys())

        # Re-order recommended list to match the user's selected_categories order
        selected_records.sort(
            key=lambda x: (cat_order_idx.get(x["category"], 999), x["category_rank"])
        )

        # Recompute final basket overlap metrics (since earlier picks now overlap with later picks)
        for rec in selected_records:
            others = [o for o in selected_records if o["id"] != rec["id"]]
            if others:
                ovs = [_pair_ov(rec["id"], o["id"]) for o in others]
                rec["final_avg_overlap_pct"] = round(float(np.mean(ovs)), 2)
                rec["final_max_overlap_pct"] = round(float(np.max(ovs)), 2)
            else:
                rec["final_avg_overlap_pct"] = 0.0
                rec["final_max_overlap_pct"] = 0.0

        recommended_df = pd.DataFrame(selected_records)
        swapped_out_df = pd.DataFrame(swapped_out_records)

        # Full overlap analysis on the recommended basket
        overlap_analysis = (
            cls.compute_overlap_from_holdings(selected_records, holdings_by_scheme)
            if len(selected_records) >= 2
            else {}
        )

        # Naive Top-N Baseline (pure composite score per category, ignoring overlap)
        baseline_meta = []
        for cat in active_cats:
            top_rows = cat_pools[cat].head(per_cat)
            for _, br in top_rows.iterrows():
                baseline_meta.append(
                    {
                        "id": int(br["id"]),
                        "scheme_code": str(br.get("scheme_code", br["id"])),
                        "scheme_name": str(br["scheme_name"]),
                        "amc": str(br.get("amc_name", br.get("amc", "Unknown AMC")) or "Unknown AMC"),
                        "category": cat,
                        "aum_cr": float(br.get("aum_cr", 0.0) or 0.0),
                    }
                )
        baseline_analysis = (
            cls.compute_overlap_from_holdings(baseline_meta, holdings_by_scheme)
            if len(baseline_meta) >= 2
            else {}
        )

        opt_avg = overlap_analysis.get("summary", {}).get("avg_pairwise_overlap_pct", 0.0)
        opt_max = overlap_analysis.get("summary", {}).get("max_pairwise_overlap_pct", 0.0)
        base_avg = baseline_analysis.get("summary", {}).get("avg_pairwise_overlap_pct", opt_avg)
        base_max = baseline_analysis.get("summary", {}).get("max_pairwise_overlap_pct", opt_max)

        baseline_comparison = {
            "baseline_avg_overlap_pct": round(base_avg, 2),
            "optimized_avg_overlap_pct": round(opt_avg, 2),
            "avg_overlap_reduction_pp": round(base_avg - opt_avg, 2),
            "baseline_max_overlap_pct": round(base_max, 2),
            "optimized_max_overlap_pct": round(opt_max, 2),
            "max_overlap_reduction_pp": round(base_max - opt_max, 2),
            "baseline_unique_stocks": baseline_analysis.get("summary", {}).get(
                "total_unique_stocks", 0
            ),
            "optimized_unique_stocks": overlap_analysis.get("summary", {}).get(
                "total_unique_stocks", 0
            ),
        }

        return {
            "recommended_df": recommended_df,
            "overlap_analysis": overlap_analysis,
            "baseline_comparison": baseline_comparison,
            "swapped_out_df": swapped_out_df,
        }

    @classmethod
    def build_diversified_recommendations(
        cls,
        snapshot_month: str | None = None,
        selected_categories: list[str] | None = None,
        schemes_per_category: int = 1,
        max_pairwise_overlap_pct: float = 20.0,
        diversification_weight: float = 0.6,
        top_n_funnel_pool: int = 15,
        prefer_distinct_amc: bool = False,
    ) -> dict[str, Any]:
        """
        End-to-end DB-backed diversified recommendation pipeline:
          1. Pulls top-ranked schemes per category via the 5-stage screening funnel.
          2. Restricts to schemes with disclosed holdings in `snapshot_month`.
          3. Runs `optimize_diversified_basket` to minimize cross-category overlap.
        """
        cats = list(selected_categories) if selected_categories else list(DEFAULT_DIVERSIFIED_CATEGORIES)
        disclosed_df = cls.get_schemes_with_holdings(
            snapshot_month=snapshot_month,
            category_filter=cats,
        )
        if disclosed_df.empty:
            return {}

        disclosed_ids = set(disclosed_df["id"].tolist())

        # Stage 1: Quality funnel pool (without single-category Gate 4 so our cross-category optimizer has full choice)
        funnel_top_df, _, _ = MFConsensusEngine.get_funnel_results(
            snapshot_month=snapshot_month,
            category_filter=cats,
            top_n=max(int(top_n_funnel_pool), int(schemes_per_category) * 5),
            apply_overlap_guardrail=False,
        )

        frames = []
        covered_cats: set[str] = set()
        if not funnel_top_df.empty:
            valid_funnel = funnel_top_df[funnel_top_df["id"].isin(disclosed_ids)].copy()
            if not valid_funnel.empty:
                frames.append(valid_funnel)
                covered_cats = set(valid_funnel["category"].unique().tolist())

        # Graceful fallback for any requested category where funnel had 0 disclosed survivors
        missing_cats = [c for c in cats if c not in covered_cats]
        if missing_cats:
            fb = disclosed_df[disclosed_df["category"].isin(missing_cats)].copy()
            if not fb.empty:
                fb["amc_name"] = fb["amc"]
                # Rank fallback pool by AUM percentile as neutral proxy score (40-75)
                fb["composite_score"] = (
                    40.0 + 35.0 * fb.groupby("category")["aum_cr"].rank(pct=True)
                ).round(1)
                frames.append(fb)

        if not frames:
            return {}

        candidates_df = pd.concat(frames, ignore_index=True)
        cand_ids = [int(x) for x in candidates_df["id"].unique().tolist()]

        # Fetch holdings for all candidate schemes in a single DB query
        db = SessionLocal()
        try:
            if not snapshot_month:
                snap = (
                    db.query(MFPortfolioSnapshot)
                    .order_by(MFPortfolioSnapshot.snapshot_date.desc())
                    .first()
                )
            else:
                snap = (
                    db.query(MFPortfolioSnapshot)
                    .filter(MFPortfolioSnapshot.month_str == snapshot_month)
                    .first()
                )
            if not snap:
                return {}

            h_rows = (
                db.query(MFSchemeHolding)
                .filter(
                    MFSchemeHolding.snapshot_date == snap.snapshot_date,
                    MFSchemeHolding.scheme_id.in_(cand_ids),
                )
                .all()
            )
            holdings_by_scheme: dict[int, list[dict[str, Any]]] = {cid: [] for cid in cand_ids}
            for h in h_rows:
                holdings_by_scheme.setdefault(int(h.scheme_id), []).append(
                    {
                        "isin": h.isin,
                        "ticker": h.ticker,
                        "stock_name": h.stock_name,
                        "sector": h.sector,
                        "market_cap_category": h.market_cap_category,
                        "weight_pct": float(h.weight_pct or 0.0),
                    }
                )
        finally:
            db.close()

        return cls.optimize_diversified_basket(
            candidates_df=candidates_df,
            holdings_by_scheme=holdings_by_scheme,
            selected_categories=cats,
            schemes_per_category=schemes_per_category,
            max_pairwise_overlap_pct=max_pairwise_overlap_pct,
            diversification_weight=diversification_weight,
            prefer_distinct_amc=prefer_distinct_amc,
        )
