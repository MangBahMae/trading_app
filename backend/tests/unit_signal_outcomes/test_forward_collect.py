import csv
import hashlib
import io
import json
import tempfile
import unittest
from datetime import date, datetime, timezone
from pathlib import Path
from zipfile import ZipFile

from app.services.forward_collect import FIELDS, bounded_read, collect, local_reader


class CollectTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.history = self.root / "history.csv"
        self.output = self.root / "out"
        self.raw = self.root / "raw"
        self.raw.mkdir()
        with self.history.open("w", newline="") as f:
            w = csv.writer(f)
            w.writerow(FIELDS)
            w.writerow(["2026-10-28T00:00:00.000000+0000",100,110,90,105,42,
                        "2026-10-28T23:59:59.999000+0000"])
        for day in (28, 29):
            self.make(day)

    def make(self, day, close=105):
        stamp = (date(2026,10,day) - date(1970,1,1)).days * 86400 * 1000000
        name = f"BTCUSDT-1d-2026-10-{day}.zip"
        buf = io.BytesIO()
        with ZipFile(buf,"w") as z:
            z.writestr(name[:-4]+".csv",f"{stamp},100,110,90,{close},42,{stamp+86400000000-1},0,1,0,0,0\n")
        data = buf.getvalue()
        (self.raw/name).write_bytes(data)
        (self.raw/(name+".CHECKSUM")).write_text(hashlib.sha256(data).hexdigest()+"  "+name)

    def run_collect(self, last=date(2026,10,29), cutoff=datetime(2026,10,30,tzinfo=timezone.utc)):
        return collect(self.history,last,cutoff,self.output,reader=local_reader(self.raw),source_mode="local_import")

    def test_success(self):
        original = self.history.read_bytes()
        manifest = self.run_collect()
        self.assertEqual(manifest["new_days"],1)
        self.assertEqual(manifest["rows"],2)
        self.assertEqual(manifest["unused_data_status"],"unverified")
        self.assertEqual(manifest["source_mode"],"local_import")
        self.assertEqual(json.loads((self.output/"manifest.json").read_text()),manifest)
        self.assertEqual(hashlib.sha256((self.output/"merged.csv").read_bytes()).hexdigest(),manifest["merged_sha256"])
        self.assertEqual(len(list((self.output/"raw").iterdir())),4)
        self.assertEqual(self.history.read_bytes(),original)
        with (self.output/"merged.csv").open() as f:
            self.assertEqual(list(csv.DictReader(f))[-1]["open_time"],"2026-10-29T00:00:00.000000+0000")

    def test_overlap_disagreement(self):
        self.make(28,106)
        with self.assertRaisesRegex(ValueError,"overlap mismatch"):
            self.run_collect()
        self.assertFalse(self.output.exists())

    def test_missing_file(self):
        (self.raw/"BTCUSDT-1d-2026-10-29.zip").unlink()
        with self.assertRaises(FileNotFoundError):
            self.run_collect()
        self.assertFalse(self.output.exists())

    def test_no_overwrite(self):
        self.output.mkdir()
        marker = self.output/"keep"
        marker.write_text("keep")
        with self.assertRaises(FileExistsError):
            self.run_collect()
        self.assertEqual(marker.read_text(),"keep")

    def test_unclosed_and_no_new(self):
        for last in (date(2026,10,28),date(2026,10,30)):
            with self.assertRaises(ValueError):
                self.run_collect(last)
        self.assertFalse(self.output.exists())

    def test_byte_limit(self):
        with self.assertRaises(ValueError):
            bounded_read(io.BytesIO(b"123"),2)


if __name__ == "__main__":
    unittest.main()
