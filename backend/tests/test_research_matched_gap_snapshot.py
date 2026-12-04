"""두 Draft PR의 고정 스냅샷을 합친 연구 사본에서만 실행하는 검증."""
import json
import runpy
from pathlib import Path

from app.services import candle_validation


def test_matched_gap_on_real_fixed_sample(capsys):
    root = Path(__file__).resolve().parents[2]
    build_report = runpy.run_path(str(root / "research/candle_matched_gap.py"))["build_report"]
    report = build_report(candle_validation)
    assert report["dataset"]["bars"] == 1762
    assert len(report["rows"]) == 8
    assert report["evidence"] == "exploratory_development_sample_not_causal_or_out_of_sample"
    summary = []
    for row in report["rows"]:
        assert row["estimate"] is not None
        assert [v["block_days"] for v in row["intervals"]] == [15, 30, 60]
        assert all(0 <= v["valid_repeats"] <= 2000 for v in row["intervals"])
        summary.append(dict(direction=row["direction"], horizon=row["horizon"],
                            estimate=row["estimate"], intervals=row["intervals"]))
    with capsys.disabled():
        print("\nCCX_MATCHED_GAP_RESULT=" + json.dumps(summary, allow_nan=False), flush=True)
