"""Replay fictional quotes, customer decisions and reminder cancellations."""

import argparse
import csv
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from zoneinfo import ZoneInfo

from followup import Ledger

START = datetime(2026, 12, 1, 9, tzinfo=timezone.utc)


def replies(path):
    """The same contact has a repair quote and a separate maintenance quote."""
    repair = "<repair@office.example>"
    service = "<maintenance@office.example>"
    with Ledger(path) as store:
        for quote, message in (("Q-301", repair), ("Q-302", service)):
            store.record("A", quote, "issued", "C3", quote, at=START, consent=True)
            store.link_email("A", "C3", quote, message)

    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow(("input", "result", "cancelled_now", "Q-301_first", "Q-302_first"))
    for hour, (label, event, parent, flag, human) in enumerate(
        [
            ("Out of office", "vacation", service, "auto-replied", False),
            ("Different thread", "other", "<other@office.example>", None, True),
            ("Repair reply", "reply", repair, None, True),
            ("Reply retry", "reply", repair, None, True),
        ],
        start=1,
    ):
        at = START + timedelta(hours=hour)
        with Ledger(path) as store:
            result = store.email_reply(
                "A",
                event,
                "C3",
                at=at,
                in_reply_to=parent,
                auto_submitted=flag,
                human_confirmed=human,
            )
            first = [row[3] for row in store.report_rows("A", at=at)]
            writer.writerow((label, result.status, result.affected, *first))
    with Ledger(path) as store:
        at = START + timedelta(days=1)
        store.preview_due("A", at=at)
        first = [row[3] for row in store.report_rows("A", at=at)]
        writer.writerow(("Next morning", "preview", 0, *first))


def options(path):
    """One customer, three repair options and a separate maintenance visit."""
    with Ledger(path) as store:
        for quote in ("Q-101", "Q-102", "Q-103", "Q-104"):
            store.record("A", quote, "issued", "C1", quote, at=START, consent=True)
        store.record(
            "A",
            "approve",
            "accepted",
            "C1",
            "Q-102",
            at=START + timedelta(hours=2),
            alternatives=["Q-101", "Q-103"],
        )
    with Ledger(path) as store:
        at = START + timedelta(days=1)
        store.record(
            "A",
            "approve",
            "accepted",
            "C1",
            "Q-102",
            at=at,
            alternatives=["Q-103", "Q-101"],
        )
        store.preview_due("A", at=at)
        store.write_report("A", sys.stdout, at=at)


def contact_gap(path):
    """Three estimates for one job. The customer replies about one while waiting."""
    quotes = ("Q-901", "Q-902", "Q-903")
    with Ledger(path) as store:
        store.set_contact_gap("A", 24)
        for hour, quote in enumerate(quotes):
            store.record(
                "A",
                quote,
                "issued",
                "C9",
                quote,
                at=START + timedelta(hours=hour),
                consent=True,
            )
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow(("check_utc", "customer", "new_preview", *quotes))
    first = START + timedelta(days=1)
    reply_at = first + timedelta(hours=4)
    ready = first + timedelta(days=1)
    for at in (
        first,
        first + timedelta(hours=2),
        reply_at,
        ready - timedelta(minutes=1),
        ready,
    ):
        with Ledger(path) as store:
            if at == reply_at:
                store.record("A", "reply", "replied", "C9", "Q-902", at=at)
            previews = store.preview_due("A", at=at)
            writer.writerow(
                (
                    at.strftime("%Y-%m-%dT%H:%MZ"),
                    "C9",
                    " ".join(quote for quote, _ in previews),
                    *(row[3] for row in store.report_rows("A", at=at)),
                )
            )


def business_hours(path):
    """Two Friday quotes, one weekend reply and a change of UTC offset."""
    ny = ZoneInfo("America/New_York")
    friday = datetime(2026, 10, 30, 15, 30, tzinfo=ny)
    monday = datetime(2026, 11, 2, 15, 30, tzinfo=ny)
    with Ledger(path) as store:
        store.set_weekday_hours("A", ny.key, 9, 17, business_delays=(8, 24))
        for quote in ("Q-701", "Q-702"):
            store.record("A", quote, "issued", "C7", quote, at=friday, consent=True)
        store.record(
            "A", "reply", "replied", "C7", "Q-702", at=friday + timedelta(days=1)
        )

    print_new_york_checks(
        path, (monday - timedelta(minutes=1), monday, monday + timedelta(days=2))
    )


def holidays(path):
    """A Thursday and Friday closure, a reply and a quote with a short lifetime."""
    ny = ZoneInfo("America/New_York")
    issued = datetime(2026, 12, 23, 15, 30, tzinfo=ny)
    friday = datetime(2026, 12, 25, 10, 0, tzinfo=ny)
    monday = datetime(2026, 12, 28, 15, 30, tzinfo=ny)
    with Ledger(path) as store:
        store.set_weekday_hours("A", ny.key, business_delays=(8, 24))
        store.set_closed_dates("A", ["2026-12-24", "2026-12-25"])
        for quote in ("Q-801", "Q-802", "Q-803"):
            store.record(
                "A",
                quote,
                "issued",
                "C8",
                quote,
                at=issued,
                consent=True,
                expires_at=monday if quote == "Q-803" else None,
            )
    with Ledger(path) as store:
        store.record("A", "reply", "replied", "C8", "Q-802", at=friday)
    print_new_york_checks(path, (friday, monday - timedelta(minutes=1), monday))


def print_new_york_checks(path, checks):
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow(
        ("new_york_time", "quote", "follow_up", "first", "second", "next_due_utc")
    )
    for now in checks:
        with Ledger(path) as store:
            store.preview_due("A", at=now)
            for quote, _, state, first, second, due in store.report_rows("A", at=now):
                writer.writerow(
                    (
                        now.isoformat(timespec="minutes"),
                        quote,
                        state,
                        first,
                        second,
                        due,
                    )
                )


def bookings(path):
    """Count bookings even when a reply stopped the reminders first."""
    with Ledger(path) as store:
        for number in range(601, 605):
            store.record(
                "A", f"i{number}", "issued", "C6", f"Q-{number}", at=START, consent=True
            )
        store.record(
            "A", "reply", "replied", "C6", "Q-601", at=START + timedelta(hours=1)
        )
        store.record(
            "A", "ok", "accepted", "C6", "Q-603", at=START + timedelta(hours=2)
        )
        store.record(
            "A", "no", "declined", "C6", "Q-604", at=START + timedelta(hours=3)
        )
        store.record(
            "A", "visit", "booked", "C6", "Q-602", at=START + timedelta(hours=4)
        )

    with Ledger(path) as store:
        store.record(
            "A", "visit", "booked", "C6", "Q-602", at=START + timedelta(days=1)
        )
        store.record("A", "call", "booked", "C6", "Q-601", at=START + timedelta(days=2))
        start = START.replace(hour=0)
        store.write_booking_rate(
            "A",
            sys.stdout,
            start=start,
            end=start + timedelta(days=1),
            at=start + timedelta(days=3),
        )


def pause_demo(path):
    """A sales rep checks two prices. One customer replies during the pause."""
    with Ledger(path) as store:
        for quote, customer in (("Q-501", "C501"), ("Q-502", "C502")):
            store.record("A", quote, "issued", customer, quote, at=START, consent=True)
            store.pause("A", quote, "check-price", at=START + timedelta(hours=23))

    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow(
        ("hour", "quote", "follow_up", "reminder_1", "reminder_2", "next_due_utc")
    )
    for hour in (24, 27, 72):
        now = START + timedelta(hours=hour)
        with Ledger(path) as store:
            if hour == 27:
                store.record(
                    "A",
                    "reply",
                    "replied",
                    "C502",
                    "Q-502",
                    at=START + timedelta(hours=25),
                )
                for quote in ("Q-501", "Q-502"):
                    store.resume("A", quote, "check-price", at=now)
            store.preview_due("A", at=now)
            for quote, _, state, first, second, due in store.report_rows("A", at=now):
                writer.writerow((hour, quote, state, first, second, due))


def review(path, *, handoff=False):
    """Replay a late queue check and optionally assign the remaining work."""
    next_day = START + timedelta(days=1)
    restart = START + timedelta(days=4)
    check = restart + timedelta(days=1)
    with Ledger(path) as store:
        store.record("A", "i400", "issued", "C400", "Q-400", at=START, consent=True)
        store.preview_due("A", at=next_day)
        for n in range(401, 406 if handoff else 405):
            store.record(
                "A",
                f"i{n}",
                "issued",
                f"C{n}",
                f"Q-{n}",
                at=next_day,
                consent=True,
                expires_at=check if n == 404 else None,
            )
        store.preview_due("A", at=next_day + timedelta(days=1))

    with Ledger(path) as store:
        store.preview_due("A", at=restart)
        store.record(
            "A", "reply", "replied", "C402", "Q-402", at=restart + timedelta(hours=1)
        )
        store.record(
            "A",
            "call",
            "staff_contact",
            "C403",
            "Q-403",
            at=restart + timedelta(hours=2),
        )
    with Ledger(path) as store:
        if handoff:
            store.write_handoff(
                "A",
                sys.stdout,
                at=check,
                assignments=[
                    ("A", "Q-400", "C400", "Jo"),
                    ("A", "Q-401", "C401", "Sam"),
                    ("B", "Q-405", "C405", "Pat"),
                ],
                manager="Lee",
            )
        else:
            store.write_review("A", sys.stdout, at=check)


def weekend(path):
    """Restart a New York queue across the November clock change."""
    ny = ZoneInfo("America/New_York")
    issued = datetime(2026, 10, 29, 17, tzinfo=ny)
    monday = datetime(2026, 11, 2, 9, tzinfo=ny)
    with Ledger(path) as store:
        store.set_weekday_hours("A", ny.key)
        for quote in ("Q-301", "Q-302", "Q-303"):
            store.record(
                "A",
                quote,
                "issued",
                "C1",
                quote,
                at=issued,
                consent=True,
                expires_at=monday if quote == "Q-302" else None,
            )

    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow(("new_york_time", "quote", "follow_up", "reminder_1", "reminder_2"))
    for check in (issued + timedelta(days=1), monday - timedelta(minutes=1), monday):
        with Ledger(path) as store:
            if check == monday - timedelta(minutes=1):
                store.record(
                    "A",
                    "reply",
                    "replied",
                    "C1",
                    "Q-301",
                    at=datetime(2026, 10, 31, 10, tzinfo=ny),
                )
            store.preview_due("A", at=check.astimezone(timezone.utc))
            for quote, _, state, first, second, _ in store.report_rows("A", at=check):
                writer.writerow(
                    (check.isoformat(timespec="minutes"), quote, state, first, second)
                )


def expiry(path):
    """Replay the first check after 27 hours offline."""
    limits = {
        f"Q-{n}": START + timedelta(hours=hours)
        for n, hours in enumerate((24, 26, 72, 96), start=206)
    }
    with Ledger(path) as store:
        for quote, cutoff in limits.items():
            store.record(
                "A",
                quote,
                "issued",
                "C1",
                quote,
                at=START,
                consent=True,
                expires_at=cutoff,
            )

    check = START + timedelta(hours=27)
    with Ledger(path) as store:
        store.record(
            "A",
            "Q-207",
            "issued",
            "C1",
            "Q-207",
            at=check,
            consent=True,
            expires_at=limits["Q-207"],
        )
        store.preview_due("A", at=check)
        writer = csv.writer(sys.stdout, lineterminator="\n")
        writer.writerow(
            (
                "quote",
                "expires_utc",
                "checked_utc",
                "follow_up",
                "reminder_1",
                "reminder_2",
                "next_due_utc",
            )
        )
        for quote, _, state, first, second, due in store.report_rows("A", at=check):
            writer.writerow(
                (
                    quote,
                    limits[quote].strftime("%Y-%m-%dT%H:%M:%SZ"),
                    check.strftime("%Y-%m-%dT%H:%M:%SZ"),
                    state,
                    first,
                    second,
                    due,
                )
            )


def decisions(path, *, report=False):
    """The first approval arrives between previews. The CSV adds a manual closure."""
    quotes = ("Q-201", "Q-202", "Q-203", "Q-204")
    with Ledger(path) as store:
        for quote in quotes:
            store.record("A", quote, "issued", "C1", quote, at=START, consent=True)
        if report:
            store.record("A", "Q-205", "issued", "C1", "Q-205", at=START, consent=True)
        store.record("A", "d", "declined", "C1", "Q-202", at=START + timedelta(hours=2))
        store.record(
            "A", "r", "changes_requested", "C1", "Q-203", at=START + timedelta(hours=3)
        )
        store.preview_due("A", at=START + timedelta(hours=24))
        store.record(
            "A", "a", "accepted", "C1", "Q-201", at=START + timedelta(hours=26)
        )
        if report:
            store.record(
                "A", "c", "closed", "C1", "Q-205", at=START + timedelta(hours=26)
            )

    with Ledger(path) as store:
        retry = store.record(
            "A", "a", "accepted", "C1", "Q-201", at=START + timedelta(hours=27)
        )
        if report:
            store.write_report("A", sys.stdout)
            return
        store.preview_due("A", at=START + timedelta(hours=72))
        print("Quote    Decision             24 hours     72 hours")
        for quote, _, decision, first, second, _ in store.report_rows("A"):
            print(f"{quote:<9}{decision.replace('_', ' '):<21}{first:<13}{second}")
        print(f"Approval retry marked {retry.status} after restart. No messages sent.")


def scenes(path):
    with Ledger(path) as store:
        for number in (101, 102, 103):
            store.record(
                "A",
                f"E{number}",
                "issued",
                f"C{number}",
                f"Q-{number}",
                at=START,
                consent=True,
            )
        store.record("B", "E101", "issued", "C101", "Q-101", at=START, consent=True)
        planned = store.counts("A")["pending"] + store.counts("B")["pending"]
        try:
            store.record("A", "E104", "issued", "C104", at=START, consent=True)
        except ValueError as error:
            missing = str(error)
        else:
            raise RuntimeError("An incomplete quote was accepted")
        yield (
            "Day 1   /   Quotes arrive",
            [
                "Office A    Q-101, Q-102, Q-103",
                "Office B    Q-101, a separate customer record",
                f"Rejected    {missing}",
            ],
            f"{planned} reminders planned for 4 quotes, at 24 and 72 hours",
        )

    with Ledger(path) as store:
        retry = store.record(
            "A",
            "E101",
            "issued",
            "C101",
            "Q-101",
            at=START + timedelta(minutes=5),
            consent=True,
        )
        repeat = store.record(
            "A",
            "E200",
            "issued",
            "C101",
            "Q-101",
            at=START + timedelta(minutes=7),
            consent=True,
        )
        after = store.counts("A")["pending"] + store.counts("B")["pending"]
        yield (
            "Day 1   /   After a restart",
            [
                f"Same event ID      {retry.status.capitalize()} ignored",
                f"New event ID       {repeat.status.capitalize()} quote kept",
                "Original deadlines stay in place.",
            ],
            f"{after} reminders still planned. {after - planned} added by retries.",
        )

        stopped = []
        for i, kind, label in [
            (101, "replied", "Customer replied"),
            (102, "booked", "Visit booked"),
            (103, "opted_out", "Opted out"),
        ]:
            result = store.record(
                "A",
                f"Stop{i}",
                kind,
                f"C{i}",
                None if kind == "opted_out" else f"Q-{i}",
                at=START + timedelta(hours=i - 99),
            )
            stopped.append(f"Q-{i}    {label:<20} {result.affected} cancelled")
        blocked = store.record(
            "A",
            "E201",
            "issued",
            "C103",
            "Q-104",
            at=START + timedelta(hours=6),
            consent=True,
        )
        if blocked.status != "opted_out":
            raise RuntimeError("Customer preference was lost")
        yield (
            "Day 1   /   Office A stops follow-ups",
            stopped,
            ("The opt-out also blocks a new quote for that customer."),
        )

        next_day = START + timedelta(days=1)
        preview_a = store.preview_due("A", at=next_day)
        preview_b = store.preview_due("B", at=next_day)
        if preview_a or preview_b != [("Q-101", 1)]:
            raise RuntimeError("Unexpected preview decision")

    with Ledger(path) as store:
        repeated = store.preview_due("B", at=next_day)
        booked = store.record(
            "B", "Visit", "booked", "C101", "Q-101", at=next_day + timedelta(minutes=10)
        )
        day_four = START + timedelta(days=3)
        final = [
            item for org in ("A", "B") for item in store.preview_due(org, at=day_four)
        ]
        cancelled = sum(store.counts(org)["cancelled"] for org in ("A", "B"))
        if repeated or final or booked.affected != 1 or cancelled != planned - 1:
            raise RuntimeError("Unexpected final count")
        yield (
            "Days 2 to 4   /   Two offices, one quote number",
            [
                f"Day 2    Office A has {len(preview_a)} due. Office B previews {preview_b[0][0]}.",
                f"Retry    {len(repeated)} duplicate previews after another restart.",
                f"Day 4    Office B booked the visit. {len(final)} reminders due.",
            ],
            f"{cancelled} cancelled    1 local preview    0 messages sent",
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument(
        "--replies",
        action="store_true",
        help="compare an automatic response, an unrelated email and a repair reply",
    )
    modes.add_argument(
        "--options",
        action="store_true",
        help="stop reminders for the other repair options after approval",
    )
    modes.add_argument(
        "--contact-gap",
        action="store_true",
        help="space previews for three quotes to one customer 24 hours apart",
    )
    modes.add_argument(
        "--play", action="store_true", help="show four timed terminal scenes"
    )
    modes.add_argument(
        "--decisions", action="store_true", help="compare decisions across a restart"
    )
    modes.add_argument(
        "--report",
        action="store_true",
        help="print the pending and stopped quotes as CSV at hour 27",
    )
    modes.add_argument(
        "--expiry",
        action="store_true",
        help="compare quote cutoffs after a late restart",
    )
    modes.add_argument(
        "--weekend", action="store_true", help="check a Friday close and Monday restart"
    )
    modes.add_argument(
        "--review", action="store_true", help="list open quotes for staff review as CSV"
    )
    modes.add_argument(
        "--handoff", action="store_true", help="assign one reviewer per open quote as CSV"
    )
    modes.add_argument(
        "--pause",
        action="store_true",
        help="show a price check and a reply during a pause",
    )
    modes.add_argument(
        "--business-hours",
        action="store_true",
        help="count only open hours for two Friday quotes",
    )
    modes.add_argument(
        "--holidays",
        action="store_true",
        help="skip two closed days and a weekend for three quotes",
    )
    modes.add_argument(
        "--bookings",
        action="store_true",
        help="count bookings from one day's quotes as CSV",
    )
    args = parser.parse_args()
    live = args.play and sys.stdout.isatty()
    with TemporaryDirectory(
        prefix="quotes-", dir=Path(__file__).resolve().parent
    ) as folder:
        if args.replies:
            return replies(Path(folder) / "demo.db")
        if args.options:
            return options(Path(folder) / "demo.db")
        if args.contact_gap:
            return contact_gap(Path(folder) / "demo.db")
        if args.business_hours:
            return business_hours(Path(folder) / "demo.db")
        if args.holidays:
            return holidays(Path(folder) / "demo.db")
        if args.bookings:
            return bookings(Path(folder) / "demo.db")
        if args.pause:
            return pause_demo(Path(folder) / "demo.db")
        if args.review or args.handoff:
            return review(Path(folder) / "demo.db", handoff=args.handoff)
        if args.weekend:
            return weekend(Path(folder) / "demo.db")
        if args.expiry:
            return expiry(Path(folder) / "demo.db")
        if args.decisions or args.report:
            return decisions(Path(folder) / "demo.db", report=args.report)
        for i, (title, rows, summary) in enumerate(scenes(Path(folder) / "demo.db"), 1):
            if live:
                print("\033[2J\033[H", end="")
            print(f"\n  QUOTE FOLLOW-UPS                                     {i} / 4")
            print("  " + "─" * 58)
            print(f"\n  {title}\n")
            for row in rows:
                print("  " + row, flush=True)
                if args.play:
                    time.sleep(0.65)
            print("\n  " + summary)
            print(
                "\n  Synthetic data   /   Local simulation   /   No delivery\n",
                flush=True,
            )
            if args.play:
                time.sleep(3.3)


if __name__ == "__main__":
    main()
