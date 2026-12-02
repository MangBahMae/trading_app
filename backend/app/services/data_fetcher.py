"""
Binance 공개 REST API에서 캔들을 가져와 로컬 캐시를 관리한다.

- 인증 불필요 (klines는 공개 시세 데이터)
- 캐시가 없으면 config.HISTORY_START부터 지금까지 전체를 페이지네이션으로 받아오고,
  있으면 마지막 캔들 이후분만 증분으로 받아와서 이어붙인다
  (data/merged/{SYMBOL}_{INTERVAL}_dashboard.parquet 에 캐시)
- 하루 한 번, 새 봉이 마감된 뒤 갱신되는 정도면 충분 (요청 스펙)
"""
from pathlib import Path
from tempfile import NamedTemporaryFile
from threading import Lock

import numpy as np
import pandas as pd
import requests

from config import SYMBOL, INTERVAL, HISTORY_START, DASHBOARD_CACHE_PATH

BINANCE_KLINES_URL = "https://api.binance.com/api/v3/klines"

COLUMNS = [
    "open_time", "open", "high", "low", "close", "volume",
    "close_time", "quote_asset_volume", "number_of_trades",
    "taker_buy_base_asset_volume", "taker_buy_quote_asset_volume", "ignore",
]
# 신호 계산에 실제로 쓰이는 컬럼만 유지 (Binance API의 나머지 필드는 타입이
# 소스마다 달라서(zip=int, API=str) 합칠 때 충돌하므로 애초에 버림)
KEEP_COLS = ["open_time", "open", "high", "low", "close", "volume", "close_time"]
NUMERIC_COLS = ["open", "high", "low", "close", "volume"]
DAY = pd.Timedelta(days=1)
_DAILY_CACHE_LOCK = Lock()


class DailyPriceError(ValueError):
    """거래소 마감 일봉이 비었거나 연속성·최신성을 확인하지 못한 경우."""


def daily_ohlc(frame):
    """종가가 포함된 실제 가격 범위와 유한한 양수 여부를 마감봉별로 확인한다."""
    prices = frame[['open', 'high', 'low', 'close']].apply(pd.to_numeric, errors='coerce').astype(float)
    valid = np.isfinite(prices).all(axis=1) & prices.gt(0).all(axis=1)
    valid &= prices.low.le(prices[['open', 'close']].min(axis=1)) & prices.high.ge(prices[['open', 'close']].max(axis=1))
    return prices, valid


def fetch_klines(symbol: str, interval: str, start_time_ms: int | None = None, limit: int = 1000) -> pd.DataFrame:
    params = {"symbol": symbol, "interval": interval, "limit": limit}
    if start_time_ms is not None:
        params["startTime"] = start_time_ms

    resp = requests.get(BINANCE_KLINES_URL, params=params, timeout=15)
    resp.raise_for_status()
    rows = resp.json()

    if not rows:
        return pd.DataFrame(columns=COLUMNS)

    try:
        df = pd.DataFrame(rows, columns=COLUMNS)
        df["open_time"] = pd.to_datetime(df["open_time"].astype(np.int64), unit="ms", utc=True)
        df["close_time"] = pd.to_datetime(df["close_time"].astype(np.int64), unit="ms", utc=True)
        for col in NUMERIC_COLS:
            df[col] = df[col].astype(float)
    except (TypeError, ValueError, OverflowError) as exc:
        if interval != '1d':
            raise
        raise DailyPriceError('거래소 일봉의 시각 또는 가격·거래량 형식을 읽을 수 없습니다.') from exc
    return df[KEEP_COLS]


def fetch_full_history(symbol: str, interval: str, start_date: str) -> pd.DataFrame:
    """Binance API를 여러 번 나눠 호출(페이지네이션)해서 start_date부터 지금까지
    전체 이력을 받아온다. 캐시가 없을 때(최초 적재) 사용 - zip 아카이브에
    의존하지 않으므로 zip이 커버하지 않는 과거 구간(예: 2022~2024)도 받을 수 있다."""
    start_ms = int(pd.Timestamp(start_date, tz="UTC").timestamp() * 1000)
    frames = []
    while True:
        batch = fetch_klines(symbol, interval, start_time_ms=start_ms, limit=1000)
        if batch.empty:
            break
        if interval == "1d" and batch["open_time"].iloc[0] < pd.to_datetime(start_ms, unit="ms", utc=True):
            raise DailyPriceError("거래소가 이미 받은 일봉을 반환했습니다.")
        frames.append(batch)
        if len(batch) < 1000:
            break
        start_ms = int(batch["close_time"].iloc[-1].timestamp() * 1000) + 1

    if not frames:
        return pd.DataFrame(columns=KEEP_COLS)
    df = pd.concat(frames, ignore_index=True)
    if interval == "1d":
        return df  # 중복·역순은 일봉 캐시를 기록하기 전에 검사한다.
    return df.drop_duplicates(subset="open_time").sort_values("open_time").reset_index(drop=True)


def _closed_days(frame, today):
    """UTC 마감 시각과 순서를 확인한다. 현재 진행 봉만 제외한다."""
    if frame.empty:
        return frame
    opens = pd.to_datetime(frame["open_time"], utc=True)
    closes = pd.to_datetime(frame["close_time"], utc=True)
    if (not opens.eq(opens.dt.normalize()).all()
            or not closes.eq(opens + DAY - pd.Timedelta(milliseconds=1)).all()
            or not opens.diff().iloc[1:].eq(DAY).all()):
        raise DailyPriceError("거래소 일봉 시각 또는 연속성 오류 (중복·누락·역순)")
    closed = frame.loc[opens < today]
    prices, valid = daily_ohlc(closed)
    if not valid.all():
        raise DailyPriceError('거래소 마감 일봉의 시가·고가·저가·종가 범위를 확인할 수 없습니다.')
    return closed.assign(open_time=opens, close_time=closes, **{k: prices[k] for k in prices}).reset_index(drop=True)


def _save_daily_cache(frame):
    # 읽는 요청에는 기존 파일 또는 완성된 새 파일만 보인다.
    path = DASHBOARD_CACHE_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=path.parent, prefix=path.stem, suffix=".tmp", delete=False) as tmp:
        staged = Path(tmp.name)
    try:
        frame.to_parquet(staged, index=False)
        staged.replace(path)
    finally:
        staged.unlink(missing_ok=True)


def ensure_fresh_data(force: bool = False) -> pd.DataFrame:
    """마지막 UTC 마감일까지 빠짐없이 수집한 뒤 시세 캐시를 갱신한다."""
    with _DAILY_CACHE_LOCK:
        today = pd.Timestamp.now(tz="UTC").normalize()
        first = pd.Timestamp(HISTORY_START, tz="UTC")
        last = today - DAY
        cached = None
        if DASHBOARD_CACHE_PATH.exists():
            try:
                cached = _closed_days(pd.read_parquet(DASHBOARD_CACHE_PATH), today)
                if cached.empty or cached.open_time.iloc[0] != first:
                    cached = None
            except (DailyPriceError, ValueError, KeyError, OSError):
                # 시세 캐시에 문제가 있으면 전체를 다시 확인한다. 수집 실패 시 기존 파일을 보존한다.
                cached = None
        if cached is not None and cached.open_time.iloc[-1] == last and not force:
            return cached

        start = first if cached is None else cached.open_time.iloc[-1] + DAY
        fresh = _closed_days(fetch_full_history(SYMBOL, INTERVAL, start.date().isoformat()), today)
        if not fresh.empty and fresh.open_time.iloc[0] != start:
            raise DailyPriceError("요청한 첫 일봉이 거래소 응답에 없습니다.")
        if cached is None:
            frame = fresh
        elif fresh.empty:
            frame = cached
        else:
            frame = pd.concat([cached, fresh], ignore_index=True)
        if frame.empty or frame.open_time.iloc[-1] != last:
            raise DailyPriceError(f"거래소에서 {last.date()} UTC 마감 일봉까지 확인할 수 없습니다.")
        if cached is None or not fresh.empty:
            _save_daily_cache(frame)
        return frame


if __name__ == "__main__":
    df = ensure_fresh_data(force=True)
    print(f"{SYMBOL} {INTERVAL}: {len(df)}개 캔들, {df['open_time'].min()} ~ {df['open_time'].max()}")
