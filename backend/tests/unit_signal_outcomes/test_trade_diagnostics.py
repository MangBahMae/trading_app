import copy
import unittest

from app.services.trade_diagnostics import build_diagnostics


def row(day, side, quote, segment="early"):
    sign = 1 if side == "long" else -1
    a, b = 100*(1+sign*.0005), quote*(1-sign*.0005)
    return dict(status="closed", direction=side, segment=segment, entry_open=100,
                exit_quote=quote, entry_day=f"2024-01-{day:02d}", exit_day=f"2024-01-{day:02d}",
                net_return_pct=sign*(b-a)-(a+b)*.0005)


def report(*rows):
    return dict(method_version="fixed-daily-trades-v1",
                policy=dict(fee_pct_per_side=.05, slippage_pct_per_side=.05), trades=list(rows))


class DiagnosticsTest(unittest.TestCase):
    def test_ordered_drawdown_profit_factor_and_streak(self):
        data = report(row(4,"long",98), row(1,"long",104), row(2,"short",102), row(5,"short",96,"late"))
        result = build_diagnostics(data)["segments"][0]["scenarios"][0]
        self.assertEqual(result["realized_drawdown_points"], 4)
        self.assertEqual(result["profit_factor"], 2)
        self.assertEqual(result["max_consecutive_losses"], 2)
        self.assertEqual(result["cumulative_net_points"], 4)

    def test_costs_change_small_win_and_not_paths(self):
        data = report(row(1,"long",100.1), row(2,"short",99.9))
        saved = copy.deepcopy(data)
        scenarios = build_diagnostics(data)["segments"][0]["scenarios"]
        self.assertEqual([x["wins"] for x in scenarios], [2,0,0])
        self.assertEqual([x["closed"] for x in scenarios], [2,2,2])
        self.assertGreater(scenarios[1]["mean_net_pct"], scenarios[2]["mean_net_pct"])
        self.assertEqual(data,saved)

    def test_pending_empty_and_no_losses(self):
        result = build_diagnostics(report(row(1,"long",104),dict(status="pending")))
        self.assertEqual(result["excluded_nonclosed"],1)
        self.assertIsNone(result["segments"][0]["scenarios"][1]["profit_factor"])
        self.assertEqual(result["segments"][0]["scenarios"][1]["profit_factor_status"],"no_losses")
        self.assertIsNone(result["segments"][2]["scenarios"][1]["mean_net_pct"])
        self.assertIsNone(result["segments"][2]["scenarios"][1]["realized_drawdown_points"])

    def test_first_loss_drawdown_starts_at_zero(self):
        result = build_diagnostics(report(row(1,"long",98)))["segments"][0]["scenarios"][0]
        self.assertEqual(result["realized_drawdown_points"],2)
        self.assertEqual(result["profit_factor"],0)

    def test_overlap_and_mismatch_rejected(self):
        with self.assertRaises(ValueError):
            build_diagnostics(report(row(1,"long",104),row(1,"short",96)))
        invalid = row(1,"short",96)
        invalid["net_return_pct"] = 999
        with self.assertRaises(ValueError):
            build_diagnostics(report(invalid))

    def test_breakeven_and_bad_version(self):
        result = build_diagnostics(report(row(1,"long",100)))["segments"][0]["scenarios"][0]
        self.assertEqual(result["breakeven"],1)
        self.assertEqual(result["profit_factor_status"],"no_nonzero_trades")
        data = report()
        data["method_version"] = "unknown"
        with self.assertRaises(ValueError):
            build_diagnostics(data)
