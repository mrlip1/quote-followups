import csv
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import redirect_stdout
from datetime import datetime, timedelta, timezone
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from zoneinfo import ZoneInfoNotFoundError

from demo import (
    bookings,
    business_hours,
    contact_gap,
    decisions,
    expiry,
    holidays,
    options,
    pause_demo,
    replies,
    review,
    scenes,
    weekend,
)
from followup import Conflict, Ledger, Result

T = datetime(2026, 12, 1, 9, tzinfo=timezone.utc)


def later(hours):
    return T + timedelta(hours=hours)


def issue(
    store,
    org="A",
    event="e1",
    quote="q1",
    customer="p1",
    consent=True,
    at=T,
    expires_at=None,
):
    return store.record(
        org,
        event,
        "issued",
        customer,
        quote,
        at=at,
        consent=consent,
        expires_at=expires_at,
    )


class FollowUpTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory(dir=Path(__file__).resolve().parent)
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "test.db"

    def test_replies_csv_and_final_queue(self):
        with redirect_stdout(StringIO()) as out:
            replies(self.path)
        self.assertEqual(
            out.getvalue(), Path(__file__).with_name("replies.csv").read_text()
        )
        rows = list(csv.DictReader(StringIO(out.getvalue())))
        self.assertEqual(
            [r["result"] for r in rows],
            ["automatic", "review", "replied", "duplicate", "preview"],
        )
        self.assertEqual([r["cancelled_now"] for r in rows], list("00200"))
        with Ledger(self.path) as s:
            self.assertEqual(
                s.counts("A"), {"cancelled": 2, "previewed": 1, "pending": 1}
            )
            self.assertEqual(s.preview_due("A", at=later(72)), [("Q-302", 2)])

    def test_auto_submitted_overrides_human_flag_without_stopping_quote(self):
        msg = "<estimate@office.example>"
        with Ledger(self.path) as s:
            issue(s)
            s.link_email("A", "p1", "q1", msg)
            for i, flag in enumerate(("Auto-Replied; owner=office", "auto-generated")):
                self.assertEqual(
                    s.email_reply(
                        "A",
                        f"auto{i}",
                        "p1",
                        at=later(1),
                        in_reply_to=msg,
                        auto_submitted=flag,
                        human_confirmed=True,
                    ),
                    Result("automatic"),
                )
            self.assertEqual(s.preview_due("A", at=later(24)), [("q1", 1)])
            s.link_email("A", "p1", "q1", "<reminder@office.example>")
            self.assertEqual(
                s.email_reply(
                    "A",
                    "real",
                    "p1",
                    at=later(25),
                    in_reply_to="<reminder@office.example>",
                    auto_submitted="No",
                    human_confirmed=True,
                ),
                Result("replied", 1),
            )
            self.assertEqual(s.counts("A"), {"previewed": 1, "cancelled": 1})

    def test_email_unknown_or_ambiguous_requires_review(self):
        msg = "<Quote@office.example>"
        with Ledger(self.path) as s:
            issue(s)
            s.link_email("A", "p1", "q1", msg)
            for parent, flag, human in (
                (msg, "no", False),
                (msg, None, "true"),
                (msg, None, 1),
                (msg, "x-other", True),
                (msg, "no\r\n", True),
                (msg, ["no", "auto-replied"], True),
                (msg, "", True),
                (None, None, True),
                (msg.lower(), None, True),
                (msg + " <second@office.example>", None, True),
            ):
                with self.subTest(parent=parent, flag=flag, human=human):
                    self.assertEqual(
                        s.email_reply(
                            "A",
                            "review",
                            "p1",
                            at=later(1),
                            in_reply_to=parent,
                            auto_submitted=flag,
                            human_confirmed=human,
                        ),
                        Result("review"),
                    )
            self.assertEqual(s.counts("A"), {"pending": 2})

    def test_email_is_scoped_to_office_and_customer(self):
        msg = "<one@office.example>"
        with Ledger(self.path) as s:
            issue(s)
            issue(s, org="B", quote="q2")
            s.link_email("A", "p1", "q1", msg)
            for office, customer in (("B", "p1"), ("A", "p2")):
                self.assertEqual(
                    s.email_reply(
                        office,
                        "answer",
                        customer,
                        at=later(1),
                        in_reply_to=msg,
                        human_confirmed=True,
                    ),
                    Result("review"),
                )
            s.link_email("B", "p1", "q2", msg)
            self.assertEqual(
                s.email_reply(
                    "B",
                    "answer",
                    "p1",
                    at=later(2),
                    in_reply_to=msg,
                    human_confirmed=True,
                ),
                Result("replied", 2),
            )
            self.assertEqual(s.preview_due("A", at=later(24)), [("q1", 1)])
            self.assertEqual(s.preview_due("B", at=later(24)), [])

    def test_email_link_is_immutable_and_requires_issued_quote(self):
        msg = "<private-token@office.example>"
        with Ledger(self.path) as s:
            issue(s)
            issue(s, event="e2", quote="q2")
            s.record("A", "early", "replied", "p1", "q3", at=T)
            for customer, quote in (("p2", "q1"), ("p1", "q3"), ("p1", "missing")):
                with self.assertRaises(Conflict):
                    s.link_email("A", customer, quote, msg)
            for invalid in (
                "",
                "no-brackets",
                "<a b@c>",
                "<a@b>\n",
                msg * 2,
                "<a@b@c>",
            ):
                with self.assertRaises(ValueError):
                    s.link_email("A", "p1", "q1", invalid)
            self.assertEqual(s.link_email("A", "p1", "q1", msg), Result("linked"))
        self.assertNotIn(msg.encode(), self.path.read_bytes())
        with Ledger(self.path) as s:
            self.assertEqual(s.link_email("A", "p1", "q1", msg), Result("duplicate"))
            with self.assertRaises(Conflict):
                s.link_email("A", "p1", "q2", msg)
            other = "<other@office.example>"
            s.link_email("A", "p1", "q2", other)
            s.email_reply(
                "A", "answer", "p1", at=later(2), in_reply_to=msg, human_confirmed=True
            )
            with self.assertRaises(Conflict):
                s.email_reply(
                    "A",
                    "answer",
                    "p1",
                    at=later(3),
                    in_reply_to=other,
                    human_confirmed=True,
                )
            self.assertEqual(s.preview_due("A", at=later(24)), [("q2", 1)])

    def test_linked_reply_never_reopens_or_overwrites_an_earlier_stop(self):
        msg = "<repair@office.example>"
        with Ledger(self.path) as s:
            issue(s)
            s.link_email("A", "p1", "q1", msg)
            s.record("A", "choice", "opted_out", "p1", at=later(1))
            self.assertEqual(
                s.email_reply(
                    "A",
                    "answer",
                    "p1",
                    at=later(2),
                    in_reply_to=msg,
                    human_confirmed=True,
                ),
                Result("already_stopped"),
            )
            self.assertEqual(next(s.report_rows("A", at=later(24)))[2], "opted_out")
            self.assertEqual(s.preview_due("A", at=later(72)), [])

    def test_options_sample_stops_three_quotes_and_leaves_service_alone(self):
        with redirect_stdout(StringIO()) as out:
            options(self.path)
        self.assertEqual(
            out.getvalue(), Path(__file__).with_name("options.csv").read_text()
        )
        rows = list(csv.DictReader(StringIO(out.getvalue())))
        self.assertEqual(
            [r["follow_up"] for r in rows],
            ["other_selected", "accepted", "other_selected", "open"],
        )
        with Ledger(self.path) as s:
            self.assertEqual(
                s.counts("A"), {"cancelled": 6, "previewed": 1, "pending": 1}
            )
            self.assertEqual(s.preview_due("A", at=later(72)), [("Q-104", 2)])

    def test_option_retry_checks_the_exact_set_and_preserves_earlier_reasons(self):
        with Ledger(self.path) as s:
            for q in ("q1", "q2", "q3"):
                issue(s, event=q, quote=q)
            s.record("A", "reply", "replied", "p1", "q1", at=later(1))
            s.record("A", "decline", "declined", "p1", "q3", at=later(1))
            event = ("A", "decision", "accepted", "p1", "q1")
            r = s.record(*event, at=later(2), alternatives=["q2", "q3"])
            self.assertEqual(r, Result("accepted", 2))
        with Ledger(self.path) as s:
            self.assertEqual(
                s.record(*event, at=later(3), alternatives=("q3", "q2")),
                Result("duplicate"),
            )
            for changed in ([], ["q2"], ["q2", "q4"]):
                with self.assertRaises(Conflict):
                    s.record(*event, at=later(4), alternatives=changed)
            s.record("A", "late", "replied", "p1", "q2", at=later(5))
            self.assertEqual(
                [r[2] for r in s.report_rows("A", at=later(6))],
                ["replied", "other_selected", "declined"],
            )

    def test_options_wrong_customer_rolls_back_all_changes(self):
        with Ledger(self.path) as s:
            issue(s)
            issue(s, event="e2", quote="q2")
            issue(s, event="e3", quote="q3", customer="p2")
            event = ("A", "choice", "accepted", "p1", "q1")
            with self.assertRaises(Conflict):
                s.record(*event, at=later(1), alternatives=["q2", "q3"])
            self.assertEqual(s.counts("A"), {"pending": 6})
            self.assertEqual(
                s.record(*event, at=later(2), alternatives=["q2"]),
                Result("accepted", 4),
            )
            self.assertEqual(s.preview_due("A", at=later(24)), [("q3", 1)])

    def test_options_early_booking_keeps_late_issues_stopped_in_only_one_office(self):
        with Ledger(self.path) as s:
            s.record("A", "b", "booked", "p1", "q1", at=T, alternatives=["q2"])
            for q in ("q1", "q2"):
                self.assertEqual(
                    issue(s, event=q, quote=q, at=later(1)), Result("existing")
                )
                issue(s, org="B", event=q, quote=q, at=later(1))
            with self.assertRaises(Conflict):
                issue(s, event="e3", quote="q2", customer="p2", at=later(2))
            self.assertEqual(s.preview_due("A", at=later(25)), [])
            self.assertEqual(s.preview_due("B", at=later(25)), [("q1", 1), ("q2", 1)])
            out = StringIO()
            s.write_booking_rate("A", out, start=T, end=later(24), at=later(25))
            self.assertEqual(
                next(csv.DictReader(StringIO(out.getvalue())))["booked"], "1"
            )

    def test_options_stop_a_paused_quote_but_cannot_recall_a_preview(self):
        with Ledger(self.path) as s:
            issue(s)
            issue(s, event="e2", quote="q2")
            s.pause("A", "q2", "check", at=later(10))
            self.assertEqual(s.preview_due("A", at=later(24)), [("q1", 1)])
            r = s.record(
                "A", "ok", "accepted", "p1", "q2", at=later(30), alternatives=["q1"]
            )
            self.assertEqual(r, Result("accepted", 3))
            s.resume("A", "q2", "check", at=later(40))
            self.assertEqual(s.preview_due("A", at=later(72)), [])
            self.assertEqual(s.counts("A"), {"previewed": 1, "cancelled": 3})

    def test_options_reject_ambiguous_requests_and_contradictory_winners(self):
        with Ledger(self.path) as s:
            issue(s)
            for bad in (None, "q2", ["q2", "q2"], ["q1"], [""], ["q 2"]):
                with self.assertRaises((TypeError, ValueError)):
                    s.record("A", "ok", "accepted", "p1", "q1", at=T, alternatives=bad)
            with self.assertRaises(ValueError):
                s.record("A", "ok", "replied", "p1", "q1", at=T, alternatives=["q2"])
            s.record("A", "ok", "accepted", "p1", "q1", at=T, alternatives=["q2"])
            for winner, others in (("q2", []), ("q3", ["q1"]), ("q3", ["q2"])):
                with self.assertRaises(Conflict):
                    s.record(
                        "A",
                        "b",
                        "booked",
                        "p1",
                        winner,
                        at=later(1),
                        alternatives=others,
                    )
            self.assertEqual(
                s.record(
                    "A", "b", "booked", "p1", "q1", at=later(1), alternatives=["q2"]
                ),
                Result("already_stopped"),
            )
            self.assertEqual(len(list(s.report_rows("A"))), 2)

    def test_options_concurrent_approvals_have_only_one_winner(self):
        with Ledger(self.path) as s:
            issue(s)
            issue(s, event="e2", quote="q2")

        def choose(pair):
            q, other = pair
            with Ledger(self.path) as s:
                try:
                    return s.record(
                        "A", q, "accepted", "p1", q, at=later(1), alternatives=[other]
                    )
                except Conflict:
                    return "conflict"

        with ThreadPoolExecutor(2) as workers:
            decisions = list(workers.map(choose, [("q1", "q2"), ("q2", "q1")]))
        self.assertCountEqual(decisions, [Result("accepted", 4), "conflict"])
        with Ledger(self.path) as s:
            self.assertCountEqual(
                [r[2] for r in s.report_rows("A")], ["accepted", "other_selected"]
            )

    def test_contact_gap_sample_with_reply_and_restart(self):
        with redirect_stdout(StringIO()) as output:
            contact_gap(self.path)
        self.assertEqual(
            output.getvalue(), Path(__file__).with_name("contact-gap.csv").read_text()
        )
        rows = list(csv.DictReader(StringIO(output.getvalue())))
        self.assertEqual(
            [r["new_preview"] for r in rows], ["Q-901", "", "", "", "Q-903"]
        )
        self.assertEqual(rows[2]["Q-902"], "cancelled")
        with Ledger(self.path) as s:
            self.assertEqual(s.preview_due("A", at=later(48)), [])
            self.assertEqual(
                s.counts("A"), {"cancelled": 2, "previewed": 2, "pending": 2}
            )

    def test_contact_gap_is_scoped_and_uses_actual_preview_time(self):
        with Ledger(self.path) as s:
            s.set_contact_gap("A", 4)
            issue(s)
            issue(s, event="e2", quote="q2", at=later(1))
            issue(s, event="e3", quote="q3", customer="p2")
            issue(s, org="B")
            issue(s, org="B", event="e2", quote="q2")
            # Both quotes were due long ago. Pick the oldest for each customer.
            self.assertEqual(s.preview_due("A", at=later(30)), [("q1", 1), ("q3", 1)])
            self.assertEqual(s.preview_due("B", at=later(30)), [("q1", 1), ("q2", 1)])
            s.record("A", "reply", "replied", "p1", "q1", at=later(31))
        with Ledger(self.path) as s:
            self.assertEqual(
                s.preview_due("A", at=later(34) - timedelta(seconds=1)), []
            )
            self.assertEqual(s.preview_due("A", at=later(34)), [("q2", 1)])

    def test_gap_keeps_original_age_limit_and_expiry(self):
        with Ledger(self.path) as s:
            s.set_contact_gap("A", 24)
            issue(s, event="e2", quote="q2")
            issue(s)
            issue(s, event="e3", quote="q3", at=later(1), expires_at=later(48))
            self.assertEqual(s.preview_due("A", at=later(24)), [("q1", 1)])
            self.assertEqual(s.preview_due("A", at=later(48)), [])
            self.assertEqual(
                s.counts("A"),
                {"previewed": 1, "expired": 1, "cancelled": 2, "pending": 2},
            )

    def test_contact_gap_survives_invalid_changes_and_can_be_disabled(self):
        with Ledger(self.path) as s:
            issue(s)
            issue(s, event="e2", quote="q2", at=later(1))
            self.assertEqual(s.preview_due("A", at=later(24)), [("q1", 1)])
            s.set_contact_gap("A", 1)
            s.set_contact_gap("A", 8)
            for bad in (False, True, 1.5, "4", -1, 0, 25):
                with self.assertRaises(ValueError):
                    s.set_contact_gap("A", bad)
            self.assertEqual(s.preview_due("A", at=later(25)), [])
            s.set_contact_gap("A", None)
            self.assertEqual(s.preview_due("A", at=later(25)), [("q2", 1)])

    def test_contact_gap_serializes_simultaneous_pickups(self):
        with Ledger(self.path) as s:
            s.set_contact_gap("A", 12)
            issue(s)
            issue(s, event="e2", quote="q2")

        def check(_):
            with Ledger(self.path) as s:
                return s.preview_due("A", at=later(24))

        with ThreadPoolExecutor(max_workers=4) as workers:
            results = list(workers.map(check, range(4)))
        self.assertCountEqual(results, [[("q1", 1)], [], [], []])
        with Ledger(self.path) as s:
            self.assertEqual(s.preview_due("A", at=later(36)), [("q2", 1)])

    def test_holiday_demo_keeps_only_one_monday_preview(self):
        with redirect_stdout(StringIO()) as output:
            holidays(self.path)
        self.assertEqual(
            output.getvalue(), Path(__file__).with_name("holidays.csv").read_text()
        )
        rows = list(csv.DictReader(StringIO(output.getvalue())))
        self.assertEqual(len(rows), 9)
        self.assertEqual(
            [r["first"] for r in rows[::3]], ["pending", "pending", "previewed"]
        )
        self.assertEqual(
            [r["next_due_utc"] for r in rows[::3]],
            ["2026-12-28T20:30:00Z"] * 2 + ["2026-12-30T20:30:00Z"],
        )
        for row in rows[1::3] + rows[2::3]:
            self.assertEqual((row["first"], row["second"]), ("cancelled", "cancelled"))
        self.assertEqual(rows[1]["follow_up"], "replied")
        self.assertEqual(rows[-1]["follow_up"], "expired")
        with Ledger(self.path) as s:
            self.assertEqual(
                s.counts("A"), {"cancelled": 4, "previewed": 1, "pending": 1}
            )
            self.assertEqual(
                s.preview_due(
                    "A", at=datetime.fromisoformat(rows[-1]["new_york_time"])
                ),
                [],
            )

    def test_holidays_are_office_local_even_when_utc_has_rolled_over(self):
        # 21:00 in New York on Dec 1, already Dec 2 in UTC.
        t = datetime(2026, 12, 2, 2, tzinfo=timezone.utc)
        with Ledger(self.path) as s:
            for org in ("A", "B"):
                s.set_weekday_hours(org, "America/New_York", 20, 24)
                issue(s, org=org, at=t - timedelta(days=1))
            s.set_closed_dates("A", ["2026-12-01"])
        with Ledger(self.path) as s:
            self.assertEqual(s.preview_due("A", at=t), [])
            self.assertEqual(s.preview_due("B", at=t), [("q1", 1)])
            # The elapsed deadline stays fixed and the preview is now a day late.
            self.assertEqual(s.preview_due("A", at=t + timedelta(days=1)), [])
            self.assertEqual(s.counts("A"), {"expired": 1, "pending": 1})

    def test_closure_at_next_opening_and_quote_received_on_closed_date(self):
        with Ledger(self.path) as s:
            s.set_weekday_hours("A", "UTC", business_delays=(8, 16))
            s.set_closed_dates("A", ["2026-12-02", "2026-12-02", "2026-12-03"])
        with Ledger(self.path) as s:
            issue(s)  # Tue 09:00 plus 8h hits closing. Next opening is Fri 09:00.
            issue(s, event="e2", quote="q2", at=later(24))
            self.assertEqual(s.preview_due("A", at=later(48)), [])
            self.assertEqual(s.preview_due("A", at=later(72)), [("q1", 1)])
            self.assertEqual(s.preview_due("A", at=later(144)), [("q1", 2), ("q2", 1)])

    def test_closed_dates_replace_atomically_and_clear_without_rescheduling(self):
        with Ledger(self.path) as s:
            with self.assertRaises(ValueError):
                s.set_closed_dates("A", ["2026-12-01"])
            s.set_weekday_hours("A", "UTC", business_delays=(1, 2))
            s.set_closed_dates("A", ["2026-12-02"])
            s.set_closed_dates("A", ["2026-12-01"])
            for bad in ("2026-12-02", None):
                with self.subTest(bad=bad), self.assertRaises(TypeError):
                    s.set_closed_dates("A", bad)
            for bad in (
                [None],
                ["20261201"],
                ["2026-12-02", "2026-02-29"],
                [T],
            ):
                with self.subTest(bad=bad), self.assertRaises(ValueError):
                    s.set_closed_dates("A", bad)
            issue(s)
            s.set_closed_dates("A", [])
            issue(s, event="e2", quote="q2")
            self.assertEqual(s.preview_due("A", at=later(1)), [("q2", 1)])
            self.assertEqual(s.preview_due("A", at=later(2)), [("q2", 2)])
            self.assertEqual(s.preview_due("A", at=later(25)), [("q1", 1)])

    def test_closing_an_existing_due_day_still_honors_expiry_and_opt_out(self):
        with Ledger(self.path) as s:
            s.set_weekday_hours("A", "UTC", business_delays=(1, 4))
            issue(s, expires_at=later(2))
            issue(s, event="e2", quote="q2", customer="p2")
            s.set_closed_dates("A", ["2026-12-01"])
            self.assertEqual(s.preview_due("A", at=later(1)), [])
            s.record("A", "stop", "opted_out", "p2", at=later(1))
            self.assertEqual(s.preview_due("A", at=later(2)), [])
            self.assertEqual(s.counts("A"), {"cancelled": 4})
            s.set_closed_dates("A", [])
            self.assertEqual(s.preview_due("A", at=later(3)), [])

    def test_business_demo_counts_hours_across_the_fall_clock_change(self):
        with redirect_stdout(StringIO()) as output:
            business_hours(self.path)
        self.assertEqual(
            output.getvalue(),
            Path(__file__).with_name("business-hours.csv").read_text(),
        )
        rows = list(csv.DictReader(StringIO(output.getvalue())))
        self.assertEqual(
            [r["first"] for r in rows[::2]], ["pending", "previewed", "previewed"]
        )
        self.assertEqual(
            [r["next_due_utc"] for r in rows[::2]],
            ["2026-11-02T20:30:00Z", "2026-11-04T20:30:00Z", ""],
        )
        for row in rows[1::2]:
            self.assertEqual(
                (row["follow_up"], row["first"], row["second"]),
                ("replied", "cancelled", "cancelled"),
            )
        with Ledger(self.path) as s:
            self.assertEqual(s.counts("A"), {"cancelled": 2, "previewed": 2})
            self.assertEqual(
                s.preview_due(
                    "A", at=datetime.fromisoformat(rows[-1]["new_york_time"])
                ),
                [],
            )

    def test_business_delays_survive_restart_and_spring_clock_change(self):
        friday = datetime(2026, 3, 6, 21, 47, 12, tzinfo=timezone.utc)
        monday = datetime(2026, 3, 9, 20, 47, 12, tzinfo=timezone.utc)
        with Ledger(self.path) as s:
            s.set_weekday_hours("A", "America/New_York", business_delays=(8, 16))
        with Ledger(self.path) as s:
            issue(s, at=friday)
            issue(s, org="B", at=friday)
            self.assertEqual(
                s.preview_due("B", at=friday + timedelta(days=1)), [("q1", 1)]
            )
            self.assertEqual(s.preview_due("A", at=monday - timedelta(seconds=1)), [])
            self.assertEqual(s.preview_due("A", at=monday), [("q1", 1)])
            self.assertEqual(
                s.preview_due("A", at=monday + timedelta(days=1)), [("q1", 2)]
            )

    def test_business_delay_at_close_rolls_to_open_before_expiry_check(self):
        friday = T + timedelta(days=3)
        monday = friday + timedelta(days=3)
        with Ledger(self.path) as s:
            s.set_weekday_hours("A", "UTC", business_delays=(8, 16))
            self.assertEqual(
                issue(s, at=friday, expires_at=monday), Result("outside_validity")
            )
            issue(s, at=friday, event="e2", quote="q2")
            issue(s, at=friday + timedelta(hours=8), event="e3", quote="q3")
            issue(s, at=friday + timedelta(days=1), event="e4", quote="q4")
            self.assertEqual(s.preview_due("A", at=friday + timedelta(hours=8)), [])
            self.assertEqual(s.preview_due("A", at=monday), [("q2", 1)])
            self.assertEqual(
                s.preview_due("A", at=monday + timedelta(days=1)),
                [("q2", 2), ("q3", 1), ("q4", 1)],
            )

    def test_short_delays_skip_a_superseded_step_on_late_pickup(self):
        with Ledger(self.path) as s:
            s.set_weekday_hours("A", "UTC", business_delays=(2, 4))
            issue(s)
            issue(s, event="e2", quote="q2")
            s.pause("A", "q2", "review", at=later(1))
            self.assertEqual(s.preview_due("A", at=later(5)), [("q1", 2)])
            self.assertEqual(s.resume("A", "q2", "review", at=later(5)).affected, 2)
            self.assertEqual(
                s.counts("A"), {"expired": 1, "previewed": 1, "cancelled": 2}
            )

    def test_switch_to_elapsed_time_only_affects_new_quotes(self):
        with Ledger(self.path) as s:
            s.set_weekday_hours("A", "UTC", business_delays=(1, 3))
            issue(s)
            s.set_weekday_hours("A", "UTC")
            self.assertEqual(issue(s, at=later(1)), Result("duplicate"))
            self.assertEqual(issue(s, event="retry", at=later(1)), Result("existing"))
            issue(s, event="e2", quote="q2", at=later(1))
            self.assertEqual(s.preview_due("A", at=later(1)), [("q1", 1)])
            self.assertEqual(s.preview_due("A", at=later(3)), [("q1", 2)])
            self.assertEqual(s.preview_due("A", at=later(25)), [("q2", 1)])

    def test_invalid_delays_keep_previous_hours_and_delays(self):
        with Ledger(self.path) as s:
            s.set_weekday_hours("A", "UTC", business_delays=(1, 2))
            for pair in (
                (),
                (2,),
                (0, 2),
                (3, 3),
                (2, 1),
                (True, 2),
                (1, 2.0),
                (2, 8761),
                "12",
            ):
                with self.subTest(pair=pair), self.assertRaises(ValueError):
                    s.set_weekday_hours("A", "UTC", 12, 16, business_delays=pair)
            issue(s)
            self.assertEqual(s.preview_due("A", at=later(1)), [("q1", 1)])

    def review_list(self, store, at, org="A"):
        output = StringIO()
        store.write_review(org, output, at=at)
        return list(csv.DictReader(StringIO(output.getvalue())))

    def rate(self, store, start=T, end=None, at=None, org="A"):
        output = StringIO()
        store.write_booking_rate(
            org, output, start=start, end=end or later(24), at=at or later(72)
        )
        (row,) = csv.DictReader(StringIO(output.getvalue()))
        return row["quotes"], row["booked"], row["booked_pct"]

    def test_booking_rate_sample_survives_retries_and_replies(self):
        with redirect_stdout(StringIO()) as output:
            bookings(self.path)
        self.assertEqual(
            output.getvalue(), Path(__file__).with_name("bookings.csv").read_text()
        )
        with Ledger(self.path) as s:
            self.assertEqual(self.rate(s, at=later(47)), ("4", "1", "25.00"))
            self.assertEqual(self.rate(s, at=later(48)), ("4", "2", "50.00"))
            self.assertEqual(s.counts("A"), {"cancelled": 8})

    def test_booking_rate_uses_first_issue_and_exclusive_end(self):
        with Ledger(self.path) as s:
            issue(s, at=later(-1))
            issue(s, event="retry", at=later(1))
            issue(s, event="first", quote="first")
            issue(s, event="last", quote="last", at=later(24) - timedelta(seconds=1))
            issue(s, event="next", quote="next", at=later(24))
            for quote in ("q1", "last", "next"):
                s.record("A", "book-" + quote, "booked", "p1", quote, at=later(25))
            east = timezone(timedelta(hours=3))
            self.assertEqual(
                self.rate(s, start=T.astimezone(east)), ("2", "1", "50.00")
            )
            self.assertEqual(
                self.rate(s, start=later(24), end=later(48)), ("1", "1", "100.00")
            )
            self.assertEqual(
                self.rate(s, start=later(48), end=later(72)), ("0", "0", "")
            )

    def test_booking_rate_separates_offices_and_leaves_reminders_alone(self):
        with Ledger(self.path) as s:
            issue(s)
            issue(s, org="B")
            s.record("B", "book", "booked", "p1", "q1", at=later(1))
            s.record("A", "other", "booked", "p1", "unknown", at=later(1))
            changes = s.db.total_changes
            self.assertEqual(self.rate(s), ("1", "0", "0.00"))
            self.assertEqual(self.rate(s, org="B"), ("1", "1", "100.00"))
            self.assertEqual(s.db.total_changes, changes)
            self.assertEqual(s.preview_due("A", at=later(24)), [("q1", 1)])

    def test_booking_before_issue_and_repeated_booking_count_once(self):
        with Ledger(self.path) as s:
            s.record("A", "book", "booked", "p1", "q1", at=later(-1))
            issue(s)
            issue(s, event="e2", quote="q2", consent=False)
            issue(s, event="e3", quote="q3")
            s.record("A", "again", "booked", "p1", "q1", at=later(2))
            s.record("A", "approved", "accepted", "p1", "q2", at=later(3))
            self.assertEqual(self.rate(s), ("3", "1", "33.33"))

    def test_booking_rate_rejects_bad_windows_before_writing(self):
        with Ledger(self.path) as s:
            for start, end, cutoff in [
                (T, T, later(4)),
                (later(3), later(2), later(4)),
                (T, later(2), later(1)),
                (T, later(2), later(4).replace(tzinfo=None)),
                (T.replace(microsecond=1), later(2), later(4)),
            ]:
                output = StringIO()
                with self.assertRaises(ValueError):
                    s.write_booking_rate("A", output, start=start, end=end, at=cutoff)
                self.assertEqual(output.getvalue(), "")

    def test_pause_sample_and_reply_during_price_check(self):
        with redirect_stdout(StringIO()) as output:
            pause_demo(self.path)
        self.assertEqual(
            output.getvalue(), Path(__file__).with_name("pause.csv").read_text()
        )
        rows = list(csv.reader(StringIO(output.getvalue())))[1:]
        self.assertEqual(
            [r[2] for r in rows],
            ["paused", "paused", "open", "replied", "open", "replied"],
        )
        self.assertEqual([r[5] for r in rows if r[5]], ["2026-12-04T09:00:00Z"])
        with Ledger(self.path) as s:
            self.assertEqual(s.counts("A"), {"cancelled": 3, "previewed": 1})
            self.assertEqual(s.preview_due("A", at=later(72)), [])
            self.assertEqual(
                [r["quote"] for r in self.review_list(s, later(96))], ["Q-501"]
            )

    def test_pause_skips_only_due_steps_and_only_on_one_quote(self):
        with Ledger(self.path) as s:
            issue(s)
            issue(s, event="e2", quote="q2")
            issue(s, org="B")
            self.assertEqual(
                s.pause("A", "q1", "check", at=later(22)), Result("paused")
            )
        with Ledger(self.path) as s:
            self.assertEqual(s.preview_due("A", at=later(24)), [("q2", 1)])
            self.assertEqual(s.preview_due("B", at=later(24)), [("q1", 1)])
            self.assertEqual(
                next(s.report_rows("A", at=later(24)))[2:],
                ("paused", "pending", "pending", None),
            )
            self.assertEqual(
                s.resume("A", "q1", "check", at=later(24)), Result("pause_ended", 1)
            )
            self.assertEqual(s.preview_due("A", at=later(24)), [])
            self.assertEqual(s.preview_due("A", at=later(72)), [("q1", 2), ("q2", 2)])

    def test_pause_retries_cannot_lift_a_later_hold(self):
        with Ledger(self.path) as s:
            issue(s)
            s.pause("A", "q1", "first", at=T)
            self.assertEqual(s.resume("A", "q1", "first", at=later(4)).affected, 0)
            self.assertEqual(
                s.pause("A", "q1", "first", at=later(5)), Result("duplicate")
            )
            self.assertEqual(s.preview_due("A", at=later(24)), [("q1", 1)])
            s.pause("A", "q1", "second", at=later(25))
        with Ledger(self.path) as s:
            self.assertEqual(
                s.pause("A", "q1", "second", at=later(26)), Result("duplicate")
            )
            self.assertEqual(
                s.resume("A", "q1", "first", at=later(27)), Result("duplicate")
            )
            with self.assertRaises(Conflict):
                s.pause("A", "q1", "third", at=later(28))
            self.assertEqual(s.preview_due("A", at=later(96)), [])
            self.assertEqual(self.review_list(s, later(96)), [])
            self.assertEqual(s.resume("A", "q1", "second", at=later(97)).affected, 1)
            self.assertEqual(s.counts("A"), {"previewed": 1, "cancelled": 1})
            self.assertEqual(self.review_list(s, later(98)), [])

    def test_pause_does_not_override_opt_out_contact_or_expiry(self):
        with Ledger(self.path) as s:
            for n in ("1", "2", "3"):
                issue(
                    s,
                    event="e" + n,
                    customer="c" + n,
                    quote="q" + n,
                    expires_at=later(30),
                )
                s.pause("A", "q" + n, "hold", at=T)
            s.record("A", "stop", "opted_out", "c1", at=later(1))
            s.record("A", "call", "staff_contact", "c2", "q2", at=later(2))
            for hour in (30, 31):
                rows = list(s.report_rows("A", at=later(hour)))
                self.assertEqual(
                    [r[2] for r in rows], ["opted_out", "staff_contact", "expired"]
                )
                self.assertTrue(
                    all(r[3:] == ("cancelled", "cancelled", None) for r in rows)
                )
                if hour == 30:
                    for n in ("1", "2", "3"):
                        s.resume("A", "q" + n, "hold", at=later(30))
            self.assertEqual(s.preview_due("A", at=later(31)), [])
            self.assertEqual(s.counts("A"), {"cancelled": 6})

    def test_pause_hides_an_open_quote_already_due_for_review(self):
        with Ledger(self.path) as s:
            issue(s)
            s.preview_due("A", at=later(72))
            self.assertEqual(len(self.review_list(s, later(96))), 1)
            s.pause("A", "q1", "check", at=later(96))
            self.assertEqual(self.review_list(s, later(97)), [])
            s.resume("A", "q1", "check", at=later(98))
            self.assertEqual(self.review_list(s, later(98))[0]["reason"], "no_reply")

    def test_invalid_pauses_leave_the_schedule_unchanged(self):
        with Ledger(self.path) as s:
            issue(s, consent=False)
            issue(s, quote="q2", event="e2", expires_at=later(5))
            for quote in ("unknown", "q1", "q2"):
                with self.assertRaises(Conflict):
                    s.pause("A", quote, "hold", at=later(5))
            issue(s, quote="q3", event="e3")
            with self.assertRaises(ValueError):
                s.pause("A", "q3", "", at=later(6))
            s.pause("A", "q3", "hold", at=later(7))
            with self.assertRaises(Conflict):
                s.resume("A", "q3", "hold", at=later(6))
            with self.assertRaises(Conflict):
                s.resume("A", "q3", "wrong", at=later(8))
            self.assertEqual(s.preview_due("A", at=later(24)), [])

    def test_concurrent_resume_and_pickup_cannot_replay_due_reminder(self):
        with Ledger(self.path) as s:
            issue(s)
            s.pause("A", "q1", "check", at=later(20))

        def worker(action):
            with Ledger(self.path) as s:
                if action == "resume":
                    return s.resume("A", "q1", "check", at=later(25))
                return s.preview_due("A", at=later(25))

        with ThreadPoolExecutor(max_workers=3) as workers:
            results = list(workers.map(worker, ("resume", "read", "resume")))
        self.assertEqual(results[1], [])
        self.assertCountEqual(
            results[::2], [Result("pause_ended", 1), Result("duplicate")]
        )
        with Ledger(self.path) as s:
            self.assertEqual(s.preview_due("A", at=later(72)), [("q1", 2)])

    def test_review_sample_matches_after_restart(self):
        with redirect_stdout(StringIO()) as output:
            review(self.path)
        self.assertEqual(
            output.getvalue(), Path(__file__).with_name("review.csv").read_text()
        )
        with Ledger(self.path) as s:
            self.assertEqual(s.counts("A"), {"previewed": 9, "expired": 1})
            rows = self.review_list(s, later(120))
            self.assertEqual(
                [(r["quote"], r["reason"], r["review_from_utc"]) for r in rows],
                [
                    ("Q-400", "missed_final", "2026-12-05T09:00:00Z"),
                    ("Q-401", "no_reply", "2026-12-06T09:00:00Z"),
                ],
            )
            self.assertEqual(s.preview_due("A", at=later(120)), [])

    def test_handoff_example_matches_and_preserves_the_review_list(self):
        with redirect_stdout(StringIO()) as output:
            review(self.path, handoff=True)
        self.assertEqual(
            output.getvalue(), Path(__file__).with_name("handoff.csv").read_text()
        )
        rows = list(csv.DictReader(StringIO(output.getvalue())))
        self.assertEqual(
            [(r["quote"], r["reviewer"], r["route"]) for r in rows],
            [
                ("Q-400", "Lee", "overdue"),
                ("Q-401", "Sam", "assigned"),
                ("Q-405", "Lee", "unassigned"),
            ],
        )
        with Ledger(self.path) as s:
            plain = self.review_list(s, later(120))
            self.assertEqual([{k: row[k] for k in plain[0]} for row in rows], plain)
            self.assertEqual(s.preview_due("A", at=later(120)), [])

    def handoff_list(self, store, at, *assignments, **options):
        out = StringIO()
        store.write_handoff(
            "A", out, at=at, assignments=assignments, manager="lead", **options
        )
        return list(csv.DictReader(StringIO(out.getvalue())))

    def test_reassignment_uses_current_roster_without_resetting_escalation(self):
        old = ("A", "q1", "p1", "old")
        new = ("A", "q1", "p1", "new")
        with Ledger(self.path) as s:
            issue(s)
            s.preview_due("A", at=later(24))
            s.preview_due("A", at=later(78))
            self.assertEqual(self.handoff_list(s, later(101), old), [])
            (first,) = self.handoff_list(s, later(102), old, old)
            self.assertEqual(first["reviewer"], "old")
        with Ledger(self.path) as s:
            changes = s.db.total_changes
            deadline = later(105)
            (before,) = self.handoff_list(
                s, deadline - timedelta(seconds=1), new, escalate_hours=3
            )
            self.assertEqual(before["reviewer"], "new")
            (after,) = self.handoff_list(s, deadline, new, escalate_hours=3)
            self.assertEqual(after["assigned_to"], "new")
            self.assertEqual(after["reviewer"], "lead")
            self.assertEqual(after["route"], "overdue")
            self.assertEqual(after["review_from_utc"], first["review_from_utc"])
            self.assertEqual(s.db.total_changes, changes)
            s.record("A", "call", "staff_contact", "p1", "q1", at=deadline)
            self.assertEqual(self.handoff_list(s, deadline, new), [])

    def test_handoff_never_guesses_by_customer_or_quote_number_alone(self):
        with Ledger(self.path) as s:
            for org in "AB":
                issue(s, org=org)
                s.preview_due(org, at=later(96))
            for roster in [
                [],
                [("A", "q1", "another", "wrong")],
                [("B", "q1", "p1", "wrong")],
                [("A", "q2", "p1", "wrong")],
            ]:
                (row,) = self.handoff_list(s, later(96), *roster)
                self.assertEqual(row["assigned_to"], "")
                self.assertEqual(row["route"], "unassigned")
                self.assertEqual(row["reviewer"], "lead")
            s.pause("A", "q1", "check", at=later(97))
            self.assertEqual(self.handoff_list(s, later(120)), [])

    def test_invalid_handoff_inputs_fail_before_writing(self):
        entry = ("A", "q1", "p1", "Jo")
        with Ledger(self.path) as s:
            issue(s)
            s.preview_due("A", at=later(96))
            for bad in [
                ("A", "q1", "p1", "Sam"),
                ("A", "q1", "p2", "Jo"),
                ("A", "q1", "p1", "=bad"),
                ("A", "q1", "p1"),
                "abcd",
            ]:
                out = StringIO()
                with self.assertRaises(ValueError):
                    s.write_handoff(
                        "A", out, at=later(97), assignments=[entry, bad], manager="M"
                    )
                self.assertEqual(out.getvalue(), "")
            for delay in (0, -1, 8761, True, 1.25, "24"):
                with self.assertRaises(ValueError):
                    self.handoff_list(s, later(97), entry, escalate_hours=delay)
            with self.assertRaises(ValueError):
                s.write_handoff("A", StringIO(), at=T, assignments=[], manager="")

    def test_review_waits_a_day_from_actual_pickup_and_honors_quote_expiry(self):
        with Ledger(self.path) as s:
            issue(s, expires_at=later(115))
            s.preview_due("A", at=later(24))
            s.preview_due("A", at=later(90))
        with Ledger(self.path) as s:
            before = s.db.total_changes
            self.assertEqual(self.review_list(s, later(114) - timedelta(seconds=1)), [])
            for _ in range(2):
                (row,) = self.review_list(s, later(114))
                self.assertEqual(row["review_from_utc"], "2026-12-06T03:00:00Z")
                self.assertEqual(row["reason"], "no_reply")
            self.assertEqual(self.review_list(s, later(115)), [])
            self.assertEqual(s.db.total_changes, before)

    def test_missed_final_requires_queue_check_and_is_scoped_to_office(self):
        with Ledger(self.path) as s:
            for org in ("A", "B"):
                issue(s, org=org)
                s.preview_due(org, at=later(24))
                self.assertEqual(self.review_list(s, later(96), org), [])
                self.assertEqual(s.preview_due(org, at=later(96)), [])
            s.record("A", "call", "staff_contact", "p1", "q1", at=later(96))
            self.assertEqual(self.review_list(s, later(96)), [])
            (row,) = self.review_list(s, later(96), "B")
            self.assertEqual(row["reason"], "missed_final")
            s.record("B", "stop", "opted_out", "p1", at=later(97))
            self.assertEqual(self.review_list(s, later(97), "B"), [])

    def test_staff_contact_stops_pending_previews_only_for_that_quote(self):
        with Ledger(self.path) as s:
            issue(s)
            issue(s, event="e2", quote="q2")
            s.preview_due("A", at=later(24))
            result = s.record("A", "call", "staff_contact", "p1", "q1", at=later(25))
            self.assertEqual(result, Result("staff_contact", 1))
        with Ledger(self.path) as s:
            result = s.record("A", "call", "staff_contact", "p1", "q1", at=later(26))
            self.assertEqual(result.status, "duplicate")
            self.assertEqual(s.preview_due("A", at=later(72)), [("q2", 2)])
            self.assertEqual(next(s.report_rows("A", at=later(96)))[2], "staff_contact")
            self.assertEqual(
                [r["quote"] for r in self.review_list(s, later(96))], ["q2"]
            )
            s.record("A", "b", "booked", "p1", "q2", at=later(97))
            self.assertEqual(self.review_list(s, later(97)), [])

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

    def test_quote_decisions_stop_only_the_matching_quote(self):
        decisions = ("accepted", "declined", "changes_requested")
        with Ledger(self.path) as s:
            for kind in decisions:
                issue(s, event="issue_" + kind, quote=kind)
                result = s.record("A", kind, kind, "p1", kind, at=later(2))
                self.assertEqual(result, Result(kind, 2))
            issue(s, event="revision", quote="q2", at=later(3))
        with Ledger(self.path) as s:
            for kind in decisions:
                retry = s.record("A", kind, kind, "p1", kind, at=later(4))
                self.assertEqual(retry, Result("duplicate"))
            with self.assertRaises(Conflict):
                s.record("A", "accepted", "declined", "p1", "accepted", at=later(4))
            self.assertEqual(s.preview_due("A", at=later(27)), [("q2", 1)])
            self.assertEqual(s.preview_due("A", at=later(75)), [("q2", 2)])
            self.assertEqual(s.counts("A"), {"cancelled": 6, "previewed": 2})

    def test_early_decision_and_late_approval_survive_restart(self):
        with Ledger(self.path) as s:
            s.record("A", "d", "declined", "p1", "q1", at=T)
            issue(s, event="e2", quote="q2")
            self.assertEqual(s.preview_due("A", at=later(24)), [("q2", 1)])
        with Ledger(self.path) as s:
            self.assertEqual(issue(s, at=later(25)).affected, 0)
            decision = s.record("A", "a", "accepted", "p1", "q2", at=later(26))
            self.assertEqual(decision, Result("accepted", 1))
            self.assertEqual(s.preview_due("A", at=later(72)), [])
            self.assertEqual(s.counts("A"), {"cancelled": 1, "previewed": 1})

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

    def test_cutoff_is_exclusive_and_local_to_one_office(self):
        with Ledger(self.path) as s:
            self.assertEqual(issue(s, expires_at=later(24)), Result("outside_validity"))
            self.assertEqual(
                issue(s, org="B", expires_at=later(72)), Result("scheduled", 1)
            )
        with Ledger(self.path) as s:
            self.assertEqual(s.preview_due("A", at=later(24)), [])
            self.assertEqual(s.preview_due("B", at=later(24)), [("q1", 1)])
            self.assertEqual(s.preview_due("B", at=later(72)), [])
            self.assertEqual(
                next(s.report_rows("B", at=later(72)))[2:],
                ("expired", "previewed", "cancelled", None),
            )

    def test_delayed_worker_and_read_only_report_agree_at_cutoff(self):
        with Ledger(self.path) as s:
            issue(s, expires_at=later(26))
        with Ledger(self.path) as s:
            before = next(s.report_rows("A", at=later(25)))
            self.assertEqual(
                before[2:], ("open", "pending", "cancelled", "2026-12-02T09:00:00Z")
            )
            row = next(s.report_rows("A", at=later(26)))
            self.assertEqual(row[2:], ("expired", "cancelled", "cancelled", None))
            self.assertEqual(s.counts("A"), {"pending": 1, "cancelled": 1})
            self.assertEqual(s.preview_due("A", at=later(26)), [])
            self.assertEqual(s.counts("A"), {"cancelled": 2})
            self.assertEqual(next(s.report_rows("A", at=later(27))), row)
            self.assertEqual(s.preview_due("A", at=later(25)), [])

    def test_retry_cannot_move_or_remove_expiry(self):
        with Ledger(self.path) as s:
            issue(s, expires_at=later(26))
        with Ledger(self.path) as s:
            equivalent = later(26).astimezone(timezone(timedelta(hours=3)))
            self.assertEqual(
                issue(s, at=later(3), expires_at=equivalent), Result("duplicate")
            )
            for event in ("e1", "new"):
                for cutoff in (None, later(25), later(90)):
                    with (
                        self.subTest(event=event, cutoff=cutoff),
                        self.assertRaises(Conflict),
                    ):
                        issue(s, event=event, at=later(3), expires_at=cutoff)
            self.assertEqual(
                issue(s, event="new", expires_at=equivalent), Result("existing")
            )
            self.assertEqual(s.preview_due("A", at=later(27)), [])

    def test_expired_intake_does_not_schedule_and_invalid_times_roll_back(self):
        with Ledger(self.path) as s:
            with self.assertRaises(ValueError):
                issue(s, expires_at=T.replace(tzinfo=None))
            with self.assertRaises(ValueError):
                s.record("A", "book", "booked", "p1", "q1", at=T, expires_at=later(26))
            self.assertEqual(issue(s, expires_at=T, at=later(2)), Result("expired"))
            self.assertEqual(s.counts("A"), {"cancelled": 2})
            self.assertEqual(s.preview_due("A", at=later(26)), [])

    def test_early_reply_beats_expiry_and_does_not_reopen_on_retry(self):
        with Ledger(self.path) as s:
            s.record("A", "reply", "replied", "p1", "q1", at=T)
            self.assertEqual(
                issue(s, at=later(1), expires_at=later(50)), Result("existing")
            )
            self.assertEqual(
                issue(s, at=later(2), expires_at=later(50)), Result("duplicate")
            )
            self.assertEqual(next(s.report_rows("A", at=later(51)))[2], "replied")
            self.assertEqual(s.counts("A"), {})

    def test_expiry_csv_matches_replay_and_next_check(self):
        with redirect_stdout(StringIO()) as output:
            expiry(self.path)
        self.assertEqual(
            output.getvalue(), Path(__file__).with_name("expiry.csv").read_text()
        )
        rows = list(csv.DictReader(StringIO(output.getvalue())))
        self.assertEqual(
            [r["quote"] for r in rows if r["follow_up"] == "expired"],
            ["Q-206", "Q-207"],
        )
        self.assertEqual(
            [r["quote"] for r in rows if r["reminder_1"] == "previewed"],
            ["Q-208", "Q-209"],
        )
        self.assertEqual([r["quote"] for r in rows if r["next_due_utc"]], ["Q-209"])
        with Ledger(self.path) as s:
            self.assertEqual(s.preview_due("A", at=later(27)), [])
            self.assertEqual(s.preview_due("A", at=later(72)), [("Q-209", 2)])

    def test_weekday_hours_survive_restart_and_apply_to_one_office(self):
        with Ledger(self.path) as s:
            s.set_weekday_hours("A", "America/New_York")
            issue(s)
            issue(s, org="B")
        with Ledger(self.path) as s:
            self.assertEqual(s.preview_due("A", at=later(24)), [])
            self.assertEqual(s.preview_due("B", at=later(24)), [("q1", 1)])
            self.assertEqual(
                s.preview_due("A", at=later(29) - timedelta(seconds=1)), []
            )
            self.assertEqual(s.preview_due("A", at=later(29)), [("q1", 1)])
            self.assertEqual(s.preview_due("A", at=later(29)), [])

    def test_closing_time_does_not_reset_age_or_block_cancellation(self):
        with Ledger(self.path) as s:
            s.set_weekday_hours("A", "UTC", 8, 9)
            issue(s)
            issue(s, event="e2", quote="q2")
            self.assertEqual(s.preview_due("A", at=later(24)), [])
            self.assertEqual(s.counts("A"), {"pending": 4})
            s.record("A", "stop", "booked", "p1", "q2", at=later(25))
            self.assertEqual(s.preview_due("A", at=later(48)), [])
            self.assertEqual(
                s.counts("A"), {"expired": 1, "pending": 1, "cancelled": 2}
            )

    def test_both_weekend_days_are_closed_even_during_normal_hours(self):
        friday = T + timedelta(days=3)
        with Ledger(self.path) as s:
            s.set_weekday_hours("A", "UTC", 0, 24)
            for day in (0, 1):
                issue(
                    s, event=f"e{day}", quote=f"q{day}", at=friday + timedelta(days=day)
                )
                self.assertEqual(
                    s.preview_due("A", at=friday + timedelta(days=day + 1)), []
                )
            self.assertEqual(
                s.preview_due("A", at=friday + timedelta(days=3)), [("q0", 2)]
            )

    def test_invalid_hours_preserve_the_last_working_window(self):
        with Ledger(self.path) as s:
            s.set_weekday_hours("A", "UTC", 12, 18)
            issue(s)
            for opening, closing in [
                (-1, 21),
                (9, 25),
                (9, 9),
                (22, 6),
                (False, 12),
                (1.5, 3),
            ]:
                with self.assertRaises(ValueError):
                    s.set_weekday_hours("A", "UTC", opening, closing)
            with self.assertRaises(ZoneInfoNotFoundError):
                s.set_weekday_hours("A", "Not/A_Zone")
            self.assertEqual(s.preview_due("A", at=later(24)), [])
            s.set_weekday_hours("A", "UTC", 9, 12)
            self.assertEqual(s.preview_due("A", at=later(24)), [("q1", 1)])

    def test_expiry_and_opt_out_apply_while_an_office_is_closed(self):
        with Ledger(self.path) as s:
            s.set_weekday_hours("A", "UTC", 12, 18)
            issue(s, expires_at=later(25))
            issue(s, event="e2", customer="p2", quote="q2")
            s.record("A", "stop", "opted_out", "p2", at=later(24))
            self.assertEqual(s.preview_due("A", at=later(25)), [])
            self.assertEqual(s.counts("A"), {"cancelled": 4})
            self.assertEqual(s.preview_due("A", at=later(27)), [])

    def test_weekend_csv_crosses_clock_change_and_replays_once(self):
        with redirect_stdout(StringIO()) as output:
            weekend(self.path)
        example = Path(__file__).with_name("weekend.csv").read_text()
        self.assertEqual(output.getvalue(), example)
        rows = list(csv.DictReader(StringIO(example)))
        self.assertEqual(len(rows), 9)
        self.assertEqual(rows[0]["new_york_time"], "2026-10-30T17:00-04:00")
        self.assertEqual(rows[-1]["new_york_time"], "2026-11-02T09:00-05:00")
        self.assertEqual(
            [r["follow_up"] for r in rows[-3:]], ["replied", "expired", "open"]
        )
        self.assertEqual(
            [r["quote"] for r in rows if r["reminder_2"] == "previewed"], ["Q-303"]
        )
        self.assertFalse(any(r["reminder_1"] == "previewed" for r in rows))
        with Ledger(self.path) as s:
            self.assertEqual(
                s.preview_due(
                    "A", at=datetime.fromisoformat(rows[-1]["new_york_time"])
                ),
                [],
            )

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

    def test_decision_demo_shows_the_recorded_outcomes(self):
        with redirect_stdout(StringIO()) as output:
            decisions(self.path)
        lines = output.getvalue().splitlines()
        self.assertEqual(
            [" ".join(row.split()) for row in lines[1:-1]],
            [
                "Q-201 accepted previewed cancelled",
                "Q-202 declined cancelled cancelled",
                "Q-203 changes requested cancelled cancelled",
                "Q-204 open previewed previewed",
            ],
        )
        self.assertIn("duplicate", lines[-1])

    def test_published_report_matches_replay_after_restart(self):
        with redirect_stdout(StringIO()) as output:
            decisions(self.path, report=True)
        sample = Path(__file__).with_name("reminders.csv").read_text()
        self.assertEqual(output.getvalue(), sample)
        rows = list(csv.DictReader(StringIO(sample)))
        self.assertEqual(len(rows), 5)
        self.assertEqual(
            [r["follow_up"] for r in rows],
            ["accepted", "declined", "changes_requested", "open", "closed"],
        )
        self.assertEqual(
            [(r["quote"], r["next_due_utc"]) for r in rows if r["next_due_utc"]],
            [("Q-204", "2026-12-04T09:00:00Z")],
        )
        with Ledger(self.path) as s:
            self.assertEqual(s.preview_due("A", at=later(72)), [("Q-204", 2)])

    def test_report_is_read_only_and_scoped_to_one_office(self):
        with Ledger(self.path) as s:
            issue(s)
            issue(s, org="B")
            issue(s, org="B", event="e2", quote="q2")
            s.record("B", "b", "booked", "p1", "q1", at=T)
            for _ in range(2):
                self.assertEqual(
                    list(s.report_rows("A")),
                    [
                        (
                            "q1",
                            "p1",
                            "open",
                            "pending",
                            "pending",
                            "2026-12-02T09:00:00Z",
                        )
                    ],
                )
            self.assertEqual(s.preview_due("A", at=later(24)), [("q1", 1)])
            self.assertEqual(next(s.report_rows("A"))[-1], "2026-12-04T09:00:00Z")
            s.preview_due("A", at=later(96))
            self.assertEqual(
                next(s.report_rows("A"))[3:], ("previewed", "expired", None)
            )

    def test_report_preserves_first_stop_and_quotes_without_reminders(self):
        with Ledger(self.path) as s:
            s.record("A", "z", "closed", "p1", "q1", at=T)
            s.record("A", "a", "accepted", "p1", "q1", at=later(1))
            issue(s, at=later(2))
            issue(s, event="e2", quote="q2", consent=False)
            issue(s, event="e3", quote="q3")
            s.record("A", "stop", "opted_out", "p1", at=later(3))
        with Ledger(self.path) as s:
            self.assertEqual(
                list(s.report_rows("A")),
                [
                    ("q1", "p1", "closed", None, None, None),
                    ("q2", "p1", "no_consent", None, None, None),
                    ("q3", "p1", "opted_out", "cancelled", "cancelled", None),
                ],
            )


if __name__ == "__main__":
    unittest.main()
