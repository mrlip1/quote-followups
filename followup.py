"""Local quote follow-ups. The only output of a due reminder is a preview ID."""

import csv
import re
import sqlite3
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime

DAY = 86_400
DELAYS = (DAY, 3 * DAY)
DECISIONS = ("accepted", "declined", "changes_requested", "closed")
ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,47}")

SCHEMA = """
CREATE TABLE IF NOT EXISTS events (
    org TEXT, event_id TEXT, kind TEXT, customer TEXT, quote TEXT,
    consent INTEGER, received_at INTEGER,
    PRIMARY KEY (org, event_id)
);
CREATE TABLE IF NOT EXISTS opt_outs (
    org TEXT, customer TEXT, PRIMARY KEY (org, customer)
);
CREATE TABLE IF NOT EXISTS quotes (
    org TEXT, quote TEXT, customer TEXT NOT NULL, state TEXT NOT NULL
        CHECK (state IN ('open', 'replied', 'booked', 'opted_out', 'no_consent')),
    PRIMARY KEY (org, quote)
);
CREATE TABLE IF NOT EXISTS reminders (
    org TEXT, quote TEXT, step INTEGER, due INTEGER NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('pending', 'cancelled', 'previewed', 'expired')),
    decided_at INTEGER,
    PRIMARY KEY (org, quote, step),
    FOREIGN KEY (org, quote) REFERENCES quotes(org, quote)
);
CREATE INDEX IF NOT EXISTS upcoming ON reminders(org, due) WHERE status = 'pending';
CREATE INDEX IF NOT EXISTS stops ON events(org, quote) WHERE kind != 'issued';
"""


class Conflict(ValueError):
    """A stable ID refers to two different records."""


@dataclass(frozen=True)
class Result:
    status: str
    affected: int = 0  # Number of newly scheduled or cancelled reminders.


def check_id(value, label):
    if not isinstance(value, str) or not ID.fullmatch(value):
        raise ValueError(f"A valid {label} ID is required")


def timestamp(at):
    if not isinstance(at, datetime) or at.utcoffset() is None:
        raise ValueError("Use a timezone-aware clock")
    return int(at.timestamp())


class Ledger:
    def __init__(self, path):
        self.db = sqlite3.connect(path, isolation_level=None, timeout=5)
        self.db.execute("PRAGMA foreign_keys = ON")
        self.db.executescript(SCHEMA)

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.db.close()

    @contextmanager
    def _write(self):
        # Writers serialize the receipt, state change and queue decision together.
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            yield self.db.execute

    def record(self, org, event, kind, customer, quote=None, *, at, consent=None):
        """'at' is receipt time. Redeliveries may have a different receipt time."""
        check_id(org, "organization")
        check_id(event, "event")
        check_id(customer, "customer")
        if kind not in ("issued", "replied", "booked", "opted_out", *DECISIONS):
            raise ValueError("Unknown event type")
        if kind != "opted_out":
            check_id(quote, "quote")
        elif quote is not None:
            raise ValueError("An opt-out applies to the customer across all quotes")
        if consent is not None and (kind != "issued" or type(consent) is not bool):
            raise ValueError("Only a quote can carry explicit boolean consent")
        now = timestamp(at)
        body = kind, customer, quote, consent

        with self._write() as sql:
            previous = sql(
                """SELECT kind, customer, quote, consent FROM events
                              WHERE org=? AND event_id=?""",
                (org, event),
            ).fetchone()
            if previous:
                if previous != body:
                    raise Conflict("Event ID reused with a different payload")
                return Result("duplicate")
            sql("INSERT INTO events VALUES (?,?,?,?,?,?,?)", (org, event, *body, now))
            if kind == "opted_out":
                sql("INSERT OR IGNORE INTO opt_outs VALUES (?,?)", (org, customer))
                sql(
                    """UPDATE quotes SET state='opted_out'
                       WHERE org=? AND customer=? AND state='open'""",
                    (org, customer),
                )
                count = sql(
                    """UPDATE reminders SET status='cancelled', decided_at=?
                               WHERE org=? AND status='pending' AND quote IN
                               (SELECT quote FROM quotes WHERE org=? AND customer=?)""",
                    (now, org, org, customer),
                ).rowcount
                return Result("opted_out", count)

            current = sql(
                "SELECT customer, state FROM quotes WHERE org=? AND quote=?",
                (org, quote),
            ).fetchone()
            if current and current[0] != customer:
                raise Conflict("Quote ID already belongs to another customer")

            if kind == "issued":
                if current:
                    return Result("existing")
                blocked = sql(
                    "SELECT 1 FROM opt_outs WHERE org=? AND customer=?", (org, customer)
                ).fetchone()
                state = "opted_out" if blocked else "open" if consent else "no_consent"
                sql(
                    "INSERT INTO quotes VALUES (?,?,?,?)", (org, quote, customer, state)
                )
                if state != "open":
                    return Result(state)
                for step, delay in enumerate(DELAYS, start=1):
                    sql(
                        "INSERT INTO reminders VALUES (?,?,?,?,'pending',NULL)",
                        (org, quote, step, now + delay),
                    )
                return Result("scheduled", len(DELAYS))

            # Keep the exact decision in events. For the existing queue schema,
            # a portal decision or closing a case stops the queue like a reply.
            state = "replied" if kind in DECISIONS else kind
            # Keep a stop even if delivery order put it ahead of the original quote.
            if not current:
                sql(
                    "INSERT INTO quotes VALUES (?,?,?,?)", (org, quote, customer, state)
                )
            elif current[1] == "open":
                sql(
                    "UPDATE quotes SET state=? WHERE org=? AND quote=?",
                    (state, org, quote),
                )
            else:
                return Result("already_stopped")
            count = sql(
                """UPDATE reminders SET status='cancelled', decided_at=?
                           WHERE org=? AND quote=? AND status='pending'""",
                (now, org, quote),
            ).rowcount
            return Result(kind, count)

    def preview_due(self, org, *, at):
        """Consume local previews once. Never contact anyone or emit a delivery job."""
        check_id(org, "organization")
        now = timestamp(at)
        previews = []
        with self._write() as sql:
            rows = sql(
                """SELECT r.quote, r.step, r.due FROM reminders r
                          JOIN quotes q USING (org, quote)
                          WHERE r.org=? AND r.status='pending' AND r.due<=?
                            AND q.state='open' AND NOT EXISTS
                              (SELECT 1 FROM opt_outs o
                               WHERE o.org=q.org AND o.customer=q.customer)
                          ORDER BY r.due, r.quote""",
                (org, now),
            ).fetchall()
            for quote, step, due in rows:
                # A late restart must never produce a burst of old reminders.
                status = "expired" if now >= due + DAY else "previewed"
                sql(
                    """UPDATE reminders SET status=?, decided_at=?
                       WHERE org=? AND quote=? AND step=?""",
                    (status, now, org, quote, step),
                )
                if status == "previewed":
                    previews.append((quote, step))
        return previews

    def report_rows(self, org):
        """Read one office's queue without consuming any reminders."""
        check_id(org, "organization")
        return self.db.execute(
            """SELECT q.quote, q.customer,
                      CASE WHEN q.state='replied' THEN
                          (SELECT e.kind FROM events e
                           WHERE e.org=q.org AND e.quote=q.quote AND e.kind!='issued'
                           ORDER BY e.rowid LIMIT 1)
                      ELSE q.state END,
                      MAX(CASE WHEN r.step=1 THEN r.status END),
                      MAX(CASE WHEN r.step=2 THEN r.status END),
                      strftime('%Y-%m-%dT%H:%M:%SZ',
                               MIN(CASE WHEN r.status='pending' THEN r.due END),
                               'unixepoch')
               FROM quotes q LEFT JOIN reminders r USING (org, quote)
               WHERE q.org=? GROUP BY q.quote ORDER BY q.quote""",
            (org,),
        )

    def write_report(self, org, stream):
        rows = self.report_rows(org)
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(
            (
                "quote",
                "customer",
                "follow_up",
                "reminder_1",
                "reminder_2",
                "next_due_utc",
            )
        )
        writer.writerows(rows)

    def counts(self, org):
        check_id(org, "organization")
        return dict(
            self.db.execute(
                "SELECT status, COUNT(*) FROM reminders WHERE org=? GROUP BY status",
                (org,),
            )
        )
