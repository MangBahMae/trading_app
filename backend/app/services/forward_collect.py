"""공개 일봉 자료를 격리된 새 연구 폴더에 수집한다. 주문/DB/캐시 접근 없음."""
import argparse
import csv
import hashlib
import io
import json
from datetime import date, datetime, timezone
from pathlib import Path
from urllib.request import urlopen

from app.services.forward_archive import DAY, MAX_BYTES, SOURCE, join_daily_records, read_daily_archive

FIELDS = ("open_time", "open", "high", "low", "close", "volume", "close_time")
MAX_HISTORY_BYTES = 8 * 1024 * 1024
MAX_ARCHIVE_DAYS = 366


def bounded_read(stream, limit):
    data = stream.read(limit + 1)
    if len(data) > limit:
        raise ValueError("input exceeds byte limit")
    return data


def local_reader(folder):
    def read(name):
        with (folder / name).open("rb") as stream:
            return bounded_read(stream, MAX_BYTES)
    return read


def public_reader(name):
    url = SOURCE + name
    with urlopen(url, timeout=15) as stream:
        if stream.geturl() != url:
            raise ValueError("unexpected archive redirect")
        return bounded_read(stream, MAX_BYTES)


def collect(history_path, last, as_of, output, *, reader, source_mode):
    """마지막 기존 날짜부터 다시 받아 겹침을 검증하고 원본/병합 CSV를 저장한다."""
    if source_mode not in ("local_import", "https_download"):
        raise ValueError("invalid source mode")
    if as_of.tzinfo is None or as_of.utcoffset() is None:
        raise ValueError("as_of must be timezone-aware")
    if last >= as_of.astimezone(timezone.utc).date():
        raise ValueError("requested day is not closed at cutoff")
    if output.exists() or output.is_symlink():
        raise FileExistsError(output)
    with history_path.open("rb") as stream:
        history_bytes = bounded_read(stream, MAX_HISTORY_BYTES)
    table = csv.DictReader(io.StringIO(history_bytes.decode("utf-8-sig")))
    if tuple(table.fieldnames or ()) != FIELDS:
        raise ValueError("unexpected history CSV columns")
    history = list(table)
    if not history or any(None in row or any(v is None for v in row.values()) for row in history):
        raise ValueError("invalid history CSV rows")
    first = datetime.fromisoformat(history[0]["open_time"]).date()
    overlap = datetime.fromisoformat(history[-1]["open_time"]).date()
    join_daily_records(history, [], first=first, last=overlap)
    days = (last - overlap).days + 1
    if not 2 <= days <= MAX_ARCHIVE_DAYS:
        raise ValueError("need overlap plus 1..365 new days")
    extension, entries, originals = [], [], {}
    for index in range(days):
        day = overlap + index * DAY
        name = f"BTCUSDT-1d-{day.isoformat()}.zip"
        payload, checksum = reader(name), reader(name + ".CHECKSUM")
        row, meta = read_daily_archive(payload, checksum.decode("utf-8"), day, as_of)
        extension.append(row)
        entries.append(dict(meta, source_mode=source_mode,
                            observed_at_utc=datetime.now(timezone.utc).isoformat(),
                            checksum_sha256=hashlib.sha256(checksum).hexdigest()))
        originals[name], originals[name + ".CHECKSUM"] = payload, checksum
    merged = join_daily_records(history, extension, first=first, last=last)
    # 통일된 시간 문자열로 pandas의 혼합 형식 파싱 문제를 방지한다.
    buffer = io.StringIO(newline="")
    writer = csv.DictWriter(buffer, fieldnames=FIELDS, lineterminator="\n")
    writer.writeheader()
    for row in merged:
        normalized = dict(row)
        for key in ("open_time", "close_time"):
            normalized[key] = datetime.fromisoformat(row[key]).strftime("%Y-%m-%dT%H:%M:%S.%f%z")
        writer.writerow(normalized)
    csv_bytes = buffer.getvalue().encode("utf-8")
    manifest = dict(schema="forward-collection-v1", evidence="input_integrity_only",
                    unused_data_status="unverified", source_mode=source_mode,
                    history_sha256=hashlib.sha256(history_bytes).hexdigest(),
                    merged_sha256=hashlib.sha256(csv_bytes).hexdigest(),
                    first=first.isoformat(), overlap=overlap.isoformat(), last=last.isoformat(),
                    new_days=days - 1, rows=len(merged), archives=entries)
    # 모든 입력 검사 후 새 디렉터리만 생성한다. manifest는 마지막에 기록한다.
    output.mkdir(exist_ok=False)
    raw = output / "raw"
    raw.mkdir()
    for name, content in originals.items():
        (raw / name).write_bytes(content)
    (output / "merged.csv").write_bytes(csv_bytes)
    (output / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--history", type=Path, required=True)
    parser.add_argument("--last", type=date.fromisoformat, required=True)
    parser.add_argument("--as-of", type=datetime.fromisoformat, required=True)
    parser.add_argument("--output", type=Path, required=True, help="존재하지 않는 새 폴더")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--archive-dir", type=Path)
    mode.add_argument("--download", action="store_true")
    args = parser.parse_args()
    if args.download and args.last >= datetime.now(timezone.utc).date():
        parser.error("download requires a UTC day already closed now")
    result = collect(args.history, args.last, args.as_of, args.output,
                     reader=public_reader if args.download else local_reader(args.archive_dir),
                     source_mode="https_download" if args.download else "local_import")
    print(json.dumps({key: value for key, value in result.items() if key != "archives"}, indent=2))


if __name__ == "__main__":
    main()
