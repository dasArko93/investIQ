class PortfolioHealthEngine:
    @staticmethod
    def breakdown(
        portfolio_df,
        avg_quality,
        sector_count,
        diversification_alignment=None,
        hedge_score=None,
    ):
        """Return detailed component breakdown and total Portfolio Health score (0-100)."""
        if portfolio_df is None or portfolio_df.empty:
            return {
                "total": 0.0,
                "benchmark_alignment": 0.0,
                "holdings_breadth": 0.0,
                "concentration": 0.0,
                "quality": 0.0,
                "hedge_buffer": 0.0,
            }

        max_weight = float(portfolio_df["Portfolio Weight %"].max()) if "Portfolio Weight %" in portfolio_df.columns else 0.0
        quality_pts = round((max(0.0, min(100.0, float(avg_quality or 0.0))) / 100.0) * 20.0, 2)

        if diversification_alignment is not None:
            # Benchmark-driven Portfolio Health (100 pts total):
            # 1. Diversification Benchmark Alignment (Sector + L/M/S): max 35 pts
            # 2. Holdings Breadth: max 15 pts (10+ holdings = full 15 pts)
            # 3. Concentration Control: max 20 pts (no single stock > 25%)
            # 4. Fundamental Quality: max 20 pts
            # 5. Hedge / Liquidity Buffer: max 10 pts (based on Gold/Hedge target adherence)
            align_clamped = max(0.0, min(100.0, float(diversification_alignment)))
            benchmark_pts = round((align_clamped / 100.0) * 35.0, 2)
            breadth_pts = round(min(len(portfolio_df) * 1.5, 15.0), 2)
            concentration_pts = 8.0 if max_weight > 25.0 else 20.0
            hedge_pts = round(max(0.0, min(10.0, float(hedge_score))), 2) if hedge_score is not None else 10.0

            total = round(min(benchmark_pts + breadth_pts + concentration_pts + quality_pts + hedge_pts, 100.0), 2)
            return {
                "total": total,
                "benchmark_alignment": benchmark_pts,
                "holdings_breadth": breadth_pts,
                "concentration": concentration_pts,
                "quality": quality_pts,
                "hedge_buffer": hedge_pts,
            }

        # Legacy fallback when benchmark alignment is not passed
        diversification = min(len(portfolio_df) * 2, 25)
        concentration = 10 if max_weight > 25 else 25
        sector_score = min(sector_count * 2, 20)
        cash_allocation = 10

        total = round(min(diversification + concentration + sector_score + quality_pts + cash_allocation, 100.0), 2)
        return {
            "total": total,
            "benchmark_alignment": float(sector_score),
            "holdings_breadth": float(diversification),
            "concentration": float(concentration),
            "quality": quality_pts,
            "hedge_buffer": float(cash_allocation),
        }

    @staticmethod
    def calculate(
        portfolio_df,
        avg_quality,
        sector_count,
        diversification_alignment=None,
        hedge_score=None,
    ):
        return PortfolioHealthEngine.breakdown(
            portfolio_df,
            avg_quality,
            sector_count,
            diversification_alignment=diversification_alignment,
            hedge_score=hedge_score,
        )["total"]
