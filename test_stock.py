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

from stock.watch import Discount, export, observe, replay


class StockTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.db = Path(folder.name) / "check.db"
        self.now = datetime(2026, 12, 1, 10, tzinfo=timezone.utc)

    def check(
        self, minute, available, cents=700, sku="A", *, below=None, discount=None
    ):
        when = self.now + timedelta(minutes=minute)
        return observe(
            self.db,
            sku,
            when,
            {"available": available, "cents": cents},
            below_cents=below,
            discount=discount,
        )

    def history(self):
        output = StringIO()
        export(self.db, output)
        return output.getvalue()

    def inventory(self, minute, units, sku="A", threshold=3):
        return observe(
            self.db,
            sku,
            self.now + timedelta(minutes=minute),
            {"units": units},
            reorder_at=threshold,
        )

    def test_inventory_preview_and_history(self):
        alerts = replay(self.db, inventory_alert=True)
        self.assertEqual(len(alerts), 2)
        self.assertIn(
            "Low stock · Blue mug, 12 oz\nMUG-12 · 3 left · Reorder at 3", alerts[0]
        )
        self.assertIn("13:05 UTC", alerts[0])
        self.assertIn("Out of stock · Blue mug, 12 oz\nMUG-12 · 0 left", alerts[1])
        self.assertIn("13:20 UTC", alerts[1])
        self.assertEqual(replay(self.db, inventory_alert=True), [])
        self.assertEqual(
            self.history(),
            Path(__file__).with_name("stock").joinpath("inventory.csv").read_text(),
        )

    def test_direct_sellout_and_partial_replenishment(self):
        readings = [8, 0, 0, 2, 3, 0, 4, 2, 1, 3, 5, 3]
        alerts = [i for i, units in enumerate(readings) if self.inventory(i, units)]
        self.assertEqual(alerts, [1, 5, 7, 11])
        history = list(csv.DictReader(StringIO(self.history())))
        self.assertEqual(
            [history[i]["result"] for i in alerts],
            ["out of stock", "out of stock", "low stock", "low stock"],
        )

    def test_missing_units_do_not_mean_zero_or_reset_warnings(self):
        self.assertFalse(
            observe(self.db, "A", self.now, {"available": False}, reorder_at=3)
        )
        self.assertFalse(self.inventory(1, 2))
        invalid = [False, True, None, -1, 0.0, "0", [], 2**63]
        for i, value in enumerate(invalid, 2):
            self.assertFalse(self.inventory(i, value))
        self.assertFalse(self.inventory(10, 1))
        self.assertTrue(self.inventory(11, 0))
        rows = list(csv.DictReader(StringIO(self.history())))
        self.assertEqual(rows[1]["result"], "baseline")
        self.assertEqual(sum(r["result"] == "incomplete" for r in rows), 9)
        self.assertTrue(
            all(
                r["in_stock"] == r["units"] == ""
                for r in rows
                if r["result"] == "incomplete"
            )
        )
        self.assertEqual((rows[-1]["in_stock"], rows[-1]["units"]), ("no", "0"))

    def test_reorder_rule_and_check_identity(self):
        for limit in (False, -1, 0, 3.5, "3", 2**63):
            with self.assertRaises(ValueError):
                self.inventory(0, 3, threshold=limit)
        for other in ({"below_cents": 99}, {"discount": Discount(100, 50)}):
            with self.assertRaises(ValueError):
                observe(self.db, "A", self.now, {"units": 4}, reorder_at=3, **other)
        with self.assertRaises(ValueError):
            replay(self.db, price_alert=True, inventory_alert=True)
        self.assertFalse(self.db.exists())
        self.assertFalse(self.inventory(0, None))
        with self.assertRaisesRegex(ValueError, "different rule"):
            self.inventory(1, 6, threshold=4)
        with self.assertRaisesRegex(ValueError, "different rule"):
            self.check(1, False)
        self.assertFalse(self.inventory(2, 5))
        with self.assertRaisesRegex(ValueError, "Conflicting retry"):
            self.inventory(2, 7)
        with self.assertRaisesRegex(ValueError, "Out-of-order"):
            self.inventory(1, 0)
        self.assertTrue(self.inventory(3, 3))
        self.assertFalse(self.inventory(2, 5))

    def test_legacy_history_with_new_inventory_products(self):
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute("""CREATE TABLE history (
                sku TEXT NOT NULL, utc TEXT NOT NULL, available INTEGER,
                cents INTEGER, result TEXT NOT NULL, PRIMARY KEY (sku, utc))""")
            db.execute(
                "INSERT INTO history VALUES ('A', ?, 0, 700, 'baseline')",
                (self.now.isoformat(timespec="microseconds"),),
            )
        old = self.history()
        self.assertTrue(self.check(1, True))
        self.assertTrue(self.history().startswith(old))
        self.assertFalse(self.inventory(1, 6, "B", 5))
        self.assertFalse(self.inventory(1, 6, "C"))
        self.assertTrue(self.inventory(2, 4, "B", 5))
        self.assertFalse(self.inventory(2, 4, "C"))
        self.assertFalse(self.check(2, True, sku="D", discount=Discount(900, 10)))
        with self.assertRaisesRegex(ValueError, "different rule"):
            self.inventory(2, 0)
        rows = list(csv.DictReader(StringIO(self.history())))
        self.assertEqual(len(rows), 7)
        for row in rows:
            self.assertEqual(
                row["reorder_at"], {"B": "5", "C": "3"}.get(row["sku"], "")
            )
            self.assertEqual(row["reference_usd"], "9.00" if row["sku"] == "D" else "")

    def test_simultaneous_sellout_only_emits_once(self):
        self.inventory(0, 2)
        barrier = Barrier(2, timeout=5)

        def check_zero(_):
            barrier.wait()
            return self.inventory(1, 0)

        with ThreadPoolExecutor(2) as pool:
            self.assertCountEqual(pool.map(check_zero, range(2)), [False, True])
        self.assertEqual(len(self.history().splitlines()), 3)

    def test_sample_and_published_history(self):
        self.assertEqual(
            replay(self.db),
            [
                (
                    "Back in stock · Blue mug, 12 oz\n"
                    "USD 24.50 · 2026-12-01 10:20 UTC\n"
                    "https://shop.example/products/mug-12"
                )
            ],
        )
        self.assertEqual(replay(self.db), [])
        self.assertEqual(
            self.history(),
            Path(__file__).with_name("stock").joinpath("history.csv").read_text(),
        )

    def test_baseline_and_price_changes_do_not_trigger_stock_alerts(self):
        self.assertFalse(self.check(1, True))
        self.assertFalse(self.check(2, True, cents=0))
        self.assertFalse(self.check(3, False))
        self.assertFalse(self.check(4, False, cents=123))
        self.assertTrue(self.check(5, True, cents=123))
        self.assertFalse(self.check(6, True))
        self.assertFalse(self.check(7, False))
        self.assertTrue(self.check(8, True))

    def test_price_preview_and_published_history(self):
        self.assertEqual(
            replay(self.db, price_alert=True),
            [
                (
                    "In stock below USD 25.00 · Blue mug, 12 oz\n"
                    "USD 24.50 · 2026-12-01 11:20 UTC\n"
                    "https://shop.example/products/mug-12"
                )
            ],
        )
        self.assertEqual(replay(self.db, price_alert=True), [])
        self.assertEqual(
            self.history(),
            Path(__file__).with_name("stock").joinpath("price.csv").read_text(),
        )

    def test_price_rearms_only_after_a_confirmed_exit(self):
        self.assertFalse(self.check(0, True, 500, below=700))
        self.assertFalse(self.check(1, False, None, below=700))
        self.assertFalse(self.check(2, True, 600, below=700))
        self.assertFalse(self.check(3, False, 500, below=700))
        self.assertFalse(self.check(4, None, 400, below=700))
        self.assertTrue(self.check(5, True, 500, below=700))
        self.assertFalse(self.check(6, True, 700, below=700))
        self.assertTrue(self.check(7, True, 699, below=700))
        self.assertFalse(self.check(8, True, 0, below=700))
        self.assertFalse(self.check(9, True, 701, below=700))
        self.assertTrue(self.check(10, True, 0, below=700))

    def test_minimum_discount_preview_and_history(self):
        self.assertEqual(
            replay(self.db, discount_alert=True),
            [
                (
                    "At least 30% off USD 40.00 · Blue mug, 12 oz\n"
                    "USD 28.00 · 2026-12-01 12:20 UTC\n"
                    "https://shop.example/products/mug-12"
                )
            ],
        )
        self.assertEqual(replay(self.db, discount_alert=True), [])
        self.assertEqual(
            self.history(),
            Path(__file__).with_name("stock").joinpath("discount.csv").read_text(),
        )

    def test_fractional_cent_limit_and_rearming(self):
        # 30% off $29.99 allows $20.993 at most. $21 is too high.
        rule = Discount(2999, 30)
        for minute, (stock, cents, alert) in enumerate(
            [
                (True, 2999, False),
                (True, 2100, False),
                (True, 2099, True),
                (None, 2200, False),
                (True, 1800, False),
                (False, 1700, False),
                (True, 2000, True),
                (True, 2100, False),
                (True, 2099, True),
            ]
        ):
            with self.subTest(minute=minute):
                self.assertIs(self.check(minute, stock, cents, discount=rule), alert)

    def test_first_discounted_reading_sets_a_baseline_even_after_missing_data(self):
        rule = Discount(4000, 30)
        self.assertFalse(self.check(0, None, 2800, discount=rule))
        self.assertFalse(self.check(1, True, 2800, discount=rule))
        self.assertFalse(self.check(2, True, 2700, discount=rule))
        self.assertFalse(self.check(3, True, 2801, discount=rule))
        self.assertTrue(self.check(4, True, 2800, discount=rule))

    def test_rules_cannot_change_on_retry_even_with_the_same_cutoff(self):
        self.assertFalse(self.check(0, False, 2700, discount=Discount(4000, 30)))
        for rule in [None, Discount(3500, 20), Discount(4000, 31)]:
            with self.assertRaisesRegex(ValueError, "different rule"):
                self.check(0, False, 2700, discount=rule)
        with self.assertRaisesRegex(ValueError, "different rule"):
            self.check(1, True, 2800, below=2801)
        self.assertTrue(self.check(1, True, 2800, discount=Discount(4000, 30)))

    def test_mixed_rules_remain_separate_in_export(self):
        self.check(0, False, 100, "A")
        self.check(0, False, 100, "B", below=100)
        self.check(0, False, 100, "C", discount=Discount(200, 50))
        self.assertTrue(self.check(1, True, 100, "A"))
        self.assertFalse(self.check(1, True, 100, "B", below=100))
        self.assertTrue(self.check(1, True, 100, "C", discount=Discount(200, 50)))
        rows = list(csv.DictReader(StringIO(self.history())))
        self.assertEqual(len(rows), 6)
        for row in rows:
            self.assertEqual(
                (row["reference_usd"], row["min_percent_off"]),
                ("2.00", "50") if row["sku"] == "C" else ("", ""),
            )

    def test_discount_limits_and_conflicting_modes(self):
        for invalid in (True, 0, -1, 2**63, 1.0, "25"):
            with self.assertRaises(ValueError):
                Discount(invalid, 30)
            with self.assertRaises(ValueError):
                Discount(4000, invalid)
        with self.assertRaises(ValueError):
            Discount(100, 101)
        with self.assertRaises(ValueError):
            self.check(0, True, below=100, discount=Discount(100, 1))
        with self.assertRaises(ValueError):
            self.check(0, True, discount=(4000, 30))
        with self.assertRaises(ValueError):
            replay(self.db, price_alert=True, discount_alert=True)
        self.assertFalse(self.db.exists())
        self.assertFalse(self.check(1, True, 1, discount=Discount(1, 100)))
        self.assertTrue(self.check(2, True, 0, discount=Discount(1, 100)))

    def test_target_is_per_product_and_persists_across_retries(self):
        self.assertFalse(self.check(0, False, below=700))
        self.assertFalse(self.check(0, False, sku="B", below=701))
        self.assertFalse(self.check(0, False, sku="C"))
        for minute, target in [(0, 701), (1, None), (1, 900)]:
            with self.assertRaisesRegex(ValueError, "different rule"):
                self.check(minute, False, below=target)
        with self.assertRaisesRegex(ValueError, "different rule"):
            self.check(1, True, sku="C", below=700)
        self.assertFalse(self.check(1, True, below=700))
        self.assertTrue(self.check(1, True, sku="B", below=701))
        self.assertTrue(self.check(1, True, sku="C"))
        self.assertEqual(len(self.history().splitlines()), 7)

    def test_invalid_targets_never_create_a_baseline(self):
        for target in (True, 0, -1, 2**63, 1.0, "25"):
            with self.assertRaisesRegex(ValueError, "positive price"):
                self.check(0, False, below=target)
        self.assertFalse(self.check(1, True, below=710))
        self.assertEqual(len(self.history().splitlines()), 2)

    def test_concurrent_price_drop_only_emits_once(self):
        self.assertFalse(self.check(0, True, 700, below=700))
        gate = Barrier(2, timeout=5)

        def drop(_):
            gate.wait()
            return self.check(1, True, 699, below=700)

        with ThreadPoolExecutor(2) as pool:
            self.assertCountEqual(pool.map(drop, range(2)), [False, True])
        self.assertEqual(len(self.history().splitlines()), 3)

    def test_incomplete_checks_keep_the_previous_complete_state(self):
        self.assertFalse(self.check(0, True))
        self.assertFalse(self.check(1, "false"))
        self.assertFalse(self.check(2, 0))
        self.assertFalse(observe(self.db, "A", self.now + timedelta(minutes=3), None))
        self.assertFalse(self.check(4, True))
        self.assertFalse(self.check(5, False))
        for i, price in enumerate([None, False, -2, 0.25, "15", 2**63], 6):
            self.assertFalse(self.check(i, True, cents=price))
        self.assertTrue(self.check(12, True))
        rows = list(csv.DictReader(StringIO(self.history())))
        self.assertEqual(sum(r["result"] == "incomplete" for r in rows), 9)

    def test_separate_products_and_time_zones(self):
        self.assertFalse(self.check(1, False))
        self.assertFalse(self.check(1, True, sku="B"))
        self.assertTrue(self.check(2, True))
        same_time = (self.now + timedelta(minutes=2)).astimezone(
            timezone(timedelta(hours=3))
        )
        self.assertFalse(
            observe(self.db, "A", same_time, {"available": True, "cents": 700})
        )
        self.assertEqual(len(self.history().splitlines()), 4)

    def test_late_or_conflicting_readings_do_not_rewind_stock(self):
        self.assertFalse(self.check(1, True))
        self.assertFalse(self.check(3, True))
        with self.assertRaises(ValueError):
            self.check(3, False)
        with self.assertRaises(ValueError):
            self.check(2, False)
        with self.assertRaises(ValueError):
            observe(self.db, "A", self.now.replace(tzinfo=None), {})
        self.assertFalse(self.check(4, True))

    def test_simultaneous_replay_only_emits_once(self):
        self.check(1, False)
        gate = Barrier(2, timeout=5)

        def check_again(_):
            gate.wait()
            return self.check(2, True)

        with ThreadPoolExecutor(2) as pool:
            self.assertCountEqual(pool.map(check_again, range(2)), [False, True])
        self.assertEqual(len(self.history().splitlines()), 3)
