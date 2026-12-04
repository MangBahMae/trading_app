import hashlib
import io
import unittest
from datetime import date, datetime, timedelta, timezone
from zipfile import ZipFile

from app.services.forward_archive import join_daily_records, read_daily_archive

UTC = timezone.utc
DAY = date(2026, 10, 29)
AS_OF = datetime(2026, 11, 2, tzinfo=UTC)


def archive(day=DAY, *, wrong_unit=False, bad_price=False, extra=False):
    unit = 1_000_000 if day.year >= 2025 else 1000
    if wrong_unit:
        unit = 1000
    start = (day - date(1970, 1, 1)).days * 86400 * unit
    name = f"BTCUSDT-1d-{day.isoformat()}"
    row = f"{start},100,110,90,{120 if bad_price else 105},42,{start+86400*unit-1},0,1,0,0,0\n"
    buf = io.BytesIO()
    with ZipFile(buf, "w") as z:
        z.writestr(name + ".csv", row)
        if extra:
            z.writestr("extra.csv", row)
    payload = buf.getvalue()
    return payload, hashlib.sha256(payload).hexdigest() + "  " + name + ".zip"


class ArchiveTests(unittest.TestCase):
    def read(self, day=DAY, **kwargs):
        return read_daily_archive(*archive(day, **kwargs), day, AS_OF)

    def test_microseconds(self):
        row, meta = self.read()
        self.assertEqual(row["close_time"], "2026-10-29T23:59:59.999000+00:00")
        self.assertEqual(meta["timestamp_unit"], "us")
        self.assertEqual(row["volume"], "42")

    def test_milliseconds(self):
        self.assertEqual(self.read(date(2024, 12, 31))[1]["timestamp_unit"], "ms")

    def test_wrong_unit(self):
        with self.assertRaises(ValueError):
            self.read(wrong_unit=True)

    def test_checksum_and_filename(self):
        data, checksum = archive()
        for wrong in ("0" * 64 + checksum[64:], checksum.replace("BTCUSDT", "ETHUSDT")):
            with self.assertRaises(ValueError):
                read_daily_archive(data, wrong, DAY, AS_OF)

    def test_unclosed_and_naive(self):
        for cutoff in (datetime(2026, 10, 29, 23, 59, tzinfo=UTC), datetime(2026, 11, 2)):
            with self.assertRaises(ValueError):
                read_daily_archive(*archive(), DAY, cutoff)

    def test_bad_ohlc(self):
        with self.assertRaises(ValueError):
            self.read(bad_price=True)

    def test_extra_member(self):
        with self.assertRaises(ValueError):
            self.read(extra=True)

    def test_overlap_and_continuity(self):
        a, _ = self.read()
        last = DAY + timedelta(days=1)
        b, _ = self.read(last)
        self.assertEqual(join_daily_records([a], [a, b], first=DAY, last=last), [a, b])
        for extension in ([b, b], [dict(a, volume="43"), b], []):
            with self.assertRaises(ValueError):
                join_daily_records([a], extension, first=DAY, last=last)

    def test_outside_range(self):
        a, _ = self.read()
        b, _ = self.read(DAY + timedelta(days=1))
        with self.assertRaises(ValueError):
            join_daily_records([a], [b], first=DAY, last=DAY)

    def test_invalid_history(self):
        a, _ = self.read()
        for invalid in (dict(a, close="NaN"), dict(a, high="99"), dict(a, volume="-1"),
                        dict(a, close_time="2026-10-30T08:59:59.999000+09:00")):
            with self.assertRaises(ValueError):
                join_daily_records([invalid], [], first=DAY, last=DAY)
