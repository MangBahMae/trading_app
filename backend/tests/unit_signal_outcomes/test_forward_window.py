"""합성 기간 경계 검사. 실제 #19 엔진 통합 검사와 별개다."""
import unittest
from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace

import pandas as pd

from app.services.forward_window import prepare_window, evaluate_trades

D = date(2026, 1, 1)
DAY = timedelta(days=1)


def frame(n=35):
    opens = pd.date_range(D, periods=n, tz="UTC")
    return pd.DataFrame(dict(open_time=opens, close_time=opens + pd.Timedelta(days=1, milliseconds=-1)))


def cutoff(i):
    return datetime.combine(D+i*DAY, datetime.min.time(), timezone.utc)


class BoundaryTests(unittest.TestCase):
    def test_warmup_evaluation_and_followup(self):
        result, first, last = prepare_window(frame(), D+10*DAY, D+15*DAY, cutoff(35))
        self.assertEqual((len(result), first, last), (26, 10, 15))

    def test_unclosed_and_unobserved_days_excluded(self):
        result, first, last = prepare_window(frame(), D+10*DAY, D+15*DAY, cutoff(13))
        self.assertEqual((len(result), first, last), (13, 10, 12))

    def test_missing_closed_followup_rejected(self):
        with self.assertRaises(ValueError):
            prepare_window(frame(24), D+10*DAY, D+15*DAY, cutoff(26))

    def test_insufficient_warmup_rejected(self):
        with self.assertRaises(ValueError):
            prepare_window(frame(), D+9*DAY, D+15*DAY, cutoff(26))

    def test_duplicate_or_bad_close_rejected(self):
        f = frame()
        with self.assertRaises(ValueError):
            prepare_window(pd.concat([f.iloc[:12], f.iloc[11:]]), D+10*DAY, D+15*DAY, cutoff(26))
        f.loc[12, "close_time"] = f.loc[12, "open_time"]
        with self.assertRaises(ValueError):
            prepare_window(f, D+10*DAY, D+15*DAY, cutoff(26))

    def test_nat_open_rejected_even_outside_evaluation(self):
        f = frame()
        f.loc[34, "open_time"] = pd.NaT
        with self.assertRaisesRegex(ValueError, "시작 시각"):
            prepare_window(f, D+10*DAY, D+15*DAY, cutoff(26))

    def test_no_closed_evaluation_or_naive_cutoff_rejected(self):
        for as_of in (cutoff(10), cutoff(20).replace(tzinfo=None)):
            with self.assertRaises(ValueError):
                prepare_window(frame(), D+10*DAY, D+15*DAY, as_of)

    def test_trade_boundary_delegation_and_conflicts(self):
        bars = [SimpleNamespace(day=D+i*DAY) for i in range(20)]
        long = SimpleNamespace(direction="long")
        short = SimpleNamespace(direction="short")
        calls = []

        def simulate(row, day, by_day, last):
            calls.append((day, last))
            row["status"] = "closed"
            return day+2*DAY

        engine = SimpleNamespace(METHOD_VERSION="synthetic", _simulate=simulate,
                                 _summary=lambda name, dates, rows: len(rows))
        report = evaluate_trades(bars, {9:[long], 10:[long], 11:[long], 12:[short],
                                        13:[long, short], 14:[short], 15:[long]}, 10, 14, engine)
        self.assertEqual([r["status"] for r in report["trades"]],
                         ["closed", "skipped_overlap", "closed", "skipped_conflict", "skipped_conflict", "closed"])
        self.assertEqual(calls, [(D+i*DAY, D+19*DAY) for i in (10, 12, 14)])

    def test_duplicate_same_side_rejected(self):
        bars = [SimpleNamespace(day=D+i*DAY) for i in range(20)]
        long = SimpleNamespace(direction="long")
        with self.assertRaises(ValueError):
            evaluate_trades(bars, {10:[long, long]}, 10, 14, None)


if __name__ == "__main__":
    unittest.main()
