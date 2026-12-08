# -*- coding: utf-8 -*-
"""
V15.0 Phase 3 — Benchmark Panel · 적격성 · 매칭 · 성과 등급 · 추천값

원칙
- 시장 성과 등급(Best/Normal/Worst)은 '유저당 지표'(리텐션·과금 효율·이용 빈도)를 정한다.
  유입 규모는 GW 실행 계획(사전등록·UA·브랜딩)이 정하며, 비교작 규모는 결과 검증선으로만 쓴다.
- 등급은 같은 플랫폼·관측 범위·매출 정의에서 출시(또는 F2P 전환) 후 12개월 누적 매출로 나눈다.
  표본 < 8이면 백분위 대신 게임 이름을 그대로 보여준다.
- 한 등급의 지표는 같은 게임에서 가져온다 (게임별 최고치 혼합 금지).
- 적격성은 게임 단위가 아니라 지표 단위로 판정한다.
- 미확보 지표는 추천값을 만들지 않고 빈칸 + 사유로 둔다.
"""
import datetime as dt
from typing import Dict, List, Optional
import numpy as np
import pandas as pd
import taxonomy as TX

FX = 1370.0  # 벤치마크 비교용 고정 환율 (원/USD). 공식 엔진 환율과 별개
SIX_CC = ["US", "GB", "DE", "FR", "ES", "IT"]
MIN_PERCENTILE_N = 8
RET_KEYS = ["ret_d1", "ret_d2", "ret_d4", "ret_d7", "ret_d14", "ret_d28", "ret_d30", "ret_d60", "ret_d90", "ret_d180", "ret_d365"]


def _ym(s: str) -> pd.Period:
    return pd.Period(s, freq="M")


def _launch_year(month: str, launch: str) -> int:
    return (_ym(month) - _ym(launch)).n // 12 + 1


# ─────────────── 적격성 (지표 단위) ───────────────
FAMILY = {"revenue": "monetization", "arpu": "monetization", "arpdau": "monetization", "arppu": "monetization",
          "retention": "engagement", "mau": "engagement", "dau": "engagement", "stickiness": "engagement",
          "organic_share": "acquisition", "scale": "scale"}


def eligibility(game: str, family: str) -> Dict:
    cat = TX.GAME_CATALOG.get(game)
    if not cat:
        return {"eligible": False, "reason": "카탈로그 미등록 게임"}
    if FAMILY.get(family, family) == "monetization":
        if cat["revenue_basis"] == "total_includes_premium":
            return {"eligible": False, "reason": "총매출에 패키지 판매 포함 — F2P 과금 효율 벤치마크 부적격"}
        if cat["access"] != "F2P":
            return {"eligible": False, "reason": f"BM 접근 방식 {cat['access']} — F2P 비교 부적격"}
        if cat["event"] == "f2p_conversion":
            return {"eligible": True, "reason": "F2P 전환 이후 구간만 사용 (전환 사례로 별도 표시)", "event": "f2p_conversion"}
        return {"eligible": True, "reason": "F2P, 매출 정의 확인됨"}
    return {"eligible": True, "reason": "트래픽·리텐션 지표는 BM과 무관하게 사용 가능"}


# ─────────────── 패널 빌드 ───────────────
def _platform_series(o: pd.DataFrame, game: str, plat: str, metric: str, scope: str) -> pd.Series:
    sub = o[(o.game == game) & (o.metric == metric) & (o.scope == scope)]
    if plat == "Console":
        sub = sub[sub.platform.isin(["PlayStation", "Xbox"])]
    else:
        sub = sub[sub.platform == plat]
    if sub.empty:
        return pd.Series(dtype=float)
    return sub.groupby("date")["value"].sum().sort_index()


def _annualize(rev: pd.Series, launch: str, extra: Dict[str, pd.Series] = None) -> List[Dict]:
    rows = {}
    for m, v in rev.items():
        if m < launch:
            continue
        y = _launch_year(m, launch)
        r = rows.setdefault(y, {"year": y, "months": 0, "revenue_usd": 0.0, "first": m, "last": m})
        r["months"] += 1; r["revenue_usd"] += float(v); r["last"] = m
    out = []
    for y in sorted(rows):
        r = rows[y]
        r["complete"] = r["months"] == 12
        r["revenue_krw"] = r["revenue_usd"] * FX
        out.append(r)
    return out


def _retention_summary(o: pd.DataFrame, game: str, plat: str, source_scope: str) -> Optional[Dict]:
    sub = o[(o.game == game) & (o.scope == source_scope) & (o.metric.isin(RET_KEYS)) & (o.platform == plat)]
    if sub.empty:
        return None
    w = sub.pivot_table(index="date", columns="metric", values="value", aggfunc="first")
    keys = [k for k in RET_KEYS if k in w.columns]
    med = {k: float(w[k].median()) for k in keys if w[k].notna().any()}
    p75 = {k: float(w[k].quantile(.75)) for k in keys if w[k].notna().any()}
    n = {k: int(w[k].notna().sum()) for k in keys}
    best_month = w["ret_d1"].idxmax() if "ret_d1" in w and w["ret_d1"].notna().any() else None
    best = {k: (None if pd.isna(w.at[best_month, k]) else float(w.at[best_month, k])) for k in keys} if best_month else None
    return {"median": med, "p75": p75, "n_months": n, "best_d1_month": {"month": best_month, "curve": best},
            "scope": source_scope, "period": f"{w.index.min()}~{w.index.max()}",
            "note": "동일 월 관측 커브. 서비스 중 코호트이며 출시 직후 전체 신규 유저 성과와 다를 수 있음"}


def _mobile_scope(o: pd.DataFrame, game: str, app_filter) -> Dict[str, Dict]:
    sub = o[(o.game == game) & (o.platform == "Mobile") & (o.source == "sensortower")].copy()
    if sub.empty:
        return {}
    if "app_scope" in sub:
        sub = sub[sub["app_scope"].fillna("unified").map(app_filter)]
    out = {}
    six = sub[sub.scope == "6MKT"]
    countries = sub[sub.scope.astype(str).str.startswith("COUNTRY:")].copy()
    countries["cc"] = countries.scope.str[8:]
    # 6개 시장: 직접 6MKT 표가 있으면 우선, 없으면 국가 합산 (보유 국가 표시)
    if not six.empty:
        piv = six.pivot_table(index="date", columns="metric", values="value", aggfunc="sum")
        out["6MKT"] = {"piv": piv, "countries": SIX_CC, "label": "6개 시장 (Sensor Tower 6MKT 표)"}
    cs = countries[countries.cc.isin(SIX_CC)]
    if not cs.empty and "6MKT" not in out:
        present = sorted(cs.cc.unique())
        out["6MKT"] = {"piv": _country_piv(cs), "countries": present,
                       "label": f"6개 시장 중 {len(present)}개 ({','.join(present)})"}
    ex = countries[countries.cc != "CN"]
    if not ex.empty:
        cov = {m: int(ex[ex.metric == m].cc.nunique()) for m in ("revenue_usd", "dau", "downloads") if (ex.metric == m).any()}
        out["EX_CN"] = {"piv": _country_piv(ex), "countries": sorted(ex.cc.unique()), "coverage": cov,
                        "label": "중국 제외 국가 합계 (" + ", ".join(f"{k} {v}개국" for k, v in cov.items()) + ")"}
    for sk in out:
        cs_ = six if (sk == "6MKT" and not six.empty) else (cs if sk == "6MKT" else ex)
        if "coverage" not in out[sk]:
            out[sk]["coverage"] = {m: int(cs_[cs_.metric == m]["cc"].nunique()) if "cc" in cs_ else len(SIX_CC)
                                   for m in ("revenue_usd", "dau") if (cs_.metric == m).any()}
        cv = out[sk]["coverage"]
        out[sk]["coverage_warning"] = (f"매출 {cv.get('revenue_usd')}개국 vs DAU {cv.get('dau')}개국 — 범위 불일치. "
                                       "매출 합계는 전체 범위가 아니며 ARPDAU는 두 지표가 모두 있는 국가로만 계산")            if cv.get("revenue_usd") and cv.get("dau") and cv["revenue_usd"] < cv["dau"] * 0.8 else None
    return out


def dedupe_country_metric(cs: pd.DataFrame) -> pd.DataFrame:
    """같은 국가·월·지표가 여러 표(국가별 표, 기기별 표, 매출 시트 역산)에 있으면 합산하지 않고 하나만 사용.
    우선순위: 직접 관측 > 역산(Derived). 같은 등급이면 가장 큰 값(기기 누락이 가장 적은 표)."""
    c = cs.copy()
    c["derived"] = c["derived"].fillna(False).astype(bool) if "derived" in c else False
    c = c.sort_values(["derived", "value"], ascending=[True, False])
    return c.drop_duplicates(subset=["date", "cc", "metric"], keep="first")


def _country_piv(cs: pd.DataFrame) -> pd.DataFrame:
    # 매출과 DAU를 같은 국가 집합으로 맞춤: 국가별로 두 지표가 모두 있는 월만 ARPDAU 계산에 사용
    cs = dedupe_country_metric(cs)
    piv = cs.pivot_table(index=["date", "cc"], columns="metric", values="value", aggfunc="sum").reset_index()
    agg = piv.groupby("date").sum(numeric_only=True)
    if "revenue_usd" in piv and "dau" in piv:
        both = piv.dropna(subset=["revenue_usd", "dau"])
        b = both.groupby("date")[["revenue_usd", "dau"]].sum()
        agg["rev_matched"] = b["revenue_usd"]; agg["dau_matched"] = b["dau"]
    return agg


def build_panel(obs: pd.DataFrame, version: str) -> Dict:
    o = obs.copy()
    o["date"] = o["date"].astype(str)
    games = {}
    for game, cat in TX.GAME_CATALOG.items():
        g = {"catalog": cat, "platforms": {}, "eligibility": {f: eligibility(game, f) for f in ("revenue", "retention", "organic_share")}}
        for plat, launch in cat["platform_launch"].items():
            p = {"launch_ref": launch, "event": cat["event"]}
            if plat in ("PC", "Console"):
                rev = _platform_series(o, game, plat, "revenue_total_usd", "6MKT")
                mau6 = _platform_series(o, game, plat, "mau", "6MKT")
                mau37 = _platform_series(o, game, plat, "mau", "37MKT")
                ann = _annualize(rev, launch) if not rev.empty else []
                for a in ann:
                    months = [m for m in rev.index if launch <= m and _launch_year(m, launch) == a["year"]]
                    mm = [m for m in months if m in mau6.index]
                    a["mau6_avg"] = float(mau6.loc[mm].mean()) if mm else None
                    a["arpu_monthly_usd_6mkt"] = float(rev.loc[mm].sum() / mau6.loc[mm].sum()) if mm else None
                    a["arpu_months_matched"] = len(mm)
                    m37 = [m for m in months if m in mau37.index]
                    a["mau37_avg"] = float(mau37.loc[m37].mean()) if m37 else None
                p["annual"] = ann
                p["revenue_scope"] = "6MKT"
                rplat = "PC" if plat == "PC" else "Console"
                p["retention"] = _retention_summary(o, game, rplat, "NZ_RETENTION")
            else:  # Mobile
                filt = (lambda a: a == "PUBG MOBILE") if game == "PUBG MOBILE" else (lambda a: True)
                scopes = _mobile_scope(o, game, filt)
                p["scopes"] = {}
                for sk, sd in scopes.items():
                    piv = sd["piv"]
                    if "revenue_usd" not in piv:
                        continue
                    rev = piv["revenue_usd"].dropna()
                    ann = _annualize(rev, launch)
                    for a in ann:
                        months = [m for m in rev.index if m >= launch and _launch_year(m, launch) == a["year"]]
                        if "dau" in piv:
                            d = piv.loc[months, "dau"].dropna() if "dau" in piv else pd.Series(dtype=float)
                            a["dau_avg"] = float(d.mean()) if len(d) else None
                        rm = piv.loc[months, "rev_matched"] if "rev_matched" in piv else piv.loc[months, "revenue_usd"]
                        dm = piv.loc[months, "dau_matched"] if "dau_matched" in piv else (piv.loc[months, "dau"] if "dau" in piv else None)
                        if dm is not None and dm.notna().any():
                            days = sum(pd.Period(m, "M").days_in_month for m in dm.dropna().index)
                            a["arpdau_usd"] = float(rm[dm.notna()].sum() / (dm.dropna().mean() * days)) if days else None
                        if "organic_downloads" in piv and "paid_downloads" in piv:
                            od, pdl = piv.loc[months, "organic_downloads"].fillna(0).sum(), piv.loc[months, "paid_downloads"].fillna(0).sum()
                            a["organic_share_downloads"] = float(od / (od + pdl)) if (od + pdl) > 0 else None
                    p["scopes"][sk] = {"label": sd["label"], "countries": sd["countries"], "annual": ann,
                                       "coverage": sd.get("coverage"), "coverage_warning": sd.get("coverage_warning")}
                ret = _retention_summary(o, game, "Mobile", "ALL_WITH_CN")
                p["retention"] = ret
            g["platforms"][plat] = p
        games[game] = g
    snap = o[o.metric == "stickiness"].groupby(["game", "platform"])["value"].median()
    stick = {f"{k[0]}|{k[1]}": float(v) for k, v in snap.items()}
    return {"version": version, "built_at": dt.datetime.now().isoformat(timespec="seconds"), "fx_usd_krw": FX,
            "games": games, "stickiness": stick,
            "summary": {"games": len(games), "observations": int(len(o)),
                        "sources": sorted(o.source.dropna().unique().tolist())}}


# ─────────────── 매칭 ───────────────
def match(panel: Dict, genre_major: str, sub_genres: List[str], platforms: List[str], regions: List[str]) -> Dict:
    """기본 검색 4조건 + 자동 확장 (1: 장르+세부+플랫폼+지역, 2: 유사 세부, 3: 대분류+플랫폼, 4: 내부 벤치마크, 5: 직접 입력)."""
    if TX.GENRES.get(genre_major, {}).get("panel_status") != "built":
        return {"level": 4, "label": "내부 장르 벤치마크 (외부 패널 미구축)", "games": [],
                "note": f"{genre_major} 외부 패널 미구축 — 기존 내부 35종 자료로 계산"}
    cands = {n: g for n, g in panel["games"].items() if g["catalog"]["genre"] == genre_major}
    observed_regions = {"NA", "WEU"}  # PC/Console 매출 관측 범위(6개 시장). Mobile은 국가 단위
    lvl1 = [n for n, g in cands.items() if set(g["catalog"]["sub"]) & set(sub_genres)
            and set(g["platforms"]) & set(platforms)]
    level, chosen = (1, lvl1) if lvl1 else (3, [n for n, g in cands.items() if set(g["platforms"]) & set(platforms)])
    cov = {r: ("관측" if r in observed_regions else "PC·Console 미관측 (Mobile은 국가별 관측 일부)") for r in regions}
    return {"level": level, "label": {1: "동일 장르·세부 장르·플랫폼", 3: "동일 대분류·플랫폼 (세부 장르 확장)"}[level],
            "games": sorted(chosen), "region_coverage": cov,
            "requested": {"genre_major": genre_major, "sub_genres": sub_genres, "platforms": platforms, "regions": regions}}


# ─────────────── 성과 등급 ───────────────
def tiers(panel: Dict, games: List[str], platform: str, scope: str = None) -> Dict:
    rows = []
    for n in games:
        p = panel["games"][n]["platforms"].get(platform)
        if not p:
            continue
        el = eligibility(n, "revenue")
        if platform == "Mobile":
            sc = scope or "6MKT"
            ann = (p.get("scopes", {}).get(sc) or {}).get("annual", [])
        else:
            ann = p.get("annual", [])
        y1 = next((a for a in ann if a["year"] == 1), None)
        rows.append({"game": n, "eligible": el["eligible"], "eligibility_reason": el["reason"],
                     "event": panel["games"][n]["catalog"]["event"],
                     "y1_revenue_krw": y1["revenue_krw"] if y1 and y1["complete"] else None,
                     "y1_complete": bool(y1 and y1["complete"]), "y1_months": y1["months"] if y1 else 0,
                     "status": panel["games"][n]["catalog"]["status"]})
    ranked = sorted([r for r in rows if r["eligible"] and r["y1_complete"]], key=lambda r: -r["y1_revenue_krw"])
    mode = "percentile" if len(ranked) >= MIN_PERCENTILE_N else "named"
    pick = {}
    if ranked:
        pick = {"best": ranked[0]["game"], "normal": ranked[len(ranked) // 2]["game"] if len(ranked) >= 3 else None,
                "worst": ranked[-1]["game"] if len(ranked) >= 2 else None}
    warn = []
    if mode == "named":
        warn.append(f"적격 표본 {len(ranked)}개 — 백분위 등급 대신 게임 이름으로 표시 (8개 이상부터 상·중·하위 성과군)")
    if not any(r["status"] == "shutdown" for r in rows):
        warn.append("서비스 종료작이 패널에 없어 Worst가 실제 하방보다 높게 나올 수 있음 (생존자 편향)")
    if any(r["event"] == "f2p_conversion" for r in ranked):
        warn.append("F2P 전환 사례(PUBG)가 포함됨 — 신규 출시와 다른 이벤트 유형")
    return {"platform": platform, "scope": scope or ("6MKT"), "mode": mode, "ranked": ranked,
            "excluded": [r for r in rows if r not in ranked], "pick": pick, "warnings": warn}


# ─────────────── 추천값 ───────────────
def _prov(value, unit, game, platform, scope, period, n, definition, panel_version, grade="Observed", note=""):
    return {"value": value, "unit": unit, "source_game": game, "platform": platform, "scope": scope,
            "period": period, "sample_n": n, "definition": definition, "evidence_grade": grade,
            "panel_version": panel_version, "note": note, "recommended": value is not None}


def recommend(panel: Dict, platform: str, game: str, mobile_scope: str = "6MKT") -> Dict:
    ver = panel["version"]
    p = panel["games"].get(game, {}).get("platforms", {}).get(platform)
    if not p:
        return {"game": game, "platform": platform, "metrics": {}, "missing": ["플랫폼 데이터 없음"]}
    m, missing = {}, []
    ret = p.get("retention")
    if ret:
        for k in ("ret_d1", "ret_d7", "ret_d14", "ret_d28", "ret_d30", "ret_d90", "ret_d180", "ret_d365"):
            if k in ret["median"]:
                m[k] = _prov(round(ret["median"][k], 4), "%", game, platform, ret["scope"], ret["period"],
                             ret["n_months"].get(k), f"{k.upper()[4:]} 리텐션 월별 중앙값", ver,
                             note=ret["note"] + (" · 중국 포함 전체 국가 — ex-CN 기본값 자동 채택 금지" if ret["scope"] == "ALL_WITH_CN" else ""))
        m["ret_best_month"] = _prov(ret["best_d1_month"], "curve", game, platform, ret["scope"], ret["best_d1_month"]["month"],
                                    1, "D1 최고 월의 동일 월 전체 커브 (상단 참고)", ver, note="최댓값 1개월 — 민감도 참고용")
    else:
        missing.append("리텐션: 해당 게임·플랫폼 관측 없음")
    el = eligibility(game, "revenue")
    if platform in ("PC", "Console"):
        ann = p.get("annual", [])
        if not el["eligible"]:
            missing.append(f"과금 효율: {el['reason']}")
        else:
            for a in ann:
                if a.get("arpu_monthly_usd_6mkt"):
                    m[f"arpu_monthly_usd_y{a['year']}"] = _prov(round(a["arpu_monthly_usd_6mkt"], 3), "USD/월", game, platform, "6MKT",
                        f"{a['first']}~{a['last']}", a["arpu_months_matched"], "월 ARPU = 매출÷MAU (같은 6개 시장·같은 월)", ver,
                        note=("불완전 연차" if not a["complete"] else ""))
            if not any(k.startswith("arpu") for k in m):
                missing.append("월 ARPU: 같은 시장 범위의 MAU 관측 없음")
        y1 = next((a for a in ann if a["year"] == 1), None)
        m["scale_y1_revenue_krw"] = _prov(y1["revenue_krw"] if y1 and y1["complete"] and el["eligible"] else None, "KRW", game, platform,
                                          "6MKT", f"{y1['first']}~{y1['last']}" if y1 else "", y1["months"] if y1 else 0,
                                          "출시 후 12개월 누적 매출 — 결과 검증선 (입력 아님)", ver, grade="Observed (검증 전용)")
    else:
        sc = p.get("scopes", {}).get(mobile_scope)
        if not sc:
            missing.append(f"Mobile {mobile_scope} 범위 관측 없음")
        elif not el["eligible"]:
            missing.append(f"과금 효율: {el['reason']}")
        else:
            for a in sc["annual"]:
                if a.get("arpdau_usd"):
                    m[f"arpdau_usd_y{a['year']}"] = _prov(round(a["arpdau_usd"], 4), "USD/DAU/일", game, platform, sc["label"],
                        f"{a['first']}~{a['last']}", a["months"], "ARPDAU = 스토어 Gross 매출 ÷ (평균 DAU × 일수), 같은 국가 집합", ver,
                        note=("불완전 연차. " if not a["complete"] else "") + (sc.get("coverage_warning") or ""))
                if a.get("organic_share_downloads") is not None:
                    m[f"organic_share_dl_y{a['year']}"] = _prov(round(a["organic_share_downloads"], 3), "%", game, platform, sc["label"],
                        f"{a['first']}~{a['last']}", a["months"], "오가닉 다운로드 비중 (다운로드 기준 — 활성 NRU 기준 아님)", ver,
                        grade="Observed (정의 차이 주의)")
    st = panel.get("stickiness", {}).get(f"{game}|{platform}")
    m["stickiness"] = _prov(st, "DAU/MAU", game, platform, "37MKT", "Newzoo 스냅샷", None, "월평균 DAU ÷ MAU", ver)
    if st is None:
        missing.append("이용 빈도(Stickiness): 해당 게임 스냅샷 미등록")
    return {"game": game, "platform": platform, "metrics": m, "missing": missing}


def engine_inputs_from_recommendation(rec_by_platform: Dict[str, Dict]) -> Dict:
    """현재 엔진(V14.4 D1 입력 + 커브 shape 파생)이 직접 받을 수 있는 추천값만 반환.
    D7 이후 앵커·ARPU·ARPDAU는 표시·검증 전용 (엔진 반영은 Phase 5 승인 후)."""
    first = next((r for p, r in rec_by_platform.items() if r.get("metrics", {}).get("ret_d1")), None)
    return {"target_d1": first["metrics"]["ret_d1"]["value"] if first else None,
            "applied": ["target_d1"] if first else [],
            "display_only": ["ret_d7", "ret_d14", "ret_d28", "arpu_monthly", "arpdau", "stickiness", "organic_share_dl"],
            "note": "현재 공식 엔진은 D1 입력 + 장르 커브 shape 파생 구조. 나머지 추천값은 결과 검증에 사용"}
