"""소재명 파싱 유틸.

관찰된 패턴: {소재타입}_{컨셉}_{시즌/카테고리}_{AB구분}_{버전}
AB구분은 생략될 수 있음. dashboard/docs/data-conventions.md 참고.
"""

import re

_TYPE_MAP = {
    "VID": "영상",
    "IMG": "이미지",
    "CRS": "캐러셀",
    "TXT": "텍스트",
}

_PATTERN = re.compile(
    r"^(?P<type>VID|IMG|CRS|TXT)_(?P<concept>[^_]+)_(?P<season>[^_]+)"
    r"(?:_(?P<ab>[A-Z]))?_(?P<version>v\d+)$"
)


def parse_creative_name(name: str) -> dict:
    match = _PATTERN.match(name)
    if not match:
        return {"소재타입": "미분류", "컨셉": name, "AB구분": None, "버전": None}

    groups = match.groupdict()
    return {
        "소재타입": _TYPE_MAP[groups["type"]],
        "컨셉": groups["concept"],
        "AB구분": groups["ab"],
        "버전": groups["version"],
    }
