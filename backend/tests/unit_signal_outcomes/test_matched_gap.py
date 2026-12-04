import json
import unittest
from datetime import date, timedelta

from app.services.matched_gap import MatchedDay, matched_gap

START = date(2022, 1, 1)


def row(i, signal, hit, trend="up", volatility="low"):
    return MatchedDay(START + timedelta(days=i), trend, volatility, signal, hit)


def run(rows, last=119, **kwargs):
    return matched_gap(rows, START, START + timedelta(days=last), **kwargs)


class MatchedGapTest(unittest.TestCase):
    def test_weighted_by_signal_not_control_count(self):
        rows = [row(0, True, True), row(1, True, False), row(2, False, True),
                row(3, True, True, "down"), row(4, False, False, "down"),
                row(5, False, False, "down"), row(6, False, False, "down")]
        e = run(rows)["estimate"]
        self.assertEqual(e["signal_n"], 3)
        self.assertEqual(e["control_n"], 4)
        self.assertAlmostEqual(e["signal_hit_pct"], 200 / 3)
        self.assertAlmostEqual(e["control_hit_pct"], 200 / 3)
        self.assertEqual(e["gap_pp"], 0)

    def test_unknown_and_unsupported_excluded(self):
        result = run([row(0, True, True), row(1, False, False),
                      row(2, True, True, "unknown"), row(3, True, False, "down")])
        self.assertEqual(result["total_signal_n"], 3)
        self.assertEqual(result["unsupported_signal_n"], 2)
        self.assertEqual(result["estimate"]["gap_pp"], 100)

    def test_no_overlap_and_empty(self):
        for rows in ([], [row(0, True, True), row(1, False, True, "down")]):
            result = run(rows)
            self.assertIsNone(result["estimate"])
            self.assertTrue(all(i["status"] == "no_matched_strata" for i in result["intervals"]))

    def test_resample_both_groups_same_blocks(self):
        # 각 10일 블록 내부 두 그룹의 적중률이 동일하지만 블록 사이에서는 변한다.
        rows = [row(i + offset, offset == 0, i % 20 == 0)
                for i in range(0, 120, 10) for offset in (0, 1)]
        result = run(rows, block_lengths=(10,), repeats=100)
        interval = result["intervals"][0]
        self.assertEqual(interval["status"], "exploratory")
        self.assertEqual(interval["ci95_gap_pp"], [0, 0])
        self.assertEqual(interval["valid_repeats"], 100)

    def test_insufficient_informative_blocks(self):
        interval = run([row(0, True, True), row(1, False, False)])["intervals"][0]
        self.assertEqual(interval["status"], "insufficient_blocks")
        self.assertIsNone(interval["ci95_gap_pp"])

    def test_missing_stratum_replicates_not_silently_reweighted(self):
        rows = [row(i, True, True) for i in range(0, 60, 10)]
        rows += [row(i, False, True) for i in range(60, 120, 10)]
        # 희소한 다른 층의 비교군이 없는 재표집은 폐기된다.
        rows += [row(1, True, True, "down"), row(61, False, False, "down")]
        interval = run(rows, block_lengths=(10,), repeats=200)["intervals"][0]
        self.assertLess(interval["valid_repeats"], 180)
        self.assertEqual(interval["status"], "insufficient_valid_repeats")
        self.assertIsNone(interval["ci95_gap_pp"])

    def test_reproducible_order_and_serialization(self):
        rows = [row(i, i % 3 == 0, i % 4 == 0) for i in range(120)]
        a = run(rows, block_lengths=(10, 20), repeats=100)
        b = run(reversed(rows), block_lengths=(10, 20), repeats=100)
        self.assertEqual(a, b)
        json.dumps(a, allow_nan=False)
        self.assertEqual(len(a["intervals"]), 2)

    def test_reject_duplicate_and_bad_dates_or_settings(self):
        for rows, kwargs in (([row(0, True, True), row(0, False, False)], {}),
                             ([row(120, True, True)], {}), ([], {"block_lengths": (0,)}),
                             ([], {"repeats": 0}), ([row(0, True, 1)], {})):
            with self.assertRaises(ValueError):
                run(rows, **kwargs)


if __name__ == "__main__":
    unittest.main()
