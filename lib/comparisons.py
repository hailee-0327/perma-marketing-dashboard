"""DoD/WoW 비교 계산 유틸."""

from datetime import date, timedelta

import pandas as pd


def compare_period(
    df: pd.DataFrame,
    metric_cols: list[str],
    group_col: str,
    latest_date: date,
    offset_days: int,
) -> pd.DataFrame | None:
    prior_date = latest_date - timedelta(days=offset_days)

    dates_present = set(df["일"].dt.date)
    if latest_date not in dates_present or prior_date not in dates_present:
        return None

    latest = df[df["일"].dt.date == latest_date].groupby(group_col)[metric_cols].sum()
    prior = df[df["일"].dt.date == prior_date].groupby(group_col)[metric_cols].sum()

    merged = latest.join(prior, how="outer", lsuffix="_현재", rsuffix="_이전").fillna(0)

    for metric in metric_cols:
        cur, prev = f"{metric}_현재", f"{metric}_이전"
        merged[f"{metric}_변동률"] = merged.apply(
            lambda row: round((row[cur] - row[prev]) / row[prev] * 100, 1)
            if row[prev] != 0
            else 0.0,
            axis=1,
        )

    return merged.reset_index()


def flag_threshold(
    df: pd.DataFrame, rate_cols: list[str], threshold: float = 20.0
) -> pd.DataFrame:
    df = df.copy()
    exceeds = df[rate_cols].abs().max(axis=1) >= threshold
    df["판정"] = exceeds.map({True: "확인 필요", False: "정상"})
    return df
