"""
12개 신호 로직을 하나로 묶어 실행하고, 날짜별로 그날 충족된 신호 목록을 만든다.

각 신호의 판정 로직 자체는 이미 검증 완료된 scripts/*.py의 함수를 그대로
가져다 쓴다 (로직 재구현/변경 없음). 이 파일은 그것들을 순서대로 실행해서
결과를 하나의 "날짜 -> Signal 목록" 구조로 모아주는 역할만 한다.

Signal(text, direction)의 direction("long"/"short"/"reference")이 롱/숏 카운트
포함 여부를 결정하는 유일한 기준 - 표시 문구가 바뀌어도 카운트 로직은 안 바뀐다.

6개 카운트 신호 (RSI 다이버전스는 유효성 검증 결과 MAE가 목표폭보다 커서
카운트 신호에서 제외 - 차트 참고 표시(get_divergence_markers)로만 남음):
1. 매물소진 매수/매도 (exhaustion.py)
2. 정배열 진입/유지 (ma_regime.py - bullish_trigger/bullish_state, 유지되는 동안 매일 표시)
3. 역배열 진입/유지 (ma_regime.py - bearish_trigger/bearish_state, 유지되는 동안 매일 표시)
4. 이동평균(EMA50/EMA200) 터치 롱/숏 (sr_touch.py)
5. RSI 과매도 (rsi_overbought_oversold.py)
6. 장악형 하락 - 숏 (bearish_engulfing.py)
(다우이론/RSI 과매수 표시 신호는 삭제됨)

옛 신호2(도지캔들)/9(고점 도지)/10(고점 스피닝탑)은 완전 폐기됨 - 캔들패턴
4종(도지/망치형/역망치형 x 롱/숏, 9~14번)으로 재설계돼서 candle_patterns.py로
이전. 이 신호들은 수평선 방향 조건(사용자가 그은 선)에 의존해서 여기(캐시된
흐름) 말고 app.py의 언캐시드 경로에서 계산된다 - candle_patterns.py 참고.

무효화 필터:
- 시세 분출(volatility_expansion.py) 구간에서는 bearish_engulfing을 카운트에서
  뺀다(direction="reference"로 강등, 텍스트에 "시세분출 구간 - 카운트 제외" 표시)
  - 신호 자체를 안 띄우던 예전 방식은 사용자가 억제 사실을 알 길이 없어서 변경함.
  invalidated_log 인자를 넘기면 상세 내역(N/cum_pct)도 별도로 기록된다(검토용).
  캔들패턴 6종 중 숏 3종에도 동일 방식이 candle_patterns.py 안에서 별도로
  적용된다(롱 3종은 대칭 필터 없어서 미적용).

RSI 다이버전스(divergence.py)는 로직 자체는 정확하지만(구조발생일/확정일 분리,
born-invalid 필터, 은닉 비활성화까지 검증 완료), MAE(반대 방향 최대 역행폭)가
중앙값 6.32%로 목표 움직임 폭(2~3%)보다 훨씬 커서 단독 카운트 신호로는 부적합
판단 - get_divergence_markers()가 차트 표시용 데이터만 별도로 만든다.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import pandas as pd

import ma_regime
import sr_touch
import ema50_breakout
import ema20_first_touch
import rsi2_dip
import volume_breakout
import bearish_engulfing
import volatility_expansion
import exhaustion
import rsi
import rsi_swings
import divergence
import rsi_overbought_oversold
import feature_flags
from data_fetcher import ensure_fresh_data
from signal_types import Signal

DIV_LABEL_KR = {
    "regular_bullish": "RSI 다이버전스 - 정상 강세",
    "regular_bearish": "RSI 다이버전스 - 정상 약세",
    "hidden_bullish": "RSI 다이버전스 - 은닉 강세",
    "hidden_bearish": "RSI 다이버전스 - 은닉 약세",
}


def _volatility_expansion_matches(vol_exp_df: pd.DataFrame, i: int) -> list[dict]:
    """i번째 캔들이 걸린 시세 분출 창(N) 목록. 없으면 빈 리스트."""
    matches = []
    for window in volatility_expansion.WINDOWS:
        if vol_exp_df[f"expansion_{window}"].iloc[i]:
            matches.append(
                {
                    "n": window,
                    "cum_pct": vol_exp_df[f"cum_pct_{window}"].iloc[i],
                    "cum_pct_per_n": vol_exp_df[f"cum_pct_per_n_{window}"].iloc[i],
                }
            )
    return matches


def _emit_bearish_signal(
    i: int,
    text: str,
    base_df: pd.DataFrame,
    vol_exp_df: pd.DataFrame,
    signals: dict,
    invalidated_log: list | None,
) -> None:
    """시세 분출 구간이면 신호를 완전히 죽이지 않고, 카운트에서만 빼고(reference)
    텍스트로 그 사실을 남긴다 - 예전엔 신호 자체를 안 띄워서 사용자가 억제됐다는
    걸 알 방법이 없었음(invalidated_log도 app.py가 안 넘겨서 UI에 노출 안 됐음)."""
    matches = _volatility_expansion_matches(vol_exp_df, i)
    if matches:
        if invalidated_log is not None:
            for m in matches:
                invalidated_log.append(
                    {
                        "index": i,
                        "date": base_df["open_time"].iloc[i],
                        "signal_text": text,
                        "n": m["n"],
                        "cum_pct": m["cum_pct"],
                        "cum_pct_per_n": m["cum_pct_per_n"],
                    }
                )
        signals[i].append(Signal(f"{text} (시세분출 구간 - 카운트 제외)", "reference"))
        return
    signals[i].append(Signal(text, "short"))


def daily_candle_signals(base_df, invalidated_log=None, *, require_known_volume=False):
    """일봉 장악형·매물소진 원본을 계산한다. 통합 설명에서는 거래량이 확인된 소진만 쓴다."""
    n = len(base_df)
    bearish_engulfing_df = bearish_engulfing.compute_bearish_engulfing(base_df)
    vol_exp_df = volatility_expansion.compute_volatility_expansion(base_df)
    exhaustion_df = exhaustion.compute_exhaustion(base_df)

    signals = {i: [] for i in range(n)}
    volume_known = base_df['volume'].gt(0)
    for i in range(n):
        if require_known_volume and (not i or not (volume_known.iloc[i-1] and volume_known.iloc[i])):
            continue
        sig = exhaustion_df["exhaustion_signal"].iloc[i]
        if sig == "buy":
            signals[i].append(Signal("매물소진 - 매수 신호", "long"))
        elif sig == "sell":
            signals[i].append(Signal("매물소진 - 매도 신호", "short"))

    for i in range(n):
        if bearish_engulfing_df["is_bearish_engulfing"].iloc[i]:
            _emit_bearish_signal(i, "장악형 하락 - 숏 신호", base_df, vol_exp_df, signals, invalidated_log)
    return signals


def build_signals_by_date(
    base_df: pd.DataFrame,
    regime_df: pd.DataFrame | None = None,
    invalidated_log: list | None = None,
) -> dict:
    base_df = base_df.reset_index(drop=True)
    n = len(base_df)
    if regime_df is None:
        regime_df = ma_regime.compute_ma_regime(base_df)
    touch_df = sr_touch.compute_sr_touch(regime_df)
    signals = daily_candle_signals(base_df, invalidated_log)

    # RSI 과매도는 플래그가 꺼져 있으면 계산도 호출하지 않는다(feature_flags.py).
    ob_os_df = None
    if feature_flags.ENABLE_RSI_OVERSOLD_SIGNAL:
        rsi_df = rsi.compute_rsi_signals(base_df)
        ob_os_df = rsi_overbought_oversold.compute_ob_os_signals(rsi_df)

    for i in range(n):
        if regime_df["bullish_state"].iloc[i]:
            ratchet = int(regime_df["bullish_suspicion_ratchet"].iloc[i])
            label = "정배열 진입" if regime_df["bullish_trigger"].iloc[i] else "정배열 유지 중"
            signals[i].append(Signal(f"{label} · 이력 {ratchet}단계", "long"))
            if regime_df["bullish_suspicion"].iloc[i] == 2:
                signals[i].append(Signal("⚠ 오늘 EMA 이탈 (위험)", "reference"))
        if regime_df["bullish_exit_trigger"].iloc[i]:
            signals[i].append(Signal("정배열 종료", "reference"))

    for i in range(n):
        if regime_df["bearish_state"].iloc[i]:
            text = "역배열 진입" if regime_df["bearish_trigger"].iloc[i] else "역배열 유지 중"
            signals[i].append(Signal(text, "short"))

    for ma_col in ["EMA50", "EMA200"]:
        signal_col = f"{ma_col}_signal"
        case_col = f"{ma_col}_case"
        for i in range(n):
            sig = touch_df[signal_col].iloc[i]
            case = touch_df[case_col].iloc[i]
            if case == "touch_reject" and sig == "long":
                signals[i].append(Signal(f"{ma_col} 지지", "long"))
            elif case == "touch_reject" and sig == "short":
                signals[i].append(Signal(f"{ma_col} 저항 (거부)", "short"))
            elif case == "breakout" and sig == "long":
                signals[i].append(Signal(f"{ma_col} 상향 돌파", "long"))
            elif case == "breakout" and sig == "short":
                signals[i].append(Signal(f"{ma_col} 하향 이탈", "short"))
            elif case == "gray_zone":
                signals[i].append(Signal(f"{ma_col} 근접했으나 회색지대라 신호 제외", "reference"))

    if ob_os_df is not None:
        for i in range(n):
            if ob_os_df["oversold_state"].iloc[i]:
                text = "RSI 과매도 진입" if ob_os_df["oversold_trigger"].iloc[i] else "RSI 과매도 유지 중"
                signals[i].append(Signal(text, "long"))

    return signals


# build_signals_by_date가 내는 옛 EMA 터치 문구 전체 - 패널에서 이것만 정확히 골라 새 EMA 신호로 바꾼다.
LEGACY_EMA_TEXTS = frozenset(
    f"{ma_col} {suffix}"
    for ma_col in sr_touch.MA_TARGETS
    for suffix in ("지지", "저항 (거부)", "상향 돌파", "하향 이탈", "근접했으나 회색지대라 신호 제외")
)


def panel_signals_by_date(df: pd.DataFrame, signals: dict) -> dict:
    """일봉 패널용: build_signals_by_date 결과에서 옛 EMA 터치 신호를 빼고 새 규칙(sr_touch.compute_ema_side_signals)을
    넣은 새 dict. EMA50 돌파 규칙(ema50_breakout), EMA20 첫 접촉(ema20_first_touch), RSI2 눌림(rsi2_dip),
    거래량 돌파(volume_breakout)는
    feature_flags로 따로 끄고 켠다. 입력 signals(1시간 캐시)는 바꾸지 않는다. build_signals_by_date 자체는 scripts/ 원본과의
    회귀 비교 기준이라 그대로 둔다.
    df: load_dashboard_data가 돌려주는 캔들 + EMA 데이터프레임."""
    ema_signals = sr_touch.compute_ema_side_signals(df)
    if feature_flags.ENABLE_EMA50_BREAKOUT_HOLD:
        ema_signals = ema50_breakout.apply_breakouts(df, ema_signals)
    first_touches = ema20_first_touch.compute_first_touch_signals(df) if feature_flags.ENABLE_EMA20_FIRST_TOUCH else {}
    dips = rsi2_dip.compute_dip_signals(df) if feature_flags.ENABLE_RSI2_DIP else {}
    volume_breakouts = volume_breakout.compute_breakout_signals(df) if feature_flags.ENABLE_VOLUME_BREAKOUT else {}
    return {
        i: [
            *(s for s in signals.get(i, []) if s.text not in LEGACY_EMA_TEXTS), *ema_signals[i], *first_touches.get(i, []),
            *dips.get(i, []), *volume_breakouts.get(i, []),
        ]
        for i in range(len(df))
    }


def get_divergence_markers(base_df: pd.DataFrame, rsi_df: pd.DataFrame | None = None) -> list[dict]:
    """정상 RSI 다이버전스(현재 lbL=lbR=3 기준 36건)를 차트 마커용 데이터로 변환.

    신호 카운트(build_signals_by_date)에는 안 들어간다 - MAE가 목표 움직임 폭보다
    커서 유효성 검증 결과 단독 카운트 신호로 부적합 판단, 차트 참고 표시로만 남김.
    계산 로직(divergence.compute_divergences/compute_divergence_state)은 그대로
    재사용 - 여기서는 결과를 표시용 dict로 변환만 한다.

    lbR(우측 확인 봉수)=3 - rsi_swings.py 기본값(N=5, 다른 용도의 표준 대조에 계속
    쓰임)은 그대로 두고, 여기 표시 전용 호출에서만 n=3으로 국소 적용한다(사용자
    확인 실험 결과: 5봉 대비 이벤트 27->36건 증가, 확정 2일 단축, 다만 3봉 피벗의
    35.7%가 5봉 기준으론 재역전되는 "가짜 피벗" - 그래도 육안 확인 후 3봉으로 결정).
    """
    if not feature_flags.ENABLE_DIVERGENCE_MARKERS:
        return []

    base_df = base_df.reset_index(drop=True)
    if rsi_df is None:
        rsi_df = rsi.compute_rsi_signals(base_df)
    rsi_swings_df = rsi_swings.find_rsi_swings(rsi_df, n=3)
    events, _excluded = divergence.compute_divergences(rsi_swings_df)
    state_events = divergence.compute_divergence_state(rsi_swings_df, events)

    markers = []
    for _, ev in state_events.iterrows():
        prev_idx = int(ev["prev_index"])
        structure_idx = int(ev["structure_idx"])
        confirmed_idx = int(ev["confirmed_idx"])
        markers.append({
            "type": ev["type"],
            "label": DIV_LABEL_KR[ev["type"]],
            "prev_date": base_df["open_time"].iloc[prev_idx].strftime("%Y-%m-%d"),
            "prev_price": float(ev["prev_price"]),
            "prev_rsi": float(ev["prev_rsi"]),
            "structure_date": base_df["open_time"].iloc[structure_idx].strftime("%Y-%m-%d"),
            "price": float(ev["price"]),
            "rsi": float(ev["rsi"]),
            "confirmed_date": base_df["open_time"].iloc[confirmed_idx].strftime("%Y-%m-%d"),
        })
    return markers


EMA_COLS = ["EMA9", "EMA20", "EMA50", "EMA200"]


def load_dashboard_data(invalidated_log: list | None = None):
    """대시보드에서 쓸 (OHLCV+EMA+RSI 데이터프레임, 날짜별 Signal 목록 dict,
    다이버전스 차트 마커 목록)를 반환.

    EMA9/20/50/200은 ma_regime.py가 이미 계산하는 값을 그대로 가져다 붙인다
    (차트 표시용으로 별도 재계산하지 않음 - 4-3에서 검증된 것과 동일한 값).

    invalidated_log: 리스트를 넘기면 시세 분출로 무효화된 약세 신호 케이스가
    거기에 기록된다 (검토용, 기본 동작에는 영향 없음).
    """
    base_df = ensure_fresh_data().reset_index(drop=True)
    regime_df = ma_regime.compute_ma_regime(base_df)
    signals = build_signals_by_date(base_df, regime_df=regime_df, invalidated_log=invalidated_log)

    base_df = base_df.copy()
    for col in EMA_COLS:
        base_df[col] = regime_df[col]

    rsi_df = rsi.compute_rsi_signals(base_df)
    base_df["rsi"] = rsi_df["rsi"]
    divergence_markers = get_divergence_markers(base_df, rsi_df=rsi_df)

    return base_df, signals, divergence_markers


if __name__ == "__main__":
    df, signals, divergence_markers = load_dashboard_data()
    total = sum(1 for lst in signals.values() for s in lst if s.direction != "reference")
    ref_total = sum(1 for lst in signals.values() for s in lst if s.direction == "reference")
    print(f"캔들 {len(df)}개, 신호 총 {total}건 (참고 지표 {ref_total}건 별도)")
    print(f"다이버전스 차트 마커 {len(divergence_markers)}건 (카운트 제외, 차트 표시 전용)")
    for i, sigs in signals.items():
        if sigs:
            print(df["open_time"].iloc[i].date(), [f"{s.text} [{s.direction}]" for s in sigs])
