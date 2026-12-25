import sqlite3
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier

from booking.slots import (
    block_time,
    cancel,
    initialize,
    release_time,
    replay,
    replay_blocks,
    replay_buffer,
    replay_limit,
    reschedule,
    reserve,
    set_daily_limit,
    simultaneous,
)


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

    def test_limit_is_shared_across_durations_and_survives_reopening(self):
        set_daily_limit(self.path, 2)
        self.assertEqual(block_time(self.path, "lunch", 720, 780), "blocked")
        self.assertEqual(reserve(self.path, "A", 660, 710, buffer=10), "confirmed")
        self.assertEqual(reserve(self.path, "B", 780, 830, buffer=10), "confirmed")
        initialize(self.path)
        self.assertEqual(reserve(self.path, "C", 840, 940, buffer=20), "daily limit")
        self.assertEqual(reserve(self.path, "A", 660, 710, buffer=10), "already booked")
        with self.assertRaises(ValueError):
            reserve(self.path, "B", 840, 940)
        self.assertEqual(reschedule(self.path, "A", "D", 600), "moved")
        self.assertEqual(reschedule(self.path, "A", "D", 600), "already moved")
        self.assertEqual(reserve(self.path, "C", 840, 940, buffer=20), "daily limit")
        self.assertTrue(cancel(self.path, "D"))
        self.assertEqual(reserve(self.path, "C", 840, 940, buffer=20), "confirmed")
        self.assertEqual(reserve(self.path, "D", 600, 650, buffer=10), "cancelled")
        self.assertEqual(self.active(), [("B", 780, 830), ("C", 840, 940)])

    def test_lowering_or_removing_limit_preserves_visits_and_blocks(self):
        reserve(self.path, "A", 540, 600)
        reserve(self.path, "B", 600, 660)
        block_time(self.path, "lunch", 720, 780)
        set_daily_limit(self.path, 3)
        set_daily_limit(self.path, 1)
        self.assertEqual(self.active(), [("A", 540, 600), ("B", 600, 660)])
        self.assertEqual(reserve(self.path, "C", 660, 720), "daily limit")
        self.assertTrue(cancel(self.path, "B"))
        self.assertEqual(reserve(self.path, "C", 660, 720), "daily limit")
        set_daily_limit(self.path, None)
        self.assertEqual(reserve(self.path, "C", 660, 720), "confirmed")
        self.assertEqual(reserve(self.path, "D", 720, 780), "unavailable")

    def test_invalid_limits_do_not_clear_an_existing_limit(self):
        set_daily_limit(self.path, 1)
        for value in (0, -1, True, False, 1.5, "2"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                set_daily_limit(self.path, value)
        reserve(self.path, "A", 600, 660)
        self.assertEqual(reserve(self.path, "B", 660, 720), "daily limit")

    def test_different_slots_compete_for_the_last_visit(self):
        set_daily_limit(self.path, 2)
        reserve(self.path, "existing", 660, 710, buffer=10)
        barrier = Barrier(2, timeout=5)

        def book(key, start, finish):
            barrier.wait()
            return reserve(self.path, key, start, finish)

        with ThreadPoolExecutor(2) as pool:
            results = list(pool.map(book, ["A", "B"], [600, 780], [650, 880]))
        self.assertCountEqual(results, ["confirmed", "daily limit"])
        self.assertEqual(
            {r[0] for r in self.active()},
            {"existing", ["A", "B"][results.index("confirmed")]},
        )

    def test_limit_demo(self):
        with redirect_stdout(StringIO()) as out:
            replay_limit(self.path)
        lines = out.getvalue().splitlines()
        self.assertEqual(len(lines), 6)
        results = [
            "confirmed",
            "confirmed",
            "daily limit",
            "moved",
            "daily limit",
            "confirmed",
        ]
        for line, result in zip(lines, results, strict=True):
            self.assertTrue(line.endswith(result))

    def test_buffer_blocks_both_sides_but_does_not_change_the_visit_length(self):
        self.assertEqual(reserve(self.path, "A", 600, 650, buffer=10), "confirmed")
        self.assertEqual(self.active(), [("A", 600, 650)])
        self.assertEqual(reserve(self.path, "B", 659, 700), "unavailable")
        self.assertEqual(reserve(self.path, "B", 660, 700), "confirmed")
        self.assertEqual(reserve(self.path, "C", 540, 590, buffer=11), "unavailable")
        self.assertEqual(reserve(self.path, "C", 540, 590, buffer=10), "confirmed")
        initialize(self.path)
        self.assertEqual(reserve(self.path, "A", 600, 650, buffer=10), "already booked")
        with self.assertRaises(ValueError):
            reserve(self.path, "A", 600, 650)
        self.assertTrue(cancel(self.path, "A"))
        self.assertEqual(reserve(self.path, "D", 650, 660), "confirmed")

    def test_move_keeps_the_buffer_and_releases_the_old_one(self):
        reserve(self.path, "A", 600, 650, buffer=10)
        reserve(self.path, "B", 660, 690)
        self.assertEqual(reschedule(self.path, "A", "C", 605), "unavailable")
        self.assertEqual(self.active(), [("A", 600, 650), ("B", 660, 690)])
        self.assertEqual(reserve(self.path, "X", 650, 660), "unavailable")
        self.assertEqual(reschedule(self.path, "A", "D", 690), "moved")
        initialize(self.path)
        self.assertEqual(reschedule(self.path, "A", "D", 690), "already moved")
        self.assertEqual(self.active(), [("B", 660, 690), ("D", 690, 740)])
        self.assertEqual(reserve(self.path, "X", 650, 660), "confirmed")
        self.assertEqual(reserve(self.path, "E", 740, 770), "unavailable")
        self.assertEqual(reserve(self.path, "E", 750, 780), "confirmed")

    def test_buffer_validation_and_last_minute_of_the_day(self):
        for minutes in (-1, False, 1.5, None, "10", 11):
            with self.subTest(minutes=minutes), self.assertRaises(ValueError):
                reserve(self.path, "A", 1380, 1430, buffer=minutes)
        reserve(self.path, "B", 60, 110, buffer=10)
        with self.assertRaises(ValueError):
            reschedule(self.path, "B", "C", 1381)
        self.assertEqual(self.active(), [("B", 60, 110)])
        self.assertEqual(reschedule(self.path, "B", "C", 1380), "moved")
        self.assertEqual(reserve(self.path, "D", 1439, 1440), "unavailable")

    def test_two_simultaneous_requests_conflict_only_during_cleanup(self):
        barrier = Barrier(2, timeout=5)

        def book(args):
            key, start, finish, minutes = args
            barrier.wait()
            return reserve(self.path, key, start, finish, buffer=minutes)

        with ThreadPoolExecutor(2) as pool:
            results = list(pool.map(book, [("A", 600, 650, 10), ("B", 655, 680, 0)]))
        self.assertCountEqual(results, ["confirmed", "unavailable"])
        self.assertEqual(len(self.active()), 1)

    def test_old_visits_keep_zero_buffer(self):
        old = self.path.with_name("old.db")
        with closing(sqlite3.connect(old)) as db, db:
            db.execute("""CREATE TABLE visits (
                request TEXT PRIMARY KEY NOT NULL, start INTEGER NOT NULL,
                finish INTEGER NOT NULL, cancelled INTEGER NOT NULL DEFAULT 0)""")
            db.execute("INSERT INTO visits VALUES ('A', 600, 660, 0)")
            db.execute("INSERT INTO visits VALUES ('B', 660, 710, 1)")
        initialize(old)
        initialize(old)
        self.assertEqual(reserve(old, "A", 600, 660), "already booked")
        self.assertEqual(reserve(old, "B", 660, 710), "cancelled")
        self.assertEqual(reserve(old, "C", 660, 710, buffer=15), "confirmed")
        self.assertEqual(reschedule(old, "A", "D", 710), "unavailable")
        self.assertEqual(reschedule(old, "A", "D", 725), "moved")

    def test_lunch_protects_cleanup_in_both_directions_and_on_a_move(self):
        reserve(self.path, "A", 660, 710, buffer=10)
        self.assertEqual(block_time(self.path, "lunch", 719, 780), "unavailable")
        self.assertEqual(block_time(self.path, "lunch", 720, 780), "blocked")
        self.assertEqual(block_time(self.path, "shift", 680, 700), "unavailable")
        self.assertEqual(block_time(self.path, "meeting", 779, 810), "unavailable")
        self.assertEqual(reschedule(self.path, "A", "B", 661), "unavailable")
        self.assertEqual(self.active(), [("A", 660, 710)])
        self.assertEqual(reserve(self.path, "C", 750, 780), "unavailable")
        self.assertEqual(reschedule(self.path, "A", "B", 780), "moved")
        self.assertEqual(reserve(self.path, "C", 660, 710, buffer=11), "unavailable")
        self.assertEqual(reserve(self.path, "C", 660, 710, buffer=10), "confirmed")
        self.assertEqual(self.active(), [("C", 660, 710), ("B", 780, 830)])

    def test_retry_after_reopening_cannot_close_the_slot_again(self):
        self.assertEqual(block_time(self.path, "A", 0, 1440), "blocked")
        initialize(self.path)
        self.assertEqual(block_time(self.path, "A", 0, 1440), "already blocked")
        for start in (0, 720, 1439):
            self.assertEqual(reserve(self.path, "A", start, start + 1), "unavailable")
        self.assertFalse(cancel(self.path, "A"))
        self.assertEqual(reschedule(self.path, "A", "B", 60), "inactive")
        self.assertTrue(release_time(self.path, "A"))
        initialize(self.path)
        self.assertEqual(block_time(self.path, "A", 0, 1440), "released")
        with self.assertRaises(ValueError):
            block_time(self.path, "A", 10, 60)
        self.assertEqual(reserve(self.path, "A", 0, 1440), "confirmed")
        self.assertFalse(release_time(self.path, "A"))
        self.assertEqual(self.active(), [("A", 0, 1440)])

    def test_invalid_block_and_adjacent_blocks(self):
        for args in [
            ("", 0, 5),
            ("A", True, 10),
            ("A", 10, 12.5),
            ("A", 20, 20),
            ("A", 10, 9),
            ("A", -1, 10),
            ("A", 0, 1441),
        ]:
            with self.subTest(args=args), self.assertRaises(ValueError):
                block_time(self.path, *args)
        with self.assertRaises(ValueError):
            release_time(self.path, "  ")
        self.assertEqual(block_time(self.path, "A", 0, 1), "blocked")
        self.assertEqual(block_time(self.path, "B", 1, 1440), "blocked")
        self.assertTrue(release_time(self.path, "A"))
        self.assertEqual(reserve(self.path, "A", 0, 1), "confirmed")
        self.assertEqual(reserve(self.path, "B", 1, 2), "unavailable")

    def test_staff_and_customer_compete_for_cleanup_minutes(self):
        barrier = Barrier(2, timeout=5)

        def attempt(staff):
            barrier.wait()
            if staff:
                return block_time(self.path, "lunch", 715, 780)
            return reserve(self.path, "A", 660, 710, buffer=10)

        with ThreadPoolExecutor(2) as pool:
            result = tuple(pool.map(attempt, (True, False)))
        self.assertIn(
            result, [("blocked", "unavailable"), ("unavailable", "confirmed")]
        )
        self.assertEqual(
            self.active(), [] if result[0] == "blocked" else [("A", 660, 710)]
        )
        self.assertEqual(release_time(self.path, "lunch"), result[0] == "blocked")

    def test_previously_booked_cleanup_survives_adding_blocks(self):
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("DROP TABLE staff_blocks")
            db.execute(
                "INSERT INTO visits (request, start, finish, buffer) VALUES ('A',660,710,10)"
            )
        initialize(self.path)
        self.assertEqual(block_time(self.path, "gap", 710, 720), "unavailable")
        self.assertEqual(block_time(self.path, "gap", 720, 780), "blocked")
        self.assertEqual(self.active(), [("A", 660, 710)])

    def test_block_walkthrough(self):
        with redirect_stdout(StringIO()) as out:
            replay_blocks(self.path)
        self.assertEqual(
            [line.split()[-1] for line in out.getvalue().splitlines()],
            [
                "confirmed",
                "unavailable",
                "blocked",
                "unavailable",
                "booked",
                "unavailable",
                "confirmed",
                "confirmed",
                "released",
            ],
        )
        self.assertEqual(
            self.active(), [("A", 660, 710), ("C", 750, 780), ("D", 780, 810)]
        )

    def test_buffer_walkthrough(self):
        with redirect_stdout(StringIO()) as out:
            replay_buffer(self.path)
        self.assertEqual(
            [line.split()[-1] for line in out.getvalue().splitlines()],
            [
                "confirmed",
                "unavailable",
                "confirmed",
                "unavailable",
                "booked",
                "moved",
                "unavailable",
                "confirmed",
            ],
        )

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
