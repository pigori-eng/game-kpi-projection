# -*- coding: utf-8 -*-
"""
V15.0 Phase 1 — 통합 화면 입력 → 기존 엔진 호출 (엔진 계산식은 변경하지 않음)

라우팅
- 플랫폼 1개 + 12개월 + legacy_single 제공  → 기존 Single Wave 엔진(calculate_projection) 그대로
- 그 외 (플랫폼 2개 이상 또는 12개월 초과)   → 기존 Launch 엔진(product_3y) 그대로
결과에는 사용 엔진, 엔진 버전, 패널 버전, 입력값 출처(추천/수동)를 함께 기록한다.
"""
import copy
import hashlib
import json
from typing import Dict, Any, List, Optional

import taxonomy as TX
import benchmark_panel as BP
import benchmark_manager as BM

ENGINE_VERSION = "v15.0 (Phase 0-3) / engines v14.4.0"
LEGACY_STICKINESS = 0.2975  # 기존 S&O 변환에 쓰던 PUBG PC 실측 이용 빈도


def _offset_of(p: Dict) -> int:
    return int(p.get("offset_months", 0) or 0)


def build_launch_payload(req: Dict) -> Dict:
    bm = TX.bm_to_legacy(req.get("bm", {}).get("access", "F2P"), req.get("bm", {}).get("items", []))
    horizon_m = int(req.get("horizon_months", 36))
    if horizon_m % 12:
        raise ValueError("분석 기간은 12·24·36·48·60개월 중 하나")
    waves = []
    for p in req["platforms"]:
        w = {"wave_id": p.get("wave_id") or f"{p['platform'].lower()}_wave", "platform": p["platform"],
             "offset_months": _offset_of(p), "ua_budget": float(p.get("ua_budget", 0)),
             "brand_budget": float(p.get("brand_budget", 0)), "target_cpa": float(p.get("target_cpa", 5000)),
             "d1_nru_normal": 0, "prereg_users": float(p.get("prereg_users", 0)),
             "prereg_activation_rate": float(p.get("prereg_activation_rate", 0.4))}
        if p.get("identity_policy"):
            w["identity_policy"] = p["identity_policy"]
        waves.append(w)
    prod = req.get("product", {})
    return {"product_name": req.get("product_name", "Product"), "anchor_launch_date": req.get("launch_date", "2029-03-01"),
            "horizon_years": horizon_m // 12, "genre": _legacy_genre(req), "bm_ui": bm["bm_ui"],
            "reference_mode": req.get("reference_mode", "auto"), "manual_samples": req.get("manual_samples", {}),
            "quality_score": "B",  # V15: 품질 등급 입력 삭제 → 중립(×1.0) 고정
            "target_d1": float(req["retention"]["target_d1"]),
            "organic_share_of_total": float(req.get("organic_share_of_total", 0.364)),
            "region_scope": {"mode": "global_ex_cn"} if req.get("regions", {}).get("preset", "global_ex_cn") == "global_ex_cn"
                            else {"mode": "custom", "regions": _legacy_regions(req)},
            "costs": req.get("costs", {}), "strategic_hurdle": req.get("strategic_hurdle"),
            "enable_bridge": bool(req.get("enable_bridge", False)), "light": bool(req.get("light", True)),
            "waves": waves, "mode": prod.get("mode", {"ex_only": {"initial": 0.10, "target": 0.15, "ramp_days": 180},
                                                     "both": {"initial": 0.08, "target": 0.25, "ramp_days": 180}}),
            "synergy": {"retention_lift": 1.0, "monetization_lift": 1.0},
            "mode_synergy": prod.get("mode_synergy", {"enabled": False})}


def _legacy_genre(req: Dict) -> str:
    sub = req.get("game", {}).get("sub_genres") or []
    for s in ("Battle Royale", "Extraction Shooter"):
        if s in sub:
            return s
    return {"RPG": "MMORPG", "Simulation": "Simulation"}.get(req.get("game", {}).get("genre_major"), "Battle Royale")


_LEGACY_REGION = {"NA": "NA", "WEU": "EU", "KR": "KR", "JP": "JP", "SEA": "SEA", "CN": "CN", "GCN": "OTHER",
                  "IN": "OTHER", "LATAM": "OTHER", "MEA": "OTHER", "OTHER": "OTHER"}


def _legacy_regions(req: Dict) -> List[str]:
    sel = req.get("regions", {}).get("selected") or TX.REGION_PRESETS[req.get("regions", {}).get("preset", "global_ex_cn")]["regions"]
    return sorted({_LEGACY_REGION[r] for r in sel})


def route(req: Dict) -> str:
    if len(req["platforms"]) == 1 and int(req.get("horizon_months", 12)) == 12 and req.get("legacy_single"):
        return "single_wave"
    return "launch"


def input_set_id(req: Dict, panel_version: Optional[str]) -> str:
    blob = json.dumps({"req": req, "panel": panel_version, "engine": ENGINE_VERSION}, sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256(blob.encode()).hexdigest()[:12]


async def run(req: Dict, project_fn, ProjectionInput) -> Dict:
    import product_3y as P3
    panel = BM.load_panel(req.get("panel_version"))
    panel_ver = panel["version"] if panel else None
    r = route(req)
    if r == "single_wave":
        res = await project_fn(ProjectionInput(**req["legacy_single"]))
        out = {"route": r, "engine": "calculate_projection (Single Wave v14.4.0)", "result": res}
    else:
        # 기존 Launch 화면에서 만든 엔진 입력이 있으면 그대로 사용 (기존 결과와 동일 보장)
        payload = copy.deepcopy(req["launch_payload"]) if req.get("launch_payload") else build_launch_payload(req)
        res = await P3.run_product_3y(payload, project_fn, ProjectionInput)
        out = {"route": r, "engine": "run_product_3y (Launch v14.4.0)", "result": res, "engine_payload": payload}
    out["validation"] = benchmark_validation(req, out, panel) if (panel and r == "launch") else None
    out["meta"] = {"input_set_id": input_set_id(req, panel_ver), "panel_version": panel_ver, "engine_version": ENGINE_VERSION,
                   "input_provenance": req.get("input_provenance", {}),
                   "strategic_target_reference_only": req.get("strategic_target"),
                   "ai_role": "AI는 해설·보고서만 담당. 이 결과의 수치는 결정론적 엔진 산출"}
    return out


def _engine_platform_year1(res: Dict) -> Dict[str, Dict]:
    """엔진 결과에서 플랫폼별 '플랫폼 출시 후 첫 12개월' 매출·DAU (비교작 Y1과 같은 기준)."""
    out = {}
    monthly = res["monthly"]
    for p in ("PC", "Mobile", "Console"):
        key = f"rev_{p}"
        idx = [i for i, m in enumerate(monthly) if m.get(f"dau_{p}", 0) > 0]
        if not idx:
            continue
        s = idx[0]
        win = monthly[s:s + 12]
        out[p] = {"months": len(win), "revenue_krw": sum(m.get(key, 0) for m in win),
                  "avg_dau": sum(m.get(f"dau_{p}", 0) for m in win) / max(1, len(win))}
    return out


def benchmark_validation(req: Dict, out: Dict, panel: Dict) -> Dict:
    res = out["result"]
    y1 = _engine_platform_year1(res)
    tiers = req.get("scenario", {}).get("benchmark_games", {})
    rows = []
    for p, e in y1.items():
        g = tiers.get(p)
        row = {"platform": p, "engine_y1_revenue_krw": e["revenue_krw"], "engine_avg_dau": e["avg_dau"],
               "engine_scope": "출시 지역 전체 (엔진 기준)", "benchmark_game": g, "complete": e["months"] == 12}
        if p in ("PC", "Console"):
            mau = e["avg_dau"] / LEGACY_STICKINESS
            row["engine_monthly_arpu_usd"] = (e["revenue_krw"] / BP.FX / 12) / mau if mau else None
        else:
            row["engine_arpdau_krw"] = e["revenue_krw"] / (e["avg_dau"] * 365) if e["avg_dau"] else None
        if g and g in panel["games"]:
            rec = BP.recommend(panel, p, g, "6MKT")
            row["benchmark_y1_revenue_krw_6mkt"] = (rec["metrics"].get("scale_y1_revenue_krw") or {}).get("value")
            if p == "Mobile":
                sc = panel["games"][g]["platforms"]["Mobile"]["scopes"].get("6MKT", {})
                a1 = next((a for a in sc.get("annual", []) if a["year"] == 1), None)
                row["benchmark_y1_revenue_krw_6mkt"] = a1["revenue_krw"] if a1 and a1["complete"] else None
                arp = [v["value"] for k, v in rec["metrics"].items() if k.startswith("arpdau_usd_y") and v["value"]]
                row["benchmark_arpdau_krw_range"] = [min(arp) * BP.FX, max(arp) * BP.FX] if arp else None
            else:
                arpu = [v["value"] for k, v in rec["metrics"].items() if k.startswith("arpu_monthly_usd_y") and v["value"]]
                row["benchmark_monthly_arpu_usd_range"] = [min(arpu), max(arpu)] if arpu else None
            b = row.get("benchmark_y1_revenue_krw_6mkt")
            row["ratio_engine_vs_benchmark"] = (e["revenue_krw"] / b) if b else None
            row["scope_warning"] = "엔진은 출시 지역 전체, 비교작은 6개 시장(미국·서유럽) 기준 — 비율은 규모 감각용, 같은 범위 비교 아님"
        rows.append(row)
    df = panel["games"].get("Delta Force", {}).get("platforms", {})
    diag = None
    if {"PC", "Mobile"} <= set(y1):
        e_dau_ratio = y1["Mobile"]["avg_dau"] / max(1, y1["PC"]["avg_dau"])
        e_arp_ratio = ((y1["Mobile"]["revenue_krw"] / max(1, y1["Mobile"]["avg_dau"])) /
                       (y1["PC"]["revenue_krw"] / max(1, y1["PC"]["avg_dau"])))
        df_dau = df_arp = None
        try:
            pc1 = next(a for a in df["PC"]["annual"] if a["year"] == 1)
            mb1 = next(a for a in df["Mobile"]["scopes"]["6MKT"]["annual"] if a["year"] == 1)
            st = panel.get("stickiness", {}).get("Delta Force|PC")
            if st and pc1.get("mau6_avg") and mb1.get("dau_avg"):
                pc_dau = pc1["mau6_avg"] * st
                df_dau = mb1["dau_avg"] / pc_dau
                df_arp = (mb1["revenue_usd"] / mb1["dau_avg"]) / (pc1["revenue_usd"] / pc_dau)
        except (KeyError, StopIteration):
            pass
        diag = {"engine_mobile_to_pc_dau": e_dau_ratio, "engine_mobile_to_pc_rev_per_dau": e_arp_ratio,
                "delta_force_6mkt_mobile_to_pc_dau": df_dau, "delta_force_6mkt_mobile_to_pc_rev_per_dau": df_arp,
                "note": "Delta Force(구조 유사작) 6개 시장, 각 플랫폼 출시 후 12개월. PC DAU는 MAU×이용 빈도 환산값. 진단용이며 입력이 아님"}
    return {"rows": rows, "platform_diagnostic": diag,
            "principle": "비교작 규모는 검증선. GW 유입 규모는 사전등록·UA·브랜딩 계획에서 결정됨"}
