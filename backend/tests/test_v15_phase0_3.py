# -*- coding: utf-8 -*-
"""V15.0 Phase 0~3 승인 테스트 — 기존 결과 보존 / 신규 기능 검증"""
import sys, os, json, asyncio, copy, math
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), 'golden'))
import pytest
import main as M
import product_3y as P
import taxonomy as TX
import benchmark_manager as BM
import benchmark_panel as BP
import projection_orchestrator as ORCH
import make_golden as G

GOLD = json.load(open(os.path.join(os.path.dirname(__file__), "golden", "legacy_v14_4_0.json")))
PANEL = BM.load_panel()
needs_panel = pytest.mark.skipif(PANEL is None, reason="승인된 벤치마크 패널 없음")


def run(c):
    return asyncio.get_event_loop().run_until_complete(c) if False else asyncio.run(c)


# ── 1. Legacy Regression ──
def test_legacy_single_wave_unchanged():
    for k, v in G.SINGLE_CASES.items():
        r = run(M.calculate_projection(M.ProjectionInput(**v)))
        assert G.single_fingerprint(r) == GOLD[k], k


def test_legacy_launch_unchanged():
    r = run(P.run_product_3y(copy.deepcopy(G.GW), M.calculate_projection, M.ProjectionInput))
    fp = G.multi_fingerprint(r)
    assert fp["annual"] == GOLD["gw_launch_36m"]["annual"]
    assert fp["monthly_rev"] == GOLD["gw_launch_36m"]["monthly_rev"]
    assert [round(x / 1e8) for x in fp["annual"]] == [883, 1142, 1141]


# ── 2. UI Integration (통합 입력 → 기존 엔진, 결과 동일) ──
def unified_from_gw():
    g = G.GW
    return {"product_name": "GW", "launch_date": g["anchor_launch_date"], "horizon_months": 36,
            "game": {"genre_major": "Shooter", "sub_genres": ["Battle Royale", "Extraction Shooter"]},
            "platforms": [{**w} for w in g["waves"]], "regions": {"preset": "global_ex_cn"},
            "bm": {"access": "F2P", "items": ["Cosmetic", "Battle Pass"]}, "retention": {"target_d1": 0.5},
            "organic_share_of_total": 0.4, "costs": g["costs"], "light": True,
            "product": {"mode": g["mode"], "mode_synergy": g["mode_synergy"]}}


def test_unified_launch_route_matches_legacy():
    out = run(ORCH.run(unified_from_gw(), M.calculate_projection, M.ProjectionInput))
    assert out["route"] == "launch"
    assert G.multi_fingerprint(out["result"])["annual"] == GOLD["gw_launch_36m"]["annual"]
    assert out["meta"]["engine_version"].startswith("v15.0")


def test_unified_single_route_matches_legacy():
    req = {"platforms": [{"platform": "PC"}], "horizon_months": 12, "legacy_single": G.SINGLE_CASES["single_benchmark_pc"]}
    out = run(ORCH.run(req, M.calculate_projection, M.ProjectionInput))
    assert out["route"] == "single_wave"
    assert G.single_fingerprint(out["result"]) == GOLD["single_benchmark_pc"]


# ── 3. Neutrality / Target Independence ──
def test_target_reference_only():
    a = unified_from_gw(); b = unified_from_gw()
    a["strategic_target"] = {"5y_krw": 1.665e12}; b["strategic_target"] = {"5y_krw": 9.9e12}
    ra = run(ORCH.run(a, M.calculate_projection, M.ProjectionInput))
    rb = run(ORCH.run(b, M.calculate_projection, M.ProjectionInput))
    assert G.multi_fingerprint(ra["result"]) == G.multi_fingerprint(rb["result"])


def test_quality_grade_removed_is_neutral():
    assert ORCH.build_launch_payload(unified_from_gw())["quality_score"] == "B"
    assert M.QUALITY_SCORES["B"] == 1.0


# ── 4. Account Deduplication (2·3개 플랫폼, 동시 출시) ──
@pytest.mark.parametrize("offsets", [(0, 6, 12), (0, 0, 0)])
def test_dedup_three_platforms(offsets):
    req = unified_from_gw()
    for w, o in zip(req["platforms"], offsets):
        w["offset_months"] = o
    res = run(ORCH.run(req, M.calculate_projection, M.ProjectionInput))["result"]
    for m in res["monthly"]:
        plats = [m.get(f"dau_{p}", 0) for p in ("PC", "Mobile", "Console")]
        assert m["unique_dau"] <= sum(plats) + 1
        assert m["unique_dau"] >= max(plats) - 1


def test_platform_revenue_sums_to_total_with_synergy():
    res = run(P.run_product_3y(copy.deepcopy(G.GW), M.calculate_projection, M.ProjectionInput))
    for m in res["monthly"]:
        s = sum(m.get(f"rev_{p}", 0) for p in ("PC", "Mobile", "Console"))
        assert abs(s - m["revenue_krw"]) <= max(1.0, 1e-6 * m["revenue_krw"])


# ── 5. Data Validation (Benchmark Manager) ──
@needs_panel
def test_apex_annual_revenue_reproduced():
    pc = PANEL["games"]["Apex Legends"]["platforms"]["PC"]["annual"]
    co = PANEL["games"]["Apex Legends"]["platforms"]["Console"]["annual"]
    tot = [round((a["revenue_krw"] + b["revenue_krw"]) / 1e8) for a, b in zip(pc[:5], co[:5])]
    assert [abs(x - y) <= 1 for x, y in zip(tot, [3656, 3793, 6763, 5666, 3668])] == [True] * 5


@needs_panel
def test_validation_rules_fired():
    reg = BM._load_registry()
    codes = {i["code"] for d in reg["datasets"].values() for i in d["issues"]}
    assert {"duplicate_key_conflict", "mixed_market_scope", "overlap_base_title_unverified",
            "retention_includes_cn", "coverage_starts_after_launch"} <= codes


@needs_panel
def test_unobserved_retention_not_zero():
    ver = BM._load_registry()["current_panel"]
    import pandas as pd
    o = pd.read_csv(os.path.join(BM.PANEL_DIR, f"{ver}_observations.csv.gz"), dtype={"date": str})
    r = o[(o.game == "Delta Force") & (o.metric == "ret_d365")]
    late = r[r.date >= "2025-12"]
    assert len(late) and late["value"].isna().all() and (late["observed"] == False).all()


@needs_panel
def test_mau_existing_not_return_users():
    assert "복귀율 근거로 사용 금지" in BM.METRIC_DEFS["mau_existing"]


@needs_panel
def test_mobile_metrics_not_double_counted():
    sc = PANEL["games"]["Call of Duty: Mobile"]["platforms"]["Mobile"]["scopes"]["6MKT"]["annual"]
    y2 = next(a for a in sc if a["year"] == 2)
    assert 4e6 < y2["dau_avg"] < 8e6          # 6개 시장 DAU 400~800만 (중복 합산 시 2,000만 이상)
    assert 100 < y2["arpdau_usd"] * BP.FX < 250


# ── 6. 적격성 · 등급 · 추천 ──
def test_metric_level_eligibility():
    assert BP.eligibility("Call of Duty HQ", "retention")["eligible"]
    assert not BP.eligibility("Call of Duty HQ", "revenue")["eligible"]
    assert BP.eligibility("PUBG: BATTLEGROUNDS", "revenue").get("event") == "f2p_conversion"


@needs_panel
def test_tiers_named_mode_and_consistent_source():
    mt = BP.match(PANEL, "Shooter", ["Battle Royale"], ["PC"], ["NA", "WEU"])
    t = BP.tiers(PANEL, mt["games"], "PC")
    assert t["mode"] == "named" and t["pick"]["best"] == "Apex Legends"
    assert all(r["eligible"] for r in t["ranked"])
    assert any("생존자 편향" in w for w in t["warnings"])
    rec = BP.recommend(PANEL, "PC", t["pick"]["best"])
    assert {v["source_game"] for v in rec["metrics"].values()} == {"Apex Legends"}  # 한 게임의 일관된 지표


@needs_panel
def test_missing_metrics_left_blank():
    rec = BP.recommend(PANEL, "Mobile", "Call of Duty: Mobile")
    assert "ret_d1" not in rec["metrics"] and any("리텐션" in m for m in rec["missing"])


def test_non_built_genre_falls_back():
    p = PANEL or {"games": {}}
    assert BP.match(p, "RPG", ["MMORPG"], ["PC"], ["KR"])["level"] == 4


# ── 7. 패널 버전 고정 · 메타 기록 ──
@needs_panel
def test_projection_records_versions():
    out = run(ORCH.run(unified_from_gw(), M.calculate_projection, M.ProjectionInput))
    assert out["meta"]["panel_version"] == PANEL["version"] and len(out["meta"]["input_set_id"]) == 12
    assert out["validation"]["rows"]


# ── 8. AI 분리 ──
def test_ai_model_config():
    pl = M.build_openai_payload("x", "gpt-6.2-sol")
    assert pl["model"] == "gpt-6.2-sol" and pl["reasoning_effort"] in ("low", "medium", "high", "xhigh")
    assert "temperature" not in pl
    assert "max_tokens" in M.build_openai_payload("x", "gpt-4o")


def test_taxonomy_bm_mapping():
    assert TX.bm_to_legacy("F2P", ["Cosmetic", "Battle Pass"])["bm_ui"] == "F2P Cosmetic + Battle Pass"
    assert TX.bm_to_legacy("B2P", [])["bm_ui"] == "B2P Package"
    assert len(TX.REGIONS) == 11 and "CN" not in TX.REGION_PRESETS["global_ex_cn"]["regions"]


def test_launch_payload_passthrough_identical():
    req = {"platforms": G.GW["waves"], "horizon_months": 36, "launch_payload": copy.deepcopy(G.GW)}
    out = run(ORCH.run(req, M.calculate_projection, M.ProjectionInput))
    fp = G.multi_fingerprint(out["result"])
    assert fp["annual"] == GOLD["gw_launch_36m"]["annual"] and fp["monthly_rev"] == GOLD["gw_launch_36m"]["monthly_rev"]
