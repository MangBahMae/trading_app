"""시세 공백·날짜 전환과 조회 전용 차트의 사용자 데이터 보호를 확인한다."""
from hashlib import sha256
import sqlite3

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.services import dashboard, rise_response, unified_signals
import data_fetcher
from data_fetcher import ensure_fresh_data  # 세션의 고정 시세 대체 전 실제 수집기를 검사한다.
from rise_examples import market_example
from test_rapid_drop_signals import DOJI, BOUNCE, synthetic_frame
from triple_examples import horizontal
from rise_support_examples import support_example


@pytest.fixture
def exchange(tmp_path, monkeypatch):
    times = pd.date_range(end=pd.Timestamp.now('UTC').normalize(), periods=1040)
    candles = pd.DataFrame(dict(open_time=times, open=100., high=101., low=99., close=100., volume=10.,
                                close_time=times + pd.Timedelta(days=1, milliseconds=-1)))
    path = tmp_path / 'prices.parquet'
    monkeypatch.setattr(data_fetcher, 'DASHBOARD_CACHE_PATH', path)
    monkeypatch.setattr(data_fetcher, 'HISTORY_START', times[0].date().isoformat())
    requests = []

    def fetch(symbol, interval, start_time_ms, limit):
        start = pd.to_datetime(start_time_ms, unit='ms', utc=True)
        requests.append(start)
        return candles.loc[candles.open_time >= start].iloc[:limit].copy()

    monkeypatch.setattr(data_fetcher, 'fetch_klines', fetch)
    return candles, path, requests


def test_stale_cache_catches_up_across_pages_and_keeps_only_closed_candles(exchange):
    frame, path, calls = exchange
    frame.iloc[:1].to_parquet(path)
    result = ensure_fresh_data()
    assert calls == [frame.open_time.iloc[1], frame.open_time.iloc[1001]]
    assert result.open_time.tolist() == frame.open_time.iloc[:-1].tolist()
    assert pd.read_parquet(path).open_time.tolist() == result.open_time.tolist()


def test_gap_in_cached_prices_is_rebuilt_from_complete_exchange_data(exchange):
    frame, path, calls = exchange
    frame.iloc[[0, 2, -2]].to_parquet(path)
    assert len(ensure_fresh_data()) == len(frame) - 1 and calls[0] == frame.open_time.iloc[0]


@pytest.mark.parametrize('problem', ['gap', 'duplicate', 'reverse', 'late', 'empty'])
def test_bad_exchange_response_preserves_previous_cache(exchange, monkeypatch, problem):
    frame, path, _ = exchange
    frame.iloc[:-5].to_parquet(path)
    tail = frame.iloc[-5:]
    bad = {'gap': [0, 2, 3], 'duplicate': [0, 0, 1, 2, 3], 'reverse': [1, 0, 2, 3],
           'late': [0, 1], 'empty': []}
    monkeypatch.setattr(data_fetcher, 'fetch_klines', lambda *args, **kwargs: tail.iloc[bad[problem]])
    before = path.read_bytes()
    with pytest.raises(data_fetcher.DailyPriceError):
        ensure_fresh_data()
    assert path.read_bytes() == before


@pytest.mark.parametrize('field,value', [('high', 99.5), ('low', 101.), ('close', float('nan')), ('open', 0.)])
def test_invalid_closed_ohlc_cannot_replace_the_cache(exchange, field, value):
    candles, path, _ = exchange
    candles.iloc[:-3].to_parquet(path)
    before = path.read_bytes()
    candles.loc[candles.index[-2], field] = value
    with pytest.raises(data_fetcher.DailyPriceError, match='종가 범위'):
        ensure_fresh_data()
    assert path.read_bytes() == before


def test_invalid_unclosed_ohlc_does_not_hide_the_last_valid_close(exchange):
    candles, _, _ = exchange
    candles.loc[candles.index[-1], 'low'] = 102.
    assert ensure_fresh_data().open_time.iloc[-1] == candles.open_time.iloc[-2]


def test_malformed_exchange_row_is_a_price_error(monkeypatch):
    class Reply:
        def raise_for_status(self):
            pass

        def json(self):
            return [[1, '읽을 수 없는 가격']]

    monkeypatch.setattr(data_fetcher.requests, 'get', lambda *a, **kw: Reply())
    with pytest.raises(data_fetcher.DailyPriceError, match='형식'):
        data_fetcher.fetch_klines('BTCUSDT', '1d')


def test_memory_cache_is_rechecked_on_the_next_utc_day(monkeypatch):
    midnight = pd.Timestamp('2026-06-03', tz='UTC').timestamp()
    old, updated = object(), (object(), {}, [])
    monkeypatch.setattr(dashboard, '_cache', dict(data=old, computed_at=midnight - 10))
    monkeypatch.setattr(dashboard.time, 'time', lambda: midnight)
    monkeypatch.setattr(dashboard.pipeline, 'load_dashboard_data', lambda: updated)
    assert dashboard._get_base_data() == updated


def test_dashboard_price_failure_is_unavailable_instead_of_an_empty_market(monkeypatch):
    def late(*args, **kwargs):
        raise data_fetcher.DailyPriceError('마지막 마감 일봉 미확인')
    monkeypatch.setattr(dashboard, '_get_base_data', late)
    with TestClient(app) as client:
        r = client.get('/api/dashboard')
    assert r.status_code == 503 and r.json()['detail'] == '마지막 마감 일봉 미확인'


def test_chart_read_does_not_initialize_or_migrate_private_drawings(tmp_path, monkeypatch):
    store = dashboard.lines_store
    path = tmp_path / 'manual_lines.db'
    monkeypatch.setattr(store, 'DB_PATH', path)
    assert store.list_lines('BTCUSDT', '1d', read_only=True) == [] and not path.exists()
    with sqlite3.connect(path) as conn:
        conn.execute(store._TABLE_SQL.format(name='lines').replace("'horizontal', 'trend', 'zone'", "'horizontal', 'trend'"))
        conn.execute("INSERT INTO lines (symbol,interval,line_type,price1,created_at) VALUES ('BTCUSDT','1d','horizontal',100,'2022-01-01')")
    before = sha256(path.read_bytes()).digest()
    assert store.list_lines('BTCUSDT', '1d', read_only=True)[0]['price1'] == 100
    assert sha256(path.read_bytes()).digest() == before


def test_maintained_high_retry_shows_the_original_high_and_ended_watch_its_release_price():
    frame = market_example('high_retry')
    source = rise_response.build_timeline(frame)
    rows = unified_signals.build_timeline(frame)
    issue = next(e for row in source for e in row['events'] if e['kind'] == 'high_retry_failed')
    maintained = next(s for row in rows for s in row['signals'] if s['id'] == issue['id'] and s['status'] == 'maintained')
    assert maintained['reference_price'] == issue['first_peak'] and maintained['occurred_on'] == issue['date']
    end = next(e for row in source for e in row['events'] if e['kind'] == 'high_watch_released')
    released = next(s for row in rows for s in row['signals'] if s['id'] == end['id'])
    assert released['reference_price'] == end['watch_breakout'] and issue['id'] in released['related_ids']


def test_later_decimal_ohlc_does_not_reformat_an_integer_price_fact():
    prefix = synthetic_frame(DOJI, BOUNCE)
    longer = synthetic_frame(DOJI, BOUNCE, (99.1, 100.2, 97.2, 99.5, 90))
    zone = dict(horizontal(96.), kind='zone', top=98.)
    assert unified_signals.build_timeline(longer, [zone])[:len(prefix)] == unified_signals.build_timeline(prefix, [zone])


def test_ema_watch_keeps_touch_price_and_shows_today_invalidation():
    frame, versions = support_example('ema_resist_fail')
    source = rise_response.build_timeline(frame, versions)
    rows = unified_signals.build_timeline(frame, versions)
    checked = []
    for row, original in zip(rows, source, strict=True):
        for level in original['details']['drawings']['levels']:
            if level.get('source') != 'EMA50' or level['state'] not in ('종가 거부 확인', '거부 관찰 유지'):
                continue
            signal, = [s for s in row['signals'] if s['label'] == '숏 관찰 · EMA50 거부']
            assert signal['reference_price'] == level['price']
            assert signal['invalidation'] == f"종가 {level['current_price']:g} 초과"
            checked.append(level['current_price'])
    assert len(set(checked)) > 1
