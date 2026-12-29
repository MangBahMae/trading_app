"""
GET /api/dashboard 응답 + 수동 선 CRUD를 만드는 오케스트레이션 계층.

scripts/*.py를 그대로 이식한(이 디렉토리의) pipeline.py, lines_store.py,
manual_lines.py, candle_patterns.py를 app.py(Streamlit 신호 스캐너 화면)와
정확히 같은 순서/방식으로 조합한다. 계산 로직 자체는 그 모듈들 안에 있고,
여기서는 합치는 역할만 한다.

이 파일 하나가 sys.path 삽입 + bare import(scripts/ 방식과 동일한 flat
네임스페이스)를 전담한다 - 다른 router가 lines_store 등을 각자
"app.services.lines_store"로 패키지 import하면, 여기서 bare import한
"lines_store"와 sys.modules상 서로 다른 모듈 객체로 이중 로드된다(파일은
같아도 식별자가 갈림). lines_store.py 자체는 상태가 없는 순수 SQLite
CRUD라 이중 로드돼도 기능상 문제는 없지만, 굳이 그럴 이유가 없어서 이
파일이 유일한 창구가 되도록 한다 - routers/*.py는 전부 이 모듈의 함수만
호출한다.
"""
import logging
import sys
import time
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))

import pipeline  # noqa: E402
import lines_store  # noqa: E402
import manual_lines  # noqa: E402
import candle_patterns  # noqa: E402
import zone_signals  # noqa: E402
import bullish_engulfing  # noqa: E402
import selling_climax  # noqa: E402
import crash_retest  # noqa: E402
import floor_candle  # noqa: E402
import high_retest  # noqa: E402
import invalidation  # noqa: E402
import trend_risk  # noqa: E402
import double_pattern  # noqa: E402
import ema_cross  # noqa: E402
import market_state  # noqa: E402
import zone_suggestions  # noqa: E402
import feature_flags  # noqa: E402
from config import SYMBOL, INTERVAL  # noqa: E402

logger = logging.getLogger(__name__)

EMA_COLS = ["EMA9", "EMA20", "EMA50", "EMA200"]

# app.py의 @st.cache_data(ttl=3600)과 동일한 TTL - 캔들+9개+ 자동신호만 캐싱하고,
# 수동 선 관련(라인 근접/돌파, 캔들패턴)은 매 요청 재계산(원본과 동일한 신선도).
_CACHE_TTL_SECONDS = 3600
_cache: dict = {"data": None, "computed_at": 0.0}


def _nan_to_none(value):
    """FastAPI 기본 JSON 인코더는 NaN을 그대로 흘려보내 브라우저 JSON.parse가
    깨진다 - EMA200(첫 199일)/RSI(첫 13일)는 계산상 NaN이 나오므로 null로 바꾼다.
    (계산 로직과 무관한 직렬화 이슈)"""
    if isinstance(value, float) and value != value:  # NaN != NaN
        return None
    return value


def _get_base_data(force_refresh: bool = False):
    now = time.time()
    computed_at = _cache["computed_at"]
    if (not force_refresh and _cache["data"] is not None and now - computed_at < _CACHE_TTL_SECONDS
            and pd.Timestamp(now, unit="s", tz="UTC").date() == pd.Timestamp(computed_at, unit="s", tz="UTC").date()):
        return _cache["data"]

    df, signals, divergence_markers = pipeline.load_dashboard_data()
    _cache["data"] = (df, signals, divergence_markers)
    _cache["computed_at"] = now
    return _cache["data"]


def get_dashboard_data(force_refresh: bool = False) -> dict:
    df, signals, divergence_markers = _get_base_data(force_refresh)
    climax_signals = selling_climax.compute_selling_climax_signals(df)
    signals = selling_climax.prefer_climax(pipeline.panel_signals_by_date(df, signals), climax_signals)
    signals = trend_risk.drop_trend_signals(signals)   # 추세는 신호가 아니라 날짜별 값(trend_by_date)으로 내려준다
    crash_retests = crash_retest.find_crash_retests(df)
    high_retests = high_retest.find_high_retests(df)
    bullish_engulfing_signals = bullish_engulfing.compute_bullish_engulfing_signals(df)

    lines = lines_store.list_lines(SYMBOL, INTERVAL, read_only=True)
    for line in lines:
        line["label"] = manual_lines.line_label(line)

    line_signals = manual_lines.compute_line_side_signals(df, lines) if lines else {}
    candle_pattern_signals = candle_patterns.compute_candle_streak_signals(df, zones=lines)
    floor_candle_signals = (
        floor_candle.compute_floor_candle_signals(df, candle_pattern_signals) if feature_flags.ENABLE_FLOOR_CANDLE else {}
    )
    # 존 신호는 수동선 신호처럼 요청마다 다시 계산(1시간 캐시 밖). 캔들패턴 등 다른 신호의
    # 자리 판정에는 연결하지 않고, 기존 신호의 순서가 안 바뀌게 맨 뒤에 붙인다.
    zone_signal_map = zone_signals.compute_zone_side_signals(df, lines) if lines else {}

    dates = df["open_time"].dt.strftime("%Y-%m-%d").tolist()
    risk = trend_risk.compute_risk(df, lines)

    def retest_zones(retests: dict[int, int], side: str, zone_of) -> dict:
        """차트의 재방문 구간 띠 {신호 날짜: 구간}. 위험 단계로 막히지 않아 개수에 센 날만."""
        return {
            dates[i]: {"date": dates[ref], **zone_of(df, ref)}
            for i, ref in retests.items() if not trend_risk.is_blocked(side, trend_risk.OTHER, risk[side][i].level)
        }

    signal_groups = (
        (signals, trend_risk.OTHER),
        (climax_signals, trend_risk.CLIMAX),
        (crash_retest.retest_signals(df, crash_retests), trend_risk.OTHER),
        (high_retest.retest_signals(df, high_retests), trend_risk.OTHER),
        (bullish_engulfing_signals, trend_risk.ENGULFING),
        (line_signals, trend_risk.OTHER),
        (candle_pattern_signals, trend_risk.CANDLE),
        (floor_candle_signals, trend_risk.CANDLE),   # 방향이 reference라 위험 단계는 붙지 않는다
        (zone_signal_map, trend_risk.OTHER),
    )
    signals_by_date = {}
    risk_by_date = {}
    with_invalidation = []   # 개수에 센 신호 중 무효선이 있는 것
    for i, date in enumerate(dates):
        day_risk = {side: risk[side][i] for side in risk}
        risk_by_date[date] = {side: trend_risk.risk_to_dict(r) for side, r in day_risk.items()}
        day_all = [
            item for group, kind in signal_groups
            for item in trend_risk.apply_risk(group.get(i, []), day_risk, kind)
        ]
        with_invalidation += [(i, s) for s, _side in day_all if invalidation.boundary(s) is not None]
        if day_all:
            signals_by_date[date] = [
                {
                    "text": s.text, "direction": s.direction,
                    "source": s.source, "tier": s.tier, "evidence": list(s.evidence),
                    "ref_id": s.ref_id, "ref_created_at": s.ref_created_at, "near_zone": s.near_zone, "next_bar": s.next_bar,
                    "risk": None if side is None else {"side": side, **risk_by_date[date][side]},
                    "invalidation": invalidation.signal_text(s),
                }
                for s, side in day_all
            ]

    # 아래 셋은 표시 전용 - signals와 섞지 않는다(개수와 위험 단계에서 제외)
    tracked = invalidation.track(with_invalidation, df["close"].tolist())
    double_patterns = double_pattern.compute_double_patterns(df)
    ema_crosses = ema_cross.compute_ema_crosses(df)

    candle_cols = ["open", "high", "low", "close", "volume"] + EMA_COLS + ["rsi"]
    candles = []
    for row in df.itertuples():
        entry = {"date": row.open_time.strftime("%Y-%m-%d")}
        for col in candle_cols:
            entry[col.lower()] = _nan_to_none(getattr(row, col))
        candles.append(entry)

    return {
        "candles": candles,
        "date_range": {
            "min": df["open_time"].iloc[0].strftime("%Y-%m-%d"),
            "max": df["open_time"].iloc[-1].strftime("%Y-%m-%d"),
        },
        "signals": signals_by_date,
        "trend_by_date": dict(zip(dates, trend_risk.compute_trend(df), strict=True)),
        "risk_by_date": risk_by_date,
        "double_pattern_by_date": {dates[i]: texts for i, texts in sorted(double_pattern.pattern_texts(double_patterns).items())},
        "double_pattern_lines": double_pattern.chart_lines(double_patterns, df, dates),
        "ema_cross_by_date": {date: [ema_cross.cross_to_dict(c) for c in day] for date, day in zip(dates, ema_crosses, strict=True) if day},
        "crash_low_by_date": retest_zones(crash_retests, "long", crash_retest.crash_zone),
        "prior_high_by_date": retest_zones(high_retests, "short", high_retest.high_zone),
        "invalidated_by_date": {dates[i]: texts for i, texts in sorted(invalidation.broken_texts(tracked, dates).items())},
        "invalidation_lines_by_date": invalidation.chart_lines(tracked, dates),
        "divergence_markers": divergence_markers,
        "manual_lines": lines,
        "zone_suggestions": _suggest_zones(df, lines),
    }


def _suggest_zones(df: pd.DataFrame, lines: list[dict]) -> list[dict] | None:
    """차트에 흐리게 보여줄 제안 존. 신호가 아니라서, 계산이 실패해도 차트와 신호는 그대로 내려준다."""
    if not feature_flags.ENABLE_ZONE_SUGGESTIONS:
        return None
    try:
        drawn = [line for line in lines if line["line_type"] == "zone"]
        return zone_suggestions.suggest_zones(df, drawn + zone_suggestions.list_answers())
    except Exception:
        logger.exception("제안 존 계산 실패 - 제안 없이 응답한다")
        return []


def add_horizontal_line(price: float) -> int:
    line_id = lines_store.add_horizontal_line(SYMBOL, INTERVAL, price)
    _record_manual_drawings()
    return line_id


def add_trend_line(time1: str, price1: float, time2: str, price2: float) -> int:
    line_id = lines_store.add_trend_line(SYMBOL, INTERVAL, time1, price1, time2, price2)
    _record_manual_drawings()
    return line_id


def update_trend(line_id: int, time1: str, price1: float, time2: str, price2: float) -> bool:
    updated = lines_store.update_trend(line_id, time1, price1, time2, price2)
    if updated:
        _record_manual_drawings()
    return updated


def add_zone(time1: str, price1: float, time2: str, price2: float) -> int:
    line_id = lines_store.add_zone(SYMBOL, INTERVAL, time1, time2, price1, price2)
    _record_manual_drawings()
    return line_id


def save_zone_suggestion(zone: dict) -> int:
    """제안 존을 직접 그린 존처럼 저장하고, 저장했다고 남긴다. 반환: 새 존의 lines.id"""
    line_id = add_zone(zone["time1"], zone["price1"], zone["time2"], zone["price2"])
    try:
        zone_suggestions.record_answer("save", zone, line_id)
    except Exception:
        # 존은 이미 저장됐다. 실패로 답하면 다시 눌러서 같은 존이 둘 생긴다.
        logger.exception("제안 존 저장 기록 실패 - 존 %s은(는) 저장됨", line_id)
    return line_id


def dismiss_zone_suggestion(zone: dict) -> None:
    zone_suggestions.record_answer("dismiss", zone)


def get_zone_suggestion_history() -> dict:
    return {
        "answers": zone_suggestions.list_answers(),
        "lines": lines_store.list_lines(SYMBOL, INTERVAL, read_only=True),
    }


def update_zone(line_id: int, time1: str, price1: float, time2: str, price2: float) -> bool:
    updated = lines_store.update_zone(line_id, time1, time2, price1, price2)
    if updated:
        _record_manual_drawings()
    return updated


def delete_line(line_id: int) -> None:
    lines_store.delete_line(line_id)
    _record_manual_drawings()


def _record_manual_drawings() -> None:
    if not (feature_flags.ENABLE_RAPID_DROP_SIGNALS or feature_flags.ENABLE_RISE_RESPONSE
            or feature_flags.ENABLE_BREAKOUT_RETEST):
        return
    from app.services import rapid_drop_signals
    try:
        rapid_drop_signals.capture_support_snapshot()
    except Exception as exc:
        # 기존 저장은 끝났다. 재시도 중복 생성을 유발하지 않고 이력 실패를 로그에 남긴다.
        import logging
        logging.getLogger(__name__).warning('수동 도형 이력 기록 실패 · 지지 미확인: %s', exc)


def get_market_state(n: int, k: int) -> dict:
    """시장 상태(상승/하락/횡보) - 신호가 아니라 차트 음영 전용. 1시간 캐시된 캔들(EMA 포함)로
    매 요청 새로 계산한다(벡터 연산이라 수 ms) - 프론트가 N/K를 바꿔 가며 바로 재계산한다.
    ValueError(잘못된 n/k)는 호출한 라우터가 422로 바꾼다."""
    market_state.validate_params(n, k)
    df, _signals, _markers = _get_base_data(False)
    states = market_state.compute_market_state(df, n, k)
    dates = [d.strftime("%Y-%m-%d") for d in df["open_time"]]
    blocks = market_state.find_blocks(states, dates)

    candles = []
    for date, row in zip(dates, states.itertuples(index=False)):
        insufficient = pd.isna(row.state)  # EMA50이 아직 없는 앞 49봉
        candles.append({
            "date": date,
            "state": None if insufficient else row.state,
            "reason": None if insufficient else row.reason,
            "a": bool(row.a),
            "b": bool(row.b),
            "c": bool(row.c),
            "gap_now": None if pd.isna(row.gap_now) else float(row.gap_now),
            "gap_prev": None if pd.isna(row.gap_prev) else float(row.gap_prev),
            "cross_count": None if pd.isna(row.cross_count) else int(row.cross_count),
        })
    summary = market_state.summarize(states, blocks)
    return {
        "params": {"n": n, "k": k},
        "counts": {**summary["state_counts"], **{f"reason_{r}": c for r, c in summary["reason_counts"].items()}},
        "candles": candles,
        "blocks": blocks,
    }
