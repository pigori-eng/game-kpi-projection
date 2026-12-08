// V15.0 Phase 1~3: 통합 화면 공통 단계 (01 게임 정의 · 02 플랫폼·출시·지역 · 03 BM · 04 벤치마크·시나리오)
// + Benchmark Data Manager. 선택값은 기존 Single Wave / Launch 상세 입력으로 전달된다 (엔진 계산식 불변).
import { useEffect, useRef, useState } from 'react';
import axios from 'axios';

const API_URL = import.meta.env.VITE_API_URL || '/api';
export type Plat = 'PC' | 'Mobile' | 'Console';
export interface UnifiedProfile {
  seq: number;
  genreMajor: string; subGenres: string[]; views: string[]; tags: Record<string, string[]>;
  platforms: { platform: Plat; offset: number }[];
  horizon: number; regionPreset: string; regions: string[];
  bmAccess: string; bmItems: string[];
  tier: 'best' | 'normal' | 'worst'; benchmarkGames: Record<string, string>;
  rec: any | null; d1Applied: boolean;
}

export const bmToLegacy = (access: string, items: string[]) => {
  const s = new Set(items);
  if (access === 'B2P') return { bm_ui: 'B2P Package', bm_type: 'Hardcore' };
  if (access === 'Subscription') return { bm_ui: 'Subscription', bm_type: 'Midcore' };
  if (s.has('Gacha')) return { bm_ui: 'F2P Gacha', bm_type: 'Gacha' };
  if (s.has('DLC')) return { bm_ui: 'Hybrid F2P + DLC', bm_type: 'Midcore' };
  if (s.has('Cosmetic') || s.has('Battle Pass')) return { bm_ui: 'F2P Cosmetic + Battle Pass', bm_type: 'F2P_Cosmetic' };
  if (s.has('Progression') || s.has('Convenience') || s.has('Ads')) return { bm_ui: 'F2P Consumable', bm_type: 'Casual' };
  return { bm_ui: 'F2P Cosmetic + Battle Pass', bm_type: 'Midcore' };
};
export const legacyGenre = (u: UnifiedProfile) => {
  if (u.genreMajor === 'Shooter') {
    if (u.subGenres.includes('Battle Royale')) return 'Battle Royale';
    if (u.subGenres.includes('Extraction Shooter')) return 'Extraction Shooter';
    return 'FPS/TPS';
  }
  if (u.genreMajor === 'RPG') return u.subGenres.includes('Action RPG') ? 'Action RPG' : 'MMORPG';
  return ({ Strategy: 'Strategy', Simulation: 'Strategy', Casual: 'Casual', Sports: 'Sports' } as any)[u.genreMajor] || 'Battle Royale';
};
export const legacyRegionKeys = (u: UnifiedProfile) => {
  const k: string[] = [];
  if (u.regions.some(r => !['KR', 'JP', 'CN'].includes(r))) k.push('global');
  if (u.regions.includes('KR')) k.push('korea');
  if (u.regions.includes('JP')) k.push('japan');
  if (u.regions.includes('CN')) k.push('china');
  return k.length ? k : ['global'];
};
export const tierD1 = (u: UnifiedProfile): { best?: number; normal?: number; worst?: number } | null => {
  const first = u.platforms[0]?.platform;
  const t = u.rec?.platforms?.[first]?.tier_d1;
  if (!t) return null;
  return { best: t.best?.d1 ?? undefined, normal: t.normal?.d1 ?? undefined, worst: t.worst?.d1 ?? undefined };
};
export const selectedD1 = (u: UnifiedProfile): number | null => {
  const first = u.platforms[0]?.platform;
  return u.rec?.platforms?.[first]?.recommendation?.metrics?.ret_d1?.value ?? null;
};

const Guide = ({ children }: { children: any }) => (
  <details className="bg-blue-50 border border-blue-100 rounded-lg text-xs text-blue-800">
    <summary className="px-3 py-2 cursor-pointer select-none font-medium">💡 가이드 · 자세히 보기</summary>
    <div className="px-3 pb-3 leading-relaxed space-y-1">{children}</div>
  </details>
);
const Step = ({ no, title, sub, children }: { no: string; title: string; sub: string; children: any }) => (
  <details open className="border border-gray-200 rounded-xl overflow-hidden bg-white">
    <summary className="cursor-pointer select-none bg-gradient-to-r from-slate-50 to-white px-4 py-3 border-b border-gray-100 flex items-center gap-3">
      <span className="inline-flex items-center justify-center w-8 h-8 rounded-lg bg-gray-100 text-gray-700 text-sm font-semibold">{no}</span>
      <span><span className="font-semibold text-gray-800">{title}</span><span className="block text-xs text-gray-500">{sub}</span></span>
    </summary>
    <div className="p-4 space-y-3">{children}</div>
  </details>
);
const Chip = ({ on, label, onClick, rec }: { on: boolean; label: string; onClick: () => void; rec?: boolean }) => (
  <button type="button" onClick={onClick}
    className={`px-3 py-1.5 rounded-lg border text-sm transition-colors ${on ? 'bg-indigo-600 text-white border-indigo-600' : 'bg-white text-gray-700 hover:bg-gray-50'}`}>
    {label}{rec && <span className={`ml-1 text-xs ${on ? 'text-red-200' : 'text-red-500'}`}>☆추천</span>}
  </button>
);
const fmtEok = (v: number | null | undefined) => (v === null || v === undefined ? '—' : `${Math.round(v / 1e8).toLocaleString()}억`);
const pct = (v: number | null | undefined) => (v === null || v === undefined ? '—' : `${(v * 100).toFixed(1)}%`);
const toggle = (arr: string[], v: string) => (arr.includes(v) ? arr.filter(x => x !== v) : [...arr, v]);

export default function UnifiedSetup({ onChange }: { onChange: (u: UnifiedProfile) => void }) {
  const [tx, setTx] = useState<any>(null);
  const [txErr, setTxErr] = useState('');
  const [u, setU] = useState<UnifiedProfile>({
    seq: 0, genreMajor: 'Shooter', subGenres: ['Battle Royale', 'Extraction Shooter'], views: ['FPP', 'TPP'], tags: {},
    platforms: [{ platform: 'PC', offset: 0 }, { platform: 'Mobile', offset: 6 }, { platform: 'Console', offset: 12 }],
    horizon: 36, regionPreset: 'global_ex_cn', regions: [], bmAccess: 'F2P', bmItems: ['Cosmetic', 'Battle Pass'],
    tier: 'best', benchmarkGames: {}, rec: null, d1Applied: false,
  });
  const [recErr, setRecErr] = useState('');
  const [loadingRec, setLoadingRec] = useState(false);
  const timer = useRef<any>(null);

  useEffect(() => {
    axios.get(`${API_URL}/v15/taxonomy`).then(r => {
      setTx(r.data);
      setU(p => ({ ...p, regions: r.data.region_presets.global_ex_cn.regions }));
    }).catch(() => setTxErr('분류 체계를 불러오지 못했어요 — 백엔드(/api/v15/taxonomy) 배포를 확인하세요'));
  }, []);

  // 조건이 바뀌면 추천값 자동 재조회 (0.4초 디바운스)
  useEffect(() => {
    if (!tx || !u.platforms.length) return;
    clearTimeout(timer.current);
    timer.current = setTimeout(async () => {
      setLoadingRec(true); setRecErr('');
      try {
        const r = await axios.post(`${API_URL}/v15/benchmark/recommend`, {
          genre_major: u.genreMajor, sub_genres: u.subGenres, platforms: u.platforms.map(p => p.platform),
          regions: u.regions, tier: u.tier, benchmark_games: u.benchmarkGames,
        });
        setU(p => ({ ...p, rec: r.data }));
      } catch (e: any) {
        setU(p => ({ ...p, rec: null }));
        setRecErr(e?.response?.data?.detail || '추천값을 불러오지 못했어요');
      }
      setLoadingRec(false);
    }, 400);
  }, [tx, u.genreMajor, JSON.stringify(u.subGenres), JSON.stringify(u.platforms.map(p => p.platform)), JSON.stringify(u.regions), u.tier, JSON.stringify(u.benchmarkGames)]);

  useEffect(() => { onChange({ ...u, seq: Date.now() }); }, [u]);  // eslint-disable-line

  if (txErr) return <div className="bg-red-50 border border-red-200 text-red-700 rounded-lg p-3 text-sm">{txErr}</div>;
  if (!tx) return <div className="text-sm text-gray-400 p-4">분류 체계 불러오는 중…</div>;

  const genre = tx.genres[u.genreMajor];
  const bmRec = tx.bm_recommend[u.genreMajor] || { access: 'F2P', items: [] };
  const singleMode = u.platforms.length === 1 && u.horizon === 12;
  const setPlat = (p: Plat) => setU(s => {
    const has = s.platforms.find(x => x.platform === p);
    const next = has ? s.platforms.filter(x => x.platform !== p) : [...s.platforms, { platform: p, offset: s.platforms.length ? 6 * s.platforms.length : 0 }];
    return { ...s, platforms: next.length ? next : s.platforms, benchmarkGames: {} };
  });

  return (
    <div className="space-y-4">
      <div className="bg-gradient-to-r from-slate-50 to-indigo-50 border border-indigo-100 rounded-xl p-4 text-xs text-gray-700">
        <p className="font-semibold text-sm text-gray-800">Game KPI Projection Tool · V15</p>
        <p className="mt-1">게임의 사업 조건(장르·플랫폼·지역·BM)을 정하면 필요한 기능이 자동으로 열립니다. 플랫폼 1개 + 12개월이면 <b>단일 플랫폼 분석</b>, 그 외에는 <b>멀티플랫폼·장기 분석</b>으로 계산됩니다.
          현재 모드: <b className="text-indigo-700">{singleMode ? '단일 플랫폼 (기존 Single Wave 엔진)' : '멀티플랫폼·장기 (기존 Launch 엔진)'}</b></p>
        <p className="mt-1 text-amber-700">⚠ 결과는 Sales Commitment가 아니라 사업 가정 기반 Projection입니다. AI는 해설만 담당하며 수치 계산에 관여하지 않습니다.</p>
      </div>

      <Step no="01" title="게임 및 시장 정의" sub="장르 · 세부 장르 · 시점 · 참고 태그">
        <Guide>
          <p><b>대분류와 세부 장르</b>가 벤치마크 검색 조건이 됩니다. 세부 장르는 여러 개 선택할 수 있습니다 (예: BR + Extraction).</p>
          <p><b>시점·모드·서비스 구조·IP</b>는 참고 태그로만 쓰입니다. 조건이 너무 많으면 맞는 비교작이 0개가 되기 때문입니다.</p>
          <p>외부 패널이 아직 없는 장르(슈터 외)는 기존 내부 35종 자료로 계산되고 "패널 미구축"으로 표시됩니다.</p>
        </Guide>
        <div className="flex flex-wrap gap-2">
          {Object.entries(tx.genres).map(([k, g]: any) => (
            <Chip key={k} on={u.genreMajor === k} label={`${g.label}${g.panel_status !== 'built' ? ' (패널 미구축)' : ''}`}
              onClick={() => setU(s => ({ ...s, genreMajor: k, subGenres: [g.sub[0]], benchmarkGames: {} }))} />))}
        </div>
        <div>
          <p className="text-xs text-gray-500 mb-1">세부 장르 · 다중 선택</p>
          <div className="flex flex-wrap gap-2">
            {genre.sub.map((s: string) => <Chip key={s} on={u.subGenres.includes(s)} label={s}
              onClick={() => setU(p => ({ ...p, subGenres: toggle(p.subGenres, s).length ? toggle(p.subGenres, s) : p.subGenres, benchmarkGames: {} }))} />)}
          </div>
        </div>
        <div>
          <p className="text-xs text-gray-500 mb-1">플레이 시점 (참고 태그)</p>
          <div className="flex flex-wrap gap-2">
            {tx.views.map((v: string) => <Chip key={v} on={u.views.includes(v)} label={v} onClick={() => setU(p => ({ ...p, views: toggle(p.views, v) }))} />)}
          </div>
        </div>
        <div className="grid md:grid-cols-4 gap-2">
          {Object.entries(tx.reference_tags).map(([k, vals]: any) => (
            <div key={k}>
              <p className="text-[11px] text-gray-500 mb-1">{({ game_mode: '게임 모드', service: '서비스 구조', product_features: '제품 특성', ip: 'IP' } as any)[k]}</p>
              <div className="flex flex-wrap gap-1">
                {vals.map((v: string) => (
                  <button key={v} type="button" onClick={() => setU(p => ({ ...p, tags: { ...p.tags, [k]: toggle(p.tags[k] || [], v) } }))}
                    className={`px-2 py-0.5 rounded border text-[11px] ${(u.tags[k] || []).includes(v) ? 'bg-gray-800 text-white' : 'bg-white text-gray-600'}`}>{v}</button>))}
              </div>
            </div>))}
        </div>
      </Step>

      <Step no="02" title="플랫폼 및 출시 전략" sub="PC · Mobile · Console · 출시 일정 · 분석 기간 · 지역">
        <Guide>
          <p>플랫폼을 <b>여러 개</b> 고르면 플랫폼별 출시 시점이 열리고, 같은 계정이 여러 플랫폼을 쓰는 경우의 <b>중복 제거</b>가 자동으로 켜집니다.</p>
          <p><b>출시 지역</b>과 <b>벤치마크 관측 지역</b>은 다릅니다. 예: PC·Console 매출 벤치마크는 Newzoo 6개 시장(미국·서유럽)만 관측돼 있어, 그 외 지역은 "미관측"으로 표시됩니다.</p>
          <p>분석 기간 12개월 + 플랫폼 1개면 기존 Single Wave 상세 입력이, 그 외에는 멀티플랫폼 상세 입력이 아래에 열립니다.</p>
        </Guide>
        <div className="flex gap-2">
          {(['PC', 'Mobile', 'Console'] as Plat[]).map(p => <Chip key={p} on={!!u.platforms.find(x => x.platform === p)} label={p} onClick={() => setPlat(p)} />)}
        </div>
        {u.platforms.length > 1 && (
          <div className="flex flex-wrap gap-4 text-sm">
            {u.platforms.map((p, i) => (
              <label key={p.platform} className="flex items-center gap-1">{p.platform} 출시
                <input type="number" min={0} max={36} value={p.offset} disabled={i === 0}
                  onChange={e => setU(s => ({ ...s, platforms: s.platforms.map(x => x.platform === p.platform ? { ...x, offset: +e.target.value } : x) }))}
                  className="w-14 border rounded px-1 py-0.5" />개월 후{i === 0 && <span className="text-[10px] text-blue-500">(기준)</span>}
              </label>))}
            <button type="button" className="text-xs underline text-indigo-600"
              onClick={() => setU(s => ({ ...s, platforms: s.platforms.map(x => ({ ...x, offset: 0 })) }))}>동시 출시로 설정</button>
          </div>)}
        <div className="flex items-center gap-2 text-sm">
          <span className="text-gray-600">분석 기간</span>
          {tx.horizons.map((h: number) => <Chip key={h} on={u.horizon === h} label={`${h}개월`} onClick={() => setU(s => ({ ...s, horizon: h }))} />)}
        </div>
        <div>
          <div className="flex flex-wrap gap-2 mb-2">
            {Object.entries(tx.region_presets).map(([k, pr]: any) => (
              <Chip key={k} on={u.regionPreset === k} label={pr.label} onClick={() => setU(s => ({ ...s, regionPreset: k, regions: pr.regions }))} />))}
          </div>
          <div className="grid grid-cols-3 md:grid-cols-6 gap-1 text-xs">
            {Object.entries(tx.regions).map(([k, r]: any) => (
              <label key={k} className="flex items-center gap-1">
                <input type="checkbox" checked={u.regions.includes(k)} onChange={() => setU(s => ({ ...s, regionPreset: 'custom', regions: toggle(s.regions, k) }))} />{r.label}
              </label>))}
          </div>
          <p className="text-[11px] text-gray-400 mt-1">{u.regions.length}개 지역 선택 · 실제 계산 시 지역별 데이터 관측 여부는 04단계에 표시됩니다</p>
        </div>
      </Step>

      <Step no="03" title="비즈니스 모델" sub="접근 방식 · 수익화 구성 (복합 선택)">
        <Guide>
          <p><b>접근 방식</b>(F2P/B2P/구독)과 <b>수익화 구성</b>(꾸미기, 배틀패스, 확률형 등)을 나눠서 고릅니다. 대부분의 게임은 여러 수익화를 같이 씁니다.</p>
          <p>☆추천은 장르별 일반적인 구성입니다. 비교작과 같은 BM이면 비교작 실적에 BM 효과가 이미 들어 있어 <b>추가 배수를 곱하지 않습니다</b>.</p>
          <p>BM 접근 방식은 벤치마크 <b>적격성 조건</b>입니다. 예: 패키지 판매가 섞인 게임(COD HQ)은 F2P 과금 효율 비교에서 빠집니다.</p>
        </Guide>
        <div className="flex gap-2">
          {tx.bm.access.map((a: string) => <Chip key={a} on={u.bmAccess === a} label={a} rec={bmRec.access === a} onClick={() => setU(s => ({ ...s, bmAccess: a }))} />)}
        </div>
        <div className="flex flex-wrap gap-2">
          {[...tx.bm.primary_monetization, ...tx.bm.additional].map((m: string) => (
            <Chip key={m} on={u.bmItems.includes(m)} label={m} rec={bmRec.items.includes(m)} onClick={() => setU(s => ({ ...s, bmItems: toggle(s.bmItems, m) }))} />))}
        </div>
        <p className="text-[11px] text-gray-400">기존 엔진 입력으로는 <b>{bmToLegacy(u.bmAccess, u.bmItems).bm_ui}</b>로 연결됩니다.</p>
      </Step>

      <Step no="04" title="벤치마크 및 성과 시나리오" sub="Best · Normal · Worst · 추천값 · 비교작 선택">
        <Guide>
          <p><b>Best/Normal/Worst는 비교작의 실제 시장 성과 등급</b>입니다 (같은 플랫폼·관측 범위에서 출시 또는 F2P 전환 후 12개월 누적 매출 순).</p>
          <p>등급이 정하는 건 <b>리텐션·과금 효율·이용 빈도 같은 유저당 지표</b>입니다. 유저 규모는 05단계의 사전등록·UA·브랜딩 계획이 정하며, 비교작 규모는 결과 검증선으로만 씁니다.</p>
          <p>적격 표본이 8개 미만이면 백분위 대신 <b>게임 이름</b>으로 보여줍니다. 한 등급의 지표는 같은 게임에서 가져옵니다 (게임별 최고치 혼합 금지).</p>
          <p className="text-red-600">☆ 표시는 승인된 벤치마크 패널에서 자동으로 가져온 추천값입니다. 관측이 없는 지표는 빈칸으로 남깁니다.</p>
          <p>현재 엔진이 직접 받는 등급 지표는 <b>D1 리텐션</b>입니다. 나머지(D7 이후, ARPU, ARPDAU)는 결과 검증표에 쓰이며, 엔진 반영은 다음 단계(Phase 5) 승인 후입니다.</p>
        </Guide>
        <div className="flex gap-2">
          {(['worst', 'normal', 'best'] as const).map(t => (
            <button key={t} type="button" onClick={() => setU(s => ({ ...s, tier: t, benchmarkGames: {} }))}
              className={`px-5 py-2 rounded-lg border text-sm font-medium ${u.tier === t ? (t === 'best' ? 'bg-green-600 text-white' : t === 'normal' ? 'bg-indigo-600 text-white' : 'bg-red-600 text-white') : 'bg-white text-gray-700'}`}>
              {t === 'best' ? 'Best · 성공적 시장 안착' : t === 'normal' ? 'Normal · 일반적 성과' : 'Worst · 안착 실패'}
            </button>))}
          {loadingRec && <span className="text-xs text-gray-400 self-center">불러오는 중…</span>}
        </div>
        {recErr && <p className="text-xs text-red-600 bg-red-50 rounded p-2">{recErr}</p>}
        {u.rec && (
          <div className="space-y-3">
            <p className="text-[11px] text-gray-500">벤치마크 패널 <b>{u.rec.panel_version}</b> · 검색 단계 {u.rec.match.level} ({u.rec.match.label}) {u.rec.match.note || ''}</p>
            {Object.entries(u.rec.platforms).map(([plat, pd]: any) => (
              <div key={plat} className="border rounded-lg p-3">
                <div className="flex justify-between items-center mb-2">
                  <p className="font-semibold text-sm">{plat} <span className="text-[11px] text-gray-400 font-normal">관측 범위: {pd.tiers.scope === '6MKT' ? 'Newzoo/Sensor Tower 6개 시장 (미국·서유럽)' : pd.tiers.scope}</span></p>
                  <label className="text-xs">비교작
                    <select className="ml-1 border rounded px-1 py-0.5" value={pd.selected_game || ''}
                      onChange={e => setU(s => ({ ...s, benchmarkGames: { ...s.benchmarkGames, [plat]: e.target.value } }))}>
                      {[...pd.tiers.ranked, ...pd.tiers.excluded].map((r: any) => <option key={r.game} value={r.game}>{r.game}</option>)}
                    </select>
                    {pd.selection === 'manual' && <span className="ml-1 text-amber-600">수동</span>}
                  </label>
                </div>
                <table className="w-full text-xs mb-2">
                  <thead><tr className="bg-gray-50 text-gray-500"><th className="text-left p-1">비교작 ({pd.tiers.mode === 'named' ? '게임 이름 표시' : '백분위'})</th><th>12개월 매출</th><th>이벤트</th><th>등급</th></tr></thead>
                  <tbody>
                    {pd.tiers.ranked.map((r: any) => (
                      <tr key={r.game} className={`border-t ${r.game === pd.selected_game ? 'bg-indigo-50 font-medium' : ''}`}>
                        <td className="p-1">{r.game}</td><td className="text-center">{fmtEok(r.y1_revenue_krw)}</td>
                        <td className="text-center">{r.event === 'f2p_conversion' ? 'F2P 전환' : '신규 출시'}</td>
                        <td className="text-center">{Object.entries(pd.tiers.pick).filter(([, g]) => g === r.game).map(([t]) => t).join(', ')}</td>
                      </tr>))}
                    {pd.tiers.excluded.map((r: any) => (
                      <tr key={r.game} className="border-t text-gray-400">
                        <td className="p-1">{r.game}</td><td colSpan={3} className="text-center">{r.eligible ? `12개월 미관측 (${r.y1_months}개월)` : r.eligibility_reason}</td>
                      </tr>))}
                  </tbody>
                </table>
                {pd.tiers.warnings.map((w: string, i: number) => <p key={i} className="text-[11px] text-amber-700">⚠ {w}</p>)}
                <div className="grid md:grid-cols-2 gap-x-4 gap-y-1 mt-2">
                  {Object.entries(pd.recommendation.metrics).filter(([k, v]: any) => v.value !== null && k !== 'ret_best_month').map(([k, v]: any) => (
                    <div key={k} className="text-xs border-b py-1" title={`${v.definition}\n${v.note || ''}`}>
                      <span className="text-red-500">☆ </span><b>{k.replace('ret_d', 'D').replace('arpu_monthly_usd_y', '월 ARPU Y').replace('arpdau_usd_y', 'ARPDAU Y').replace('organic_share_dl_y', '오가닉(다운로드) Y').replace('scale_y1_revenue_krw', '12개월 매출(검증선)')}</b>{' '}
                      {v.unit === '%' ? pct(v.value) : v.unit === 'KRW' ? fmtEok(v.value) : v.unit.startsWith('USD') ? `$${v.value}` : v.value}
                      <span className="block text-[10px] text-gray-400">{v.source_game} · {v.platform} · {v.scope} · {v.period}{v.sample_n ? ` · n=${v.sample_n}` : ''} · {v.evidence_grade} · {v.panel_version}{v.note ? ` · ${v.note}` : ''}</span>
                    </div>))}
                </div>
                {pd.recommendation.missing.length > 0 && <p className="text-[11px] text-gray-400 mt-1">미확보(빈칸): {pd.recommendation.missing.join(' / ')}</p>}
              </div>))}
            <label className="flex items-center gap-2 text-sm">
              <input type="checkbox" checked={u.d1Applied} onChange={e => setU(s => ({ ...s, d1Applied: e.target.checked }))} />
              선택한 등급의 D1 리텐션을 엔진 입력에 적용 <span className="text-xs text-gray-400">(기본 꺼짐 — 아래 상세 입력의 D1을 그대로 사용)</span>
            </label>
            <p className="text-[11px] text-amber-700 bg-amber-50 border border-amber-200 rounded p-2">
              ⚠ 현재 엔진은 등급 지표 중 <b>D1만</b> 받습니다. D1만 적용하면 비교작의 과금 효율(ARPU·ARPDAU)은 반영되지 않아 결과가 한쪽으로 치우칩니다.
              또한 이 D1은 서비스 중 코호트의 월별 중앙값이라 출시 직후 성과와 다를 수 있습니다. 과금 효율까지 함께 반영되는 Phase 5 전까지는 ☆ 추천값을 <b>검증 참고</b>로 쓰는 것을 권장합니다.
            </p>
          </div>)}
      </Step>

      <BenchmarkManager />
    </div>
  );
}

function BenchmarkManager() {
  const [open, setOpen] = useState(false);
  const [data, setData] = useState<any>(null);
  const [busy, setBusy] = useState('');
  const load = () => axios.get(`${API_URL}/v15/benchmark/datasets`).then(r => setData(r.data)).catch(() => setData({ datasets: [], panels: [] }));
  useEffect(() => { if (open && !data) load(); }, [open]);  // eslint-disable-line
  const upload = async (f: File) => {
    setBusy('업로드·정제·검증 중… (대용량 Sensor Tower 파일은 1~2분)');
    const fd = new FormData(); fd.append('file', f);
    try { await axios.post(`${API_URL}/v15/benchmark/upload`, fd, { timeout: 600000 }); } catch (e: any) { alert(e?.response?.data?.detail || '업로드 실패'); }
    setBusy(''); load();
  };
  const approve = async () => {
    const ids = (data?.datasets || []).filter((d: any) => ['validated', 'approved'].includes(d.status)).map((d: any) => d.dataset_id);
    if (!ids.length) return;
    setBusy('승인·패널 생성 중…');
    try { await axios.post(`${API_URL}/v15/benchmark/approve`, { dataset_ids: ids, approver: 'user', note: 'UI 승인' }, { timeout: 600000 }); }
    catch (e: any) { alert(e?.response?.data?.detail || '승인 실패'); }
    setBusy(''); load();
  };
  return (
    <details className="border border-gray-200 rounded-xl bg-white" onToggle={e => setOpen((e.target as any).open)}>
      <summary className="cursor-pointer px-4 py-3 text-sm font-semibold text-gray-700">🗂 Benchmark Data Manager <span className="text-xs text-gray-400 font-normal">원본 → 정제 → 검증 → 승인 → 공식 반영</span></summary>
      <div className="p-4 space-y-3 text-xs">
        <Guide>
          <p>Newzoo·Sensor Tower API 연동이 계약상 불가하므로 <b>CSV/XLSX를 수동 등록</b>하면 자동으로 정제·검증합니다.</p>
          <p>검증 항목: 시장 범위 혼재(6개/37개 시장), 같은 월·플랫폼 중복 블록, 불완전 연차, 관측이 끝나지 않은 리텐션(0이 아니라 빈칸), 출시보다 늦은 관측 시작, 중국 포함 여부.</p>
          <p>원본은 항상 보존되지만 <b>승인한 버전만 공식 계산에 쓰입니다</b>. 새 데이터를 승인해도 이전에 저장한 결과는 바뀌지 않습니다(결과에 패널 버전이 기록됨).</p>
        </Guide>
        <div className="flex gap-2 items-center">
          <label className="px-3 py-1.5 bg-indigo-600 text-white rounded cursor-pointer">원본 등록
            <input type="file" accept=".xlsx,.csv" className="hidden" onChange={e => e.target.files?.[0] && upload(e.target.files[0])} /></label>
          <button type="button" onClick={approve} className="px-3 py-1.5 border rounded">검증된 데이터 승인 → 새 패널 버전</button>
          {busy && <span className="text-gray-500">{busy}</span>}
        </div>
        {data && (
          <>
            <p>현재 공식 패널: <b>{data.current_panel || '없음'}</b></p>
            <table className="w-full">
              <thead><tr className="bg-gray-50 text-gray-500"><th className="text-left p-1">파일</th><th>원천</th><th>상태</th><th>관측치</th><th>차단</th><th>경고</th></tr></thead>
              <tbody>{data.datasets.map((d: any) => (
                <tr key={d.dataset_id} className="border-t" title={(d.issues || []).filter((i: any) => i.level !== 'info').map((i: any) => `[${i.level}] ${i.message}`).join('\n')}>
                  <td className="p-1">{d.filename}</td><td className="text-center">{d.source}</td><td className="text-center">{d.status}</td>
                  <td className="text-center">{(d.n_observations || 0).toLocaleString()}</td>
                  <td className="text-center text-red-600">{(d.issues || []).filter((i: any) => i.level === 'blocking').length}</td>
                  <td className="text-center text-amber-600">{(d.issues || []).filter((i: any) => i.level === 'warning').length}</td>
                </tr>))}</tbody>
            </table>
            <p className="text-gray-400">행에 마우스를 올리면 검증 이슈가 보입니다. 차단 이슈가 있는 블록은 이미 정제 단계에서 제외되었습니다.</p>
          </>)}
      </div>
    </details>
  );
}
