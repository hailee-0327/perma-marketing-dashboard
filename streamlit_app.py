"""마케팅 성과 대시보드.

data/channel/YYYY-MM-DD.csv (채널 리포트), data/appsflyer/YYYY-MM-DD.csv (어트리뷰션)
폴더에 일별로 쌓인 파일들을 자동으로 모두 읽어서 병합/전처리한 뒤 EDA + 시각화를 보여준다.

데이터가 갱신되면(=폴더에 새 날짜 CSV가 추가되면) 캐시가 자동 무효화되어
다음 새로고침 때 새 파일이 반영된다 (파일 목록의 mtime 합을 캐시 키에 포함).
"""

from __future__ import annotations

import glob
import os
import sys
from pathlib import Path

import altair as alt
import pandas as pd

import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parent))

from lib.comparisons import compare_period, flag_threshold
from lib.creative import parse_creative_name

st.set_page_config(
    page_title="마케팅 성과 대시보드",
    page_icon=":material/monitoring:",
    layout="wide",
)

DATA_DIR = os.path.join(os.path.dirname(__file__), "data")
CHART_HEIGHT = 320


# =============================================================================
# 데이터 로딩 + 전처리 + 조인 (폴더 내 모든 파일 자동 스캔)
# =============================================================================


CHANNEL_DIR = os.path.join(DATA_DIR, "channel")
APPSFLYER_DIR = os.path.join(DATA_DIR, "appsflyer")


def _dir_fingerprint(folder: str) -> str:
    """폴더 내 CSV 파일들의 경로+수정시각을 캐시 키로 사용 (새 파일 추가 감지)."""
    files = sorted(glob.glob(os.path.join(folder, "*.csv")))
    return "|".join(f"{f}:{os.path.getmtime(f)}" for f in files)


@st.cache_data(show_spinner="데이터 로딩 중...")
def load_channel_data(fingerprint: str) -> pd.DataFrame:
    files = sorted(glob.glob(os.path.join(CHANNEL_DIR, "*.csv")))
    if not files:
        return pd.DataFrame()
    df = pd.concat((pd.read_csv(f) for f in files), ignore_index=True)
    df["일"] = pd.to_datetime(df["일"])
    return df


@st.cache_data(show_spinner="데이터 로딩 중...")
def load_appsflyer_data(fingerprint: str) -> pd.DataFrame:
    files = sorted(glob.glob(os.path.join(APPSFLYER_DIR, "*.csv")))
    if not files:
        return pd.DataFrame()
    df = pd.concat((pd.read_csv(f) for f in files), ignore_index=True)
    df["일"] = pd.to_datetime(df["일"])
    return df


JOIN_KEYS = ["일", "캠페인", "그룹", "소재"]


@st.cache_data(show_spinner="조인 중...")
def build_joined(channel_df: pd.DataFrame, af_df: pd.DataFrame) -> pd.DataFrame:
    """일/캠페인/그룹/소재 기준으로 채널 리포트 + 앱스플라이어 어트리뷰션 조인.

    두 소스 모두 클릭/회원가입/구매/구매매출을 갖고 있어 접미사로 구분한다.
    - _채널: 매체가 자체 보고한 수치 (과대 계상되는 경향)
    - _AF: 앱스플라이어가 실제 기여로 인정한 수치 (기준값으로 사용)
    """
    if channel_df.empty:
        return pd.DataFrame()

    merged = channel_df.merge(
        af_df,
        on=JOIN_KEYS,
        how="left",
        suffixes=("_채널", "_AF"),
    )
    merged = merged.rename(
        columns={
            "클릭_채널": "클릭_채널",
            "클릭_AF": "클릭_AF",
        }
    )
    for col in ["클릭_AF", "회원가입_AF", "구매_AF", "구매매출_AF"]:
        if col in merged.columns:
            merged[col] = merged[col].fillna(0)

    merged["CTR_채널"] = (merged["클릭_채널"] / merged["노출"] * 100).round(2)
    merged["CPA_AF"] = (merged["비용"] / merged["구매_AF"].replace(0, pd.NA)).round(0)
    merged["ROAS_AF"] = (merged["구매매출_AF"] / merged["비용"] * 100).round(1)
    merged["전환격차율"] = (
        (merged["구매_채널"] - merged["구매_AF"]) / merged["구매_채널"].replace(0, pd.NA) * 100
    ).round(1)

    parsed = merged["소재"].apply(parse_creative_name).apply(pd.Series)
    merged = pd.concat([merged, parsed], axis=1)

    return merged


channel_raw = load_channel_data(_dir_fingerprint(CHANNEL_DIR))
af_raw = load_appsflyer_data(_dir_fingerprint(APPSFLYER_DIR))

if channel_raw.empty:
    st.warning(
        f"`{CHANNEL_DIR}` 폴더에 CSV 파일이 없습니다. "
        "채널 리포트 CSV를 `data/channel/YYYY-MM-DD.csv` 형태로 넣으면 자동으로 반영됩니다."
    )
    st.stop()

df = build_joined(channel_raw, af_raw)


# =============================================================================
# 사이드바 필터
# =============================================================================

with st.sidebar:
    st.markdown("### 필터")
    min_date, max_date = df["일"].min().date(), df["일"].max().date()
    date_range = st.date_input(
        "날짜 범위", value=(min_date, max_date), min_value=min_date, max_value=max_date
    )
    channels = st.multiselect(
        "채널", options=sorted(df["채널"].unique()), default=sorted(df["채널"].unique())
    )
    campaigns = st.multiselect(
        "캠페인",
        options=sorted(df["캠페인"].unique()),
        default=sorted(df["캠페인"].unique()),
    )
    if st.button(":material/restart_alt: 초기화", type="tertiary"):
        st.session_state.clear()
        st.rerun()

if isinstance(date_range, tuple) and len(date_range) == 2:
    start, end = date_range
else:
    start, end = min_date, max_date

mask = (
    (df["일"].dt.date >= start)
    & (df["일"].dt.date <= end)
    & (df["채널"].isin(channels))
    & (df["캠페인"].isin(campaigns))
)
fdf = df[mask]

if fdf.empty:
    st.info("선택한 필터에 해당하는 데이터가 없습니다.")
    st.stop()


# =============================================================================
# KPI 카드
# =============================================================================

st.markdown("# :material/monitoring: 마케팅 성과 대시보드")
st.caption(
    f"데이터 소스: `data/channel/` {len(glob.glob(os.path.join(CHANNEL_DIR, '*.csv')))}개 / "
    f"`data/appsflyer/` {len(glob.glob(os.path.join(APPSFLYER_DIR, '*.csv')))}개 · "
    f"기간 {fdf['일'].min().date()} ~ {fdf['일'].max().date()}"
)

total_impr = int(fdf["노출"].sum())
total_click = int(fdf["클릭_채널"].sum())
total_cost = int(fdf["비용"].sum())
total_purchase_af = int(fdf["구매_AF"].sum())
total_revenue_af = int(fdf["구매매출_AF"].sum())
ctr = round(total_click / total_impr * 100, 2) if total_impr else 0
cpa = round(total_cost / total_purchase_af) if total_purchase_af else 0
roas = round(total_revenue_af / total_cost * 100, 1) if total_cost else 0

k1, k2, k3 = st.columns(3)
k1.metric("노출", f"{total_impr:,}")
k2.metric("클릭", f"{total_click:,}", help="채널 리포트 기준")
k3.metric("비용", f"₩{total_cost:,}")

k4, k5, k6 = st.columns(3)
k4.metric("구매(AF)", f"{total_purchase_af:,}", help="앱스플라이어 기여 인정 기준")
k5.metric("CPA(AF)", f"₩{cpa:,}")
k6.metric("ROAS(AF)", f"{roas}%")

st.divider()

tab_summary, tab_alerts, tab_detail, tab_creative = st.tabs(
    ["오늘의 요약", "이상 신호", "채널·캠페인 상세", "소재 성과"]
)

latest_date = fdf["일"].max().date()


# =============================================================================
# 탭 1: 오늘의 요약 (보고용)
# =============================================================================

with tab_summary:
    dod = compare_period(
        fdf,
        metric_cols=["비용", "구매매출_AF"],
        group_col="채널",
        latest_date=latest_date,
        offset_days=1,
    )

    if dod is None:
        st.info("전일 데이터 없음 — 비교 불가")
    else:
        cost_change = (
            round(
                (dod["비용_현재"].sum() - dod["비용_이전"].sum())
                / dod["비용_이전"].sum()
                * 100,
                1,
            )
            if dod["비용_이전"].sum()
            else 0.0
        )
        revenue_change = (
            round(
                (dod["구매매출_AF_현재"].sum() - dod["구매매출_AF_이전"].sum())
                / dod["구매매출_AF_이전"].sum()
                * 100,
                1,
            )
            if dod["구매매출_AF_이전"].sum()
            else 0.0
        )

        arrow_cost = "▲" if cost_change >= 0 else "▼"
        arrow_rev = "▲" if revenue_change >= 0 else "▼"
        st.markdown(
            f"**요약**: 비용 ₩{total_cost:,}(전일比 {arrow_cost}{abs(cost_change)}%), "
            f"구매매출(AF) ₩{total_revenue_af:,}(전일比 {arrow_rev}{abs(revenue_change)}%)"
        )

    st.divider()

    daily = (
        fdf.groupby("일")[["비용", "구매매출_AF", "클릭_채널", "구매_AF"]]
        .sum()
        .reset_index()
    )

    c1, c2 = st.columns(2)
    with c1:
        melted = daily.melt(
            id_vars="일", value_vars=["비용", "구매매출_AF"], var_name="지표", value_name="값"
        )
        chart = (
            alt.Chart(melted)
            .mark_line(point=True)
            .encode(
                x=alt.X("일:T", title=None),
                y=alt.Y("값:Q", title=None),
                color=alt.Color("지표:N", legend=alt.Legend(orient="bottom")),
                tooltip=["일:T", "지표:N", alt.Tooltip("값:Q", format=",.0f")],
            )
            .properties(height=CHART_HEIGHT, title="비용 vs 구매매출(AF)")
        )
        st.altair_chart(chart)
    with c2:
        melted2 = daily.melt(
            id_vars="일", value_vars=["클릭_채널", "구매_AF"], var_name="지표", value_name="값"
        )
        chart2 = (
            alt.Chart(melted2)
            .mark_bar()
            .encode(
                x=alt.X("일:T", title=None),
                y=alt.Y("값:Q", title=None),
                color=alt.Color("지표:N", legend=alt.Legend(orient="bottom")),
                xOffset="지표:N",
                tooltip=["일:T", "지표:N", alt.Tooltip("값:Q", format=",.0f")],
            )
            .properties(height=CHART_HEIGHT, title="클릭 vs 구매(AF)")
        )
        st.altair_chart(chart2)


# =============================================================================
# 탭 2: 이상 신호 / 알림
# =============================================================================

with tab_alerts:
    st.caption("전일 대비(DoD) ±20%p 이상 변동한 캠페인을 표시합니다.")

    dod_campaign = compare_period(
        fdf,
        metric_cols=["비용", "구매매출_AF"],
        group_col="캠페인",
        latest_date=latest_date,
        offset_days=1,
    )

    if dod_campaign is None:
        st.info("비교 데이터 없음 — 전일 데이터가 폴더에 없습니다.")
    else:
        flagged = flag_threshold(
            dod_campaign, rate_cols=["비용_변동률", "구매매출_AF_변동률"], threshold=20.0
        )
        alert_rows = flagged[flagged["판정"] == "확인 필요"]
        normal_rows = flagged[flagged["판정"] == "정상"]

        if alert_rows.empty:
            st.success("임계치를 넘는 변동 없음")
        else:
            st.dataframe(alert_rows, hide_index=True, width="stretch")

        with st.expander(f"정상 범위 캠페인 ({len(normal_rows)}개)"):
            st.dataframe(normal_rows, hide_index=True, width="stretch")


# =============================================================================
# 탭 3: 채널·캠페인 상세 비교
# =============================================================================

with tab_detail:
    st.markdown("### 채널별 성과")
    by_channel = (
        fdf.groupby("채널")[["노출", "클릭_채널", "비용", "구매_AF", "구매매출_AF"]]
        .sum()
        .reset_index()
    )
    by_channel["ROAS(%)"] = (by_channel["구매매출_AF"] / by_channel["비용"] * 100).round(1)
    by_channel["CPA(AF)"] = (by_channel["비용"] / by_channel["구매_AF"]).round(0)

    cc1, cc2 = st.columns([1, 1.4])
    with cc1:
        pie = (
            alt.Chart(by_channel)
            .mark_arc(innerRadius=60)
            .encode(
                theta="비용:Q",
                color=alt.Color("채널:N", legend=alt.Legend(orient="bottom")),
                tooltip=["채널:N", alt.Tooltip("비용:Q", format=",.0f")],
            )
            .properties(height=CHART_HEIGHT, title="채널별 비용 비중")
        )
        st.altair_chart(pie)
    with cc2:
        st.dataframe(
            by_channel.sort_values("비용", ascending=False),
            hide_index=True,
            column_config={
                "비용": st.column_config.NumberColumn(format="₩%d"),
                "구매매출_AF": st.column_config.NumberColumn(format="₩%d"),
                "ROAS(%)": st.column_config.NumberColumn(format="%.1f%%"),
                "CPA(AF)": st.column_config.NumberColumn(format="₩%d"),
            },
            height=CHART_HEIGHT,
        )

    st.markdown("### 캠페인별 성과")
    by_campaign = (
        fdf.groupby(["채널", "캠페인"])[["노출", "클릭_채널", "비용", "구매_AF", "구매매출_AF"]]
        .sum()
        .reset_index()
    )
    by_campaign["ROAS(%)"] = (by_campaign["구매매출_AF"] / by_campaign["비용"] * 100).round(1)

    campaign_gap = (
        fdf.groupby(["채널", "캠페인"])[["구매_채널", "구매_AF"]].sum().reset_index()
    )
    campaign_gap["격차율(%)"] = (
        (campaign_gap["구매_채널"] - campaign_gap["구매_AF"]) / campaign_gap["구매_채널"] * 100
    ).round(1)
    by_campaign = by_campaign.merge(
        campaign_gap[["채널", "캠페인", "격차율(%)"]], on=["채널", "캠페인"]
    )

    sort_low_roas = st.checkbox("ROAS 낮은 순 정렬")
    by_campaign = by_campaign.sort_values("ROAS(%)", ascending=sort_low_roas)

    st.dataframe(
        by_campaign,
        hide_index=True,
        width="stretch",
        column_config={
            "비용": st.column_config.NumberColumn(format="₩%d"),
            "구매매출_AF": st.column_config.NumberColumn(format="₩%d"),
            "ROAS(%)": st.column_config.ProgressColumn(
                format="%.0f%%",
                min_value=0,
                max_value=float(by_campaign["ROAS(%)"].max() or 100),
            ),
        },
    )

    st.markdown("### 채널 리포트 vs 앱스플라이어 전환 격차")
    st.caption(
        "채널이 자체 보고한 구매 건수 대비 앱스플라이어가 실제 기여로 인정한 건수의 차이(%). "
        "양수면 채널이 과대 계상, 음수면 과소 계상."
    )
    gap = fdf.groupby("채널")[["구매_채널", "구매_AF"]].sum().reset_index()
    gap["격차율(%)"] = ((gap["구매_채널"] - gap["구매_AF"]) / gap["구매_채널"] * 100).round(1)
    st.dataframe(gap, hide_index=True, width="stretch")


# =============================================================================
# 탭 4: 소재 성과 분석
# =============================================================================

with tab_creative:
    st.markdown("### 소재타입별 성과")
    by_type = (
        fdf.groupby("소재타입")
        .agg(
            노출=("노출", "sum"),
            클릭_채널=("클릭_채널", "sum"),
            비용=("비용", "sum"),
            구매매출_AF=("구매매출_AF", "sum"),
        )
        .reset_index()
    )
    by_type["CTR(%)"] = (by_type["클릭_채널"] / by_type["노출"] * 100).round(2)
    by_type["ROAS(%)"] = (by_type["구매매출_AF"] / by_type["비용"] * 100).round(1)
    st.dataframe(by_type, hide_index=True, width="stretch")

    st.markdown("### A/B 비교")
    ab_df = fdf[fdf["AB구분"].notna()]
    if ab_df.empty:
        st.info("A/B 태그가 있는 소재가 없습니다.")
    else:
        ab_summary = (
            ab_df.groupby(["컨셉", "AB구분"])
            .agg(비용=("비용", "sum"), 구매매출_AF=("구매매출_AF", "sum"))
            .reset_index()
        )
        ab_summary["ROAS(%)"] = (
            ab_summary["구매매출_AF"] / ab_summary["비용"] * 100
        ).round(1)
        st.dataframe(
            ab_summary.sort_values(["컨셉", "AB구분"]), hide_index=True, width="stretch"
        )

    with st.expander("소재 단위 원본 데이터 (조인 결과 전체)"):
        st.dataframe(fdf, hide_index=True, width="stretch")
