# -*- coding: utf-8 -*-
"""
V15.0 Phase 0 — Benchmark Data Manager
Raw → Staging → Validated → Approved Benchmark → Projection

원칙
- 원본 파일은 수정 없이 보존 (sha256 기록). 등록 자체는 막지 않고, 공식 패널 승격만 차단한다.
- 정제(staging)는 블록·표 단위로 지표를 식별하고, 모든 관측치에 데이터 계약 필드를 붙인다.
- 검증(validated)은 시장 범위 혼재·중복 키·불완전 연차·관측 미완료·매출 정의를 판정한다.
- 승인(approved)은 사용자가 명시적으로 수행하며, 승인 시점의 패널 버전이 고정된다.
- 공식 계산은 승인된 패널 버전만 참조한다. 새 데이터가 추가되어도 기존 결과는 바뀌지 않는다.
"""
import hashlib
import json
import os
import re
import shutil
import datetime as dt
from typing import Dict, List, Any, Optional, Tuple

import numpy as np
import pandas as pd

import taxonomy as TX

BASE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data", "benchmark")
RAW_DIR = os.path.join(BASE, "raw")
STG_DIR = os.path.join(BASE, "staging")
PANEL_DIR = os.path.join(BASE, "panels")
REGISTRY = os.path.join(BASE, "registry.json")

SIX_MKT = {"United States", "United Kingdom", "Germany", "France", "Spain", "Italy"}
SIX_CC = ["US", "GB", "DE", "FR", "ES", "IT"]

NEWZOO_SHEET_GAME = {
    "APEX": "Apex Legends", "PUBG": "PUBG: BATTLEGROUNDS", "COD HQ": "Call of Duty HQ",
    "WARZONE": "Call of Duty: Modern Warfare/Warzone", "DELTA FORCE": "Delta Force",
}
ST_SHEET_GAME = [("PUBGM", "PUBG MOBILE"), ("COD MOBILE", "Call of Duty: Mobile"), ("Deltaforce", "Delta Force")]

NZ_METRIC = {"MAU": "mau", "MAU - New": "mau_new", "MAU - Returning": "mau_existing",
             "Total Revenue": "revenue_total_usd", "ARPU": "arpu_monthly_usd", "ARPPU": "arppu_monthly_usd",
             "Payers - New %": "payers_new_pct"}
ST_COLS = {"날짜": "date", "월": "date", "국가": "country", "플랫폼": "os", "기기": "device",
           "통합 이름": "unified_app", "앱 이름": "app", "다운로드 (절대적)": "downloads",
           "오가닉 다운로드 (절대적)": "organic_downloads", "유료 다운로드 (절대적)": "paid_downloads",
           "DAU (절대적)": "dau", "수익 (절대적 $)": "revenue_usd", "ARPDAU (절대적 $)": "arpdau_usd"}
METRIC_DEFS = {
    "mau": "월간 활성 이용자 (플랫폼 합계, 계정 중복 미제거)",
    "mau_new": "해당 월 신규 이용자",
    "mau_existing": "해당 월 기존 이용자 (신규가 아닌 전부). 휴면 후 복귀 유저만이 아님 — 복귀율 근거로 사용 금지",
    "revenue_total_usd": "Newzoo Total Revenue (F2P 게임은 반복 과금과 사실상 동일, B2P 혼합 게임은 패키지 포함)",
    "arpu_monthly_usd": "Newzoo 월 ARPU", "arppu_monthly_usd": "Newzoo 월 ARPPU (월간 고유 결제자 기준)",
    "payers_new_pct": "신규 결제자 비중",
    "dau": "Sensor Tower 일 평균 DAU (월 단위로 집계)", "revenue_usd": "Sensor Tower 스토어 매출 (Gross, 2026-12-08 사용자 확인)",
    "arpdau_usd": "Sensor Tower ARPDAU", "downloads": "다운로드 (재설치 포함 가능)",
    "organic_downloads": "오가닉 다운로드 (다운로드 기준 — 활성 NRU 기준 아님)", "paid_downloads": "유료 다운로드",
}
STATUSES = ["raw", "staging", "validated", "approved", "rejected"]


# ───────────────────────── registry ─────────────────────────
def _now():
    return dt.datetime.now().isoformat(timespec="seconds")


def _load_registry() -> Dict:
    if os.path.exists(REGISTRY):
        return json.load(open(REGISTRY, encoding="utf-8"))
    return {"datasets": {}, "panels": [], "current_panel": None}


def _save_registry(reg: Dict):
    os.makedirs(BASE, exist_ok=True)
    json.dump(reg, open(REGISTRY, "w", encoding="utf-8"), ensure_ascii=False, indent=1)


def list_datasets() -> Dict:
    reg = _load_registry()
    return {"datasets": list(reg["datasets"].values()), "panels": reg["panels"], "current_panel": reg["current_panel"]}


def register_raw(path: str, source_hint: Optional[str] = None, note: str = "") -> Dict:
    """원본 등록 — 내용 검증 없이 보존만. 동일 파일(sha256)은 재등록하지 않는다."""
    os.makedirs(RAW_DIR, exist_ok=True)
    sha = hashlib.sha256(open(path, "rb").read()).hexdigest()
    reg = _load_registry()
    for d in reg["datasets"].values():
        if d["sha256"] == sha:
            return d
    did = "ds_" + sha[:10]
    fname = os.path.basename(path)
    dst_dir = os.path.join(RAW_DIR, did)
    os.makedirs(dst_dir, exist_ok=True)
    shutil.copy(path, os.path.join(dst_dir, fname))
    src = source_hint or detect_source(path)
    d = {"dataset_id": did, "filename": fname, "sha256": sha, "source": src, "status": "raw",
         "registered_at": _now(), "note": note, "issues": [], "blocks": []}
    reg["datasets"][did] = d
    _save_registry(reg)
    return d


def detect_source(path: str) -> str:
    try:
        x = pd.ExcelFile(path)
        first = pd.read_excel(path, sheet_name=x.sheet_names[0], header=None, nrows=3)
        flat = " ".join(str(v) for v in first.values.flatten())
        if "Sensor Tower" in flat:
            return "sensortower_workbook"
        names = " ".join(x.sheet_names)
        if any(k in names for k in ("_MAU", "_Revenue", "_Retention", "Overlap")):
            return "newzoo_workbook"
        cols = list(pd.read_excel(path, nrows=1).columns)
        if "Stickiness" in cols:
            return "newzoo_engagement_snapshot"
        if "Conversion rate" in cols:
            return "newzoo_revenue_snapshot"
    except Exception:
        pass
    return "unknown"


# ───────────────────────── parsers (staging) ─────────────────────────
def _issue(level: str, code: str, msg: str, **kw) -> Dict:
    return {"level": level, "code": code, "message": msg, **kw}


def _nz_blocks(df: pd.DataFrame) -> List[Tuple[int, int, List[str], pd.DataFrame]]:
    out = []
    for c in range(df.shape[1]):
        rows = [r for r in range(df.shape[0]) if str(df.iat[r, c]) == "Date"]
        for i, r in enumerate(rows):
            end = rows[i + 1] if i + 1 < len(rows) else df.shape[0]
            hdr, cc = [], c
            while cc < df.shape[1] and isinstance(df.iat[r, cc], str) and not df.iat[r, cc].startswith("*"):
                hdr.append(df.iat[r, cc]); cc += 1
            b = df.iloc[r + 1:end, c:c + len(hdr)].copy()
            b.columns = hdr
            b = b[pd.to_datetime(b["Date"], errors="coerce").notna()].copy()
            b["Date"] = pd.to_datetime(b["Date"])
            out.append((r, c, hdr, b))
    return out


def _market_scope(markets_series) -> Tuple[str, int]:
    counts = markets_series.dropna().astype(str).map(lambda s: len([x for x in s.split(",") if x.strip()]))
    mx = int(counts.max()) if len(counts) else 0
    if mx and mx <= 6:
        sets = markets_series.dropna().astype(str).map(lambda s: frozenset(re.findall(r"'([^']+)'", s)))
        if all(st <= SIX_MKT for st in sets):
            return "6MKT", mx
        return f"CUSTOM_{mx}", mx
    return ("37MKT" if mx >= 30 else f"CUSTOM_{mx}"), mx


def parse_newzoo_workbook(path: str) -> Tuple[List[Dict], List[Dict], List[Dict]]:
    sheets = pd.read_excel(path, sheet_name=None, header=None)
    obs, issues, blocks = [], [], []
    for name, df in sheets.items():
        prefix = name.rsplit("_", 1)[0] if "_" in name else name
        game = NEWZOO_SHEET_GAME.get(prefix)
        kind = name.rsplit("_", 1)[-1] if "_" in name else name
        if name == "Overlap":
            for bi, (r, c, hdr, b) in enumerate(_nz_blocks(df)):
                blocks.append({"sheet": name, "row": r, "metric": "overlap_mau", "n": len(b), "status": "quarantined"})
            issues.append(_issue("blocking", "overlap_base_title_unverified",
                                 "Overlap 시트의 기준 게임이 블록 순서로만 추정됨 — 공식 패널에 사용하지 않음", sheet=name))
            continue
        if game is None:
            issues.append(_issue("warning", "unknown_sheet", f"게임을 식별할 수 없는 시트: {name}", sheet=name))
            continue
        if kind == "Retention":
            hr = [r for r in range(len(df)) if "Day 1" in [str(x) for x in df.iloc[r]]]
            for i, r in enumerate(hr):
                row = [str(x) for x in df.iloc[r]]
                c0 = row.index("Game") - 1
                cols = []
                for x in row[c0:]:
                    if x == "nan" or x.startswith("*"):
                        break
                    cols.append(x)
                end = hr[i + 1] if i + 1 < len(hr) else len(df)
                b = df.iloc[r + 1:end, c0:c0 + len(cols)].copy()
                b.columns = cols
                b = b[pd.to_numeric(b["Day 1"], errors="coerce").notna()]
                blocks.append({"sheet": name, "row": r, "metric": "retention", "n": len(b), "status": "ok"})
                for _, x in b.iterrows():
                    pt = str(x.get("Platforms tracked"))
                    plat = "PC" if "PC" in pt else ("Console" if ("PlayStation" in pt or "Xbox" in pt) else "Unknown")
                    if "PlayStation" in pt and "Xbox" not in pt or "Xbox" in pt and "PlayStation" not in pt:
                        plat = "Console_single"  # 단일 콘솔 표본은 PS+Xbox 합산 표본과 분리
                    month = pd.to_datetime(str(x.get("Date"))[5:16], errors="coerce")
                    for d in ("Day 1", "Day 2", "Day 4", "Day 7", "Day 14", "Day 28"):
                        v = pd.to_numeric(x.get(d), errors="coerce")
                        obs.append({"game": game, "platform": plat, "scope": "NZ_RETENTION", "date": month.strftime("%Y-%m") if pd.notna(month) else None,
                                    "metric": "ret_d" + d.split()[1], "value": None if pd.isna(v) else float(v),
                                    "observed": not pd.isna(v), "source": "newzoo", "sheet": name})
            continue
        for (r, c, hdr, b) in _nz_blocks(df):
            metric_col = hdr[-1]
            metric = NZ_METRIC.get(metric_col)
            if metric is None:
                issues.append(_issue("warning", "metric_unidentified", f"식별 불가 지표 '{metric_col}'", sheet=name, row=r))
                continue
            scope, mk = _market_scope(b["Markets"]) if "Markets" in b else ("6MKT", 6)
            b[metric_col] = pd.to_numeric(b[metric_col], errors="coerce")
            dup = b.groupby(["Date", "Platform"])[metric_col].agg(["count", "nunique"])
            ndup = int((dup["count"] > 1).sum())
            nconf = int((dup["nunique"] > 1).sum())
            status = "ok"
            if nconf:
                status = "conflict"
                issues.append(_issue("blocking", "duplicate_key_conflict",
                                     f"{name} '{metric_col}' 블록에 같은 월·플랫폼 키가 서로 다른 값으로 {nconf}건 중복 — 블록 제외",
                                     sheet=name, row=r, n=nconf))
            elif ndup:
                issues.append(_issue("info", "duplicate_key_same_value", f"{name} '{metric_col}' 동일 값 중복 {ndup}건 — 1건으로 통합",
                                     sheet=name, row=r))
            note = "Newzoo 매출 파일은 6개 시장 기준 (2025~26 스냅샷 Markets=6으로 확인)" if "Markets" not in b else ""
            blocks.append({"sheet": name, "row": r, "metric": metric, "scope": scope, "markets_n": mk,
                           "n": len(b), "from": b["Date"].min().strftime("%Y-%m"), "to": b["Date"].max().strftime("%Y-%m"),
                           "status": status, "note": note})
            if status == "conflict":
                continue
            bb = b.groupby(["Date", "Platform"], as_index=False)[metric_col].first()
            for _, x in bb.iterrows():
                if pd.isna(x[metric_col]):
                    continue
                obs.append({"game": game, "platform": x["Platform"], "scope": scope, "date": x["Date"].strftime("%Y-%m"),
                            "metric": metric, "value": float(x[metric_col]), "observed": True, "source": "newzoo", "sheet": name})
        # 같은 시트·지표에 시장 범위가 다른 블록 공존 → 경고 (자동 분리 저장됨)
        sc = {}
        for bl in [x for x in blocks if x["sheet"] == name and x.get("scope")]:
            sc.setdefault(bl["metric"], set()).add(bl["scope"])
        for mtr, s in sc.items():
            if len(s) > 1:
                issues.append(_issue("warning", "mixed_market_scope",
                                     f"{name} '{mtr}'에 시장 범위 {sorted(s)} 블록 공존 — 범위별로 분리 저장, 범위가 다른 값끼리 연산 금지",
                                     sheet=name))
    return obs, issues, blocks


def _st_tables(df: pd.DataFrame) -> List[Tuple[int, Dict, pd.DataFrame]]:
    starts = [c for c in range(df.shape[1]) if str(df.iat[0, c]) == "Sensor Tower CSV"]
    out = []
    for k, c in enumerate(starts):
        nxt = starts[k + 1] if k + 1 < len(starts) else df.shape[1]
        meta = {}
        for r in range(1, 9):
            key, val = df.iat[r, c], df.iat[r, c + 1] if c + 1 < df.shape[1] else None
            if isinstance(key, str):
                meta[key] = str(val)
        hr = next(r for r in range(8, min(15, df.shape[0])) if pd.notna(df.iat[r, c]) and str(df.iat[r, c]) in ST_COLS)
        cols, idx = [], []
        for cc in range(c, nxt):
            v = df.iat[hr, cc]
            if pd.isna(v):
                if cols:
                    break
                continue
            cols.append(str(v)); idx.append(cc)
        t = df.iloc[hr + 1:, idx].copy()
        t.columns = cols
        t = t.dropna(how="all")
        out.append((c, meta, t))
    return out


def _st_scope_from_meta(meta: Dict) -> str:
    s = meta.get("Countries/Regions", "")
    if "미국, 영국, 독일, 프랑스, 스페인, 이탈리아" in s or ("US, Germany, United Kingdom" in s and "+3" in s):
        return "6MKT"
    if s.strip() == "India":
        return "COUNTRY:IN"
    m = re.search(r"\+(\d+)", s)
    n = (int(m.group(1)) + len([x for x in s.split("+")[0].split(",") if x.strip()])) if m else None
    return f"MULTI_{n}" if n else "UNSPECIFIED"


def parse_sensortower_workbook(path: str) -> Tuple[List[Dict], List[Dict], List[Dict]]:
    xl = pd.ExcelFile(path)
    obs, issues, blocks = [], [], []
    for name in xl.sheet_names:
        game = next((g for k, g in ST_SHEET_GAME if name.startswith(k)), None)
        if game is None:
            issues.append(_issue("warning", "unknown_sheet", f"게임을 식별할 수 없는 시트: {name}", sheet=name)); continue
        df = pd.read_excel(path, sheet_name=name, header=None)
        for c, meta, t in _st_tables(df):
            t = t.rename(columns=ST_COLS)
            gran = meta.get("Date Granularity", "")
            scope_meta = _st_scope_from_meta(meta)
            # 리텐션 표 (코호트 월 × Dn)
            ret_cols = [x for x in t.columns if "리텐션" in str(x)]
            has_numeric = any(k in t.columns for k in ("downloads", "dau", "revenue_usd", "arpdau_usd"))
            if ret_cols and has_numeric:
                # 매출·DAU와 리텐션이 한 표에 있는 경우(PUBGM Revenue): 리텐션은 정의 미확인으로 격리 저장
                issues.append(_issue("warning", "retention_definition_unverified",
                                     f"{name}: 월별 표에 포함된 리텐션(D1/W1/M1)은 코호트 정의 미확인 — 패널 리텐션에 사용하지 않음", sheet=name))
                t = t.drop(columns=ret_cols)
                ret_cols = []
            if ret_cols:
                t["date"] = pd.to_datetime(t["date"], errors="coerce")
                t = t[t["date"].notna()]
                n_incomplete = 0
                for _, x in t.iterrows():
                    for rc in ret_cols:
                        m = re.search(r"\((D|W|M)(\d+)\)", rc)
                        unit, n = m.group(1), int(m.group(2))
                        v = pd.to_numeric(x[rc], errors="coerce")
                        if pd.isna(v):
                            n_incomplete += 1
                        obs.append({"game": game, "platform": "Mobile", "scope": "ALL_WITH_CN" if "+109" in meta.get("Countries/Regions", "") else scope_meta,
                                    "date": x["date"].strftime("%Y-%m"), "metric": f"ret_{unit.lower()}{n}",
                                    "value": None if pd.isna(v) else float(v), "observed": not pd.isna(v),
                                    "source": "sensortower", "sheet": name})
                blocks.append({"sheet": name, "col": c, "metric": "retention", "n": len(t), "status": "ok",
                               "scope": "ALL_WITH_CN" if "+109" in meta.get("Countries/Regions", "") else scope_meta})
                if n_incomplete:
                    issues.append(_issue("info", "retention_not_yet_observed",
                                         f"{name}: 관측 기간이 끝나지 않은 리텐션 {n_incomplete}칸 — 0이 아니라 '미관측'으로 저장, 계산 제외", sheet=name))
                if "+109" in meta.get("Countries/Regions", ""):
                    issues.append(_issue("warning", "retention_includes_cn",
                                         f"{name}: 리텐션이 중국 포함 전체 국가 기준 — Global ex-CN 기본값으로 자동 채택 금지", sheet=name))
                continue
            if "date" not in t.columns:
                issues.append(_issue("warning", "no_date", f"{name}: 날짜 열 없음 — 건너뜀", sheet=name)); continue
            t["date"] = pd.to_datetime(t["date"], errors="coerce")
            t = t[t["date"].notna()].copy()
            for k in ("downloads", "organic_downloads", "paid_downloads", "dau", "revenue_usd", "arpdau_usd"):
                if k in t.columns:
                    t[k] = pd.to_numeric(t[k], errors="coerce")
            app_col = "app" if "app" in t.columns else None
            if app_col:
                t["app_scope"] = t[app_col].astype(str)
            else:
                t["app_scope"] = "unified"
            derived_dau = False
            if "dau" not in t.columns and "arpdau_usd" in t.columns and "revenue_usd" in t.columns:
                derived_dau = True
                t["dau"] = np.where(t["arpdau_usd"] > 0, t["revenue_usd"] / t["arpdau_usd"], np.nan)
                issues.append(_issue("info", "dau_derived", f"{name}: DAU 열이 없어 매출÷ARPDAU로 역산 (Derived 등급)", sheet=name))
            t["country"] = t["country"].astype(str) if "country" in t.columns else scope_meta
            t["month"] = t["date"].dt.to_period("M")
            daily = gran.lower().startswith("day")
            # 일별: 같은 날 기기·OS 합산 → 월 합계(매출·다운로드), DAU는 일 평균
            g_day = t.groupby(["app_scope", "country", "month", "date"]).sum(numeric_only=True).reset_index()
            agg = g_day.groupby(["app_scope", "country", "month"]).agg(
                days=("date", "nunique"),
                **{k: (k, "sum") for k in ("downloads", "organic_downloads", "paid_downloads", "revenue_usd") if k in g_day},
                **({"dau": ("dau", "mean")} if "dau" in g_day else {})).reset_index()
            first, last = t["date"].min(), t["date"].max()
            blocks.append({"sheet": name, "col": c, "metric": ",".join(k for k in ("downloads", "dau", "revenue_usd") if k in agg),
                           "granularity": gran, "scope_meta": meta.get("Countries/Regions", ""), "n": len(t),
                           "from": first.strftime("%Y-%m-%d"), "to": last.strftime("%Y-%m-%d"), "status": "ok"})
            for _, x in agg.iterrows():
                cc = x["country"]
                complete = True
                if daily:
                    mdays = x["month"].days_in_month
                    complete = int(x["days"]) >= mdays
                for k in ("downloads", "organic_downloads", "paid_downloads", "revenue_usd", "dau"):
                    if k in agg.columns and pd.notna(x[k]) and not (k in ("organic_downloads", "paid_downloads") and x[k] == 0 and x.get("downloads", 0) > 0 and False):
                        obs.append({"game": game, "platform": "Mobile", "scope": f"COUNTRY:{cc}" if len(cc) == 2 else cc,
                                    "date": str(x["month"]), "metric": k, "value": float(x[k]), "observed": True,
                                    "month_complete": bool(complete), "app_scope": x["app_scope"],
                                    "source": "sensortower", "sheet": name, "table_id": f"{name}@{c}",
                                    "derived": bool(derived_dau and k == "dau")})
        if game == "PUBG MOBILE":
            issues.append(_issue("info", "app_scope_rule", "PUBG MOBILE: LITE·FLASH는 별도 앱으로 저장 — 패널 산출 시 본편만 사용", sheet=name))
    issues.append(_issue("info", "revenue_definition", "Sensor Tower 매출 = 스토어 Gross (2026-12-08 사용자 확인). 외부 결제 미포함"))
    return obs, issues, blocks


def parse_newzoo_engagement_snapshot(path: str) -> Tuple[List[Dict], List[Dict], List[Dict]]:
    d = pd.read_excel(path)
    obs = []
    for _, x in d.iterrows():
        pt = str(x.get("Platforms tracked"))
        plat = "PC" if "PC" in pt else "Console"
        for col, m in (("MAU", "mau"), ("Stickiness", "stickiness"), ("Day 1", "ret_d1"), ("Day 7", "ret_d7"), ("Day 28", "ret_d28")):
            v = pd.to_numeric(x.get(col), errors="coerce")
            if pd.notna(v):
                obs.append({"game": x["Game"], "platform": plat, "scope": "37MKT", "date": str(x.get("Start date"))[:7],
                            "metric": m, "value": float(v), "observed": True, "source": "newzoo_snapshot"})
    return obs, [], [{"sheet": "table", "metric": "engagement_snapshot", "n": len(d), "status": "ok"}]


PARSERS = {"newzoo_workbook": parse_newzoo_workbook, "sensortower_workbook": parse_sensortower_workbook,
           "newzoo_engagement_snapshot": parse_newzoo_engagement_snapshot}


def stage(dataset_id: str) -> Dict:
    reg = _load_registry()
    d = reg["datasets"][dataset_id]
    path = os.path.join(RAW_DIR, dataset_id, d["filename"])
    parser = PARSERS.get(d["source"])
    if parser is None:
        d["status"] = "raw"
        d["issues"] = [_issue("blocking", "unsupported_source", f"지원하지 않는 형식: {d['source']}")]
        _save_registry(reg); return d
    obs, issues, blocks = parser(path)
    os.makedirs(STG_DIR, exist_ok=True)
    pd.DataFrame(obs).to_csv(os.path.join(STG_DIR, f"{dataset_id}.csv.gz"), index=False, compression="gzip")
    d.update({"status": "staging", "staged_at": _now(), "n_observations": len(obs), "issues": issues, "blocks": blocks})
    _save_registry(reg)
    return d


def load_staging(dataset_id: str) -> pd.DataFrame:
    return pd.read_csv(os.path.join(STG_DIR, f"{dataset_id}.csv.gz"), compression="gzip", dtype={"date": str}, keep_default_na=True)


def validate(dataset_id: str) -> Dict:
    """검증: blocking 이슈가 있는 블록은 이미 staging에서 제외됨. 데이터셋 단위 추가 검사 후 validated 판정."""
    reg = _load_registry()
    d = reg["datasets"][dataset_id]
    if d["status"] not in ("staging", "validated"):
        raise ValueError("staging 상태에서만 검증할 수 있음")
    o = load_staging(dataset_id)
    extra = []
    # 불완전 연차 검출 (게임별 마지막 월 시점)
    o = o[o["game"].isin(TX.GAME_CATALOG.keys())] if d["source"] == "newzoo_engagement_snapshot" else o
    for (game, src), g in o.groupby(["game", "source"]):
        if d["source"] == "newzoo_engagement_snapshot":
            continue
        if "date" in g and g["date"].notna().any():
            last = max(x for x in g["date"].dropna())
            extra.append(_issue("info", "series_end", f"{game} ({src}) 관측 마지막 월 {last} — 마지막 연차는 불완전 연차로 표시", game=game))
    for game, cat in TX.GAME_CATALOG.items():
        sub = o[o["game"] == game]
        if sub.empty or d["source"] == "newzoo_engagement_snapshot":
            continue
        for plat, lm in cat["platform_launch"].items():
            ps = sub[sub["platform"].isin([plat] if plat != "Console" else ["PlayStation", "Xbox", "Console"])]
            ps = ps[ps["metric"].isin(["revenue_total_usd", "revenue_usd", "mau", "dau"])]
            if not ps.empty:
                first = min(x for x in ps["date"].dropna())
                if first > lm:
                    extra.append(_issue("warning", "coverage_starts_after_launch",
                                        f"{game} {plat}: 관측 시작 {first} > 출시 {lm} — 출시 첫해 불완전", game=game, platform=plat))
    d["issues"] = [i for i in d["issues"] if i["code"] not in ("series_end", "coverage_starts_after_launch")] + extra
    d["status"] = "validated"
    d["validated_at"] = _now()
    d["blocking_issues"] = sum(1 for i in d["issues"] if i["level"] == "blocking")
    _save_registry(reg)
    return d


def approve(dataset_ids: List[str], approver: str = "user", note: str = "") -> Dict:
    """승인 → 패널 버전 고정. 승인된 데이터셋의 정제 관측치를 스냅샷으로 복사(이후 원본 변경과 무관)."""
    reg = _load_registry()
    for i in dataset_ids:
        if reg["datasets"][i]["status"] not in ("validated", "approved"):
            raise ValueError(f"{i}: validated 상태만 승인 가능")
    import benchmark_panel as BP
    frames = []
    for i in dataset_ids:
        f = load_staging(i); f["dataset_id"] = i; frames.append(f)
    obs = pd.concat(frames, ignore_index=True)
    ver = f"panel_v{len(reg['panels']) + 1}"
    os.makedirs(PANEL_DIR, exist_ok=True)
    obs.to_csv(os.path.join(PANEL_DIR, f"{ver}_observations.csv.gz"), index=False, compression="gzip")
    panel = BP.build_panel(obs, ver)
    json.dump(panel, open(os.path.join(PANEL_DIR, f"{ver}.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1, default=str)
    for i in dataset_ids:
        reg["datasets"][i]["status"] = "approved"
        reg["datasets"][i].setdefault("approved_in", []).append(ver)
    reg["panels"].append({"version": ver, "datasets": dataset_ids, "approved_at": _now(), "approver": approver, "note": note})
    reg["current_panel"] = ver
    _save_registry(reg)
    return {"version": ver, "summary": panel["summary"]}


def load_panel(version: Optional[str] = None) -> Optional[Dict]:
    reg = _load_registry()
    ver = version or reg.get("current_panel")
    if not ver:
        return None
    p = os.path.join(PANEL_DIR, f"{ver}.json")
    return json.load(open(p, encoding="utf-8")) if os.path.exists(p) else None
