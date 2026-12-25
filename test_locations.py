import csv
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier

from stock.locations import check, export, replay


class LocationTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "inventory.db"
        self.start = datetime(2026, 12, 1, tzinfo=timezone.utc)
        self.rules = {"A": 3, "B": 2}

    def read(self, minute, counts, sku="MUG", rules=None):
        return check(
            self.path,
            sku,
            self.start + timedelta(minutes=minute),
            counts,
            self.rules if rules is None else rules,
        )

    def history(self):
        stream = StringIO()
        export(self.path, stream)
        return stream.getvalue()

    def test_demo_matches_download_after_restart(self):
        alerts = replay(self.path)
        self.assertEqual(len(alerts), 3)
        for alert, site, event, time, count in zip(
            alerts,
            ["North", "North", "South"],
            ["Low stock", "Out of stock", "Low stock"],
            ["14:05", "14:15", "14:20"],
            [3, 0, 2],
        ):
            self.assertTrue(alert.startswith(f"{site} · {event}"))
            self.assertIn(time + " UTC", alert)
            self.assertIn(f"MUG-12 · {count} left", alert)
        self.assertEqual(replay(self.path), [])
        expected = Path(__file__).with_name("stock").joinpath("locations.csv")
        self.assertEqual(self.history(), expected.read_text())

    def test_sales_and_refills_only_affect_one_location(self):
        self.assertEqual(self.read(0, {"A": 7, "B": 10}), {})
        self.assertEqual(self.read(1, {"A": 3, "B": 10}), {"A": "low stock"})
        self.assertEqual(self.read(2, {"A": 3, "B": 9}), {})
        self.assertEqual(self.read(3, {"A": 3, "B": 3}), {})
        self.assertEqual(
            self.read(4, {"A": 0, "B": 2}), {"A": "out of stock", "B": "low stock"}
        )
        self.assertEqual(self.read(5, {"A": 4, "B": 2}), {})
        self.assertEqual(self.read(6, {"A": 3, "B": 2}), {"A": "low stock"})

    def test_missing_location_does_not_hide_or_rearm_an_alert(self):
        self.assertEqual(self.read(0, {"A": 6}), {})
        self.assertEqual(self.read(1, {"B": 0}), {})
        self.assertEqual(self.read(2, {"A": 2, "B": 5}), {"A": "low stock"})
        for minute, bad in enumerate((True, "0", 0.5, 2**63, -1, None), 3):
            self.assertEqual(self.read(minute, {"A": bad}), {})
        self.assertEqual(self.read(9, {"A": 1, "B": 0}), {"B": "out of stock"})
        rows = list(csv.DictReader(StringIO(self.history())))
        blanks = [r for r in rows if r["units"] == ""]
        self.assertEqual(len(blanks), 14)
        self.assertTrue(all(r["result"] == "incomplete" for r in blanks))

    def test_same_time_and_locations_can_have_different_products(self):
        self.read(0, {"A": 4, "B": 5})
        self.read(0, {"A": 4, "B": 5}, "CUP", {"A": 1, "B": 2})
        self.assertEqual(self.read(1, {"A": 3, "B": 5}), {"A": "low stock"})
        self.assertEqual(self.read(1, {"A": 3, "B": 5}, "CUP", {"A": 1, "B": 2}), {})

    def test_retries_are_atomic_and_match_across_time_zones(self):
        self.read(0, {"A": 5, "B": 5})
        self.read(2, {"A": 3, "B": 4})
        before = self.history()
        shifted = self.start.astimezone(timezone(timedelta(hours=3)))
        self.assertEqual(
            check(self.path, "MUG", shifted, {"B": 5, "A": 5}, self.rules), {}
        )
        with self.assertRaisesRegex(ValueError, "Conflicting"):
            self.read(2, {"A": 3, "B": 0})
        with self.assertRaisesRegex(ValueError, "Out-of-order"):
            self.read(1, {"A": 0, "B": 0})
        for rules in ({"A": 3}, {"A": 3, "B": 1}, {"A": 3, "B": 2, "C": 2}):
            with self.assertRaisesRegex(ValueError, "different locations"):
                self.read(3, {"A": 0}, rules=rules)
        self.assertEqual(self.history(), before)
        self.assertEqual(self.read(3, {"A": 0, "B": 4}), {"A": "out of stock"})

    def test_unknown_location_or_invalid_setup_creates_no_history(self):
        for limits in ({"": 1}, {}, {"A": True}, {"A": 0}, {"A": 1.1}, {"A": 2**63}):
            with self.assertRaises(ValueError):
                self.read(0, {}, rules=limits)
        with self.assertRaises(ValueError):
            self.read(0, {"North": 1})
        for key in (" A", "A ", "A\n", "=3+2", "@SUM(1)", None):
            with self.assertRaises(ValueError):
                self.read(0, {}, rules={key: 3})
            with self.assertRaises(ValueError):
                self.read(0, {}, sku=key)
        with self.assertRaises(ValueError):
            check(self.path, "MUG", self.start.replace(tzinfo=None), {}, self.rules)
        self.assertFalse(self.path.exists())

    def test_concurrent_deliveries_of_one_snapshot(self):
        self.read(0, {"A": 4, "B": 3})
        gate = Barrier(2, timeout=5)

        def snapshot(_):
            gate.wait()
            return self.read(1, {"A": 0, "B": 1})

        with ThreadPoolExecutor(2) as pool:
            results = list(pool.map(snapshot, range(2)))
        self.assertCountEqual(results, [{}, {"A": "out of stock", "B": "low stock"}])
        self.assertEqual(len(self.history().splitlines()), 5)
