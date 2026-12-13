import os
import sys
import sqlite3
import tempfile
from pathlib import Path

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from services.mf_disclosure_service import MFDisclosureService


def test_amc_disclosures_db_append_and_row_dedupe():
    with tempfile.TemporaryDirectory() as tmpdir:
        db_path = Path(tmpdir) / "amc_disclosures_test.db"

        # Month 1: 2 rows
        res1 = MFDisclosureService.append_deduped_amc_rows(
            rows=[
                {"year_month": "2026-10", "scheme_code": "HDFC_FLEXICAP", "isin": "INE040A01034", "ticker": "HDFCBANK", "weight_pct": 8.5},
                {"year_month": "2026-10", "scheme_code": "HDFC_FLEXICAP", "isin": "INE002A01018", "ticker": "RELIANCE", "weight_pct": 7.0},
            ],
            db_path=db_path,
            sync_to_gdrive=False,
        )
        assert res1["total_rows"] == 2

        # Re-insert duplicate for 2026-10 with updated weight + append new month 2026-11
        res2 = MFDisclosureService.append_deduped_amc_rows(
            rows=[
                {"year_month": "2026-10", "scheme_code": "HDFC_FLEXICAP", "isin": "INE040A01034", "ticker": "HDFCBANK", "weight_pct": 9.1},
                {"year_month": "2026-11", "scheme_code": "HDFC_FLEXICAP", "isin": "INE040A01034", "ticker": "HDFCBANK", "weight_pct": 9.4},
            ],
            db_path=db_path,
            sync_to_gdrive=False,
        )
        # 2 original rows + 1 new month row = 3 (duplicate updated in-place, not duplicated!)
        assert res2["total_rows"] == 3

        conn = sqlite3.connect(str(db_path))
        try:
            oct_wt = conn.execute(
                "SELECT weight_pct FROM amc_disclosure_rows WHERE year_month='2026-10' AND scheme_code='HDFC_FLEXICAP' AND isin='INE040A01034'"
            ).fetchone()[0]
            nov_wt = conn.execute(
                "SELECT weight_pct FROM amc_disclosure_rows WHERE year_month='2026-11' AND scheme_code='HDFC_FLEXICAP' AND isin='INE040A01034'"
            ).fetchone()[0]
            assert abs(oct_wt - 9.1) < 1e-6
            assert abs(nov_wt - 9.4) < 1e-6
        finally:
            conn.close()


if __name__ == "__main__":
    test_amc_disclosures_db_append_and_row_dedupe()
    print("ALL AMC DISCLOSURES DB TESTS PASSED!")
