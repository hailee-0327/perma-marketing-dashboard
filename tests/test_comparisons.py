import sys
from datetime import date
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from lib.comparisons import compare_period, flag_threshold


def _sample_df():
    return pd.DataFrame(
        {
            "일": pd.to_datetime(
                ["2025-01-01", "2025-01-01", "2025-01-02", "2025-01-02"]
            ),
            "캠페인": ["A", "B", "A", "B"],
            "비용": [100, 200, 150, 180],
        }
    )


def test_compare_period_computes_change_rate():
    df = _sample_df()
    result = compare_period(
        df, metric_cols=["비용"], group_col="캠페인", latest_date=date(2025, 1, 2), offset_days=1
    )
    assert result is not None
    row_a = result[result["캠페인"] == "A"].iloc[0]
    assert row_a["비용_이전"] == 100
    assert row_a["비용_현재"] == 150
    assert row_a["비용_변동률"] == 50.0


def test_compare_period_returns_none_when_prior_date_missing():
    df = _sample_df()
    result = compare_period(
        df, metric_cols=["비용"], group_col="캠페인", latest_date=date(2025, 1, 2), offset_days=7
    )
    assert result is None


def test_flag_threshold_marks_large_changes():
    df = pd.DataFrame({"캠페인": ["A", "B"], "비용_변동률": [50.0, 5.0]})
    result = flag_threshold(df, rate_cols=["비용_변동률"], threshold=20.0)
    assert result.loc[result["캠페인"] == "A", "판정"].iloc[0] == "확인 필요"
    assert result.loc[result["캠페인"] == "B", "판정"].iloc[0] == "정상"
