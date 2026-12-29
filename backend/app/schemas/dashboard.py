"""신호 스캐너(대시보드) API 요청/응답 스키마."""
from datetime import date
from typing import Literal

from pydantic import BaseModel, Field, model_validator


class Candle(BaseModel):
    date: str
    open: float
    high: float
    low: float
    close: float
    volume: float
    ema9: float | None
    ema20: float | None
    ema50: float | None
    ema200: float | None
    rsi: float | None


class DateRange(BaseModel):
    min: str
    max: str


class SignalItem(BaseModel):
    text: str
    direction: Literal["long", "short", "reference"]
    source: Literal["zone", "line", "ema"] | None = None
    tier: Literal["strong", "mid", "weak"] | None = None
    evidence: list[str] = []
    ref_id: int | None = None            # 신호를 만든 도형(존)의 lines.id
    ref_created_at: str | None = None    # 그 도형의 생성일(ISO) - 백테스트에서 사후 신호를 거를 때 사용
    near_zone: bool | None = None        # 캔들 패턴 신호만: 캔들 범위가 존과 겹치는지(None = 해당 없음)
    next_bar: bool | None = None         # 캔들 패턴 신호만: 고점/저점 캔들의 다음 봉에서 난 신호면 True


class DivergenceMarker(BaseModel):
    type: str
    label: str
    prev_date: str
    prev_price: float
    prev_rsi: float
    structure_date: str
    price: float
    rsi: float
    confirmed_date: str


class ManualLine(BaseModel):
    id: int
    symbol: str
    interval: str
    line_type: Literal["horizontal", "trend", "zone"]
    time1: str | None
    price1: float
    time2: str | None
    price2: float | None
    created_at: str
    label: str


class DashboardResponse(BaseModel):
    candles: list[Candle]
    date_range: DateRange
    signals: dict[str, list[SignalItem]]
    divergence_markers: list[DivergenceMarker]
    manual_lines: list[ManualLine]


# --- 일봉 전용: 추세와 위험 단계. 주봉은 위 공용 스키마를 그대로 쓴다(주봉 응답에 필드가 늘지 않게 분리).
class RiskInfo(BaseModel):
    level: int = Field(ge=0, le=3)                       # 충족한 위험 조건 개수
    stage: Literal["없음", "주의", "위험", "금지"]
    conditions: list[str]                                # 충족한 조건 이름 (예: ["역배열", "장대음봉"])


class SignalRisk(RiskInfo):
    side: Literal["long", "short"]                       # 신호의 원래 방향 - 위험/금지로 빠져 reference가 된 신호도 남는다


class DailySignalItem(SignalItem):
    risk: SignalRisk | None = None                       # 원래부터 참고인 신호는 None
    invalidation: str | None = None                      # 무효선 문구 - 개수에 센 투매 소진/급락 저점·직전 고점 재방문만


class DailyRisk(BaseModel):
    long: RiskInfo
    short: RiskInfo


class PatternPoint(BaseModel):
    date: str
    price: float


class DoublePatternLine(BaseModel):
    """차트에 그릴 더블바텀(long)의 W / 더블탑(short)의 M. 만드는 중(forming)은 마지막 날 것만 있다."""
    side: Literal["long", "short"]
    status: Literal["completed", "forming"]
    small: bool                                          # 더 큰 패턴에 딸린 작은 것 - 흐리게, 글자 없이
    height: float                                        # 글자가 겹칠 때 큰 쪽을 남기는 기준
    neckline: float                                      # 완성선
    points: list[PatternPoint]                           # 시작점, 첫 저점, 가운데 고점, 두 번째 저점, 끝


class EmaCross(BaseModel):
    """골든크로스/데드크로스 발생과 예고 - 표시 전용(신호 개수, 위험 단계와 무관)."""
    kind: Literal["golden", "dead"]
    status: Literal["crossed", "notice"]
    price: float | None                                  # 예고만: 크로스가 나는 다음 날 종가(차트 점선의 높이)
    text: str


class RetestZone(BaseModel):
    """재방문 신호가 가리키는 캔들의 가격 구간 - 차트의 회색 띠.
    급락 저점은 꼬리 끝(low)~몸통 아래(top), 직전 고점은 몸통 위(low)~꼬리 끝(top)."""
    date: str                                            # 급락 저점 / 직전 고점 캔들
    low: float
    top: float


class InvalidationLine(BaseModel):
    """무효선 - 신호 날짜에서 end까지. 표시 전용(신호 개수, 위험 단계와 무관)."""
    price: float
    end: str                                             # 무효된 날. 안 깨졌으면 20봉째, 캔들이 모자라면 마지막 캔들
    broken: bool                                         # end에서 무효됐는지 - 이후 캔들을 보는 값이라 차트에만 쓴다


class ZoneSuggestion(BaseModel):
    """앱이 제안하는 존 - 차트 표시 전용(신호 개수, 위험 단계와 무관). 뜻은 lines의 존과 같다."""
    time1: str
    price1: float                                        # 상단
    time2: str
    price2: float                                        # 하단


class LongRun(BaseModel):
    """롱 진행선 하나 - 차트 표시 전용(신호 개수, 위험 단계와 무관)."""
    start: str
    sells: list[str]                                     # 1/3씩 판 날
    end: str                                             # 끝난 날. 진행 중(open)이면 마지막 캔들
    status: Literal["done", "stopped", "open"]


class DailyDashboardResponse(DashboardResponse):
    signals: dict[str, list[DailySignalItem]]
    trend_by_date: dict[str, Literal["정배열", "역배열", "없음"]]
    risk_by_date: dict[str, DailyRisk]
    double_pattern_by_date: dict[str, dict[Literal["long", "short"], str]]   # 표시 문구 - 신호 개수와 무관
    double_pattern_lines: list[DoublePatternLine]
    ema_cross_by_date: dict[str, list[EmaCross]]         # 표시할 것이 있는 날만
    crash_low_by_date: dict[str, RetestZone]             # 급락 저점 재방문을 개수에 센 날만
    prior_high_by_date: dict[str, RetestZone]            # 직전 고점 재방문을 개수에 센 날만
    invalidated_by_date: dict[str, list[str]]            # 무효된 날의 문구 - 그날 마감까지의 값만 쓴다
    invalidation_lines_by_date: dict[str, list[InvalidationLine]]   # 신호 날짜별 차트 선
    rsi2_end_by_date: dict[str, str]                     # RSI2 눌림이 끝난 날의 문구 - 신호 개수와 무관
    zone_suggestions: list[ZoneSuggestion] | None        # 기능을 끄면 null
    long_runs: list[LongRun] | None                      # 기능을 끄면 null


class HorizontalLineRequest(BaseModel):
    price: float


class TrendLineRequest(BaseModel):
    """추세선(두 점 사이 선분). POST/PUT 공통 검증: 가격 양수, 날짜 형식(YYYY-MM-DD), 시작 <= 끝.
    같은 날(시작 == 끝)은 허용한다(그 캔들 한 칸 너비의 수평선으로 취급). 프론트가 두 점을
    시간순으로 정규화해서 보내며, 서버는 정규화하지 않고 틀린 값을 거부한다."""
    time1: str
    price1: float = Field(gt=0)
    time2: str
    price2: float = Field(gt=0)

    @model_validator(mode="after")
    def _check_trend(self):
        try:
            start, end = date.fromisoformat(self.time1), date.fromisoformat(self.time2)
        except ValueError as e:
            raise ValueError("time1/time2는 YYYY-MM-DD 형식이어야 함") from e
        if len(self.time1) != 10 or len(self.time2) != 10:
            raise ValueError("time1/time2는 YYYY-MM-DD 형식이어야 함")
        if start > end:
            raise ValueError("시작 시간(time1)은 끝 시간(time2)보다 늦을 수 없음")
        return self


class ZoneRequest(BaseModel):
    """존(가격 구간 직사각형). price1=상단, price2=하단, time1=시작, time2=끝 (YYYY-MM-DD).
    프론트가 두 모서리를 정규화해서 보내며, 서버는 정규화하지 않고 잘못된 값을 거부한다."""
    time1: str
    price1: float = Field(gt=0)
    time2: str
    price2: float = Field(gt=0)

    @model_validator(mode="after")
    def _check_zone(self):
        try:
            start, end = date.fromisoformat(self.time1), date.fromisoformat(self.time2)
        except ValueError as e:
            raise ValueError("time1/time2는 YYYY-MM-DD 형식이어야 함") from e
        if len(self.time1) != 10 or len(self.time2) != 10:
            raise ValueError("time1/time2는 YYYY-MM-DD 형식이어야 함")
        if not self.price1 > self.price2:
            raise ValueError("상단 가격(price1)은 하단 가격(price2)보다 커야 함")
        if not start < end:
            raise ValueError("시작 시간(time1)은 끝 시간(time2)보다 앞이어야 함")
        return self


class LineIdResponse(BaseModel):
    id: int
