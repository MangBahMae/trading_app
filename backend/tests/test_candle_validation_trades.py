"""일봉 모의 체결의 시점·우선순위·비용 분모·분할을 고정하는 합성 회귀 검사."""
import unittest
from datetime import date, timedelta

from app.services.candle_validation_trades import build_trade_report
from app.services.signal_outcomes import DailyBar

FIRST = date(2024, 1, 1)


def day(i):
    return FIRST + timedelta(days=i)


def report(signals, quotes=None, missing=(), length=50):
    quotes = quotes or {}
    bars = [
        DailyBar(day(i), *quotes.get(i, (100, 101, 99, 100)))
        for i in range(length) if i not in missing
    ]
    return build_trade_report(bars, [(day(i), side) for i, side in signals])


class TradeEvaluationTest(unittest.TestCase):
    def test_entry_is_next_open_and_double_touch_is_stop_first(self):
        result = report([(1, "long")], {
            1: (300, 450, 120, 320), 2: (200, 220, 188, 205),
        })["trades"][0]
        self.assertEqual(result["entry_open"], 200)
        self.assertEqual(result["entry_day"], day(2).isoformat())
        self.assertEqual(result["reason"], "both_stop_first")
        self.assertEqual(result["bars_held"], 1)
        self.assertAlmostEqual(result["gross_return_pct"], -2)
        entry_fill = 200 * 1.0005
        exit_fill = 196 * 0.9995
        net_return = (exit_fill - entry_fill - (entry_fill + exit_fill) * 0.0005) / 200
        self.assertAlmostEqual(result["net_return_pct"], net_return * 100)

    def test_short_costs_use_sell_entry_buy_exit_and_gross_denominator(self):
        result = report([(1, "short")], {2: (100, 101, 96, 98)})["trades"][0]
        self.assertEqual(result["reason"], "take_profit")
        self.assertAlmostEqual(result["gross_return_pct"], 4)
        entry = 100 * 0.9995
        exit_fill = 96 * 1.0005
        self.assertAlmostEqual(result["net_return_pct"], entry - exit_fill - (entry + exit_fill) * 0.0005)

    def test_open_precedes_intrabar_extremes_and_gap_can_exceed_stop(self):
        for side, quote, reason, gross in (
            ("long", (90, 106, 87, 101), "stop_gap", -10),
            ("short", (110, 112, 94, 101), "stop_gap", -10),
            ("long", (110, 112, 94, 101), "target_gap", 10),
            ("short", (90, 106, 87, 101), "target_gap", 10),
        ):
            with self.subTest(side=side, quote=quote):
                row = report([(1, side)], {3: quote})["trades"][0]
                self.assertEqual(row["bars_held"], 2)
                self.assertEqual(row["reason"], reason)
                self.assertEqual(row["gross_return_pct"], gross)

    def test_tenth_close_and_net_win_denominator(self):
        result = report([(0, "long"), (10, "short"), (49, "long")], {
            10: (100, 101, 99, 100.1), 11: (100, 101, 95, 98),
        })
        timed, won, pending = result["trades"]
        self.assertEqual((timed["reason"], timed["bars_held"]), ("time_limit", 10))
        self.assertGreater(timed["gross_return_pct"], 0)
        self.assertLess(timed["net_return_pct"], 0)
        self.assertEqual(won["reason"], "take_profit")
        self.assertIsNone(pending["net_return_pct"])
        totals = result["segments"][0]
        self.assertEqual((totals["signals"], totals["closed"], totals["wins"], totals["losses"]), (3, 2, 1, 1))
        self.assertEqual(totals["net_win_rate_pct"], 50)
        self.assertEqual(totals["by_direction"]["short"]["net_win_rate_pct"], 100)

    def test_conflicts_count_both_even_while_holding_and_exit_day_reopens(self):
        result = report([(0, "long"), (1, "short"), (4, "short"), (4, "long"), (10, "short")])
        self.assertEqual([r["status"] for r in result["trades"]], [
            "closed", "skipped_overlap", "skipped_conflict", "skipped_conflict", "closed",
        ])
        self.assertEqual(result["trades"][-1]["entry_day"], day(11).isoformat())

    def test_purges_before_seeing_later_prices_and_does_not_carry_across_split(self):
        # 35번째 인덱스가 뒤 구간 시작. 24일 신호 만기는 34일, 25일 신호는 35일.
        signals = [(24, "long"), (25, "long"), (34, "long"), (34, "short"), (35, "short")]
        result = report(signals, {26: (100, 106, 95, 101)})
        self.assertEqual(result["split_day"], day(35).isoformat())
        rows = result["trades"]
        self.assertEqual([r["status"] for r in rows], [
            "closed", "excluded_boundary", "excluded_boundary", "excluded_boundary", "closed",
        ])
        self.assertIsNone(rows[1]["entry_day"])
        self.assertEqual(result["segments"][1]["end_day"], day(34).isoformat())
        changed = report(signals, {26: (100, 106, 95, 101), 35: (500, 515, 490, 500)})
        self.assertEqual(result["segments"][1], changed["segments"][1])

    def test_missing_and_unclosed_holdings_produce_no_return(self):
        result = report([(0, "short"), (4, "long"), (47, "short")], missing=[3])
        missing, overlap, pending = result["trades"]
        self.assertEqual(missing["status"], "missing_data")
        self.assertEqual(overlap["status"], "skipped_overlap")
        self.assertEqual(pending["status"], "pending")
        self.assertEqual(pending["entry_day"], day(48).isoformat())
        self.assertIsNone(missing["exit_day"])
        self.assertIsNone(pending["net_return_pct"])
        self.assertIsNone(result["segments"][0]["net_win_rate_pct"])

    def test_early_exit_near_end_is_complete(self):
        result = report([(48, "short"), (49, "long")], {49: (100, 104, 95, 96)})
        closed, pending = result["trades"]
        self.assertEqual((closed["reason"], closed["status"]), ("both_stop_first", "closed"))
        self.assertEqual(pending["status"], "pending")
        self.assertEqual(result["segments"][0]["closed"], 1)

    def test_missing_day_after_exit_cannot_change_closed_result(self):
        signals = [(0, "long")]
        quotes = {1: (100, 106, 99, 102)}
        self.assertEqual(report(signals, quotes)["trades"], report(signals, quotes, missing=[2])["trades"])

    def test_each_input_signal_is_accounted_for_and_empty_rates_are_null(self):
        result = report([(0, "long"), (0, "long"), (48, "short"), (48, "long"), (49, "short")])
        for group in result["segments"]:
            self.assertEqual(group["signals"], sum(group[k] for k in (
                "closed", "skipped_overlap", "skipped_conflict", "excluded_boundary", "pending", "missing_data",
            )))
        self.assertIsNone(result["segments"][2]["mean_net_return_pct"])
