"""기존 Binance 일봉 수집기를 임시 캐시에서 실행해 UTC 마감·누락·시세 지연을 확인한다."""
import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import numpy as np
import pandas as pd
from requests import RequestException

from research.rise_response.validation import golden_support
import data_fetcher


def inspect(frame, checked_at, expected_start):
    if frame.empty:
        raise ValueError('시세 응답에 마감봉이 없습니다.')
    dates = pd.DatetimeIndex(frame.open_time)
    expected = pd.date_range(expected_start, dates.max(), freq='D')
    times = frame.close_time
    expected_latest = checked_at.normalize() - pd.Timedelta(days=1)
    prices = frame[['open', 'high', 'low', 'close']]
    valid = np.isfinite(prices).all(axis=1) & prices.gt(0).all(axis=1)
    valid &= prices.low.le(prices[['open', 'close']].min(axis=1)) & prices.high.ge(prices[['open', 'close']].max(axis=1))
    return dict(checked_at=checked_at.isoformat(), expected_latest=str(expected_latest.date()),
                first=str(dates.min().date()), latest=str(dates.max().date()), close_time=times.max().isoformat(),
                closed_bars=len(frame), lag_days=(expected_latest - dates.max()).days,
                hours_since_close=round((checked_at - times.max()).total_seconds() / 3600, 3),
                missing_dates=[str(d.date()) for d in expected.difference(dates)], duplicates=int(dates.duplicated().sum()),
                sorted=dates.is_monotonic_increasing, open_aligned=bool((dates == dates.normalize()).all()),
                close_aligned=bool((times == frame.open_time + pd.Timedelta(days=1, milliseconds=-1)).all()),
                unclosed=int(times.gt(checked_at).sum()), invalid_ohlc=int((~valid).sum()),
                invalid_volume=int((~np.isfinite(frame.volume) | frame.volume.lt(0)).sum()))


def load_prices(source):
    if source == 'fixed':
        frame = golden_support.load_daily_df()
        stats = inspect(frame, pd.Timestamp.now('UTC'), pd.Timestamp('2022-01-01', tz='UTC'))
        stats.update(source='fixed', tier='B', updated_at=None)
    else:
        start = pd.Timestamp(data_fetcher.HISTORY_START, tz='UTC')
        batches = []
        fetch = data_fetcher.fetch_klines

        def capture(*args, **kwargs):
            batch = fetch(*args, **kwargs)
            batches.append(batch)
            return batch

        with TemporaryDirectory(prefix='ccx-market-audit-') as folder:
            cache = Path(folder) / 'BTCUSDT_1d.parquet'
            with (patch.object(data_fetcher, 'DASHBOARD_CACHE_PATH', cache),
                  patch.object(data_fetcher, 'fetch_klines', capture)):
                frame = data_fetcher.ensure_fresh_data()
            checked_at = pd.Timestamp.now('UTC')
            stats = inspect(frame, checked_at, start)
            raw = pd.concat(batches, ignore_index=True)
            stats.update(source=data_fetcher.BINANCE_KLINES_URL, tier='B',
                         updated_at=pd.Timestamp(cache.stat().st_mtime_ns, unit='ns', tz='UTC').isoformat(),
                         raw_unclosed=int(raw.close_time.gt(checked_at).sum()), raw_duplicates=int(raw.open_time.duplicated().sum()),
                         raw_sorted=raw.open_time.is_monotonic_increasing)
    return frame, stats


def validate(stats, *, latest):
    failures = [k for k in ('missing_dates', 'duplicates', 'unclosed', 'invalid_ohlc', 'invalid_volume', 'raw_duplicates')
                if stats.get(k)]
    failures += [k for k in ('sorted', 'open_aligned', 'close_aligned', 'raw_sorted') if not stats.get(k, True)]
    if latest and stats['lag_days'] != 0:
        failures.append('lag_days')
    if failures:
        raise ValueError('시세 검증 실패 · ' + ', '.join(failures))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', choices=('latest', 'fixed'), default='latest')
    args = parser.parse_args()
    try:
        _, stats = load_prices(args.source)
        print(json.dumps(stats, ensure_ascii=False))
        validate(stats, latest=args.source == 'latest')
    except (RequestException, OSError, ValueError) as exc:
        raise SystemExit(f'{args.source} · {pd.Timestamp.now("UTC").isoformat()} · {type(exc).__name__} · {exc}') from exc


if __name__ == '__main__':
    main()
