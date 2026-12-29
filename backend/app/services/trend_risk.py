"""
추세 값과 추세 반대 진입 위험 단계 - 일봉 패널 전용 (docs/signal-redesign-spec.md 2-6, 2-7).

추세: 정배열(EMA9 > 20 > 50) / 역배열(EMA9 < 20 < 50) / 없음. 롱/숏 신호가 아니라 날짜별 값으로만 내려준다.

위험 조건 (롱 기준 / 숏은 전부 반대). 어떤 조건인지는 따지지 않고 충족한 개수가 단계다:
  1. 역배열 / 정배열: 그날 마감 기준.
  2. 장대음봉 / 장대양봉: 어제나 그제 몸통 3.5% 이상, 또는 3~4봉 급락/급등. 기존 "장대봉 무효" 판정을 그대로 쓴다
     (candle_patterns.opposite_move_causes와 그 상수).
  3. 지지 붕괴 / 저항 돌파: 어제나 그제(BREAK_ACTIVE_BARS) 종가로 수평선·추세선·EMA50·EMA200·존의 하향 이탈(상향 돌파)이
     나왔거나, 종가가 그 전 BREAK_RANGE_DAYS일 최저가 아래(최고가 위)로 마감. 깨진 자리는 하나씩 따로 보고, 그 뒤 오늘까지
     종가가 그 자리 위(아래)로 다시 마감한 적이 있으면 그 자리는 풀린다. 하나라도 안 풀렸으면 충족이다.
     깨진 자리의 가격: 선/EMA는 비교하는 그날의 값, 존은 상단(숏은 하단), 20일 최저가(최고가)는 깨질 때의 값.
     추세선은 두 점 사이 기간에만 있으므로, 끝 날짜가 지나면 그 선의 붕괴/돌파도 함께 끝난다.

단계별 처리 (apply_risk):
  1개 주의: 그대로 센다 / 2개 위험: 도지·망치·역망치와 장악형을 뺀다 / 3개 금지: 투매 소진만 빼고 전부 뺀다(숏은 예외 없음).
  뺀 신호는 direction="reference"가 되고 문구 뒤에 " - 롱 위험 (역배열·장대음봉)"이 붙는다. 세는 신호의 문구는 그대로다.

그날 마감까지의 값만 쓴다(미래 참조 없음). 숫자는 모두 검증 전 시작값이다.
"""
from typing import NamedTuple

import pandas as pd

import candle_patterns
import line_side
import manual_lines
import sr_touch
import zone_signals

BREAK_ACTIVE_BARS = 2    # 지지 붕괴/저항 돌파가 유효한 봉 수(어제, 그제)
BREAK_RANGE_DAYS = 20    # 최저가/최고가 붕괴를 재는 기간(깨진 날 제외, 그 전 20일)
DANGER_COUNT = 2         # 이 개수부터 도지류·장악형을 뺀다
FORBIDDEN_COUNT = 3      # 이 개수부터 (투매 소진 외) 전부 뺀다
STAGE_LABEL_KR = {0: "없음", 1: "주의", DANGER_COUNT: "위험", FORBIDDEN_COUNT: "금지"}

TREND_UP, TREND_DOWN, TREND_NONE = "정배열", "역배열", "없음"
SIDE_LABEL_KR = {"long": "롱", "short": "숏"}
# 방향별 조건 이름: (추세, 장대봉, 붕괴/돌파) - 문구와 API에 이 순서로 나온다
CONDITION_LABELS = {
    "long": (TREND_DOWN, "장대음봉", "지지 붕괴"),
    "short": (TREND_UP, "장대양봉", "저항 돌파"),
}

# 신호 종류(apply_risk의 kind)
CANDLE, ENGULFING, CLIMAX, OTHER = "candle", "engulfing", "climax", "other"
DANGER_KINDS = frozenset({CANDLE, ENGULFING})   # 위험(2개)에서 빠지는 종류
FORBIDDEN_EXEMPT = frozenset({("long", CLIMAX)})   # 금지(3개)에서도 세는 유일한 예외

BEARISH_ENGULFING_TEXT = "장악형 하락 - 숏 신호"   # pipeline이 내는 하락 장악형 문구(다른 자동 신호와 같은 묶음에 섞여 있다)
# 패널에서 빼는 추세 관련 문구: 진입/유지, 정배열 종료, 정배열 중 EMA 이탈 경고
TREND_SIGNAL_PREFIXES = ("정배열 진입", "정배열 유지 중", "정배열 종료", "역배열 진입", "역배열 유지 중", "⚠ 오늘 EMA 이탈")


class Risk(NamedTuple):
    level: int                    # 충족한 조건 개수 0~3
    conditions: tuple[str, ...]   # 충족한 조건 이름

    @property
    def stage(self) -> str:
        return STAGE_LABEL_KR[self.level]


def compute_trend(df: pd.DataFrame) -> list:
    """행별 추세 값. EMA가 아직 없는 앞부분은 "없음"."""
    out = []
    for e9, e20, e50 in zip(df["EMA9"], df["EMA20"], df["EMA50"], strict=True):
        out.append(TREND_UP if e9 > e20 > e50 else TREND_DOWN if e9 < e20 < e50 else TREND_NONE)
    return out


def drop_trend_signals(signals: dict) -> dict:
    """추세 관련 신호(TREND_SIGNAL_PREFIXES)를 뺀 새 dict (입력은 바꾸지 않는다)."""
    return {i: [s for s in day if not s.text.startswith(TREND_SIGNAL_PREFIXES)] for i, day in signals.items()}


def _level_source(df: pd.DataFrame, level: list) -> tuple:
    """(행별 사건, 되찾았는지 비교할 방향별 가격) - 수평선/추세선/EMA는 롱과 숏이 같은 가격을 쓴다."""
    return line_side.classify_line_sides(df, level), {"long": level, "short": level}


def _line_source(df: pd.DataFrame, line: dict) -> tuple | None:
    """그은 선/존 하나의 _level_source. 깨질 수 없는(미완성) 도형이면 None. 존은 롱이면 상단, 숏이면 하단과 비교한다."""
    if line["line_type"] in ("horizontal", "trend"):
        return _level_source(df, manual_lines.line_level_series(df, line))
    if not zone_signals.is_complete_zone(line):
        return None
    top, bottom = line["price1"], line["price2"]
    events = zone_signals.classify_zone_sides(df, top, bottom, line["time1"], line["time2"])
    return events, {"long": [top] * len(df), "short": [bottom] * len(df)}


def _broken_support(df: pd.DataFrame, sources: list, side: str, *, with_range: bool) -> list:
    """행별로 조건 3(지지 붕괴/저항 돌파)이 충족됐는지. sources: _level_source 묶음, with_range: 20일 최저가/최고가 붕괴도 볼지."""
    n = len(df)
    close = df["close"].tolist()
    long = side == "long"
    event_name = "break_down" if long else "break_up"

    def recovered(i: int, level) -> bool:
        if level is None or pd.isna(level):
            return True   # 선이 끝난 날(추세선의 끝 날짜 이후) - 안 보이는 선은 위험으로 세지 않는다
        return close[i] > level if long else close[i] < level

    active = [False] * n

    def mark(broken_on: int, level_at) -> None:
        for i in range(broken_on + 1, min(broken_on + BREAK_ACTIVE_BARS, n - 1) + 1):
            if recovered(i, level_at(i)):
                return
            active[i] = True

    for events, levels in sources:
        for j in range(n):
            if events[j] == event_name:
                mark(j, levels[side].__getitem__)

    if not with_range:
        return active
    if long:
        extreme = df["low"].rolling(BREAK_RANGE_DAYS).min().shift(1).tolist()
    else:
        extreme = df["high"].rolling(BREAK_RANGE_DAYS).max().shift(1).tolist()
    for j in range(BREAK_RANGE_DAYS, n):
        if (close[j] < extreme[j]) if long else (close[j] > extreme[j]):
            mark(j, lambda _i, fixed=extreme[j]: fixed)
    return active


def market_conditions(df: pd.DataFrame) -> dict:
    """그은 선/존과 상관없는 부분: {방향: (추세 충족, 장대봉 충족, EMA·20일 최저가 붕괴 충족)}, 각각 행별 목록."""
    trend = compute_trend(df)
    ema_sources = [_level_source(df, list(df[ma_col])) for ma_col in sr_touch.MA_TARGETS]
    return {
        side: (
            [value == labels[0] for value in trend],
            [cause is not None for cause in candle_patterns.opposite_move_causes(df, side)],
            _broken_support(df, ema_sources, side, with_range=True),
        )
        for side, labels in CONDITION_LABELS.items()
    }


def line_breaks(df: pd.DataFrame, line: dict) -> dict:
    """그은 선/존 하나 때문에 조건 3이 충족됐는지: {방향: 행별 목록}. 깨진 자리는 하나씩 따로 보므로 선마다 따로 구해 합칠 수 있다."""
    source = _line_source(df, line)
    sources = [] if source is None else [source]
    return {side: _broken_support(df, sources, side, with_range=False) for side in CONDITION_LABELS}


def combine_risk(market: dict, breaks: list[dict]) -> dict:
    """market_conditions()와 선/존마다의 line_breaks()를 합친 행별 위험 단계 {"long": [Risk, ...], "short": [Risk, ...]}"""
    out = {}
    for side, labels in CONDITION_LABELS.items():
        trend, big_move, broken = market[side]
        broken = [any(day) for day in zip(broken, *(b[side] for b in breaks), strict=True)]
        out[side] = []
        for met in zip(trend, big_move, broken, strict=True):
            conditions = tuple(label for label, ok in zip(labels, met, strict=True) if ok)
            out[side].append(Risk(len(conditions), conditions))
    return out


def compute_risk(df: pd.DataFrame, lines: list) -> dict:
    """{"long": [Risk, ...], "short": [Risk, ...]} - 행별 위험 단계.
    df: open_time/open/high/low/close/EMA9/EMA20/EMA50/EMA200 컬럼(0-based 연속 인덱스), lines: lines_store.list_lines()의 결과."""
    return combine_risk(market_conditions(df), [line_breaks(df, line) for line in lines])


def is_blocked(side: str, kind: str, level: int) -> bool:
    """이 위험 단계(level)에서 그 방향·종류의 신호를 개수에서 빼는지."""
    if level >= FORBIDDEN_COUNT:
        return (side, kind) not in FORBIDDEN_EXEMPT
    return level >= DANGER_COUNT and kind in DANGER_KINDS


def apply_risk(day_signals: list, day_risk: dict, kind: str = OTHER) -> list:
    """하루치 신호에 위험 단계를 적용해 [(Signal, 방향 또는 None), ...]을 돌려준다.
    방향은 그 신호가 원래 롱/숏이었는지(뺀 신호도 유지). 원래부터 참고였던 신호는 그대로 두고 None.
    day_risk: {"long": Risk, "short": Risk}. kind: 이 묶음의 신호 종류(하락 장악형은 문구로 알아본다)."""
    out = []
    for s in day_signals:
        if s.direction not in SIDE_LABEL_KR:
            out.append((s, None))
            continue
        side = s.direction
        risk = day_risk[side]
        if is_blocked(side, ENGULFING if s.text == BEARISH_ENGULFING_TEXT else kind, risk.level):
            s = s._replace(
                text=f"{s.text} - {SIDE_LABEL_KR[side]} {risk.stage} ({'·'.join(risk.conditions)})", direction="reference",
                invalid_below=None, invalid_above=None,
            )
        out.append((s, side))
    return out


def risk_to_dict(risk: Risk) -> dict:
    return {"level": risk.level, "stage": risk.stage, "conditions": list(risk.conditions)}

