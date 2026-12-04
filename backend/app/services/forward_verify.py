"""격리 수집 자료의 원본 재생 검증 및 동결 평가 CLI. 주문/DB/캐시 접근 없음."""
import argparse
import hashlib
import io
import json
import tempfile
from datetime import date, datetime, timedelta
from pathlib import Path

from app.services.forward_collect import MAX_ARCHIVE_DAYS, MAX_HISTORY_BYTES, bounded_read, collect, local_reader

MAX_MANIFEST_BYTES = 1024 * 1024
VERSION = "forward-verified-input-v1"


def _read(path, limit):
    with path.open("rb") as stream:
        return bounded_read(stream, limit)


def _sha(data):
    return hashlib.sha256(data).hexdigest()


def _no_duplicate_keys(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate manifest key")
        result[key] = value
    return result


def _utc(value):
    parsed = datetime.fromisoformat(value)
    if parsed.utcoffset() != timedelta(0):
        raise ValueError("manifest timestamps must be UTC")
    return parsed


def _without_observed_at(manifest):
    # 수집 관찰 시각은 원본에서 재구성할 수 없다. 형식만 검사하며 인증하지 않는다.
    result = dict(manifest)
    result["archives"] = [
        {k: v for k, v in item.items() if k != "observed_at_utc"}
        for item in manifest["archives"]
    ]
    return result


def verify_collection(history, folder):
    """입력 해시만 믿지 않고 원본 ZIP과 기존 이력에서 병합 CSV를 재생한다.

    원본/수집 폴더에는 쓰지 않는다. 수집 출처·시각·미사용 여부를 인증하지 않는다.
    """
    manifest_bytes = _read(folder / "manifest.json", MAX_MANIFEST_BYTES)
    manifest = json.loads(manifest_bytes, object_pairs_hook=_no_duplicate_keys)
    if not isinstance(manifest, dict) or manifest.get("schema") != "forward-collection-v1":
        raise ValueError("unsupported collection manifest")
    if manifest.get("unused_data_status") != "unverified":
        raise ValueError("collection cannot certify unused data")
    entries = manifest.get("archives")
    if not isinstance(entries, list) or not 2 <= len(entries) <= MAX_ARCHIVE_DAYS:
        raise ValueError("invalid archive count")
    if not all(isinstance(item, dict) for item in entries):
        raise ValueError("invalid archive metadata")
    as_of = _utc(entries[0]["as_of_utc"])
    for item in entries:
        if _utc(item["as_of_utc"]) != as_of:
            raise ValueError("inconsistent collection cutoff")
        _utc(item["observed_at_utc"])
    history_bytes = _read(history, MAX_HISTORY_BYTES)
    merged_bytes = _read(folder / "merged.csv", MAX_HISTORY_BYTES)
    if _sha(history_bytes) != manifest.get("history_sha256"):
        raise ValueError("history SHA-256 mismatch")
    if _sha(merged_bytes) != manifest.get("merged_sha256"):
        raise ValueError("merged SHA-256 mismatch")
    # 원본 파일명을 manifest에서 직접 받지 않고 기존 이력과 마지막 일자로 생성한다.
    # 기존 collect의 ZIP, CHECKSUM, OHLCV, 겹침 및 연속성 규칙을 그대로 사용한다.
    with tempfile.TemporaryDirectory(prefix="ccx-verify-") as temp:
        root = Path(temp)
        snapshot = root / "history.csv"
        snapshot.write_bytes(history_bytes)
        rebuilt = root / "rebuilt"
        replay = collect(snapshot, date.fromisoformat(manifest["last"]), as_of, rebuilt,
                         reader=local_reader(folder / "raw"), source_mode=manifest["source_mode"])
        if _without_observed_at(replay) != _without_observed_at(manifest):
            raise ValueError("manifest metadata differs from reconstructed collection")
        if _read(rebuilt / "merged.csv", MAX_HISTORY_BYTES) != merged_bytes:
            raise ValueError("merged CSV differs from original archive replay")
    return merged_bytes, manifest, {
        "version": VERSION, "manifest_sha256": _sha(manifest_bytes),
        "history_sha256": _sha(history_bytes), "merged_sha256": _sha(merged_bytes),
        "as_of_utc": as_of.isoformat(), "source_mode": manifest["source_mode"],
        "unused_data_status": "unverified", "evidence": "local_replay_integrity_only",
    }


def evaluate_verified(history, folder, start, end):
    """#19 평가기와 함께 있는 격리 사본에서만 실행한다. 기존 탐색일의 재평가 금지."""
    if type(start) is not date or type(end) is not date or start > end:
        raise ValueError("invalid evaluation dates")
    data, manifest, evidence = verify_collection(history, folder)
    if start <= date.fromisoformat(manifest["overlap"]):
        raise ValueError("evaluation must start after the historical overlap")
    from app.services import candle_validation as cv
    from app.services import candle_validation_trades as ct
    from app.services.forward_window import evaluate_window
    import pandas as pd

    # 기존 고정 전체 이력을 사용했는지 확인한다. 별도 임의 데이터로 워밍업하지 않는다.
    if (manifest["first"] != "2022-01-01" or manifest["overlap"] != "2026-10-28"
            or evidence["history_sha256"] != _sha(_read(cv.FIXTURE, MAX_HISTORY_BYTES))):
        raise ValueError("expected exact frozen historical fixture")
    if (cv.POLICY.neutral_band_pct != 1.0 or cv.POLICY.horizons != (1, 3, 5, 10)
            or cv.CONTEXT_BARS != 10 or cv.VOLATILITY_CUT_PCT != 3.0
            or (ct.METHOD_VERSION, ct.STOP_PCT, ct.TARGET_PCT, ct.MAX_BARS,
                ct.FEE_PCT_PER_SIDE, ct.SLIPPAGE_PCT_PER_SIDE)
            != ("fixed-daily-trades-v1", 2.0, 4.0, 10, 0.05, 0.05)):
        raise ValueError("frozen evaluation contract mismatch")
    frame = pd.read_csv(io.BytesIO(data), parse_dates=["open_time", "close_time"])
    report = evaluate_window(frame, start, end, _utc(evidence["as_of_utc"]))
    report["verified_input"] = evidence
    report["evidence"] = "verified_input_window_research_unused_status_unverified"
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--history", type=Path, required=True)
    parser.add_argument("--collection", type=Path, required=True)
    parser.add_argument("--start", type=date.fromisoformat)
    parser.add_argument("--end", type=date.fromisoformat)
    parser.add_argument("--report", type=Path, help="새 JSON 경로; 기존 파일 덮어쓰기 금지")
    args = parser.parse_args()
    options = (args.start, args.end, args.report)
    if any(x is not None for x in options):
        if not all(x is not None for x in options):
            parser.error("evaluation requires --start, --end and --report together")
        result = evaluate_verified(args.history, args.collection, args.start, args.end)
        payload = json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
        with args.report.open("x", encoding="utf-8") as stream:
            stream.write(payload)
        print(args.report)
    else:
        _, _, evidence = verify_collection(args.history, args.collection)
        print(json.dumps(evidence, indent=2))


if __name__ == "__main__":
    main()
