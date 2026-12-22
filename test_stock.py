import csv
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier

from stock.watch import export, observe, replay


class StockTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.db = Path(folder.name) / "check.db"
        self.now = datetime(2026, 12, 1, 10, tzinfo=timezone.utc)

    def check(self, minute, available, cents=700, sku="A", *, below=None):
        when = self.now + timedelta(minutes=minute)
        return observe(
            self.db,
            sku,
            when,
            {"available": available, "cents": cents},
            below_cents=below,
        )

    def history(self):
        output = StringIO()
        export(self.db, output)
        return output.getvalue()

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
