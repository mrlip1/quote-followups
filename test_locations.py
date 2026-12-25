import csv
import sqlite3
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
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

    def timed(self, second, units, sampled, age=300):
        return check(
            self.path,
            "MUG",
            self.start + timedelta(seconds=second),
            {"A": units},
            {"A": 3},
            sampled_at={"A": sampled} if sampled is not None else {},
            max_age_seconds=age,
        )

    def test_stale_zero_preserves_baseline_without_silencing_other_site(self):
        alerts = replay(self.path, freshness=True)
        self.assertEqual(len(alerts), 2)
        self.assertTrue(alerts[0].startswith("South · Low stock"))
        self.assertIn("15:10 UTC", alerts[0])
        self.assertTrue(alerts[1].startswith("North · Out of stock"))
        self.assertIn("15:12 UTC", alerts[1])
        self.assertEqual(replay(self.path, freshness=True), [])
        expected = Path(__file__).with_name("stock").joinpath("freshness.csv")
        self.assertEqual(self.history(), expected.read_text())
        rows = list(csv.DictReader(StringIO(self.history())))
        stale = rows[2]
        self.assertEqual(len(rows), 8)
        self.assertEqual(stale["result"], "stale")
        self.assertEqual(stale["units"], "")
        self.assertEqual(stale["reported_units"], "0")
        self.assertEqual(stale["sampled_utc"], "2026-12-01T15:03:00Z")

    def test_age_limit_uses_exact_instants_and_survives_a_restart(self):
        self.timed(0, 9, self.start)
        old = self.start + timedelta(seconds=1, microseconds=-1)
        self.assertEqual(self.timed(301, 0, old), {})
        offset = timezone(timedelta(hours=-4))
        self.assertEqual(self.timed(301, 0, old.astimezone(offset)), {})
        with self.assertRaisesRegex(ValueError, "Conflicting retry"):
            self.timed(301, 1, old)
        with self.assertRaisesRegex(ValueError, "Conflicting retry"):
            self.timed(301, 0, self.start)
        exact = (self.start + timedelta(seconds=2)).astimezone(offset)
        self.assertEqual(self.timed(302, 0, exact), {"A": "out of stock"})
        self.assertEqual(self.timed(303, 8, exact), {})
        self.assertEqual(self.timed(304, 0, self.start + timedelta(seconds=304)), {})
        self.assertEqual(len(self.history().splitlines()), 6)

    def test_bad_or_regressing_sample_times_never_rearm_a_warning(self):
        self.timed(0, 0, None)
        self.timed(1, 0, self.start.replace(tzinfo=None))
        self.timed(2, 9, self.start + timedelta(seconds=2))
        self.assertEqual(
            self.timed(3, 3, self.start + timedelta(seconds=3)), {"A": "low stock"}
        )
        for check_time, sample_time in [(6, 2), (7, 3), (24, 40)]:
            sample = self.start + timedelta(seconds=sample_time)
            self.assertEqual(self.timed(check_time, 9, sample), {})
        self.assertEqual(self.timed(25, 2, self.start + timedelta(seconds=25)), {})
        rows = list(csv.DictReader(StringIO(self.history())))
        self.assertEqual(
            [r["result"] for r in rows],
            [
                "missing sample time",
                "missing sample time",
                "baseline",
                "low stock",
                "older sample",
                "conflicting sample",
                "future sample",
                "within reorder range",
            ],
        )
        self.assertTrue(all(rows[i]["units"] == "" for i in [0, 1, 4, 5, 6]))

    def test_age_policy_is_explicit_and_stays_fixed(self):
        args = self.path, "MUG", self.start, {"A": 8}, {"A": 3}
        for bad in (-1, 0.1, "1", True, 10**24, None):
            with self.assertRaises(ValueError):
                check(*args, sampled_at={}, max_age_seconds=bad)
        with self.assertRaises(ValueError):
            check(*args, max_age_seconds=30)
        with self.assertRaises(ValueError):
            check(*args, sampled_at={"B": self.start}, max_age_seconds=30)
        self.assertFalse(self.path.exists())
        self.timed(0, 8, self.start, age=0)
        with self.assertRaisesRegex(ValueError, "different locations"):
            self.timed(1, 0, self.start)
        with self.assertRaisesRegex(ValueError, "different locations"):
            self.read(2, {"A": 0}, rules={"A": 3})
        self.assertEqual(self.timed(1, 0, self.start, age=0), {})
        self.assertEqual(
            self.timed(2, 0, self.start + timedelta(seconds=2), age=0),
            {"A": "out of stock"},
        )

    def test_stale_refill_cannot_repeat_a_sellout(self):
        self.timed(0, 9, self.start)
        self.assertEqual(
            self.timed(1, 0, self.start + timedelta(seconds=1)), {"A": "out of stock"}
        )
        self.assertEqual(self.timed(600, 8, self.start + timedelta(seconds=2)), {})
        self.assertEqual(self.timed(601, 0, self.start + timedelta(seconds=601)), {})
        self.assertEqual(self.timed(602, 5, self.start + timedelta(seconds=602)), {})
        self.assertEqual(
            self.timed(603, 0, self.start + timedelta(seconds=603)),
            {"A": "out of stock"},
        )

    def test_invalid_timestamp_does_not_block_another_site(self):
        self.assertEqual(
            check(
                self.path,
                "MUG",
                self.start,
                {"A": 7, "B": 8},
                self.rules,
                sampled_at=dict.fromkeys(self.rules, self.start),
                max_age_seconds=60,
            ),
            {},
        )
        when = self.start + timedelta(seconds=60)
        earlier_than_utc = datetime.min.replace(tzinfo=timezone(timedelta(hours=2)))
        self.assertEqual(
            check(
                self.path,
                "MUG",
                when,
                {"A": 0, "B": 2},
                self.rules,
                sampled_at={"A": earlier_than_utc, "B": when},
                max_age_seconds=60,
            ),
            {"B": "low stock"},
        )

    def test_upgrade_from_untimed_database_preserves_retries_and_csv(self):
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("""CREATE TABLE stock_by_location (
                sku TEXT NOT NULL, utc TEXT NOT NULL, location TEXT NOT NULL,
                units INTEGER, reorder_at INTEGER NOT NULL, result TEXT NOT NULL,
                PRIMARY KEY (sku, utc, location))""")
            db.execute(
                "INSERT INTO stock_by_location VALUES ('OLD', ?, 'A', 5, 3, 'baseline')",
                (self.start.isoformat(timespec="microseconds"),),
            )
        before = self.history()
        self.assertEqual(self.read(0, {"A": 5}, "OLD", {"A": 3}), {})
        self.assertEqual(self.history(), before)
        self.timed(0, 8, self.start)
        self.assertEqual(self.read(1, {"A": 0}, "OLD", {"A": 3}), {"A": "out of stock"})
        original = next(
            row
            for row in csv.DictReader(StringIO(self.history()))
            if row["sku"] == "OLD"
        )
        self.assertEqual(original["reported_units"], "5")
        self.assertEqual(original["sampled_utc"], "")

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
