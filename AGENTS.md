# AGENTS.md - 이 저장소에서 작업하는 에이전트(Codex 등)를 위한 안내

BTCUSDT 신호 대시보드. 사용자와는 **한국어**로 소통한다. 코드 주석/문서/커밋 메시지도 한국어(기존 스타일 유지).

**신호나 화면 작업은 시작 전에 `docs/signal-redesign-spec.md`를 먼저 읽는다. 규칙이 코드와 다르면 멈추고 물어본다.**

## 구조

| 경로 | 내용 |
|---|---|
| `backend/` | FastAPI. 신호 로직은 `backend/app/services/` (아래 "중요한 규칙" 참고) |
| `frontend/` | React + TypeScript + Vite + lightweight-charts 4.1.3. 크림색 밝은 테마, 차트 중심 레이아웃 |
| `scripts/` | **원본(Streamlit 시절) 코드. 수정 금지** - 회귀 테스트의 기준선이다 |
| `app.py`, `components/` | 예전 Streamlit 앱(scripts/ 원본을 씀). 건드리지 않는다 |
| `data/merged/` | `*.parquet` 캐시(git 제외, 자동 생성), `manual_lines.db`(**사용자가 차트에 직접 그린 선/존 - 사용자 데이터**. 제안 존을 저장하거나 지우면 `zone_suggestion_answers` 표도 생긴다) |
| `docs/` | `weekly_signals.md`(주봉 규칙/상수), `golden_tests.md`(고정 데이터/골든값), `CURRENT_STATE.md`(2026-09 시점 옛 문서 - 최신 아님) |

## 실행 / 테스트

```
# 백엔드 (포트 8000)
cd backend && .venv/Scripts/python -m uvicorn app.main:app --port 8000
# 프런트 (포트 5173, /api는 vite가 8000으로 프록시)
cd frontend && npx vite --port 5173

# 테스트
cd backend && .venv/Scripts/python -m pytest tests -q        # 네트워크/캐시/실제 DB 없이 모두 통과해야 한다
cd frontend && npx tsc -b && npx vitest run && npm run build   # 모두 통과해야 한다
```
- 백엔드 venv는 `backend/.venv`(Windows: `.venv/Scripts/python`). Windows + Git Bash 환경이다(경로는 슬래시, `/dev/null`).
- 프런트 통합 테스트(`SignalScanner.test.tsx`)는 **:8000에 떠 있는 백엔드**를 실제로 호출한다(`fileParallelism: false`). 테스트 전에 백엔드를 켜 둘 것.
- 백엔드 테스트는 고정 데이터를 쓴다: `backend/tests/fixtures/`(일봉 2022-01-01~2026-10-28과 정답 확인 테스트만 쓰는 그 뒤 ~2026-12-24, 주봉 2017-08-14~2026-10-19 CSV, 선/존 스냅샷 JSON).
  `conftest.py`가 `ensure_fresh_data`를 고정 CSV로 바꾸고 `requests` 호출을 막는다. 테스트가 네트워크/캐시/`manual_lines.db`에 기대면 안 된다.
- **골든값 테스트**(`test_daily_golden.py`): 신호 규칙을 일부러 바꿔 실패하면 `cd backend && .venv/Scripts/python tests/regen_golden.py`로 갱신하고
  `git diff backend/tests/golden/daily_golden.json`을 확인해 같은 커밋에 올린다. 상세는 `docs/golden_tests.md`.

## 중요한 규칙 (사용자와 합의된 것들)

1. **`scripts/`는 건드리지 않는다.** `backend/app/services/`는 그 이식본이고, 의도한 차이만 있다(`test_regression_pipeline.py`가 검증).
2. **`data/merged/manual_lines.db`는 사용자 데이터라 건드리지 않는다.** `git checkout`/삭제/덮어쓰기 금지. 테스트는 임시 DB만 쓴다(`conftest.py`가 격리하고 세션 끝에 해시 확인).
   사용자가 차트에서 편집하면 이 파일이 "변경됨"으로 보이는데, 사용자가 말할 때만 별도 커밋(`data: 수동 라인/존 데이터 동기화`)으로 올린다.
3. **bare import 구조:** `backend/app/services/`의 모듈들은 서로 `import pipeline`처럼 모듈 이름으로 import한다(`dashboard.py`가 경로를 `sys.path`에 넣는 유일한 창구).
   같은 프로세스에서 `scripts/`와 `services/`를 동시에 import하지 말 것(회귀 테스트는 서브프로세스로 분리).
4. **미래 참조 금지.** 모든 신호는 해당 캔들 마감 시점까지의 정보만 쓴다. 진행 중(미마감) 일봉/주봉은 데이터에 넣지 않는다(UTC 기준 일봉, 월요일 시작 주봉).
5. **일봉 로직과 주봉 로직은 분리**돼 있다. 주봉 작업이 일봉 응답(`/api/dashboard`, `/api/market-state`)을 바꾸면 안 된다 -
   일봉 응답 JSON을 수정 전/후로 비교해 동일함을 증명하는 방식을 썼다. 기준값은 상수로 빼고(일봉/주봉 상수 분리), 매직 넘버를 코드에 박지 않는다.
6. **기능 플래그**(`feature_flags.py`): RSI 과매도 신호/다이버전스 마커는 `False`로 꺼 둔 것(코드는 보존), 캔들 패턴 "참고"는 `True`(패널이 안 쓰는 옛 함수에만 영향).
   `ENABLE_EMA50_BREAKOUT_HOLD`, `ENABLE_EMA20_FIRST_TOUCH`, `ENABLE_RSI2_DIP`, `ENABLE_VOLUME_BREAKOUT`, `ENABLE_FLOOR_CANDLE`은 `True`로 켜 둔 일봉 패널 규칙이다(따로 끌 수 있다).
   `ENABLE_ZONE_SUGGESTIONS`도 `True`다. 끄면 일봉 응답의 `zone_suggestions`가 null이고 차트의 제안 존과 메뉴 항목이 없어진다.
   `ENABLE_LONG_RUNS`도 `True`다. 끄면 일봉 응답의 `long_runs`가 null이고 차트의 롱 진행선과 메뉴 항목이 없어진다.
   `feature_flags.ENABLE_X`처럼 **모듈 속성으로 읽는다**(테스트가 바꿔 볼 수 있게 `from ... import` 금지).
   화면 쪽 플래그는 `frontend/src/featureFlags.ts`: 차트 위 횡보 음영/2층 실험 버튼은 `showExperimentButtons: false`로 숨겨 두었다(코드는 보존).
7. 삭제한 것(복원하지 않기로 함): 다우이론 라벨, RSI 과매수 신호. 지우지 않고 끈 것은 위 플래그로 되살린다.

## 신호 규칙 요약 (자세한 건 각 모듈 상단 docstring)

- **캔들 패턴**(`candle_patterns.py`): 도지/망치형/역망치형. 패널은 `compute_candle_streak_signals()`만 쓴다(`docs/signal-redesign-spec.md` 2-3): 전날까지 종가가 하루도 빠짐없이
  오르고 합계 3% 이상이며 바로 전날이 몸통 1.5% 이상 양봉이면 숏, 내린 쪽은 반대로 롱, 둘 다 아니면 표시 없음. 오늘 캔들은 연속에 안 넣는다. 당일만. 장대봉/급등락 직후 처리는 위험 단계가 맡는다.
  기준값은 파일 상단 상수(`STREAK_*`, `BIG_CANDLE_*`, `HAMMER_*` 등), 모양 기준값은 `compute_candle_shape(df, params)`로 주입 가능. 직전 10봉 고점/다음 봉/"참고 (고점/저점 아님)"을 내는 옛 함수는 2층 엔진용으로 보존.
- **바닥 도지·망치**(`floor_candle.py`, 패널 전용, `docs/signal-redesign-spec.md` 2-3b): 급락 저점(`crash_retest.is_crash_low`)에서 4~40일째이고, 그 뒤 몸통들로 만든 박스의 아래쪽 25%에서 마감한 도지/망치형/역망치형. 개수에 안 세는 참고(`바닥 도지`)로 패널의 "개수에서 뺀 신호"에만 보인다(`UNCOUNTED_PREFIXES`). 같은 날 위 캔들 패턴 신호가 있으면(막힌 것 포함) 안 넣는다. `feature_flags.ENABLE_FLOOR_CANDLE`로 끈다. 결과는 `tests/test_floor_candle.py`에 넣어 둔 기준 코드와 똑같아야 한다.
- **선·EMA 공통**(`line_side.py`, `docs/signal-redesign-spec.md` 2-1): 전날 종가의 쪽과 오늘 마감한 쪽을 비교해 지지/저항/상향 돌파/하향 이탈. 닿음은 저가~고가(여유 없음), 선 하나에 하루 최대 1개, 첫날(추세선 시작일, EMA 첫 계산일)은 신호 없음.
- **수동 선**(`manual_lines.py`): 패널은 `compute_line_side_signals()`만 쓴다. 근접/돌파/유지 중을 내는 옛 함수는 꺼 둔 2층 엔진용으로 보존. **추세선은 찍은 두 점 사이(양 끝 날짜 포함)에서만** 그리고 평가한다(위험 단계의 붕괴/돌파도 같음). 같은 날 두 점이면 캔들 한 칸 너비 수평선. 오른쪽 무한 연장은 옛 함수에만 남아 있다.
- **존**(`zone_signals.py`): 시간 범위는 time1~time2만(오른쪽 연장 안 함). 패널은 `compute_zone_side_signals()`만 쓴다(`docs/signal-redesign-spec.md` 2-2): 들어오기 전 쪽과 마감한 쪽을 비교해 지지/저항/상향 돌파/하향 이탈, 존 안 마감은 위에서 들어왔으면 롱 "지지 중", 아래에서 들어왔으면 숏 "저항 중"(들어온 쪽은 존을 그린 기간보다 앞의 캔들까지 거슬러 마지막 존 밖 마감으로 정하고, 없으면 신호 없음). 반응/이탈/스윕을 내는 옛 함수와 `sweep_direction()`은 2층 엔진용으로 보존. 존 근처 판정은 캔들 신호의 `near_zone` 플래그.
- **제안 존**(`zone_rule.py` 긋는 규칙, `zone_suggestions.py` 고르기·기록, 일봉 차트 표시 전용, `docs/signal-redesign-spec.md` 2-2b): 앱이 흐린 점선으로 미리 그려 보여주는 존. 저장하기 전에는 신호가 아니라서 개수·위험 단계·"그은 선 관리"에 넣지 않는다. 저장하면 직접 그린 존과 똑같다. `zone_rule.py`의 숫자와 계산은 사용자가 그은 차트에 맞춘 것이라 바꾸지 않는다. 주봉 응답 스키마에는 이 필드가 없다.
- **EMA**(`sr_touch.py`): EMA50/200. 패널은 `compute_ema_side_signals()`를 쓴다(`pipeline.panel_signals_by_date`가 옛 EMA 신호와 바꿔 넣음). 옛 `compute_sr_touch`(0.1%/0.5% 구간)는 `scripts/` 회귀 비교용으로 보존.
- **EMA50 돌파 버티기**(`ema50_breakout.py`, 패널 전용, `docs/signal-redesign-spec.md` 2-1b): 위로 넘은 첫날은 개수에서 빼고(참고, `EMA50 위로 마감 · …`), 넘기 전날 EMA20이 EMA50보다 3%까지만 아래였고 3일 연속 위에서 마감하면 3일째에 롱(같은 날 지지는 뺌). 이틀 안에 다시 아래로 마감하면 숏 문구만 `EMA50 돌파 실패`. 위험 단계의 저항 돌파 판정은 그대로다. `feature_flags.ENABLE_EMA50_BREAKOUT_HOLD`로 끄면 옛 규칙이다. 화면은 문구 앞머리(`dailySignal.ts`의 `UNCOUNTED_PREFIXES`)로 롱에서 뺀 것임을 안다.
- **EMA20 첫 접촉**(`ema20_first_touch.py`, 패널 전용, `docs/signal-redesign-spec.md` 2-1c): EMA20이 EMA50보다 3% 이상 아래로 벌어진 하락에서 5일 이상 안 닿다가 처음 고가가 EMA20에 닿은 날 숏. EMA20이 EMA50 위로 올라온 적이 있어야 다시 첫 접촉이 된다. `feature_flags.ENABLE_EMA20_FIRST_TOUCH`로 끈다. EMA50 돌파 버티기와 이 신호의 결과는 각 테스트 파일에 넣어 둔 기준 코드와 똑같아야 한다.
- **RSI2 눌림**(`rsi2_dip.py`, 패널 전용, `docs/signal-redesign-spec.md` 2-1d): 종가가 EMA200 위이고 RSI(2)가 10보다 낮으면 롱. 끝날 때까지 다시 안 띄우고, 신호 다음 날부터 종가가 5일 평균보다 높은 첫날 끝난다. 끝난 날은 `rsi2_end_by_date` 문구로 패널에 한 줄 보일 뿐 개수·위험 단계에 안 넣고, 금지로 막힌 신호의 끝은 안 보인다. `feature_flags.ENABLE_RSI2_DIP`로 끈다. 결과는 `tests/test_rsi2_dip.py`에 넣어 둔 기준 코드와 똑같아야 한다. 주봉 응답 스키마에는 이 필드가 없다.
- **거래량 돌파**(`volume_breakout.py`, 패널 전용, `docs/signal-redesign-spec.md` 2-1e): 종가가 EMA200과 앞 20일 최고가보다 높고 거래량이 앞 20일 평균의 1.5배를 넘으면 롱. 그 21일 중 거래량이 0인 날이 있으면 판정하지 않는다. 해당하는 날마다 낸다. `feature_flags.ENABLE_VOLUME_BREAKOUT`으로 끈다. 결과는 `tests/test_volume_breakout.py`에 넣어 둔 기준 코드와 똑같아야 한다.
- **장악형 상승**(`bullish_engulfing.py`, 패널 전용): `bearish_engulfing.py`를 뒤집은 롱. 3~4봉 급락 직후는 카운트 제외. 꺼 둔 엔진의 `daily_bullish_engulfing.py`와는 별개다.
- **투매 소진**(`selling_climax.py`, 패널 전용): 전날 장대음봉(3.5%) + 오늘 몸통 70% 이하 + 거래량 80% 이상이면 롱. 거래량 배수는 문구일 뿐 조건이 아니다. 같은 날 매물소진 롱은 패널에서 뺀다.
- **급락 저점 재방문**(`crash_retest.py`, 패널 전용, `docs/signal-redesign-spec.md` 2-5c): 앞 20봉 최고가에서 20% 넘게 떨어진 최저가 캔들(급락 저점)의 꼬리 끝~몸통 아래에 4~75봉 뒤 다시 닿고, 종가가 그 저점 이상이며 양봉이거나 도지류면 롱. 닿을 때마다 내고 다른 롱과 겹쳐도 둘 다 둔다. 결과는 `tests/test_crash_retest.py`에 넣어 둔 기준 코드와 똑같아야 한다.
  개수에 센 날만 `crash_low_by_date`로 저점 구간을 내려주고, 차트는 고른 날짜의 것만 흐린 회색 띠로 그린다(`RetestZonePrimitive.ts`). 주봉 응답 스키마에는 이 필드가 없다.
- **직전 고점 재방문**(`high_retest.py`, 패널 전용, `docs/signal-redesign-spec.md` 2-5e): 앞 20봉과 오늘 중 고가가 가장 높은 캔들(직전 고점)에서 5% 이상 되밀린 뒤, 4~75봉 뒤에 그 몸통 위~꼬리 끝에 다시 닿고 종가가 그 고점 이하인 음봉이면 숏. 급락 저점(`crash_retest.py`와 같은 상수)이 나오면 직전 고점을 지우고 그다음 날부터의 최고가 캔들을 새 직전 고점으로 쓰며, 이때는 양봉이어도 숏을 낸다. 앞 20봉과 오늘 중 최고가가 나오면 보통 직전 고점으로 돌아간다. 급락 저점 재방문을 그대로 뒤집은 것이 아니다(상승 폭 조건이 없고, 도지·망치 모양은 안 본다). 닿을 때마다 내고 다른 숏과 겹쳐도 둘 다 둔다. 결과는 `tests/test_high_retest.py`에 넣어 둔 기준 코드와 똑같아야 한다.
  개수에 센 날만 `prior_high_by_date`로 고점 구간을 내려주고, 차트 띠는 급락 저점과 같은 코드로 그린다. 주봉 응답 스키마에는 이 필드가 없다.
- **무효선**(`invalidation.py`, 패널/차트 표시 전용, `docs/signal-redesign-spec.md` 2-5d): 개수에 센 투매 소진·급락 저점 재방문 롱과 직전 고점 재방문 숏에만 붙는다. 가격은 신호를 만드는 모듈이 `Signal.invalid_below`(숏은 `invalid_above`)에 넣고, 위험 단계로 막히면 지운다. 신호 다음 날부터 20봉 안에 종가가 처음으로 이 가격보다 낮게(숏은 높게) 마감한 날이 무효된 날이다. 반대 방향 신호가 아니라서 개수·위험 단계에 넣지 않는다.
  패널 문구(`signals[].invalidation`, `invalidated_by_date`)는 그날 마감까지의 값만 쓰고, 이후 캔들을 보는 것은 차트용 `invalidation_lines_by_date`뿐이다. 차트는 고른 날짜의 것만 짙은 노란 점선과 ✕로 그린다(`InvalidationPrimitive.ts`). 주봉 응답 스키마에는 이 필드들이 없다.
- **추세와 위험 단계**(`trend_risk.py`, 패널 전용, `docs/signal-redesign-spec.md` 2-6/2-7): 정배열/역배열은 신호가 아니라 `trend_by_date` 값. 롱은 역배열 / 장대음봉(2봉) / 지지 붕괴(2봉, 되찾으면 해제) 충족 개수로 주의·위험·금지(숏은 반대).
  위험(2개)은 도지류·장악형, 금지(3개)는 투매 소진 외 전부를 참고로 바꿔 개수에서 뺀다. 세는 신호의 문구는 그대로 두고 `signals[].risk`, `risk_by_date`로 내려준다. 주봉 응답 스키마에는 이 필드가 없다.
- **골든·데드크로스**(`ema_cross.py`, 패널/차트 표시 전용, `docs/signal-redesign-spec.md` 2-6b): EMA20/50, 50/200의 발생(그날 하루)과 예고(다음 날 종가가 얼마면 크로스가 나는지 - 오늘 종가에서 5% 이내이거나 이미 지났을 때).
  `ema_cross_by_date`로 내려주고 롱/숏 개수와 위험 단계에 넣지 않는다. 주봉 응답 스키마에는 이 필드가 없다. 차트에는 고른 날짜의 예고만 필요 종가 높이에 오른쪽 5칸짜리 점선으로 긋는다(`CrossNoticePrimitive.ts`).
- **더블바텀·더블탑**(`double_pattern.py`, 패널/차트 표시 전용, `docs/signal-redesign-spec.md` 2-7b): 신호가 아니라 `double_pattern_by_date`(근거 문구)와 `double_pattern_lines`(차트의 W/M 선: 완성된 것 전부 + 최신 날짜에 만드는 중인 것)로 내려주고 롱/숏 개수에 넣지 않는다. 결과는 기준 코드(`tests/double_pattern_reference.py`, 수정 금지)와 똑같아야 한다. 선은 일봉에만 그리고, 인디케이터 메뉴의 `패턴`(처음엔 꺼짐)으로 켜고 끈다. 꺼 둔 엔진의 `double_top.py`, `chart_structure.py`와는 별개다.
- **롱 진행선**(`long_runs.py`, 일봉 차트 표시 전용, `docs/signal-redesign-spec.md` 2-7c): 롱 개수가 더 많은 날 시작해 숏 개수가 더 많은 날마다 1/3씩 팔고, 세 번 팔거나 8% 손절이면 끝나는 것을 분홍색으로 보여준다. 진행 중인 것은 항상 캔들 위 선으로, 끝난 것은 메뉴의 `지난 롱 진행 기록`을 켰을 때만 거래량 위 띠로 그린다. 신호가 아니라서 개수·위험 단계를 바꾸지 않는다. 선/존은 그은 날(`created_at`)부터만 써서 개수를 다시 세므로, 나중에 그은 선/존이 지난 진행선을 바꾸지 않는다. 결과는 `tests/test_long_runs.py`에 넣어 둔 기준 코드와 똑같아야 한다. 그리기는 `LongRunPrimitive.ts`(진행 중)와 `PastRunPrimitive.ts`(끝난 것), 굵기·글자·자리는 `longRun.ts`. 주봉 응답 스키마에는 이 필드가 없다.
- **패널 신호 모으기**(`panel_signals.py`): 선/존 목록을 주면 날마다의 신호(위험 단계 적용 뒤)와 롱/숏 개수를 돌려준다. 응답의 `signals`와 롱 진행선의 개수가 같은 코드를 쓴다. 새 패널 신호는 여기 묶음에 넣는다(`pipeline.panel_signals_by_date`에 넣은 것은 저절로 들어온다).
- **주봉**(`weekly_*.py`, `docs/weekly_signals.md`): 반전 캔들/장악형/매물소진/EMA20·50·200 터치, 주봉 전용 상수. 선/존은 일봉에서 그린 것을 **표시만**(주봉 신호엔 안 씀, 1W에서 그리기/편집/삭제 불가). 날짜는 그 날이 들어 있는 주봉 캔들에 맞춰 그린다(`timeAxis.ts`).
- **일봉 신호 패널**(`DailySignalPanel.tsx`, 문구·고르기 규칙은 `dailySignal.ts`, `docs/signal-redesign-spec.md` 2-8): 위에서부터 날짜와 추세, 롱/숏 카드(센 개수, 버튼 아님), 센 신호 전부(없으면 `신호 없음`과 고른 날보다 앞의 `마지막 신호는 …`), 얇은 선 아래 회색 글씨(위험 단계 → 더블 패턴 → 골든/데드크로스 → 무효 → RSI2 종료 → "개수에서 뺀 신호"). 눌러서 펼치는 것은 없다. 문구 끝의 ` - 롱 신호` 같은 말은 화면에서만 떼고, 금지 단계에서도 센 신호에는 `(롱 금지 중에 뜬 신호)`를 화면에서만 붙인다. 서버에서 꺼 둔 실험 기능은 패널에 아무것도 안 그린다. 주봉은 옛 `SignalPanel.tsx`를 쓴다. 정답 날짜 7개를 `DailySignalPanel.test.tsx`가 확인한다.
- 화면(`docs/signal-redesign-spec.md` 2-9): 상단 바(CCX 로고, `1D / 1W`, `인디케이터` 메뉴, 매매 기록, 포지션 계산기, 새로고침), 왼쪽 도구 막대(맨 아래 `그은 선 관리`), 차트 위 두 줄 범례(OHLC와 등락률 / 켜 둔 지표 값), 오른쪽 신호 패널. 기간 버튼은 없고 처음에 마지막 260개 캔들을 보여준다. 켜고 끄는 것은 모두 인디케이터 메뉴에 있고 브라우저에 저장한다. 색은 `frontend/src/index.css` 변수와 `chartTheme.ts`의 `THEME`에만 적는다.
- **등락률 재기**(`measure.ts` 계산·문구·클릭 상태, `MeasurePrimitive.ts` 그리기): 일봉·주봉 차트에서 Shift + 왼쪽 클릭(또는 끌기)으로 시작하고, 한 번 더 클릭하면 고정, 또 클릭하거나 Esc면 지운다. 저장하지 않는다. 그리기 모드에서는 안 되고, 그리기 모드·1D/1W를 바꾸면 지운다. 재는 중의 클릭은 날짜나 선·존을 고르지 않는다.
- **폰 배치**(너비 480px 이하, 일봉/주봉 공통, CSS만): 상단 바는 두 줄, 범례는 차트 위 별도 줄. 폰 화면은 나중에 따로 꾸민다.

## 작업 방식 (사용자 선호)

- **계획 승인 없이 바로 구현한다.** 단, 규칙이 애매하거나 지시와 코드가 다르면 멈추고 물어본다.
- 최신 main에서 새 브랜치를 만들어 작업하고, 단계별로 **커밋을 나눠** 푸시한 뒤 초안 PR로 올린다. 사용자가 합치라고 하기 전에는 main에 합치지 않는다.
- 사용자가 말하기 전에는 배포하지 않는다.
- 테스트는 항상 돌리고, **모두 통과한 경우에만 커밋한다.** 통과 개수를 보고하고 실패를 숨기지 않는다.
- 커밋 메시지에 Co-Authored-By 줄을 넣지 않는다. `.vscode/`는 커밋하지 않는다.
- push가 막히면 우회하지 말고 알린다.
- 규칙/기준값을 바꾸는 작업은 **수정 전/후 신호 diff**(건수, 바뀐 날짜)를 함께 보고하고, `docs/signal-redesign-spec.md`도 같은 PR에서 고친다. 비교 스크립트는 `backend/tests/regression/`에 있다.
- 주봉을 고치라는 요청이 아니면 주봉 결과는 수정 전/후가 같아야 한다.
- 화면을 바꾸면 PC와 폰(390px) 캡처를 보여준다.
- 결과는 개발을 잘 모르는 사람도 알 수 있게 쉬운 말로 짧게 보고한다.
- 줄바꿈: 일부 파일은 CRLF, 일부는 LF다. 파일을 수정할 때 기존 줄바꿈을 유지한다(git이 경고를 내도 무시).
- 큰 Python 패치를 셸 heredoc에 넣으면 따옴표/백슬래시 문제가 나기 쉽다. 파일로 저장해서 실행하는 편이 안전하다.
