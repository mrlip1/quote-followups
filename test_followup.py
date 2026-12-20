import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory

from demo import scenes
from followup import Conflict, Ledger, Result

T = datetime(2026, 12, 1, 9, tzinfo=timezone.utc)


def later(hours):
    return T + timedelta(hours=hours)


def issue(store, org="A", event="e1", quote="q1", customer="p1", consent=True, at=T):
    return store.record(org, event, "issued", customer, quote, at=at, consent=consent)


class FollowUpTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory(dir=Path(__file__).resolve().parent)
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "test.db"

    def test_retry_with_same_or_new_event_id_preserves_deadlines(self):
        with Ledger(self.path) as s:
            self.assertEqual(issue(s), Result("scheduled", 2))
        with Ledger(self.path) as s:
            self.assertEqual(issue(s, at=later(3)).status, "duplicate")
            self.assertEqual(issue(s, event="repeat", at=later(4)).status, "existing")
            self.assertEqual(s.preview_due("A", at=later(23)), [])
            self.assertEqual(s.preview_due("A", at=later(24)), [("q1", 1)])
        with Ledger(self.path) as s:
            self.assertEqual(s.preview_due("A", at=later(24)), [])
            self.assertEqual(s.preview_due("A", at=later(72)), [("q1", 2)])
            self.assertEqual(s.counts("A"), {"previewed": 2})

    def test_reply_and_booking_each_cancel_without_leaking_between_offices(self):
        with Ledger(self.path) as s:
            issue(s)
            issue(s, org="B")
            issue(s, event="second", quote="q2")
            for kind, quote in [("replied", "q1"), ("booked", "q2")]:
                result = s.record("A", kind, kind, "p1", quote, at=later(6))
                self.assertEqual(result.affected, 2)
                self.assertEqual(
                    issue(s, event="retry" + quote, quote=quote).affected, 0
                )
        with Ledger(self.path) as s:
            self.assertEqual(s.preview_due("A", at=later(24)), [])
            self.assertEqual(s.counts("A"), {"cancelled": 4})
            self.assertEqual(s.preview_due("B", at=later(24)), [("q1", 1)])

    def test_booking_after_first_preview_stops_second(self):
        with Ledger(self.path) as s:
            issue(s)
            s.preview_due("A", at=later(24))
            self.assertEqual(
                s.record("A", "b", "booked", "p1", "q1", at=later(25)).affected, 1
            )
            self.assertEqual(s.preview_due("A", at=later(72)), [])
            self.assertEqual(s.counts("A"), {"cancelled": 1, "previewed": 1})

    def test_opt_out_scope_includes_future_quotes(self):
        with Ledger(self.path) as s:
            issue(s)
            issue(s, event="e2", quote="q2")
            issue(s, event="e3", quote="q3", customer="p2")
            self.assertEqual(
                s.record("A", "stop", "opted_out", "p1", at=later(1)).affected, 4
            )
        with Ledger(self.path) as s:
            self.assertEqual(
                issue(s, event="e4", quote="q4", at=later(2)).status, "opted_out"
            )
            self.assertEqual(issue(s, org="B").affected, 2)
            self.assertEqual(s.preview_due("A", at=later(24)), [("q3", 1)])

    def test_stop_arriving_before_quote_is_retained(self):
        with Ledger(self.path) as s:
            s.record("A", "reply", "replied", "p1", "q1", at=T)
            self.assertEqual(issue(s, at=later(1)).affected, 0)
            self.assertEqual(s.counts("A"), {})

    def test_missing_or_malformed_input_cannot_create_jobs(self):
        with Ledger(self.path) as s:
            for bad in [
                {"org": ""},
                {"quote": None},
                {"event": " "},
                {"customer": "?"},
                {"at": T.replace(tzinfo=None)},
                {"consent": "true"},
                {"consent": 1},
            ]:
                with self.subTest(bad=bad), self.assertRaises(ValueError):
                    issue(s, **bad)
            self.assertEqual(issue(s, consent=None).status, "no_consent")
            self.assertEqual(
                issue(s, event="e2", quote="q2", consent=False).status, "no_consent"
            )
            self.assertEqual(s.counts("A"), {})

    def test_conflict_does_not_consume_corrected_event(self):
        with Ledger(self.path) as s:
            issue(s)
            with self.assertRaises(Conflict):
                issue(s, quote="other")
            with self.assertRaises(Conflict):
                s.record("A", "stop", "replied", "wrong", "q1", at=T)
            self.assertEqual(
                s.record("A", "stop", "replied", "p1", "q1", at=T).affected, 2
            )

    def test_overdue_reminders_expire_instead_of_piling_up(self):
        with Ledger(self.path) as s:
            issue(s)
            self.assertEqual(s.preview_due("A", at=later(73)), [("q1", 2)])
            self.assertEqual(s.counts("A"), {"expired": 1, "previewed": 1})

    def test_two_workers_cannot_both_consume_the_same_reminder(self):
        with Ledger(self.path) as s:
            issue(s)

        def poll(_):
            with Ledger(self.path) as worker:
                return worker.preview_due("A", at=later(24))

        with ThreadPoolExecutor(max_workers=2) as workers:
            self.assertCountEqual(list(workers.map(poll, range(2))), [[], [("q1", 1)]])

    def test_demo(self):
        frames = list(scenes(self.path))
        self.assertEqual(len(frames), 4)
        self.assertIn("7 cancelled", frames[-1][-1])
        self.assertIn("0 messages sent", frames[-1][-1])


if __name__ == "__main__":
    unittest.main()
