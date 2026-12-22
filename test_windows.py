import csv
import io
import subprocess
import sys
import unittest
from decimal import Decimal
from pathlib import Path

from dispatch.manifest import PROPOSED, load
from dispatch.windows import ScheduleConflict, plan, promises, timetable, write_schedule

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "dispatch"


class WindowTest(unittest.TestCase):
    def setUp(self):
        with (DATA / "orders.csv").open(encoding="utf-8", newline="") as f:
            self.orders, _ = load(csv.DictReader(f))
        with (DATA / "windows.csv").open(encoding="utf-8", newline="") as f:
            self.data = list(csv.DictReader(f))
        self.windows = promises(self.data, self.orders)

    def test_late_trip_does_not_release_the_other_sheet(self):
        p = subprocess.run(
            [
                sys.executable,
                "-B",
                "-m",
                "dispatch.windows",
                "--check-only",
                "--trip",
                "B",
            ],
            capture_output=True,
            cwd=ROOT,
            timeout=10,
        )
        self.assertEqual(p.returncode, 1)
        self.assertEqual(p.stdout, b"")
        self.assertEqual(p.stderr, b"D-103 at 09:30, due by 09:00 (30 min late)\n")

    def test_published_schedule(self):
        result = plan(self.orders, PROPOSED, self.windows)
        csv_out = io.StringIO()
        write_schedule(result, csv_out)
        self.assertEqual(
            csv_out.getvalue().encode(), (DATA / "schedule.csv").read_bytes()
        )
        shipments = [row for row in result if row.shipment != "DEPOT"]
        self.assertCountEqual([r.shipment for r in shipments], self.orders)
        self.assertEqual(
            [r.shipment for r in shipments if r.trip == "A"],
            ["D-101", "D-103", "D-105"],
        )
        self.assertEqual(shipments[1].start, "08:40")
        returns = [row for row in result if row.shipment == "DEPOT"]
        self.assertEqual([r.trip_units for r in returns], [Decimal(18), Decimal(16)])
        self.assertEqual([(r.arrival, r.on_board) for r in returns], [("09:45", 0)] * 2)

    def test_early_arrival_wait_and_unloading(self):
        rows = plan(self.orders, PROPOSED, self.windows)
        csv_out = io.StringIO()
        write_schedule(rows, csv_out, "B")
        trip = list(csv.DictReader(io.StringIO(csv_out.getvalue())))
        self.assertEqual([i["shipment"] for i in trip], [*PROPOSED["B"], "DEPOT"])
        stop = next(row for row in rows if row.shipment == "D-106")
        self.assertEqual(
            (stop.arrival, stop.wait_min, stop.start, stop.leave),
            ("09:05", 10, "09:15", "09:20"),
        )

    def test_last_minute_is_inclusive_for_start(self):
        self.windows["D-103"] = (480, 570, 5)
        row = timetable(self.orders, PROPOSED, self.windows)[2]
        self.assertEqual((row.start, row.leave), ("09:30", "09:35"))
        self.windows["D-103"] = (480, 569, 5)
        with self.assertRaisesRegex(ScheduleConflict, "1 min late"):
            timetable(self.orders, PROPOSED, self.windows)

    def test_no_feasible_sequence_for_second_driver(self):
        self.windows["D-102"] = (480, 495, 5)
        with self.assertRaisesRegex(ValueError, "Trip B cannot meet"):
            plan(self.orders, PROPOSED, self.windows)

    def test_missing_duplicate_and_malformed_promises(self):
        for data in (self.data[:-1], self.data + [self.data[0]]):
            with self.assertRaises(ValueError):
                promises(data, self.orders)
        for change in (
            {"earliest": "08:31"},
            {"unload_min": None},
            {"latest": "24:00"},
            {"earliest": "08:60"},
            {"shipment": "D-999"},
            {"unload_min": "-1"},
        ):
            with self.subTest(change=change), self.assertRaises(ValueError):
                promises([dict(self.data[0], **change), *self.data[1:]], self.orders)

    def test_overload_and_duplicate_stop(self):
        with self.assertRaisesRegex(ValueError, "missing"):
            plan(self.orders, dict(PROPOSED, B=PROPOSED["A"]), self.windows)
        self.orders["D-102"] = ((-6, 0), 2)
        with self.assertRaisesRegex(ValueError, "capacity"):
            plan(self.orders, PROPOSED, self.windows)

    def test_skip_overnight_order_if_another_one_fits(self):
        windows = {k: (480, 1439, 5) for k in self.orders}
        windows["D-101"] = (1410, 1439, 5)
        rows = plan(self.orders, PROPOSED, windows)
        self.assertEqual(rows[2].shipment, "D-101")
        self.assertEqual(rows[3].arrival, "23:50")

    def test_equal_distance_uses_earlier_return(self):
        windows = {k: (480, 900, 5) for k in self.orders}
        windows["D-101"] = (600, 900, 5)
        rows = plan(self.orders, PROPOSED, windows)
        self.assertEqual(rows[2].shipment, "D-101")
        self.assertEqual(rows[3].arrival, "10:20")
