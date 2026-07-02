import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from lib.creative import parse_creative_name


def test_parses_type_concept_season_ab_version():
    result = parse_creative_name("VID_플러스멤버십_겨울_A_v1")
    assert result == {
        "소재타입": "영상",
        "컨셉": "플러스멤버십",
        "AB구분": "A",
        "버전": "v1",
    }


def test_parses_without_ab_tag():
    result = parse_creative_name("CRS_할인쿠폰_겨울_v1")
    assert result == {
        "소재타입": "캐러셀",
        "컨셉": "할인쿠폰",
        "AB구분": None,
        "버전": "v1",
    }


def test_maps_all_known_prefixes():
    assert parse_creative_name("IMG_x_y_v1")["소재타입"] == "이미지"
    assert parse_creative_name("TXT_x_y_v1")["소재타입"] == "텍스트"


def test_unrecognized_name_falls_back_to_uncategorized():
    result = parse_creative_name("이상한이름")
    assert result == {
        "소재타입": "미분류",
        "컨셉": "이상한이름",
        "AB구분": None,
        "버전": None,
    }
