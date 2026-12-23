import csv
import io
import subprocess
import sys
import tempfile
import unittest
from collections import Counter
from pathlib import Path

from dispatch.packing import packing_rows
from dispatch.windows import HERE, sample_schedule


def run_cli(*args):
    return subprocess.run(
        [sys.executable, "-B", "-m", "dispatch.packing", *args],
        cwd=HERE.parent,
        check=False,
        capture_output=True,
        timeout=10,
    )


class PackingTest(unittest.TestCase):
    def setUp(self):
        self.source = (HERE / "items.csv").read_text(encoding="utf-8")
        self.schedule = sample_schedule()

    def test_public_sheet_matches_cli_and_stop_order(self):
        result = run_cli()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, (HERE / "packing.csv").read_bytes())
        rows = list(csv.DictReader(io.StringIO(result.stdout.decode())))
        sequence = dict.fromkeys(
            (r["trip"], r["shipment"], r["time"]) for r in rows if r["action"] == "DROP"
        )
        self.assertEqual(
            list(sequence),
            [(s.trip, s.shipment, s.start) for s in self.schedule if s.drop],
        )
        self.assertEqual(
            list(csv.DictReader(io.StringIO(run_cli("--trip", "A").stdout.decode()))),
            [r for r in rows if r["trip"] == "A"],
        )

    def test_items_in_reverse_order_balance_by_trip_and_product(self):
        header, *lines = self.source.splitlines()
        source = io.StringIO("\n".join([header, *reversed(lines)]))
        rows = packing_rows(self.schedule, source)
        self.assertEqual(rows, packing_rows(self.schedule, io.StringIO(self.source)))
        for trip, tea, coffee in [("A", 5, 3), ("B", 3, 5)]:
            left = Counter()
            for driver, action, shipment, _, item, n in rows:
                if driver != trip:
                    continue
                if action == "LOAD":
                    self.assertEqual(shipment, "DEPOT")
                    self.assertEqual(n, {"TEA": tea, "COFFEE": coffee}[item])
                    left[item] += n
                else:
                    left[item] -= n
                    self.assertGreaterEqual(left[item], 0)
            self.assertEqual(sum(left.values()), 0)

    def test_balanced_trip_total_can_hide_two_wrong_drops(self):
        # Keep eight crates on B, moving one crate of coffee to the wrong stop.
        changed = self.source.replace("D-104,COFFEE,2", "D-104,COFFEE,1").replace(
            "D-106,COFFEE,2", "D-106,COFFEE,3"
        )
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "wrong.csv"
            path.write_text(changed, encoding="utf-8-sig")
            result = run_cli("--items", str(path), "--trip", "A")
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stdout, b"")
        self.assertEqual(
            result.stderr, b"D-104: expected 4 crates, item rows total 3\n"
        )

    def test_bad_input(self):
        for bad in (
            self.source.replace("item,crates", "crates,item"),
            self.source.replace("D-105,TEA,1", "D-105,TEA"),
            self.source.replace("D-105,TEA,1", "D-105,TEA,1,"),
            self.source.replace("D-105,TEA,1", "D-999,TEA,1"),
            self.source.replace("D-105,TEA,1", "D-105,=A1,1"),
            self.source.replace("D-105,TEA,1", "D-105,TEA,1.5"),
            self.source.replace("D-101,TEA,3", "D-101,TEA,0"),
            self.source.replace("D-103,COFFEE,2", "D-103,TEA,2"),
            self.source.replace("D-105,TEA,1\n", ""),
        ):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                packing_rows(self.schedule, io.StringIO(bad))
