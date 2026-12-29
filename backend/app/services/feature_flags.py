"""기능 1(신호 스캐너) 개별 기능 on/off 플래그.

코드를 지우지 않고 끄기만 한다 - 나중에 True로 바꾸면 그대로 되살아난다
(rsi_overbought_oversold.py / divergence.py 등 계산 모듈은 그대로 있고, pipeline.py가
이 플래그를 보고 호출 여부만 정한다). 플래그를 켠 결과가 원본(scripts/)과 같은지는
tests/test_regression_pipeline.py의 "플래그 복원" 테스트가 확인한다.

pipeline.py는 `feature_flags.ENABLE_X`처럼 모듈 속성으로 읽는다(from import 금지) -
테스트가 값을 바꿔 켜 볼 수 있게 하기 위함.

다우 라벨(HH/HL/LH/LL)과 RSI 과매수는 커밋 7c0e6c0에서 이미 삭제됐고(복원하지 않기로 결정),
그래서 이 파일에 플래그가 없다.
"""

# RSI 과매도 신호 ("RSI 과매도 진입/유지 중", 롱 카운트)
ENABLE_RSI_OVERSOLD_SIGNAL = False

# RSI 다이버전스 차트 마커 (카운트 신호는 아니고 차트 참고 표시)
ENABLE_DIVERGENCE_MARKERS = False

# 캔들 패턴 "참고"(reference, 카운트 제외): 모양은 맞는데 위치(고점/저점 캔들) 조건을 못 채워 신호가 안 된 모양
# 캔들에 "{모양} - 참고 (고점/저점 아님)"을 내는 표시. 같은 캔들에 신호가 났으면 내지 않는다.
# 위치 판정을 새 방식으로 바꿀 때 한 번 껐다가 다시 켰다(False로 두면 신호 안 되는 모양 캔들은 아무것도 안 낸다).
# candle_patterns.py가 `feature_flags.ENABLE_CANDLE_REFERENCE`로 읽는다.
# 일봉 패널은 이 표시가 없는 compute_candle_streak_signals를 쓰므로, 이 플래그는 보존된 옛 함수에만 영향을 준다.
ENABLE_CANDLE_REFERENCE = True

# 일봉 패널: EMA50을 위로 넘은 첫날은 개수에서 빼고 3일 버틴 날에 롱으로 센다 (ema50_breakout.py).
# False면 EMA50 신호는 넘은 날 바로 "EMA50 상향 돌파"를 롱으로 세는 예전 규칙(sr_touch.compute_ema_side_signals)이 된다.
ENABLE_EMA50_BREAKOUT_HOLD = True

# 일봉 패널: 벌어진 하락에서 EMA20에 처음 닿은 날의 숏 신호 (ema20_first_touch.py). False면 EMA20 신호가 없다.
ENABLE_EMA20_FIRST_TOUCH = True

# 일봉 패널: EMA200 위에서 며칠 급하게 눌린 날의 롱 신호와 끝난 날의 한 줄 (rsi2_dip.py). False면 둘 다 없다.
ENABLE_RSI2_DIP = True

# 일봉 패널: 거래량이 실리면서 앞 20일 최고가를 종가로 넘은 날의 롱 신호 (volume_breakout.py). False면 이 신호가 없다.
ENABLE_VOLUME_BREAKOUT = True

# 일봉 패널: 급락 뒤 바닥 근처의 도지/망치형/역망치형을 롱 쪽 괄호로만 보여준다 (floor_candle.py). False면 이 표시가 없다.
ENABLE_FLOOR_CANDLE = True

# 일봉 차트: 앱이 미리 그려 보여주는 제안 존 (zone_suggestions.py). 신호가 아니다. False면 응답의 zone_suggestions가 null이다.
ENABLE_ZONE_SUGGESTIONS = True

# 일봉 차트: 롱 신호에 사서 숏 신호마다 1/3씩 판다고 볼 때의 진행선 (long_runs.py). 신호가 아니다. False면 응답의 long_runs가 null이다.
ENABLE_LONG_RUNS = True

# 기본 OFF인 독립 실험 API. 기존 신호에는 합산하지 않는다.
import os
ENABLE_RAPID_DROP_SIGNALS = os.environ.get('CCX_ENABLE_RAPID_DROP_SIGNALS', '0') == '1'
ENABLE_RISE_RESPONSE = os.environ.get('CCX_ENABLE_RISE_RESPONSE', '0') == '1'
ENABLE_BREAKOUT_RETEST = os.environ.get('CCX_ENABLE_BREAKOUT_RETEST', '0') == '1'
ENABLE_CHART_STRUCTURE_SIGNALS = os.environ.get('CCX_ENABLE_CHART_STRUCTURE_SIGNALS', '0') == '1'
ENABLE_DOUBLE_TOP_SIGNALS = os.environ.get('CCX_ENABLE_DOUBLE_TOP_SIGNALS', '0') == '1'
ENABLE_TRIPLE_STRUCTURE_SIGNALS = os.environ.get('CCX_ENABLE_TRIPLE_STRUCTURE_SIGNALS', '0') == '1'
ENABLE_UNIFIED_SIGNALS = os.environ.get('CCX_ENABLE_UNIFIED_SIGNALS', '0') == '1'
ENABLE_ROUNDED_STRUCTURE = os.environ.get('CCX_ENABLE_ROUNDED_STRUCTURE', '0') == '1'
ENABLE_SIGNAL_CONTEXT_EXPLANATIONS = os.environ.get('CCX_ENABLE_SIGNAL_CONTEXT_EXPLANATIONS', '0') == '1'
ENABLE_DECISION_GUIDANCE = os.environ.get('CCX_ENABLE_DECISION_GUIDANCE', '0') == '1'
ENABLE_DAILY_BULLISH_ENGULFING = os.environ.get('CCX_ENABLE_DAILY_BULLISH_ENGULFING', '0') == '1'
ENABLE_STRUCTURE_OVERLAYS = os.environ.get('CCX_ENABLE_STRUCTURE_OVERLAYS', '0') == '1'
