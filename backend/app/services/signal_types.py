"""신호 표시 문자열과 방향(long/short/reference)을 함께 들고 다니는 구조.

방향은 "이 신호가 롱/숏 카운트에 들어가는지"를 결정하는 유일한 기준 - 화면 표시
문구가 바뀌어도 이 값은 안 바뀌므로, 카운트 로직이 문자열을 파싱할 필요가 없다.

source/tier/evidence는 신호에 "자리/등급/근거"를 붙이기 위한 확장 필드. 지금은 존
신호만 source를 채우고 나머지는 비어 있다. ref_id/ref_created_at은 그 신호를 만든
도형(지금은 존)의 lines.id / lines.created_at - 사후적으로 그린 도형이 형성 시점
이전 캔들에도 신호를 내므로, 백테스트가 생성일 이후 신호만 골라낼 수 있게 남긴다.
기존 위치 인자 호출 Signal(text, direction)이 그대로 돌도록 전부 뒤에 두고 기본값을
준다. evidence 기본값은 인스턴스 간에 공유되므로 가변 리스트 대신 튜플을 쓴다(API
직렬화 때 list로 변환).
"""
from typing import NamedTuple


class Signal(NamedTuple):
    text: str
    direction: str  # "long" | "short" | "reference"
    source: str | None = None  # "zone" | "line" | "ema" | None
    tier: str | None = None  # "strong" | "mid" | "weak" | None
    evidence: tuple[str, ...] = ()
    ref_id: int | None = None  # 신호를 만든 도형(존)의 lines.id
    ref_created_at: str | None = None  # 그 도형의 lines.created_at (ISO 문자열)
    # 캔들 패턴 신호만 채운다: 그 캔들의 고가~저가 범위가 (오른쪽으로 연장된) 존과 겹치면 True, 아니면 False.
    # 캔들 패턴이 아닌 신호는 None(해당 없음). 표시용 플래그일 뿐 후보/참고 판정에는 쓰이지 않는다.
    near_zone: bool | None = None
    # 캔들 패턴 신호만 채운다: 고점/저점 캔들의 다음 봉(t+1)에서 나온 신호면 True, 그 캔들 자신이 고점/저점
    # 캔들이라 당일에 난 신호면 False. 캔들 패턴이 아닌 신호는 None. 텍스트에는 " (다음 봉)"이 붙는다.
    next_bar: bool | None = None
    # 무효선(invalidation.py) - 둘 중 하나만 채운다. 롱(투매 소진, 급락 저점 재방문)은 종가가 invalid_below보다 낮게 마감하면,
    # 숏(직전 고점 재방문)은 invalid_above보다 높게 마감하면 무효로 표시한다.
    # 표시용이라 개수나 위험 단계에는 쓰이지 않는다. 위험 단계로 막힌 신호는 None이 된다.
    invalid_below: float | None = None
    invalid_above: float | None = None
