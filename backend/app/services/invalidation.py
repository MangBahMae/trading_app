"""
무효선 - 개수에 센 투매 소진 · 급락 저점 재방문 롱이 틀린 것으로 보는 가격 (docs/signal-redesign-spec.md 2-5d). 표시 전용.

가격은 신호를 만드는 모듈이 Signal.invalid_below에 넣는다. 위험 단계로 막힌 신호에는 없다(trend_risk.apply_risk).
무효된 날: 신호 다음 날부터 INVALIDATION_BARS봉 안에 종가가 처음으로 이 가격보다 낮게 마감한 날. 꼬리만 내려간 날은 아니다.

무효는 숏 신호가 아니다. 롱/숏 개수, 막힘, 위험 단계에 넣지 않는다.
패널 문구(signal_text, broken_texts)는 그날 마감까지의 값만 쓴다. 이후 캔들을 보는 것은 차트 선(chart_lines)의 끝과 ✕뿐이다.
"""
from typing import NamedTuple

from signal_types import Signal

INVALIDATION_BARS = 20   # 신호 다음 날부터 몇 봉 안에 깨져야 무효로 보는지 (검증 전 시작값)


class Tracked(NamedTuple):
    row: int       # 신호 행
    name: str      # "투매 소진" / "급락 저점 재방문"
    price: float   # 무효선
    end: int       # 무효된 행. 안 깨졌으면 마지막으로 본 행(20봉째, 캔들이 모자라면 마지막 캔들)
    broken: bool


def track(signals: list[tuple[int, Signal]], close: list[float]) -> list[Tracked]:
    """signals: 무효선이 있는 신호 [(행, Signal), ...] - 행 순서. close: 전체 종가."""
    out = []
    for row, s in signals:
        last = min(row + INVALIDATION_BARS, len(close) - 1)
        broken = next((i for i in range(row + 1, last + 1) if close[i] < s.invalid_below), None)
        name = s.text.split(" · ")[0]   # "투매 소진 · 거래량 평소의 5.3배" -> "투매 소진"
        out.append(Tracked(row, name, s.invalid_below, last if broken is None else broken, broken is not None))
    return out


def signal_text(signal: Signal) -> str | None:
    """신호 날 근거 아래에 붙는 문구. 무효선이 없는 신호는 None."""
    return None if signal.invalid_below is None else f"{signal.invalid_below:,.0f} 아래로 마감하면 무효"


def broken_texts(tracked: list[Tracked], dates: list[str]) -> dict[int, list[str]]:
    """{무효된 행: [문구, ...]}. 이름과 가격이 같은 신호는 날짜를 묶는다(먼저 난 신호부터)."""
    groups: dict = {}
    for t in tracked:
        if t.broken:
            groups.setdefault((t.end, t.name, t.price), []).append(dates[t.row][5:])   # 2026-11-15 -> 11-15
    out: dict[int, list[str]] = {}
    for (row, name, price), days in groups.items():
        out.setdefault(row, []).append(f"{', '.join(days)} {name} 무효 · {price:,.0f} 아래로 마감")
    return out


def chart_lines(tracked: list[Tracked], dates: list[str]) -> dict[str, list[dict]]:
    """{신호 날짜: [{price, end, broken}]}. 같은 날 가격이 같으면 선은 하나다."""
    out: dict[str, dict] = {}
    for t in tracked:
        out.setdefault(dates[t.row], {})[t.price] = {"price": t.price, "end": dates[t.end], "broken": t.broken}
    return {date: list(lines.values()) for date, lines in out.items()}
