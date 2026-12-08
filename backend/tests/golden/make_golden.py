"""V15 Legacy Regression 기준값 생성 (V14.4.0 엔진 기준). 재생성 금지 — 기준이 바뀌면 사유를 기록할 것."""
import sys, os, json, asyncio
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', '..'))
import main as M, product_3y as P

SINGLE_CASES = {
 "single_benchmark_pc": dict(launch_date="2029-03-01", projection_days=365,
   retention=dict(selected_games=[], target_d1_retention={"best":0.6,"normal":0.5,"worst":0.4}),
   nru=dict(selected_games=[], d1_nru={"best":12000,"normal":10000,"worst":8000}, ua_budget=1e10, target_cpa=7500),
   revenue={}, blending={"weight":0,"genre":"Battle Royale","platforms":["PC"],"benchmark_only":True},
   quality_score="B", bm_type="F2P_Cosmetic", regions=["global"], advanced={"arppu_unit":"daily"}),
 "single_mobile_midcore": dict(launch_date="2029-03-01", projection_days=180,
   retention=dict(selected_games=[], target_d1_retention={"best":0.5,"normal":0.4,"worst":0.3}),
   nru=dict(selected_games=[], d1_nru={"best":30000,"normal":20000,"worst":10000}, ua_budget=5e9, target_cpa=4000),
   revenue={}, blending={"weight":0,"genre":"Battle Royale","platforms":["Mobile"],"benchmark_only":True},
   quality_score="B", bm_type="Midcore", regions=["global"], advanced={"arppu_unit":"daily"}),
}
GW = {"product_name":"GW","anchor_launch_date":"2029-03-01","horizon_years":3,"genre":"Battle Royale","bm_ui":"F2P Cosmetic + Battle Pass",
 "reference_mode":"auto","manual_samples":{},"quality_score":"B","target_d1":0.5,"organic_share_of_total":0.4,"region_scope":{"mode":"global_ex_cn"},
 "costs":{"dev_cost_total_krw":30000000000,"annual_hr_cost_krw":10000000000},"enable_bridge":False,"light":True,
 "waves":[{"wave_id":"pc_launch","platform":"PC","offset_months":0,"ua_budget":15000000000,"brand_budget":10000000000,"target_cpa":7500,"d1_nru_normal":0,"prereg_users":3000000,"prereg_activation_rate":0.4},
  {"wave_id":"mobile_global","platform":"Mobile","offset_months":6,"ua_budget":20000000000,"brand_budget":5000000000,"target_cpa":4000,"d1_nru_normal":0,"prereg_users":3000000,"prereg_activation_rate":0.4,"identity_policy":{"adoption":{"initial":0.05,"target":0.25,"ramp_days":180,"source":"scenario_prior"},"same_day_overlap":{"initial":0.2,"target":0.1,"ramp_days":90,"source":"scenario_prior"}}},
  {"wave_id":"console_global","platform":"Console","offset_months":12,"ua_budget":3000000000,"brand_budget":2000000000,"target_cpa":9000,"d1_nru_normal":0,"prereg_users":500000,"prereg_activation_rate":0.4,"identity_policy":{"adoption":{"initial":0.05,"target":0.3,"ramp_days":180,"source":"scenario_prior"},"same_day_overlap":{"initial":0.05,"target":0.15,"ramp_days":90,"source":"scenario_prior"}}}],
 "mode":{"ex_only":{"initial":0.1,"target":0.15,"ramp_days":180},"both":{"initial":0.08,"target":0.25,"ramp_days":180}},
 "synergy":{"retention_lift":1.0,"monetization_lift":1.0},
 "mode_synergy":{"enabled":True,"ex_retention_lift":0.05,"both_retention_lift":0.15,"ex_monetization_lift":0.03,"both_monetization_lift":0.1,"ramp_days":180,"cap_retention_multiplier":1.08,"cap_monetization_multiplier":1.06}}

def single_fingerprint(r):
    return {sc: {"gross": round(r["summary"][sc]["gross_revenue"], 2), "peak_dau": r["summary"][sc]["peak_dau"]} for sc in ("best","normal","worst")}
def multi_fingerprint(r):
    return {"annual": [round(a["gross_revenue_krw"], 0) for a in r["annual_summary"]],
            "peak_udau": round(r["total"]["peak_unique_dau"]), "monthly_rev": [round(m["revenue_krw"], 0) for m in r["monthly"]]}

async def build():
    out = {}
    for k, v in SINGLE_CASES.items():
        out[k] = single_fingerprint(await M.calculate_projection(M.ProjectionInput(**v)))
    out["gw_launch_36m"] = multi_fingerprint(await P.run_product_3y(GW, M.calculate_projection, M.ProjectionInput))
    return out
if __name__ == "__main__":
    g = asyncio.run(build())
    json.dump(g, open(os.path.join(os.path.dirname(__file__), "legacy_v14_4_0.json"), "w"), ensure_ascii=False, indent=1)
    print({k: (v.get("annual") or v["normal"]) for k, v in g.items()})
