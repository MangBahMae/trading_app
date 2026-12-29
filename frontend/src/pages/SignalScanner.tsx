import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import type { ReactNode } from "react";
import {
  addHorizontalLine, addTrendLine, addZone, deleteLine, dismissZoneSuggestion, getDashboard, saveZoneSuggestion, updateTrend, updateZone,
} from "../api/dashboard";
import { getMarketState } from "../api/marketState";
import { breakoutTitle, getBreakoutRetest } from "../api/breakoutRetest";
import { chartStructureTitle, getChartStructure } from "../api/chartStructure";
import { doubleTopTitle, getDoubleTop } from "../api/doubleTop";
import { getTripleStructure, tripleStructureTitle } from "../api/tripleStructure";
import { getUnifiedSignals, unifiedSignalsTitle } from "../api/unifiedSignals";
import { getRiseResponse } from "../api/riseResponse";
import { useDayExperiment } from "../hooks/useDayExperiment";
import { useExpectedDay } from "../hooks/useExpectedDay";
import { useRapidDrop } from "../hooks/useRapidDrop";
import { useServerOff } from "../hooks/useServerOff";
import { useStoredSwitch } from "../hooks/useStoredSwitch";
import { featureFlags } from "../featureFlags";
import NumberInput from "../components/NumberInput";
import type { ChartSuggestion, EmaSeriesConfig } from "../components/chart/TvChart";
import { chartLongRuns, type ChartLongRun } from "../components/chart/longRun";
import { THEME } from "../components/chart/chartTheme";
import AppTopBar from "../components/AppTopBar";
import ChartArea from "../components/ChartArea";
import type { LegendToggle } from "../components/ChartLegend";
import { ExperimentControls } from "../components/ChartLegend";
import IntervalSwitch from "../components/IntervalSwitch";
import LineManager from "../components/LineManager";
import PatternSwitch from "../components/PatternSwitch";
import PeriodBar from "../components/PeriodBar";
import SignalPanel from "../components/SignalPanel";
import DailySignalPanel from "../components/DailySignalPanel";
import RapidDropPanel from "../components/RapidDropPanel";
import RiseResponsePanel from "../components/RiseResponsePanel";
import BreakoutRetestPanel from "../components/BreakoutRetestPanel";
import ChartStructurePanel from "../components/ChartStructurePanel";
import DoubleTopPanel from "../components/DoubleTopPanel";
import TripleStructurePanel from "../components/TripleStructurePanel";
import UnifiedSignalsPanel from "../components/UnifiedSignalsPanel";
import ToolRail from "../components/ToolRail";
import type { DashboardResponse, DoublePatternLine, DrawMode, EmaCross, InvalidationLine, MarketStateBlock, MarketStateResponse, Timeframe, ZoneSuggestion } from "../types";
import styles from "./SignalScanner.module.css";

const WINDOW_OPTIONS: Record<string, number | null> = {
  "최근 3개월": 90, "최근 6개월": 180, "최근 1년": 365, "전체": null,
};
const DEFAULT_WINDOW = "최근 6개월";   // 처음 열 때 보여주는 기간 (기간 바에서 바꾼다)

const EMA_STYLE: Record<string, { label: string; color: string; dashed: boolean }> = {
  ema9: { label: "EMA9", color: THEME.ema9, dashed: false },
  ema20: { label: "EMA20", color: THEME.ema20, dashed: false },
  ema50: { label: "EMA50", color: THEME.ema50, dashed: false },
  ema200: { label: "EMA200", color: THEME.ema200, dashed: false },
};

// 기간 바의 짧은 글자 (접근성 이름은 WINDOW_OPTIONS의 키 그대로)
const WINDOW_SHORT: Record<string, string> = { "최근 3개월": "3M", "최근 6개월": "6M", "최근 1년": "1Y", "전체": "전체" };

// 시장 상태(횡보/추세) 기본 파라미터 - 서버 market_state.py의 DEFAULT_N/K와 같은 임시값.
// 입력칸에서 바꾸면 바로 서버에 다시 계산을 요청한다(음영/패널이 같이 갱신).
const DEFAULT_MS_N = 10;
const DEFAULT_MS_K = 4;
const MS_DEBOUNCE_MS = 200;
const NO_PATTERNS: DoublePatternLine[] = [];
const NO_CROSSES: EmaCross[] = [];
const NO_INVALIDATION: InvalidationLine[] = [];
const NO_SUGGESTIONS: ChartSuggestion[] = [];
const NO_RUNS: ChartLongRun[] = [];
const NO_BLOCKS: MarketStateBlock[] = []; // 토글 OFF일 때 넘기는 빈 배열(참조 고정 - 불필요한 재렌더 방지)

// 1W에서 기간 바 오른쪽에 보이는 안내
const WEEKLY_HINT = "주봉: 선/존은 1D에서 그린 것을 표시만 합니다 (그리기·편집·삭제는 1D에서).";

const DIV_MARKER_COLOR: Record<string, string> = {
  regular_bullish: THEME.divergenceUp,
  regular_bearish: THEME.divergenceDown,
};

const suggestionKey = (zone: ZoneSuggestion) => `${zone.time1}|${zone.price1}|${zone.time2}|${zone.price2}`;

export default function SignalScanner({ nav }: { nav: ReactNode }) {
  // 1D(일봉) / 1W(주봉): 데이터와 선택한 날짜는 봉 간격마다 따로 들고 있어서 전환해도 서로 안 섞이고, 1D로 돌아오면 바로 보인다.
  const [timeframe, setTimeframe] = useState<Timeframe>("1D");
  const [dataByTf, setDataByTf] = useState<Record<Timeframe, DashboardResponse | null>>({ "1D": null, "1W": null });
  const [selectedByTf, setSelectedByTf] = useState<Record<Timeframe, string | null>>({ "1D": null, "1W": null });
  const data = dataByTf[timeframe];
  const dailyData = dataByTf["1D"];
  const selectedDate = selectedByTf[timeframe];
  const setSelectedDate = (date: string | null) => setSelectedByTf((prev) => ({ ...prev, [timeframe]: date }));
  const [loading, setLoading] = useState(true);
  const [failure, setFailure] = useState<{ timeframe: Timeframe; message: string } | null>(null);
  const error = failure?.message;
  const dailyFailed = failure?.timeframe === "1D";
  const pendingDashboard = useRef<{ timeframe: Timeframe } | null>(null);

  const [windowLabel, setWindowLabel] = useState(DEFAULT_WINDOW);
  const [fitRequest, setFitRequest] = useState(0);   // 기간 버튼을 누를 때마다 늘려서 차트를 그 기간에 맞춘다
  const [drawMode, setDrawMode] = useState<DrawMode>("select");
  const [showEma, setShowEma] = useState<Record<string, boolean>>({
    ema9: false, ema20: false, ema50: false, ema200: false,
  });
  const [showRsi, setShowRsi] = useState(false);
  const [showDivergence, setShowDivergence] = useState(false);
  const [showPatterns, setShowPatterns] = useStoredSwitch("ccx.showPatterns", true);
  const [showSuggestions, setShowSuggestions] = useStoredSwitch("ccx.showZoneSuggestions", true);
  const [showLongRuns, setShowLongRuns] = useStoredSwitch("ccx.showLongRuns", true);
  // 저장/지우기를 눌렀지만 새 데이터가 아직 안 온 제안. 지운 것은 바로 감추고, 저장한 것은 새 존이 올 때까지 두되 다시 못 누르게 한다.
  const [answered, setAnswered] = useState<Record<string, "save" | "dismiss">>({});
  const [showRapidDrop, setShowRapidDrop] = useState(false);
  const [showRiseResponse, setShowRiseResponse] = useState(false);
  const [showBreakout, setShowBreakout] = useState(false);
  const [showChartStructure, setShowChartStructure] = useState(false);
  const [showDoubleTop, setShowDoubleTop] = useState(false);
  const [showTriple, setShowTriple] = useState(false);
  const [observation] = useState(() => new URLSearchParams(window.location.search).get("view") === "observation");
  const [showUnified, setShowUnified] = useState(observation);
  const [hasOverlayFeature, setHasOverlayFeature] = useState(false);
  const [showStructures, setShowStructures] = useState(observation);
  const [showNeckline, setShowNeckline] = useState(true);
  const [pinned, setPinned] = useState<{ date: string; eventId: string } | null>(null);
  // 새 봉을 조회하는 동안에도 메뉴 위치를 유지한다. 구조 좌표는 해당 요청의 응답에서만 읽는다.
  const loadUnified = useCallback(async (day: string, signal: AbortSignal) => {
    const result = await getUnifiedSignals(day, signal);
    if (!signal.aborted) setHasOverlayFeature(result.enabled && result.structure_overlays !== undefined);
    return result;
  }, []);
  const rise = useDayExperiment(getRiseResponse, showRiseResponse && timeframe === "1D" ? selectedDate : null, dailyData);
  const breakout = useDayExperiment(getBreakoutRetest, showBreakout && timeframe === "1D" ? selectedDate : null, dailyData);
  const top = useDayExperiment(getDoubleTop, showDoubleTop && timeframe === "1D" ? selectedDate : null, dailyData);
  const bottom = useDayExperiment(getChartStructure, showChartStructure && timeframe === "1D" ? selectedDate : null, dailyData);
  const triple = useDayExperiment(getTripleStructure, showTriple && timeframe === "1D" ? selectedDate : null, dailyData);
  const needsUnified = showUnified || (hasOverlayFeature && showStructures);
  const unified = useDayExperiment(loadUnified, needsUnified && timeframe === "1D" && !loading && !dailyFailed ? selectedDate : null, dailyData);
  const live = observation && unified.data?.enabled === true && unified.data.data_source === "market";
  const expectedDay = useExpectedDay(live);
  const topSignal = top.data?.enabled ? top.data.signal : null;
  const topShortCandidate = (topSignal?.kind === "neckline_retest_short" && topSignal.publication !== "pending")
    || Boolean(triple.data?.enabled && triple.data.signals.some((signal) =>
      signal.pattern === "triple_top" && signal.kind === "candidate" && signal.publication !== "pending"));
  const rapidDrop = useRapidDrop(showRapidDrop, timeframe === "1D", selectedDate, dailyData);
  // 서버에서 꺼 둔 실험 기능은 범례에서 켜도 패널에 아무것도 그리지 않는다(조회 오류는 보여준다).
  const riseOff = useServerOff(rise.data);
  const breakoutOff = useServerOff(breakout.data);
  const topOff = useServerOff(top.data);
  const bottomOff = useServerOff(bottom.data);
  const tripleOff = useServerOff(triple.data);
  const unifiedOff = useServerOff(unified.data);
  const rapidDropOff = useServerOff(rapidDrop.data);
  const visible = (result: { error: string | null }, off: boolean) => !off || result.error !== null;

  // 시장 상태 - 신호가 아니라 차트 배경 음영 전용(횡보 구간 표시).
  // 실험 단계라 기본 OFF: 판정이 실제 차트와 잘 안 맞아 보류 중이다(코드는 그대로 둠).
  // OFF면 서버 요청도, 차트 음영도, 신호 패널의 상태 박스도, N/K 입력칸도 없다.
  const [showMarketState, setShowMarketState] = useState(false);
  const [msN, setMsN] = useState(DEFAULT_MS_N);
  const [msK, setMsK] = useState(DEFAULT_MS_K);
  const [marketState, setMarketState] = useState<MarketStateResponse | null>(null);
  const [msError, setMsError] = useState<string | null>(null);
  const msParamsValid = Number.isInteger(msN) && Number.isInteger(msK) && msN >= 1 && msK >= 0 && msK <= msN;

  // which: 어느 봉 간격 데이터를 불러올지(기본 현재). onLoaded: 받아온 뒤(데이터가 저장된 같은 틱)에 실행할 일 - 전환용.
  const loadDashboard = (refresh = false, which: Timeframe = timeframe, onLoaded?: () => void) => {
    const request = { timeframe: which };
    pendingDashboard.current = request;
    setLoading(true);
    getDashboard(refresh, which)
      .then((res) => {
        if (pendingDashboard.current !== request) return;
        setDataByTf((prev) => ({ ...prev, [which]: res }));
        setFailure(null);
        setSelectedByTf((prev) => {
          const previous = prev[which];
          const followLatest = !previous || previous === dataByTf[which]?.date_range.max;
          const selected = followLatest || !res.candles.some((candle) => candle.date === previous)
            ? res.candles.at(-1)?.date ?? null : previous;
          return { ...prev, [which]: selected };
        });
        onLoaded?.();
      })
      .catch((err) => { if (pendingDashboard.current === request) setFailure({ timeframe: which, message: String(err) }); })
      .finally(() => {
        if (pendingDashboard.current === request) {
          pendingDashboard.current = null;
          setLoading(false);
        }
      });
  };

  useEffect(() => {
    loadDashboard(false, "1D");
    return () => { pendingDashboard.current = null; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // 봉 간격 전환. 아직 안 받은 간격이면 받아온 뒤에 전환한다(그 동안은 화면과 줌 상태를 그대로 둔다).
  // 1W로 들어올 때마다 다시 불러온다 - 그 사이 1D에서 그린 선/존이 바뀌었을 수 있고 1W는 표시만 하기 때문.
  const switchTimeframe = (tf: Timeframe) => {
    if (tf === timeframe && (!pendingDashboard.current || pendingDashboard.current.timeframe === tf)) return;
    setDrawMode("select");
    if (dataByTf[tf]) {
      pendingDashboard.current = null;
      setLoading(false);
      setFailure(null);
      setTimeframe(tf);
      if (tf === "1W") loadDashboard(false, "1W");
    } else {
      loadDashboard(false, tf, () => setTimeframe(tf));
    }
  };

  // N/K가 바뀌거나 데이터가 새로 갱신되면(마지막 캔들 날짜가 바뀜) 서버에 다시 계산을 요청한다.
  // 타이핑마다 요청이 나가지 않게 짧게 디바운스하고, 늦게 도착한 옛 응답은 버린다.
  const lastDate = dailyData?.date_range.max ?? null;   // 횡보 음영은 일봉 전용
  // 이미 받은 결과가 지금 N/K와 마지막 캔들 날짜에 맞으면(토글을 껐다 다시 켠 경우 등) 재사용한다.
  const marketStateUpToDate =
    marketState !== null &&
    marketState.params.n === msN &&
    marketState.params.k === msK &&
    marketState.candles[marketState.candles.length - 1]?.date === lastDate;
  useEffect(() => {
    // 토글 OFF면 요청하지 않는다(보류 중인 실험 기능).
    if (timeframe !== "1D" || !showMarketState || lastDate === null || !msParamsValid || marketStateUpToDate) return;
    let stale = false;
    const timer = setTimeout(() => {
      getMarketState(msN, msK)
        .then((res) => {
          if (stale) return;
          setMarketState(res);
          setMsError(null);
        })
        .catch((err) => {
          if (!stale) setMsError(String(err));
        });
    }, MS_DEBOUNCE_MS);
    return () => {
      stale = true;
      clearTimeout(timer);
    };
  }, [timeframe, showMarketState, lastDate, msN, msK, msParamsValid, marketStateUpToDate]);

  const marketStateByDate = useMemo(
    () => new Map((marketState?.candles ?? []).map((row) => [row.date, row])),
    [marketState],
  );
  const marketStateBlocks = timeframe === "1D" && showMarketState && marketState ? marketState.blocks : NO_BLOCKS;

  const plotCandles = useMemo(() => {
    if (!data) return [];
    const days = WINDOW_OPTIONS[windowLabel];
    if (days === null) return data.candles;
    const maxDate = new Date(data.date_range.max);
    const cutoff = new Date(maxDate);
    cutoff.setDate(cutoff.getDate() - days);
    const cutoffStr = cutoff.toISOString().slice(0, 10);
    return data.candles.filter((c) => c.date >= cutoffStr);
  }, [data, windowLabel]);

  const visibleDates = useMemo(() => new Set(plotCandles.map((c) => c.date)), [plotCandles]);

  const bars = useMemo(
    () => plotCandles.map((c) => ({ time: c.date, open: c.open, high: c.high, low: c.low, close: c.close, volume: c.volume })),
    [plotCandles],
  );

  const emaSeriesConfig = useMemo(() => {
    const config: Record<string, EmaSeriesConfig> = {};
    for (const key of Object.keys(EMA_STYLE)) {
      const style = EMA_STYLE[key];
      config[style.label] = {
        color: style.color,
        dashed: style.dashed,
        visible: showEma[key],
        data: plotCandles
          .filter((c) => c[key as keyof typeof c] !== null)
          .map((c) => ({ time: c.date, value: c[key as keyof typeof c] as number })),
      };
    }
    return config;
  }, [plotCandles, showEma]);

  const rsiSeriesConfig = useMemo(
    () => ({
      visible: showRsi,
      data: plotCandles.filter((c) => c.rsi !== null).map((c) => ({ time: c.date, value: c.rsi as number })),
    }),
    [plotCandles, showRsi],
  );

  const visibleDivergenceMarkers = useMemo(() => {
    if (!data || !showDivergence) return [];
    return data.divergence_markers.filter(
      (m) => visibleDates.has(m.prev_date) && visibleDates.has(m.structure_date) && visibleDates.has(m.confirmed_date),
    );
  }, [data, showDivergence, visibleDates]);

  const suggestions = timeframe === "1D" ? data?.zone_suggestions : null;   // 서버에서 껐거나 주봉이면 없다
  const zoneSuggestions = useMemo(
    () => (showSuggestions && suggestions
      ? suggestions.filter((zone) => answered[suggestionKey(zone)] !== "dismiss")
        .map((zone) => ({ ...zone, saving: answered[suggestionKey(zone)] === "save" }))
      : NO_SUGGESTIONS),
    [suggestions, showSuggestions, answered],
  );

  const runs = timeframe === "1D" ? data?.long_runs : null;   // 서버에서 껐거나 주봉이면 없다
  const candles = data?.candles;
  const longRuns = useMemo(
    () => (showLongRuns && runs && candles ? chartLongRuns(runs, candles) : NO_RUNS),
    [runs, candles, showLongRuns],
  );

  const selectedCandle = useMemo(
    () => data?.candles.find((c) => c.date === selectedDate) ?? null,
    [data, selectedDate],
  );
  const selectedSignals = useMemo(
    () => (selectedDate && data ? data.signals[selectedDate] ?? [] : []),
    [data, selectedDate],
  );
  // 고른 날짜의 재방문 신호가 가리키는 구간(차트의 회색 띠). 주봉 응답에는 없다
  const retestZones = useMemo(() => {
    if (!selectedDate || !data) return [];
    return [data.crash_low_by_date?.[selectedDate], data.prior_high_by_date?.[selectedDate]].filter((zone) => zone !== undefined);
  }, [data, selectedDate]);

  const handleAddHorizontal = (price: number) => {
    addHorizontalLine(price).then(() => loadDashboard(false, "1D"));
  };
  const handleAddTrend = (time1: string, price1: number, time2: string, price2: number) => {
    addTrendLine(time1, price1, time2, price2).then(() => loadDashboard(false, "1D"));
  };
  const handleAddZone = (time1: string, price1: number, time2: string, price2: number) => {
    addZone(time1, price1, time2, price2).then(() => loadDashboard(false, "1D"));
  };
  // 존 꼭지점 드래그 저장 - 실패하면 reject해서 TvChart가 원래 모양으로 되돌리고 에러를 보여준다.
  const handleUpdateZone = async (lineId: number, time1: string, price1: number, time2: string, price2: number) => {
    await updateZone(lineId, time1, price1, time2, price2);
    loadDashboard(false, "1D"); // 화면(존 모양, 라벨)과 신호 목록 갱신
  };
  // 추세선 끝점 드래그 저장 - 존과 같은 방식(실패하면 reject해서 TvChart가 원복 + 에러 표시).
  const handleUpdateTrend = async (lineId: number, time1: string, price1: number, time2: string, price2: number) => {
    await updateTrend(lineId, time1, price1, time2, price2);
    loadDashboard(false, "1D"); // 화면(선 모양, 라벨)과 신호 목록 갱신
  };
  const handleDeleteLine = (lineId: number) => {
    deleteLine(lineId).then(() => loadDashboard(false, "1D"));
  };

  // 제안 존 저장/지우기 - 실패하면 제안을 되돌리고 reject해서 TvChart가 에러를 보여준다.
  const answerSuggestion = async <T,>(answer: "save" | "dismiss", zone: ZoneSuggestion, request: Promise<T>): Promise<T> => {
    const key = suggestionKey(zone);
    const forget = () => setAnswered(({ [key]: _done, ...rest }) => rest);
    setAnswered((prev) => ({ ...prev, [key]: answer }));
    try {
      const result = await request;
      loadDashboard(false, "1D", forget);
      return result;
    } catch (err) {
      forget();
      throw err;
    }
  };
  const handleSaveSuggestion = async (zone: ZoneSuggestion) =>
    (await answerSuggestion("save", zone, saveZoneSuggestion(zone))).id;
  const handleDismissSuggestion = (zone: ZoneSuggestion) =>
    answerSuggestion("dismiss", zone, dismissZoneSuggestion(zone));

  const refreshButton = (
    <button
      type="button"
      className={styles.refresh}
      onClick={() => loadDashboard(true, timeframe)}
      disabled={loading}
      aria-label="데이터 새로고침"
      title={loading ? "새로고침 중..." : "데이터 새로고침"}
    >
      <svg width="16" height="16" viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="1.7"
        strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" className={loading ? styles.spin : undefined}>
        <path d="M16.5 10a6.5 6.5 0 1 1-2-4.7" /><polyline points="16.5 3 16.5 6.5 13 6.5" />
      </svg>
    </button>
  );
  const topBar = (
    <AppTopBar
      nav={nav}
      actions={refreshButton}
      left={
        <>
          <span className={styles.symbol}>BTCUSDT · {timeframe}</span>
          <IntervalSwitch value={timeframe} onChange={switchTimeframe} />
          {data && (
            <span className={`${styles.caption} ${styles.dateRange}`} title="마지막으로 마감된 캔들까지만 반영">
              데이터 범위: {data.date_range.min} ~ {data.date_range.max}
            </span>
          )}
        </>
      }
    />
  );

  if (loading && !data) return <div className={styles.page}>{topBar}<div className={styles.message}>불러오는 중...</div></div>;
  if (error && !data) return <div className={styles.page}>{topBar}<div className={styles.message}>오류: {error}</div></div>;
  if (!data) return null;

  const emaCrosses = (selectedDate && data.ema_cross_by_date?.[selectedDate]) || NO_CROSSES;   // 주봉 응답에는 없다
  const overlayControls = timeframe === "1D" && hasOverlayFeature;
  const delayed = live && selectedDate === data.date_range.max && selectedDate < expectedDay;
  const current = unified.data;
  const options = current?.enabled && current.date === selectedDate && !delayed && current.decision.stage !== "unknown"
    ? (current.structure_overlays ?? []).filter((item) => item.occurred_on <= current.date && current.signals.some((event) =>
      event.id === item.event_id && event.source_ids.includes(item.source_event_id)))
    : [];
  const explicit = pinned && pinned.date === selectedDate ? options.find((item) => item.event_id === pinned.eventId) : undefined;
  const displayed = showStructures ? explicit ?? options.find((item) => item.active && item.representative)
    ?? options.find((item) => item.active) : undefined;

  const experimentButtons = timeframe === "1D" && featureFlags.showExperimentButtons;
  const legendToggles: LegendToggle[] = [
    ...Object.keys(EMA_STYLE).map((key) => ({
      key, label: EMA_STYLE[key].label, color: EMA_STYLE[key].color, active: showEma[key],
      onToggle: () => setShowEma((prev) => ({ ...prev, [key]: !prev[key] })),
    })),
    { key: "rsi", label: "RSI", color: THEME.rsi, active: showRsi, onToggle: () => setShowRsi((v) => !v) },
    ...(data.divergence_markers.length > 0
      ? [{ key: "div", label: "다이버전스", color: THEME.divergenceUp, active: showDivergence, onToggle: () => setShowDivergence((v) => !v) }]
      : []),
    ...(experimentButtons    // 횡보 음영은 일봉 전용 실험 기능
      ? [{
        key: "ms", label: "횡보 음영", color: THEME.horizontalLine, active: showMarketState, experimental: true,
        onToggle: () => setShowMarketState((v) => !v),
      }]
      : []),
    ...(experimentButtons
      ? [{ key: "unified-signals", label: unifiedSignalsTitle, color: THEME.text, active: showUnified,
        onToggle: () => setShowUnified((value) => !value) },
        { key: "rapid-drop", label: "급락 대응 · 실험", color: THEME.ema20, active: showRapidDrop, experimental: true,
          onToggle: () => setShowRapidDrop((value) => !value) },
        { key: "rise-response", label: "상승·급등 대응 · 실험", color: THEME.up, active: showRiseResponse, experimental: true,
          onToggle: () => setShowRiseResponse((value) => !value) },
        { key: "breakout-retest", label: breakoutTitle, color: THEME.up, active: showBreakout, experimental: true,
          onToggle: () => setShowBreakout((value) => !value) },
        { key: "chart-structure", label: chartStructureTitle, color: THEME.up, active: showChartStructure, experimental: true,
          onToggle: () => setShowChartStructure((value) => !value) },
        { key: "double-top", label: doubleTopTitle, color: THEME.down, active: showDoubleTop, experimental: true,
          onToggle: () => setShowDoubleTop((value) => !value) },
        { key: "triple-structure", label: tripleStructureTitle, color: THEME.trendLine, active: showTriple, experimental: true,
          onToggle: () => setShowTriple((value) => !value) }]
      : []),
    ...(overlayControls ? [{ key: "structures", label: "구조 보기", color: THEME.structureCurve, active: showStructures,
      onToggle: () => setShowStructures((value) => !value) }] : []),
    ...(overlayControls && showStructures ? [{ key: "neckline", label: "넥라인 보기", color: THEME.structureNeckline, active: showNeckline,
      onToggle: () => setShowNeckline((value) => !value) }] : []),
  ];

  const marketStateControls = timeframe === "1D" && showMarketState ? (
    <>
      <label className={styles.checkLabel} htmlFor="ms-n">N</label>
      <NumberInput id="ms-n" className={styles.msInput} min={1} step={1} value={msN} onChange={setMsN} />
      <label className={styles.checkLabel} htmlFor="ms-k">K</label>
      <NumberInput id="ms-k" className={styles.msInput} min={0} step={1} value={msK} onChange={setMsK} />
      <span className={styles.msLegend}>
        <span className={styles.msSwatchA} /> A 꼬임
        <span className={styles.msSwatchBC} /> BC 간격 축소+9 교차
      </span>
      {!msParamsValid && <span className={styles.msError}>N은 1 이상 정수, K는 0 이상 N 이하 정수여야 합니다.</span>}
      {msError && <span className={styles.msError}>{msError}</span>}
    </>
  ) : null;

  const drawHint =
    timeframe !== "1D" || drawMode === "select" ? null : (
      <>
        그리기 모드에서는 캔들 클릭이 신호 패널이 아니라 선 등록으로 쓰입니다. 하나를 그리면 자동으로 &quot;캔들 선택&quot;으로 돌아가며, Esc로 취소할 수 있습니다.{" "}
        {drawMode === "trend"
          ? "시작점과 끝점, 두 번 클릭하세요."
          : drawMode === "zone"
            ? "직사각형의 대각선 두 모서리를 클릭하세요. (가격 구간 + 시간 구간)"
            : "차트를 클릭해서 가격 레벨을 지정하세요."}
      </>
    );

  return (
    <div className={styles.page}>
      {topBar}
      {failure && <div role="alert" className={styles.msError}>{failure.timeframe} 조회 실패 · 마지막으로 받은 {timeframe} 차트 표시 중 ({data.date_range.max}) · {failure.message}</div>}
      <div className={styles.body}>
        <ToolRail mode={drawMode} onChange={setDrawMode} drawingEnabled={timeframe === "1D"} />
        <div className={styles.chartColumn}>
          <ChartArea
            dockLegend={overlayControls}
            candles={data.candles}
            selectedDate={selectedDate}
            toggles={overlayControls ? legendToggles.filter((toggle) => !toggle.experimental) : legendToggles}
            legendExtra={overlayControls && experimentButtons
              ? <ExperimentControls toggles={legendToggles.filter((toggle) => toggle.experimental)}>{marketStateControls}</ExperimentControls>
              : marketStateControls}
            chartProps={{
              bars,
              fitRequest,
              selectedDate,
              emaSeries: emaSeriesConfig,
              rsiSeries: rsiSeriesConfig,
              divergenceMarkers: visibleDivergenceMarkers,
              divMarkerColors: DIV_MARKER_COLOR,
              marketStateBlocks,
              doublePatternLines: (timeframe === "1D" && showPatterns && data.double_pattern_lines) || NO_PATTERNS,
              emaCrosses,
              retestZones,
              invalidationLines: (selectedDate && data.invalidation_lines_by_date?.[selectedDate]) || NO_INVALIDATION,   // 주봉 응답에는 없다
              longRuns,
              structureOverlay: displayed && selectedDate ? { asOf: selectedDate, item: displayed } : null,
              showStructureNeckline: showNeckline,
              drawMode,
              readOnly: timeframe === "1W",
              barStepDays: timeframe === "1W" ? 7 : 1,
              lines: data.manual_lines,
              zoneSuggestions,
              onSelectDate: setSelectedDate,
              onAddHorizontalLine: handleAddHorizontal,
              onAddTrendLine: handleAddTrend,
              onAddZone: handleAddZone,
              onFinishDrawing: () => setDrawMode("select"),
              onDeleteLine: handleDeleteLine,
              onUpdateZone: handleUpdateZone,
              onUpdateTrend: handleUpdateTrend,
              onSaveSuggestion: handleSaveSuggestion,
              onDismissSuggestion: handleDismissSuggestion,
            }}
          />
          <PeriodBar
            options={Object.keys(WINDOW_OPTIONS).map((value) => ({ value, short: WINDOW_SHORT[value] }))}
            value={windowLabel}
            onChange={(label) => {
              setWindowLabel(label);
              setFitRequest((n) => n + 1);
            }}
            hint={timeframe === "1W" ? WEEKLY_HINT : drawHint}
            extra={timeframe === "1D" && (
              <>
                <PatternSwitch label="패턴" on={showPatterns} onChange={setShowPatterns} />
                {suggestions && <PatternSwitch label="제안 존" on={showSuggestions} onChange={setShowSuggestions} />}
                {runs && <PatternSwitch label="진행선" on={showLongRuns} onChange={setShowLongRuns} />}
              </>
            )}
          />
        </div>
        <aside className={styles.side}>
          {timeframe === "1W" ? <SignalPanel candle={selectedCandle} signals={selectedSignals} /> : (
            <DailySignalPanel
              candle={selectedCandle}
              signals={selectedSignals}
              trend={selectedDate ? data.trend_by_date?.[selectedDate] : undefined}
              emaCrosses={emaCrosses}
              invalidated={selectedDate ? data.invalidated_by_date?.[selectedDate] : undefined}
              rsi2End={selectedDate ? data.rsi2_end_by_date?.[selectedDate] : undefined}
              doublePattern={selectedDate ? data.double_pattern_by_date?.[selectedDate] : undefined}
              risk={selectedDate ? data.risk_by_date?.[selectedDate] : undefined}
              marketState={showMarketState && selectedDate ? marketStateByDate.get(selectedDate) ?? null : null}
              marketStateParams={showMarketState ? marketState?.params ?? null : null}
            >
              {showUnified && visible(unified, unifiedOff) && selectedDate ? <UnifiedSignalsPanel {...unified} date={selectedDate}
                lastDate={data.date_range.max} expectedMarketDay={live ? expectedDay : undefined}
                chartSelection={overlayControls ? {
                  eventIds: new Set(options.map((item) => item.event_id)), shownId: displayed?.event_id,
                  onShow: (eventId) => {
                    setPinned({ date: selectedDate, eventId });
                    setShowStructures(true);
                  },
                } : undefined}
                loading={loading || unified.loading} suspended={dailyFailed} /> : null}
              {showBreakout && visible(breakout, breakoutOff) && selectedDate
                ? <BreakoutRetestPanel {...breakout} /> : null}
              {showChartStructure && visible(bottom, bottomOff) && selectedDate
                ? <ChartStructurePanel {...bottom} breakout={breakout.data} rise={rise.data} /> : null}
              {showDoubleTop && visible(top, topOff) && selectedDate
                ? <DoubleTopPanel {...top} breakout={breakout.data} rise={rise.data} /> : null}
              {showTriple && visible(triple, tripleOff) && selectedDate
                ? <TripleStructurePanel {...triple} bottom={bottom.data} top={top.data} breakout={breakout.data} rise={rise.data} /> : null}
              {showRiseResponse && visible(rise, riseOff) && selectedDate
                ? <RiseResponsePanel {...rise} breakout={breakout.data} breakoutPending={breakout.loading}
                    topShortCandidate={topShortCandidate} /> : null}
              {showRapidDrop && visible(rapidDrop, rapidDropOff)
                ? <RapidDropPanel data={rapidDrop.data} loading={rapidDrop.loading} error={rapidDrop.error} /> : null}
            </DailySignalPanel>
          )}
          <LineManager lines={data.manual_lines} onDelete={handleDeleteLine} readOnly={timeframe === "1W"} />
        </aside>
      </div>
    </div>
  );
}
