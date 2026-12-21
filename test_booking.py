import sqlite3
import unittest
from contextlib import closing, redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory

from booking.slots import cancel, initialize, replay, reserve, simultaneous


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
            ],
        )
