from engines.portfolio_health_engine import PortfolioHealthEngine


class HealthService:
    @staticmethod
    def evaluate(
        portfolio_df,
        avg_quality,
        sector_count,
        diversification_alignment=None,
        hedge_score=None,
    ):
        return PortfolioHealthEngine.calculate(
            portfolio_df,
            avg_quality,
            sector_count,
            diversification_alignment=diversification_alignment,
            hedge_score=hedge_score,
        )

    @staticmethod
    def breakdown(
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
        )
