import sqlite3
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier

from booking.slots import cancel, initialize, replay, reschedule, reserve, simultaneous


class BookingTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "day.db"
        initialize(self.path)

    def test_one_committed_winner_even_after_a_retry(self):
        result = simultaneous(self.path)
        self.assertCountEqual(result.values(), ["confirmed", "unavailable"])
        with closing(sqlite3.connect(self.path)) as db:
            [(winner,)] = db.execute("SELECT request FROM visits")
        self.assertEqual(result[winner], "confirmed")
        self.assertEqual(reserve(self.path, winner, 600, 660), "already booked")
        with self.assertRaises(ValueError):
            reserve(self.path, winner, 700, 760)

    def test_overlap_in_both_directions_containment_and_exact_boundaries(self):
        reserve(self.path, "A", 600, 660)
        for start, end in [(599, 601), (659, 720), (610, 630), (540, 720)]:
            self.assertEqual(reserve(self.path, "B", start, end), "unavailable")
        self.assertEqual(reserve(self.path, "C", 570, 600), "confirmed")
        self.assertEqual(reserve(self.path, "D", 660, 690), "confirmed")

    def test_cancellation_frees_time_without_reviving_the_original(self):
        reserve(self.path, "A", 600, 660)
        self.assertTrue(cancel(self.path, "A"))
        self.assertFalse(cancel(self.path, "A"))
        self.assertEqual(reserve(self.path, "A", 600, 660), "cancelled")
        self.assertEqual(reserve(self.path, "B", 600, 660), "confirmed")

    def test_invalid_requests_and_empty_intervals(self):
        for args in [("", 0, 1), ("A", 60, 60), ("B", -1, 5), ("C", 600, 1441)]:
            with self.assertRaises(ValueError):
                reserve(self.path, *args)

    def active(self):
        with closing(sqlite3.connect(self.path)) as db:
            return db.execute(
                "SELECT request, start, finish FROM visits WHERE cancelled=0 ORDER BY start"
            ).fetchall()

    def test_failed_move_keeps_the_original_and_success_frees_it(self):
        reserve(self.path, "A", 600, 660)
        reserve(self.path, "B", 660, 690)
        self.assertEqual(reschedule(self.path, "A", "M", 630), "unavailable")
        self.assertEqual(self.active(), [("A", 600, 660), ("B", 660, 690)])
        self.assertEqual(reschedule(self.path, "A", "N", 690), "moved")
        self.assertEqual(self.active(), [("B", 660, 690), ("N", 690, 750)])
        self.assertEqual(reserve(self.path, "C", 600, 660), "confirmed")
        self.assertEqual(reserve(self.path, "A", 600, 660), "cancelled")

    def test_shift_by_fifteen_minutes_and_retry_after_cancellation(self):
        reserve(self.path, "A", 600, 660)
        self.assertEqual(reschedule(self.path, "A", "B", 615), "moved")
        initialize(self.path)
        self.assertEqual(reschedule(self.path, "A", "B", 615), "already moved")
        self.assertEqual(self.active(), [("B", 615, 675)])
        self.assertTrue(cancel(self.path, "B"))
        self.assertEqual(reschedule(self.path, "A", "B", 615), "cancelled")
        self.assertEqual(reschedule(self.path, "A", "C", 615), "inactive")
        self.assertEqual(self.active(), [])

    def test_bad_replacement_cannot_displace_a_booking(self):
        reserve(self.path, "A", 600, 660)
        reserve(self.path, "B", 720, 780)
        for key, start in [
            ("", 1),
            ("A", 50),
            ("B", 100),
            ("C", -1),
            ("C", 1381),
            ("C", True),
        ]:
            with self.assertRaises(ValueError):
                reschedule(self.path, "A", key, start)
        self.assertEqual(reschedule(self.path, "A", "X", 600), "unchanged")
        self.assertEqual(reschedule(self.path, "A", "C", 1380), "moved")
        for old, start in [("B", 1380), ("A", 100)]:
            with self.assertRaises(ValueError):
                reschedule(self.path, old, "C", start)
        self.assertEqual(self.active(), [("B", 720, 780), ("C", 1380, 1440)])

    def test_failure_between_updates_rolls_back_the_move(self):
        reserve(self.path, "A", 600, 660)
        with closing(sqlite3.connect(self.path)) as db:
            db.execute("""CREATE TRIGGER fail_on_move BEFORE INSERT ON moves BEGIN
                SELECT RAISE(ABORT, 'simulated write failure');
            END""")
        with self.assertRaisesRegex(sqlite3.IntegrityError, "simulated write failure"):
            reschedule(self.path, "A", "B", 780)
        self.assertEqual(self.active(), [("A", 600, 660)])
        self.assertEqual(reserve(self.path, "C", 780, 840), "confirmed")

    def test_two_requests_move_one_visit_only_once(self):
        reserve(self.path, "A", 600, 660)
        barrier = Barrier(2, timeout=5)

        def move(key, start):
            barrier.wait()
            return reschedule(self.path, "A", key, start)

        with ThreadPoolExecutor(2) as pool:
            results = list(pool.map(move, ["B", "C"], [690, 810]))
        self.assertCountEqual(results, ["moved", "inactive"])
        self.assertEqual(
            self.active(),
            [[("B", 690, 750)], [("C", 810, 870)]][results.index("moved")],
        )

    def test_two_visits_compete_for_one_new_slot(self):
        reserve(self.path, "A", 600, 660)
        reserve(self.path, "B", 660, 720)
        barrier = Barrier(2, timeout=5)

        def move(key):
            barrier.wait()
            return reschedule(self.path, key, key + "2", 720)

        with ThreadPoolExecutor(2) as pool:
            results = dict(zip(("A", "B"), pool.map(move, ("A", "B")), strict=True))
        self.assertCountEqual(results.values(), ["moved", "unavailable"])
        expected = (
            [("B", 660, 720), ("A2", 720, 780)]
            if results["A"] == "moved"
            else [("A", 600, 660), ("B2", 720, 780)]
        )
        self.assertEqual(self.active(), expected)

    def test_walkthrough(self):
        with redirect_stdout(StringIO()) as out:
            replay(self.path)
        self.assertEqual(
            [line.split()[-1] for line in out.getvalue().splitlines()],
            [
                "unavailable",
                "booked",
                "unavailable",
                "confirmed",
                "cancelled",
                "confirmed",
                "unavailable",
                "booked",
                "moved",
                "moved",
                "confirmed",
            ],
        )
