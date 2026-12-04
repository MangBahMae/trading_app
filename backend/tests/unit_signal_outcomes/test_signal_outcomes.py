"""시세/DB/기존 conftest 없이 실행 가능한 합성 단위 검사."""
import json
import unittest
from datetime import date, datetime, timedelta, timezone
from app.services.signal_outcomes import DailyBar, OutcomePolicy, measure_daily_signal

DAY = date(2024, 1, 1)


def bar(offset=0, o=100, h=110, l=90, c=100):
    return DailyBar(DAY + timedelta(days=offset), o, h, l, c)


class TestSignalOutcomes(unittest.TestCase):
    def run_case(self, bars, direction="long", horizons=(1,), band=1, now=None):
        return measure_daily_signal(
            bars, signal_day=DAY, direction=direction,
            as_of=now or datetime(2024, 2, 1, tzinfo=timezone.utc),
            policy=OutcomePolicy(band, horizons),
        )

    def test_long_endpoint_and_excursions(self):
        m = self.run_case([bar(), bar(1, 100, 112, 97, 110)])["outcomes"][0]["metrics"]
        self.assertEqual(m["directional_endpoint"], "favorable_endpoint")
        self.assertAlmostEqual(m["max_favorable_pct"], 12)
        self.assertAlmostEqual(m["max_adverse_pct"], 3)

    def test_short_endpoint_and_excursions(self):
        m = self.run_case([bar(), bar(1, 100, 103, 88, 90)], direction="short")["outcomes"][0]["metrics"]
        self.assertEqual(m["directional_endpoint"], "favorable_endpoint")
        self.assertAlmostEqual(m["max_favorable_pct"], 12)
        self.assertAlmostEqual(m["max_adverse_pct"], 3)

    def test_short_that_keeps_rising_is_adverse(self):
        m = self.run_case([bar(), bar(1, 100, 110, 99, 109)], direction="short")["outcomes"][0]["metrics"]
        self.assertEqual(m["directional_endpoint"], "adverse_endpoint")

    def test_signal_candle_extremes_are_not_future_performance(self):
        a = self.run_case([bar(h=1000, l=1), bar(1)])
        b = self.run_case([bar(), bar(1)])
        self.assertEqual(a, b)

    def test_signal_close_and_next_open_are_distinct(self):
        m = self.run_case([bar(c=100), bar(1, 110, 112, 99, 100)])["outcomes"][0]["metrics"]
        self.assertAlmostEqual(m["signal_close_to_end_pct"], 0)
        self.assertAlmostEqual(m["next_open_to_end_pct"], -100 / 11)

    def test_flat_endpoint_is_not_a_flat_path(self):
        m = self.run_case([bar(), bar(1, 100, 120, 80, 100)])["outcomes"][0]["metrics"]
        self.assertEqual(m["endpoint_move"], "neutral_endpoint")
        self.assertFalse(m["whole_path_inside_band"])

    def test_band_boundary_is_inclusive(self):
        m = self.run_case([bar(), bar(1, 100, 101, 99, 101)])["outcomes"][0]["metrics"]
        self.assertEqual(m["endpoint_move"], "neutral_endpoint")
        self.assertTrue(m["whole_path_inside_band"])

    def test_only_mature_horizons_are_measured(self):
        result = self.run_case([bar(i) for i in range(12)], horizons=(1, 3, 5, 10),
                               now=datetime(2024, 1, 5, tzinfo=timezone.utc))
        self.assertEqual([r["status"] for r in result["outcomes"]], ["complete", "complete", "pending", "pending"])
        self.assertIsNone(result["outcomes"][-1]["metrics"])

    def test_missing_day_is_not_replaced_by_later_bar(self):
        r = self.run_case([bar(), bar(2), bar(3)], horizons=(1, 3))["outcomes"]
        self.assertEqual([x["status"] for x in r], ["missing_data", "missing_data"])
        self.assertEqual(r[0]["missing_closed_days"], ["2024-01-02"])
        self.assertIsNone(r[1]["metrics"])

    def test_future_append_does_not_change_completed_outcomes(self):
        self.assertEqual(self.run_case([bar(), bar(1)]), self.run_case([bar(), bar(1), bar(2, c=109)]))

    def test_unclosed_future_values_do_not_affect_outcome(self):
        now = datetime(2024, 1, 2, 12, tzinfo=timezone.utc)
        self.assertEqual(self.run_case([bar(), bar(1)], now=now),
                         self.run_case([bar(), bar(1, h=1000, l=1)], now=now))

    def test_signal_must_be_closed(self):
        with self.assertRaises(ValueError):
            self.run_case([bar()], now=datetime(2024, 1, 1, 23, tzinfo=timezone.utc))

    def test_aware_timezones_are_normalized(self):
        utc = datetime(2024, 1, 3, tzinfo=timezone.utc)
        kst = utc.astimezone(timezone(timedelta(hours=9)))
        self.assertEqual(self.run_case([bar(), bar(1)], now=utc), self.run_case([bar(), bar(1)], now=kst))

    def test_naive_time_rejected(self):
        with self.assertRaises(ValueError):
            self.run_case([bar()], now=datetime(2024, 1, 3))

    def test_duplicate_and_unsorted_dates_rejected(self):
        for bars in ([bar(), bar()], [bar(1), bar()]):
            with self.subTest(bars=bars), self.assertRaises(ValueError):
                self.run_case(bars)

    def test_invalid_ohlc_rejected(self):
        for kwargs in ({"h": 95}, {"l": 101}, {"o": 0}, {"c": float("nan")}, {"h": float("inf")}, {"c": True}):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                bar(**kwargs)

    def test_invalid_policy_rejected(self):
        for band, horizons in ((-1, (1,)), (100, (1,)), (float("nan"), (1,)), (1, ()), (1, (0,)), (1, (1, 1)), (1, (3, 1)), (1, (True,))):
            with self.subTest(band=band, horizons=horizons), self.assertRaises(ValueError):
                OutcomePolicy(band, horizons)

    def test_no_signal_bar_or_direction_rejected(self):
        with self.assertRaises(ValueError):
            self.run_case([bar(1)])
        with self.assertRaises(ValueError):
            self.run_case([bar()], direction="buy")

    def test_output_is_json_serializable_and_not_win_rate(self):
        data = self.run_case([bar(), bar(1)])
        json.dumps(data, allow_nan=False)
        self.assertNotIn("win_rate", data)
        self.assertEqual(data["evaluation_kind"], "price_observation_not_trading_performance")


if __name__ == "__main__":
    unittest.main()
