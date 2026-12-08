# -*- coding: utf-8 -*-
"""
V15.0 Phase 2 — 분류 체계 (장르·플랫폼·지역·BM) + 벤치마크 게임 카탈로그
- 검색 조건(기본 4개): 대분류, 세부 장르, 플랫폼, 지역
- 적격성 조건(지표 단위): BM 접근 방식, 매출 정의, 지표 정의  → benchmark_panel.eligibility()
- 참고 태그(유사도 표시용): 시점, 게임 모드, 서비스 구조, 제품 특성, IP
"""
from typing import Dict, List

GENRES: Dict[str, Dict] = {
    "Shooter": {"label": "슈터", "panel_status": "built",
                "sub": ["Battle Royale", "Extraction Shooter", "Hero Shooter", "Tactical Shooter",
                        "Arena / TDM", "Large-scale Combat"]},
    "RPG": {"label": "RPG", "panel_status": "not_built",
            "sub": ["MMORPG", "Action RPG", "Collectible RPG", "Roguelike"]},
    "Strategy": {"label": "전략", "panel_status": "not_built",
                 "sub": ["4X", "RTS", "Tower Defense", "Auto Battler"]},
    "Simulation": {"label": "시뮬레이션", "panel_status": "not_built",
                   "sub": ["Life Sim", "Management", "Sandbox"]},
    "Casual": {"label": "캐주얼", "panel_status": "not_built",
               "sub": ["Puzzle", "Hyper-casual", "Idle", "Party"]},
    "Sports": {"label": "스포츠", "panel_status": "not_built",
               "sub": ["Football", "Basketball", "Racing", "Fighting"]},
}
VIEWS = ["FPP", "TPP", "Quarter View", "Side View"]
REFERENCE_TAGS = {
    "game_mode": ["PvP", "PvE", "PvPvE"],
    "service": ["Single-player", "Multiplayer", "Multi-mode"],
    "product_features": ["Cross-platform", "Cross-play", "Cross-progression"],
    "ip": ["신규 IP", "기존 IP", "라이선스 IP"],
}
PLATFORMS = ["PC", "Mobile", "Console"]

# 지역 11개 — 출시 지역과 벤치마크 관측 지역은 별도로 관리
REGIONS: Dict[str, Dict] = {
    "NA":   {"label": "북미", "countries": ["US", "CA"]},
    "WEU":  {"label": "서유럽", "countries": ["GB", "DE", "FR", "ES", "IT", "NL", "BE", "AT", "CH", "IE",
                                               "PT", "SE", "NO", "DK", "FI", "PL"]},
    "KR":   {"label": "한국", "countries": ["KR"]},
    "JP":   {"label": "일본", "countries": ["JP"]},
    "GCN":  {"label": "중화권 ex-CN", "countries": ["TW", "HK", "MO"]},
    "SEA":  {"label": "동남아", "countries": ["ID", "TH", "VN", "PH", "MY", "SG", "KH", "MM", "LA"]},
    "IN":   {"label": "인도", "countries": ["IN"]},
    "LATAM": {"label": "중남미", "countries": ["BR", "MX", "AR", "CO", "CL", "PE", "EC", "VE", "UY", "BO",
                                              "PY", "CR", "PA", "GT", "DO"]},
    "MEA":  {"label": "중동·아프리카", "countries": ["SA", "AE", "EG", "TR", "ZA", "MA", "DZ", "IQ", "KW", "QA",
                                                   "OM", "BH", "JO", "NG", "KE", "IL", "PK"]},
    "CN":   {"label": "중국 본토", "countries": ["CN"]},
    "OTHER": {"label": "기타", "countries": []},  # 위에 없는 모든 국가
}
REGION_PRESETS = {
    "global_ex_cn": {"label": "글로벌 ex-CN", "regions": [r for r in REGIONS if r != "CN"]},
    "global_all":   {"label": "글로벌 전체", "regions": list(REGIONS)},
    "western":      {"label": "북미·서유럽", "regions": ["NA", "WEU"]},
    "sea":          {"label": "동남아", "regions": ["SEA"]},
    "cn":           {"label": "중국", "regions": ["CN"]},
    "in":           {"label": "인도", "regions": ["IN"]},
}
# 벤치마크 관측 범위 → 포함 지역
OBSERVATION_SCOPES = {
    "6MKT": {"label": "Newzoo 6개 시장 (미국·영국·독일·프랑스·스페인·이탈리아)",
             "countries": ["US", "GB", "DE", "FR", "ES", "IT"], "regions_partial": ["NA", "WEU"]},
    "37MKT": {"label": "Newzoo 37개 시장", "countries": None, "regions_partial": None},
    "EX_CN": {"label": "Sensor Tower 국가 합계 (중국 제외)", "countries": None, "regions_partial": None},
    "ALL_WITH_CN": {"label": "Sensor Tower 전체 국가 (중국 포함)", "countries": None, "regions_partial": None},
}


def country_region(cc: str) -> str:
    for r, d in REGIONS.items():
        if cc in d["countries"]:
            return r
    return "OTHER"


# BM: 접근 방식과 수익화 구성을 분리 (복합 선택)
BM_TAXONOMY = {
    "access": ["F2P", "B2P", "Subscription"],
    "primary_monetization": ["Cosmetic", "Gacha", "Progression", "Convenience"],
    "additional": ["Battle Pass", "DLC", "Ads", "Subscription Items"],
    "economy": ["거래 불가", "거래 가능", "유저 간 마켓"],
    "channel": ["플랫폼 스토어", "자체 결제", "외부 스토어"],
}
BM_RECOMMEND = {  # 장르별 추천 (패널 검증 후 갱신)
    "Shooter": {"access": "F2P", "items": ["Cosmetic", "Battle Pass"]},
    "RPG": {"access": "F2P", "items": ["Gacha", "Progression", "Convenience"]},
    "Strategy": {"access": "F2P", "items": ["Progression", "Convenience"]},
    "Simulation": {"access": "F2P", "items": ["Cosmetic", "Convenience", "DLC"]},
    "Casual": {"access": "F2P", "items": ["Ads", "Convenience"]},
    "Sports": {"access": "F2P", "items": ["Gacha", "Battle Pass"]},
}


def bm_to_legacy(access: str, items: List[str]) -> Dict[str, str]:
    """신규 BM 선택 → 기존 엔진 입력 (bm_ui: Launch 엔진, bm_type: Single Wave 엔진). 엔진 계산식은 변경하지 않음."""
    items = set(items or [])
    if access == "B2P":
        return {"bm_ui": "B2P Package", "bm_type": "Hardcore"}
    if access == "Subscription":
        return {"bm_ui": "Subscription", "bm_type": "Midcore"}
    if "Gacha" in items:
        return {"bm_ui": "F2P Gacha", "bm_type": "Gacha"}
    if "DLC" in items:
        return {"bm_ui": "Hybrid F2P + DLC", "bm_type": "Midcore"}
    if items & {"Cosmetic", "Battle Pass"}:
        return {"bm_ui": "F2P Cosmetic + Battle Pass", "bm_type": "F2P_Cosmetic"}
    if items & {"Progression", "Convenience", "Ads"}:
        return {"bm_ui": "F2P Consumable", "bm_type": "Casual"}
    return {"bm_ui": "F2P Cosmetic + Battle Pass", "bm_type": "Midcore"}


# 벤치마크 게임 카탈로그 — event: new_launch | f2p_conversion (서로 다른 이벤트 유형으로 관리)
GAME_CATALOG: Dict[str, Dict] = {
    "Apex Legends": {"genre": "Shooter", "sub": ["Battle Royale", "Hero Shooter"], "views": ["FPP"],
                     "access": "F2P", "monetization": ["Cosmetic", "Battle Pass", "Gacha"],
                     "platform_launch": {"PC": "2019-02", "Console": "2019-02"}, "event": "new_launch",
                     "revenue_basis": "f2p_total≈recurring", "status": "live"},
    "PUBG: BATTLEGROUNDS": {"genre": "Shooter", "sub": ["Battle Royale"], "views": ["FPP", "TPP"],
                            "access": "F2P", "monetization": ["Cosmetic", "Battle Pass"],
                            "platform_launch": {"PC": "2022-01", "Console": "2022-01"}, "event": "f2p_conversion",
                            "revenue_basis": "f2p_after_conversion", "status": "live",
                            "note": "2017 B2P 출시, 2022-01 F2P 전환 — 전환 이후만 F2P 과금 지표로 사용"},
    "Call of Duty HQ": {"genre": "Shooter", "sub": ["Arena / TDM", "Battle Royale"], "views": ["FPP"],
                        "access": "B2P", "monetization": ["Cosmetic", "Battle Pass", "DLC"],
                        "platform_launch": {"PC": "2022-10", "Console": "2022-10"}, "event": "new_launch",
                        "revenue_basis": "total_includes_premium", "status": "live"},
    "Call of Duty: Modern Warfare/Warzone": {"genre": "Shooter", "sub": ["Battle Royale"], "views": ["FPP"],
                        "access": "B2P", "monetization": ["Cosmetic", "Battle Pass", "DLC"],
                        "platform_launch": {"PC": "2020-03", "Console": "2020-03"}, "event": "new_launch",
                        "revenue_basis": "total_includes_premium", "status": "superseded",
                        "note": "Warzone(F2P)과 MW 본편(B2P) 매출 혼합 — 과금 지표 부적격"},
    "Delta Force": {"genre": "Shooter", "sub": ["Extraction Shooter", "Large-scale Combat"], "views": ["FPP", "TPP"],
                    "access": "F2P", "monetization": ["Cosmetic", "Battle Pass", "Gacha"],
                    "platform_launch": {"PC": "2024-12", "Mobile": "2025-04", "Console": "2025-08"},
                    "event": "new_launch", "revenue_basis": "f2p_total≈recurring", "status": "live",
                    "role": "platform_structure_reference"},
    "Call of Duty: Mobile": {"genre": "Shooter", "sub": ["Battle Royale", "Arena / TDM"], "views": ["FPP", "TPP"],
                             "access": "F2P", "monetization": ["Cosmetic", "Battle Pass", "Gacha"],
                             "platform_launch": {"Mobile": "2019-10"}, "event": "new_launch",
                             "revenue_basis": "store_gross", "status": "live"},
    "PUBG MOBILE": {"genre": "Shooter", "sub": ["Battle Royale"], "views": ["FPP", "TPP"],
                    "access": "F2P", "monetization": ["Cosmetic", "Battle Pass", "Gacha"],
                    "platform_launch": {"Mobile": "2018-03"}, "event": "new_launch",
                    "revenue_basis": "store_gross", "status": "live",
                    "app_scope_rule": "PUBG MOBILE 본편만 (LITE·FLASH 제외)"},
}


def taxonomy_payload() -> Dict:
    return {"genres": GENRES, "views": VIEWS, "reference_tags": REFERENCE_TAGS, "platforms": PLATFORMS,
            "regions": {k: {"label": v["label"]} for k, v in REGIONS.items()}, "region_presets": REGION_PRESETS,
            "bm": BM_TAXONOMY, "bm_recommend": BM_RECOMMEND,
            "search_conditions": ["genre_major", "sub_genres", "platforms", "regions"],
            "eligibility_conditions": ["bm_access", "revenue_definition", "metric_definition"],
            "reference_only": ["views", "game_mode", "service", "product_features", "ip"],
            "horizons": [12, 24, 36, 48, 60]}
