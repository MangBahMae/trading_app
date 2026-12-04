"""후속 BTCUSDT 현물 일봉 아카이브 검증. 네트워크/DB/캐시 접근 없음."""
import csv
import hashlib
import io
import re
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal, InvalidOperation
from zipfile import ZipFile

DAY = timedelta(days=1)
EPOCH = datetime(1970, 1, 1, tzinfo=timezone.utc)
MAX_BYTES = 64 * 1024
SOURCE = "https://data.binance.vision/data/spot/daily/klines/BTCUSDT/1d/"


def read_daily_archive(payload: bytes, checksum: str, day: date, as_of: datetime):
    """일자별 공식 ZIP/CHECKSUM을 검증하고 기존 CSV 형식으로 정규화한다.

    원본 SHA와 시간 단위를 함께 반환한다. 체크섬은 무결성 확인이지 출처 인증은 아니다.
    """
    if as_of.tzinfo is None or as_of.utcoffset() is None:
        raise ValueError("as_of must be timezone-aware")
    start = datetime.combine(day, time.min, timezone.utc)
    if start + DAY > as_of:
        raise ValueError("unclosed UTC day")
    name = f"BTCUSDT-1d-{day.isoformat()}"
    fields = checksum.split()
    digest = hashlib.sha256(payload).hexdigest()
    if (len(fields) != 2 or not re.fullmatch(r"[0-9a-fA-F]{64}", fields[0])
            or fields[1].removeprefix("*") != name + ".zip"
            or fields[0].lower() != digest):
        raise ValueError("checksum or filename mismatch")
    if len(payload) > MAX_BYTES:
        raise ValueError("oversized daily archive")
    with ZipFile(io.BytesIO(payload)) as archive:
        items = archive.infolist()
        if len(items) != 1 or items[0].filename != name + ".csv" or items[0].file_size > MAX_BYTES:
            raise ValueError("unexpected archive member")
        rows = list(csv.reader(io.StringIO(archive.read(items[0]).decode("utf-8"))))
    if len(rows) != 1 or len(rows[0]) != 12:
        raise ValueError("expected exactly one 12-column kline")
    row = rows[0]
    units = 1_000_000 if day >= date(2025, 1, 1) else 1_000
    expected = (start - EPOCH).days * 86400 * units
    if int(row[0]) != expected or int(row[6]) != expected + 86400 * units - 1:
        raise ValueError("unexpected UTC boundaries or timestamp unit")
    try:
        o, h, l, c, v = map(Decimal, row[1:6])
    except InvalidOperation as exc:
        raise ValueError("invalid OHLCV") from exc
    if (not all(x.is_finite() for x in (o, h, l, c, v))
            or min(o, h, l, c) <= 0 or v < 0
            or l > min(o, c) or h < max(o, c)):
        raise ValueError("invalid OHLCV")
    # 2025+ 원본 마이크로초 종단을 기존 REST 기반 밀리초 CSV 계약으로 맞춘다.
    record = dict(open_time=start.isoformat(), open=str(o), high=str(h), low=str(l),
                  close=str(c), volume=str(v),
                  close_time=(start + DAY - timedelta(milliseconds=1)).isoformat())
    manifest = dict(day=day.isoformat(), url=SOURCE + name + ".zip", sha256=digest,
                    timestamp_unit="us" if units == 1_000_000 else "ms",
                    raw_close_time=row[6], as_of_utc=as_of.astimezone(timezone.utc).isoformat())
    return record, manifest


def join_daily_records(history, extension, *, first, last):
    """겹치는 날짜 OHLCV가 다르거나 요청 범위에 결측/중복이 있으면 중단한다."""
    if first > last:
        raise ValueError("invalid requested range")
    merged = {}
    for batch in (history, extension):
        previous = None
        for row in batch:
            start = datetime.fromisoformat(row["open_time"])
            end = datetime.fromisoformat(row["close_time"])
            if (start.tzinfo is None or end.tzinfo is None or start.utcoffset() != timedelta(0)
                    or end.utcoffset() != timedelta(0) or start.time() != time.min
                    or end != start + DAY - timedelta(milliseconds=1)):
                raise ValueError("invalid normalized UTC boundaries")
            day = start.date()
            if previous is not None and day <= previous:
                raise ValueError("duplicate or unordered dates")
            previous = day
            values = tuple(Decimal(row[k]) for k in ("open", "high", "low", "close", "volume"))
            o, h, l, c, v = values
            if (not all(x.is_finite() for x in values) or min(o, h, l, c) <= 0
                    or v < 0 or l > min(o, c) or h < max(o, c)):
                raise ValueError("invalid normalized OHLCV")
            if day in merged and merged[day][0] != values:
                raise ValueError(f"overlap mismatch: {day}")
            merged[day] = (values, row)
    days = [first + i * DAY for i in range((last - first).days + 1)]
    if set(merged) != set(days):
        raise ValueError("missing or out-of-range UTC dates")
    return [merged[day][1] for day in days]
