import csv
import io
import unittest
from decimal import Decimal
from pathlib import Path

from dispatch.manifest import PROPOSED, check, load, write_csv

HERE = Path(__file__).resolve().parent / "dispatch"


class DispatchTest(unittest.TestCase):
    def setUp(self):
        with (HERE / "orders.csv").open(encoding="utf-8", newline="") as f:
            self.source = list(csv.DictReader(f))
        self.orders, self.original = load(self.source)

    def test_same_six_deliveries_both_depot_legs_counted(self):
        for plan, length in ((self.original, "53.70"), (PROPOSED, "32.00")):
            rows = check(self.orders, plan)
            self.assertEqual(sum(r[5] for r in rows), Decimal(length))
            self.assertCountEqual([r[2] for r in rows if r[2] != "DEPOT"], self.orders)
            for trip in ("A", "B"):
                run = [r for r in rows if r[0] == trip]
                self.assertEqual([r[1] for r in run], [0, 1, 2, 3, 4])
                self.assertEqual([r[4] for r in run], [8, 4, 3, 0, 0])
                self.assertEqual(run[0][2], "DEPOT")
                self.assertEqual(run[-1][2], "DEPOT")
                self.assertEqual(run[-1][5], 5)
                self.assertEqual(run[-1][6], Decimal(length) / 2)

    def test_sheet_matches_published_example(self):
        dest = io.StringIO()
        write_csv(check(self.orders, PROPOSED), dest)
        self.assertEqual(dest.getvalue().encode(), (HERE / "dispatch.csv").read_bytes())

    def test_one_trip_in_visit_order(self):
        dest = io.StringIO()
        write_csv(check(self.orders, PROPOSED), dest, "B")
        rows = list(csv.DictReader(io.StringIO(dest.getvalue())))
        self.assertEqual({r["trip"] for r in rows}, {"B"})
        self.assertEqual(
            [r["shipment"] for r in rows],
            ["DEPOT", "D-104", "D-102", "D-106", "DEPOT"],
        )

    def test_skipped_repeat_and_unknown(self):
        for extra in ([], ["D-101"], ["D-888"]):
            trips = dict(PROPOSED, A=PROPOSED["A"][:2] + extra)
            with (
                self.subTest(extra=extra),
                self.assertRaisesRegex(ValueError, "missing"),
            ):
                check(self.orders, trips)

    def test_overload_on_the_other_trip(self):
        self.orders["D-102"] = ((-6, 0), 2)
        with self.assertRaisesRegex(ValueError, r"B: load 9, capacity 8"):
            check(self.orders, PROPOSED)

    def test_bad_input(self):
        for bad in ({"shipment": "D-102"}, {"crates": "-1"}, {"original_trip": "C"}):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                load([dict(self.source[0], **bad), *self.source[1:]])
        with self.assertRaises(ValueError):
            load([])
