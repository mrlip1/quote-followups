import sqlite3
import unittest
from contextlib import closing
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock

from booking import sheet, slots


class SheetTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "day.db"
        sheet.initialize(self.path)

    @staticmethod
    def acknowledge(**request):
        return {"updatedRange": request["range"], "updatedData": request["body"]}

    def test_replay_matches_public_csv(self):
        output = StringIO()
        sheet.replay(self.path, output)
        csv = Path(__file__).parent / "booking" / "recovery.csv"
        self.assertEqual(output.getvalue(), csv.read_text())

    def test_lost_receipt_reuses_range_after_restart(self):
        for _ in range(2):
            slots.reserve(self.path, "0041", 780, 830, buffer=10)
        send = Mock(side_effect=TimeoutError)
        with self.assertRaises(TimeoutError):
            sheet.flush(self.path, send)
        send.assert_called_once_with(
            range="Bookings!A2:E2",
            valueInputOption="RAW",
            body={
                "majorDimension": "ROWS",
                "values": [["0041", "booked", "13:00", "13:50", "14:00"]],
            },
            includeValuesInResponse=True,
        )
        sheet.initialize(self.path)
        send.side_effect = self.acknowledge
        self.assertEqual(sheet.flush(self.path, send), 1)
        self.assertEqual(sheet.flush(self.path, send), 0)
        first, second = send.call_args_list
        self.assertEqual(first, second)

    def test_move_and_cancel_during_outage_leave_a_history(self):
        slots.reserve(self.path, "A", 600, 650, buffer=10)
        self.assertEqual(slots.reserve(self.path, "B", 655, 695), "unavailable")
        with self.assertRaises(ConnectionError):
            sheet.flush(self.path, Mock(side_effect=ConnectionError))
        slots.reschedule(self.path, "A", "C", 1380)
        slots.cancel(self.path, "C")
        slots.cancel(self.path, "C")
        send = Mock(side_effect=self.acknowledge)
        self.assertEqual(sheet.flush(self.path, send), 4)
        self.assertEqual(send.call_args.kwargs["range"], "Bookings!A2:E5")
        self.assertEqual(
            send.call_args.kwargs["body"]["values"],
            [
                ["A", "booked", "10:00", "10:50", "11:00"],
                ["A", "cancelled", "10:00", "10:50", "11:00"],
                ["C", "booked", "23:00", "23:50", "24:00"],
                ["C", "cancelled", "23:00", "23:50", "24:00"],
            ],
        )

    def test_new_booking_during_upload_stays_pending(self):
        slots.reserve(self.path, "A", 600, 660)

        def while_writing(**request):
            self.assertEqual(slots.reserve(self.path, "B", 660, 720), "confirmed")
            return self.acknowledge(**request)

        self.assertEqual(sheet.flush(self.path, while_writing), 1)
        send = Mock(side_effect=self.acknowledge)
        self.assertEqual(sheet.flush(self.path, send), 1)
        self.assertEqual(send.call_args.kwargs["range"], "Bookings!A3:E3")
        self.assertEqual(send.call_args.kwargs["body"]["values"][0][0], "B")

    def test_mismatched_response_keeps_batch_pending(self):
        slots.reserve(self.path, "A", 600, 660)
        wrong_row = {"updatedRange": "Bookings!A2:E2", "updatedData": {"values": [["B"]]}}
        for bad in ({}, wrong_row):
            with self.assertRaises(ValueError):
                sheet.flush(self.path, Mock(return_value=bad))
        self.assertEqual(sheet.flush(self.path, self.acknowledge), 1)

    def test_log_failure_rolls_back_calendar(self):
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute(
                """CREATE TRIGGER fail BEFORE INSERT ON sheet_log
                   BEGIN SELECT RAISE(ABORT, 'disk full'); END"""
            )
        with self.assertRaises(sqlite3.IntegrityError):
            slots.reserve(self.path, "A", 600, 660)
        with closing(sqlite3.connect(self.path)) as db:
            self.assertEqual(db.execute("SELECT * FROM visits").fetchall(), [])

    def test_existing_calendar_must_be_reconciled_first(self):
        path = self.path.with_name("old.db")
        slots.initialize(path)
        slots.reserve(path, "A", 600, 660)
        with self.assertRaises(ValueError):
            sheet.initialize(path)

    def test_next_batch_after_hundred_rows(self):
        for minute in range(101):
            slots.reserve(self.path, str(minute), minute, minute + 1)
        send = Mock(side_effect=self.acknowledge)
        self.assertEqual(sheet.flush(self.path, send), 100)
        self.assertEqual(sheet.flush(self.path, send), 1)
        self.assertEqual(
            [c.kwargs["range"] for c in send.call_args_list],
            ["Bookings!A2:E101", "Bookings!A102:E102"],
        )
