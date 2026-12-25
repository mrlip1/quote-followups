"""Local quote follow-ups. The only output of a due reminder is a preview ID."""

import csv
import re
import sqlite3
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from decimal import ROUND_HALF_UP, Decimal
from hashlib import sha256
from zoneinfo import ZoneInfo

DAY = 86_400
DELAYS = (DAY, 3 * DAY)
DECISIONS = ("accepted", "declined", "changes_requested", "closed", "staff_contact")
REVIEW_COLUMNS = ("quote", "customer", "reason", "review_from_utc")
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
CREATE TABLE IF NOT EXISTS weekday_hours (
    org TEXT PRIMARY KEY, zone TEXT NOT NULL,
    opening INTEGER NOT NULL, closing INTEGER NOT NULL,
    CHECK (0 <= opening AND opening < closing AND closing <= 24)
);
CREATE TABLE IF NOT EXISTS business_delays (
    org TEXT PRIMARY KEY REFERENCES weekday_hours(org),
    first_hours INTEGER NOT NULL, second_hours INTEGER NOT NULL,
    CHECK (0 < first_hours AND first_hours < second_hours)
);
CREATE TABLE IF NOT EXISTS closed_dates (
    org TEXT NOT NULL REFERENCES weekday_hours(org),
    local_day TEXT NOT NULL,
    PRIMARY KEY (org, local_day)
);
CREATE TABLE IF NOT EXISTS contact_gaps (
    org TEXT PRIMARY KEY, hours INTEGER NOT NULL CHECK (hours BETWEEN 1 AND 24)
);
CREATE TABLE IF NOT EXISTS quotes (
    org TEXT, quote TEXT, customer TEXT NOT NULL, state TEXT NOT NULL
        CHECK (state IN ('open', 'replied', 'booked', 'opted_out', 'no_consent')),
    PRIMARY KEY (org, quote)
);
CREATE TABLE IF NOT EXISTS sent_mail (
    org TEXT NOT NULL, message_key BLOB NOT NULL, quote TEXT NOT NULL,
    PRIMARY KEY (org, message_key),
    FOREIGN KEY (org, quote) REFERENCES quotes(org, quote)
);
CREATE TABLE IF NOT EXISTS alternatives (
    org TEXT NOT NULL, event_id TEXT NOT NULL, quote TEXT NOT NULL,
    stopped INTEGER NOT NULL CHECK (stopped IN (0, 1)),
    PRIMARY KEY (org, event_id, quote),
    FOREIGN KEY (org, event_id) REFERENCES events(org, event_id),
    FOREIGN KEY (org, quote) REFERENCES quotes(org, quote)
);
CREATE INDEX IF NOT EXISTS other_choices ON alternatives(org, quote);
CREATE TABLE IF NOT EXISTS deadlines (
    org TEXT, quote TEXT, expires_at INTEGER NOT NULL,
    PRIMARY KEY (org, quote),
    FOREIGN KEY (org, quote) REFERENCES quotes(org, quote)
);
CREATE TABLE IF NOT EXISTS pauses (
    org TEXT, quote TEXT, pause_id TEXT, started_at INTEGER NOT NULL,
    ended_at INTEGER CHECK (ended_at >= started_at),
    PRIMARY KEY (org, quote, pause_id),
    FOREIGN KEY (org, quote) REFERENCES quotes(org, quote)
);
CREATE UNIQUE INDEX IF NOT EXISTS active_pause ON pauses(org, quote) WHERE ended_at IS NULL;
CREATE TABLE IF NOT EXISTS reminders (
    org TEXT, quote TEXT, step INTEGER, due INTEGER NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('pending', 'cancelled', 'previewed', 'expired')),
    decided_at INTEGER,
    PRIMARY KEY (org, quote, step),
    FOREIGN KEY (org, quote) REFERENCES quotes(org, quote)
);
CREATE INDEX IF NOT EXISTS upcoming ON reminders(org, due) WHERE status = 'pending';
CREATE INDEX IF NOT EXISTS recent_previews ON reminders(org, decided_at)
    WHERE status = 'previewed';
CREATE INDEX IF NOT EXISTS stops ON events(org, quote) WHERE kind != 'issued';
CREATE INDEX IF NOT EXISTS issues ON events(org, quote) WHERE kind = 'issued';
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


def message_key(value):
    """Accept one simple, unfolded Message-ID. Never guess among multiple parents."""
    if not isinstance(value, str) or len(value) > 998:
        return None
    if not re.fullmatch(r"<[^<>@\s]+@[^<>@\s]+>", value) or not (
        value.isascii() and value.isprintable()
    ):
        return None
    return sha256(value.encode("ascii")).digest()


def timestamp(at):
    if not isinstance(at, datetime) or at.utcoffset() is None:
        raise ValueError("Use a timezone-aware clock")
    return int(at.timestamp())


def business_due(now, zone, opening, closing, hours, closed_dates=()):
    """Count elapsed seconds in local weekday shifts, starting at receipt."""
    day = datetime.fromtimestamp(now, zone).replace(
        hour=0, minute=0, second=0, microsecond=0, fold=0
    )
    remaining = hours * 3600
    while True:
        if day.weekday() < 5 and day.date().isoformat() not in closed_dates:
            # Rebuild the local boundaries each day. A weekend can change UTC offset.
            start = max(now, timestamp(day + timedelta(hours=opening)))
            end = timestamp(day + timedelta(hours=closing))
            if start < end:
                # At the exact closing instant, defer to the next opening.
                if remaining < end - start:
                    return start + remaining
                remaining -= end - start
        day += timedelta(days=1)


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

    def set_weekday_hours(
        self, org, zone, opening=9, closing=17, *, business_delays=None
    ):
        """Set pickup hours and optionally count new delays in working hours."""
        check_id(org, "organization")
        if (
            type(opening) is not int
            or type(closing) is not int
            or not (0 <= opening < closing <= 24)
        ):
            raise ValueError("Use whole hours in one day, with opening before closing")
        ZoneInfo(zone)  # Resolve the name before replacing a working schedule.
        if business_delays is not None and not (
            isinstance(business_delays, (list, tuple))
            and len(business_delays) == 2
            and all(type(h) is int for h in business_delays)
            and 0 < business_delays[0] < business_delays[1] <= 8760
        ):
            raise ValueError("Use two increasing whole business hours from 1 to 8760")
        with self._write() as sql:
            sql(
                """INSERT INTO weekday_hours VALUES (?, ?, ?, ?)
                   ON CONFLICT(org) DO UPDATE SET
                       zone=excluded.zone, opening=excluded.opening, closing=excluded.closing""",
                (org, zone, opening, closing),
            )
            sql("DELETE FROM business_delays WHERE org=?", (org,))
            if business_delays is not None:
                sql(
                    "INSERT INTO business_delays VALUES (?,?,?)",
                    (org, *business_delays),
                )

    def set_closed_dates(self, org, dates):
        """Replace one office's full-day closures. Keep existing due times intact."""
        check_id(org, "organization")
        if not isinstance(dates, (list, tuple)):
            raise TypeError("Provide a list of local dates, or [] to clear it")
        days = set()
        for day in dates:
            if not isinstance(day, str) or date.fromisoformat(day).isoformat() != day:
                raise ValueError("Use local dates in YYYY-MM-DD format")
            days.add(day)
        with self._write() as sql:
            if not sql("SELECT 1 FROM weekday_hours WHERE org=?", (org,)).fetchone():
                raise ValueError("Set the office hours and time zone first")
            sql("DELETE FROM closed_dates WHERE org=?", (org,))
            self.db.executemany(
                "INSERT INTO closed_dates VALUES (?, ?)", ((org, day) for day in days)
            )

    def set_contact_gap(self, org, hours):
        """Keep previews for one customer this many elapsed hours apart. None disables it."""
        check_id(org, "organization")
        if hours is not None and (type(hours) is not int or not 1 <= hours <= 24):
            raise ValueError("Use 1 to 24 whole hours or None")
        with self._write() as sql:
            if hours is None:
                sql("DELETE FROM contact_gaps WHERE org=?", (org,))
            else:
                sql(
                    """INSERT INTO contact_gaps VALUES (?, ?)
                       ON CONFLICT(org) DO UPDATE SET hours=excluded.hours""",
                    (org, hours),
                )

    @staticmethod
    def _due_times(sql, org, now):
        config = sql(
            """SELECT zone, opening, closing, first_hours, second_hours
               FROM weekday_hours JOIN business_delays USING (org) WHERE org=?""",
            (org,),
        ).fetchone()
        if not config:
            return [now + delay for delay in DELAYS]
        zone, opening, closing, *hours = config
        closures = {
            day
            for (day,) in sql("SELECT local_day FROM closed_dates WHERE org=?", (org,))
        }
        return [
            business_due(now, ZoneInfo(zone), opening, closing, h, closures)
            for h in hours
        ]

    def record(
        self,
        org,
        event,
        kind,
        customer,
        quote=None,
        *,
        at,
        consent=None,
        expires_at=None,
        alternatives=(),
    ):
        """'at' is receipt time. An approval or booking may name unchosen quote IDs."""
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
        if expires_at is not None and kind != "issued":
            raise ValueError("Only an issued quote can carry an expiry time")
        if not isinstance(alternatives, (list, tuple)):
            raise TypeError("Provide a list of alternative quote IDs")
        if alternatives and kind not in ("accepted", "booked"):
            raise ValueError("Only an approval or booking can rule out alternatives")
        for other in alternatives:
            check_id(other, "alternative quote")
        if quote in alternatives or len(set(alternatives)) != len(alternatives):
            raise ValueError("Use each quote ID only once")
        alternatives = sorted(alternatives)
        cutoff = timestamp(expires_at) if expires_at is not None else None
        now = timestamp(at)
        body = kind, customer, quote, consent

        with self._write() as sql:
            if kind == "issued":
                # A retry with a fresh event ID must not extend the original offer.
                issued = sql(
                    """SELECT d.expires_at FROM events e
                       LEFT JOIN deadlines d USING (org, quote)
                       WHERE e.org=? AND e.quote=? AND e.kind='issued' LIMIT 1""",
                    (org, quote),
                ).fetchone()
                if issued and issued[0] != cutoff:
                    raise Conflict("Changed expiry requires a new quote ID")
            previous = sql(
                """SELECT kind, customer, quote, consent FROM events
                              WHERE org=? AND event_id=?""",
                (org, event),
            ).fetchone()
            if previous:
                saved = sql(
                    """SELECT quote FROM alternatives
                       WHERE org=? AND event_id=? ORDER BY quote""",
                    (org, event),
                )
                if previous != body or [row[0] for row in saved] != alternatives:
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

            current = self._current(sql, org, quote, customer)

            if kind == "issued":
                if not current:
                    blocked = sql(
                        "SELECT 1 FROM opt_outs WHERE org=? AND customer=?",
                        (org, customer),
                    ).fetchone()
                    state = (
                        "opted_out" if blocked else "open" if consent else "no_consent"
                    )
                    sql(
                        "INSERT INTO quotes VALUES (?,?,?,?)",
                        (org, quote, customer, state),
                    )
                # A stop can create a quote before its first issue event arrives.
                if not issued and cutoff is not None:
                    sql("INSERT INTO deadlines VALUES (?,?,?)", (org, quote, cutoff))
                if current:
                    return Result("existing")
                if state != "open":
                    return Result(state)
                scheduled = 0
                for step, due in enumerate(self._due_times(sql, org, now), start=1):
                    valid = cutoff is None or due < cutoff
                    scheduled += int(valid)
                    sql(
                        "INSERT INTO reminders VALUES (?,?,?,?,?,?)",
                        (
                            org,
                            quote,
                            step,
                            due,
                            "pending" if valid else "cancelled",
                            None if valid else now,
                        ),
                    )
                if not scheduled:
                    return Result("expired" if cutoff <= now else "outside_validity")
                return Result("scheduled", scheduled)

            if (
                kind in ("accepted", "booked")
                and sql(
                    "SELECT 1 FROM alternatives WHERE org=? AND quote=?", (org, quote)
                ).fetchone()
            ):
                raise Conflict("Another option was already selected")

            # One receipt and one transaction, including any quotes that arrive late.
            # A reply may already have stopped the winner but left its siblings open.
            state = "replied" if kind in DECISIONS else kind
            count = self._stop(sql, org, quote, customer, current, state, now)
            changed = count is not None
            count = count or 0
            for other in alternatives:
                prior = self._current(sql, org, other, customer)
                if sql(
                    """SELECT 1 FROM events
                       WHERE org=? AND quote=? AND kind!='issued'
                         AND kind IN ('accepted','booked')""",
                    (org, other),
                ).fetchone():
                    raise Conflict("An alternative was already selected")
                if sql(
                    """SELECT 1 FROM alternatives a JOIN events e USING (org, event_id)
                       WHERE a.org=? AND a.quote=? AND e.quote!=?""",
                    (org, other, quote),
                ).fetchone():
                    raise Conflict("Alternative belongs to another selection")
                cancelled = self._stop(sql, org, other, customer, prior, "replied", now)
                sql(
                    "INSERT INTO alternatives VALUES (?,?,?,?)",
                    (org, event, other, cancelled is not None),
                )
                if cancelled is not None:
                    changed = True
                    count += cancelled
            return Result(kind if changed else "already_stopped", count)

    @staticmethod
    def _current(sql, org, quote, customer):
        row = sql(
            "SELECT customer, state FROM quotes WHERE org=? AND quote=?",
            (org, quote),
        ).fetchone()
        if row and row[0] != customer:
            raise Conflict("Quote ID already belongs to another customer")
        return row[1] if row else None

    @staticmethod
    def _stop(sql, org, quote, customer, current, state, now):
        """Return the cancellation count, or None if there was an earlier stop."""
        if current is None:
            sql("INSERT INTO quotes VALUES (?,?,?,?)", (org, quote, customer, state))
        elif current == "open":
            sql(
                "UPDATE quotes SET state=? WHERE org=? AND quote=?", (state, org, quote)
            )
        else:
            return None
        return sql(
            """UPDATE reminders SET status='cancelled', decided_at=?
               WHERE org=? AND quote=? AND status='pending'""",
            (now, org, quote),
        ).rowcount

    def link_email(self, org, customer, quote, message_id):
        """Associate an outbound quote or reminder with its exact Message-ID."""
        check_id(org, "organization")
        check_id(customer, "customer")
        check_id(quote, "quote")
        key = message_key(message_id)
        if key is None:
            raise ValueError("One simple Message-ID in angle brackets is required")
        with self._write() as sql:
            if not sql(
                """SELECT 1 FROM events
                   WHERE org=? AND customer=? AND quote=? AND kind='issued'""",
                (org, customer, quote),
            ).fetchone():
                raise Conflict("No issued quote for this customer and office")
            old = sql(
                "SELECT quote FROM sent_mail WHERE org=? AND message_key=?", (org, key)
            ).fetchone()
            if old:
                if old[0] != quote:
                    raise Conflict("Message-ID already belongs to another quote")
                return Result("duplicate")
            sql("INSERT INTO sent_mail VALUES (?,?,?)", (org, key, quote))
            return Result("linked")

    def email_reply(
        self,
        org,
        event,
        customer,
        *,
        at,
        in_reply_to=None,
        auto_submitted=None,
        human_confirmed=False,
    ):
        """Route parsed CRM metadata. Only matched replies become ledger events."""
        check_id(org, "organization")
        check_id(event, "event")
        check_id(customer, "customer")
        timestamp(at)
        if auto_submitted is not None:
            if not isinstance(auto_submitted, str) or not auto_submitted.isprintable():
                return Result("review")
            keyword = auto_submitted.partition(";")[0].strip().lower()
            if keyword in ("auto-replied", "auto-generated"):
                return Result("automatic")
            if keyword != "no":
                return Result("review")
        key = message_key(in_reply_to)
        if human_confirmed is not True or key is None:
            return Result("review")
        # Both the message binding and the customer of a quote are immutable.
        row = self.db.execute(
            """SELECT quote FROM sent_mail JOIN quotes USING (org, quote)
               WHERE org=? AND message_key=? AND customer=?""",
            (org, key, customer),
        ).fetchone()
        if not row:
            return Result("review")
        return self.record(org, event, "replied", customer, row[0], at=at)

    def pause(self, org, quote, pause_id, *, at):
        """Hold one open quote during a staff review. Each pause needs a new ID."""
        check_id(org, "organization")
        check_id(quote, "quote")
        check_id(pause_id, "pause")
        now = timestamp(at)
        with self._write() as sql:
            seen = sql(
                "SELECT 1 FROM pauses WHERE org=? AND quote=? AND pause_id=?",
                (org, quote, pause_id),
            ).fetchone()
            if seen:
                return Result("duplicate")
            row = sql(
                """SELECT p.pause_id FROM quotes q
                   LEFT JOIN deadlines d USING (org, quote)
                   LEFT JOIN pauses p ON p.org=q.org AND p.quote=q.quote AND p.ended_at IS NULL
                   WHERE q.org=? AND q.quote=? AND q.state='open'
                     AND (d.expires_at IS NULL OR d.expires_at>?)""",
                (org, quote, now),
            ).fetchone()
            if row is None or row[0] is not None:
                raise Conflict("An open quote without an active pause is required")
            sql("INSERT INTO pauses VALUES (?,?,?,?,NULL)", (org, quote, pause_id, now))
            return Result("paused")

    def resume(self, org, quote, pause_id, *, at):
        """End only this pause. Never reopen a stopped quote or replay old reminders."""
        check_id(org, "organization")
        check_id(quote, "quote")
        check_id(pause_id, "pause")
        now = timestamp(at)
        key = org, quote, pause_id
        with self._write() as sql:
            row = sql(
                "SELECT started_at, ended_at FROM pauses WHERE org=? AND quote=? AND pause_id=?",
                key,
            ).fetchone()
            if row is None or now < row[0]:
                raise Conflict("No matching pause at that time")
            if row[1] is not None:
                return Result("duplicate")
            sql(
                "UPDATE pauses SET ended_at=? WHERE org=? AND quote=? AND pause_id=?",
                (now, *key),
            )
            count = sql(
                """UPDATE reminders SET status='cancelled', decided_at=?
                   WHERE org=? AND quote=? AND status='pending' AND due<=?""",
                (now, org, quote, now),
            ).rowcount
            return Result("pause_ended", count)

    def preview_due(self, org, *, at):
        """Consume local previews once. Never contact anyone or emit a delivery job."""
        check_id(org, "organization")
        now = timestamp(at)
        previews = []
        with self._write() as sql:
            hours = sql(
                "SELECT zone, opening, closing FROM weekday_hours WHERE org=?", (org,)
            ).fetchone()
            open_now = True
            if hours:
                zone, opening, closing = hours
                local = datetime.fromtimestamp(now, ZoneInfo(zone))
                open_now = (
                    local.weekday() < 5
                    and opening <= local.hour < closing
                    and not sql(
                        "SELECT 1 FROM closed_dates WHERE org=? AND local_day=?",
                        (org, local.date().isoformat()),
                    ).fetchone()
                )
            # A reminder can be due before expiry but picked up after a restart.
            sql(
                """UPDATE reminders SET status='cancelled', decided_at=?
                   WHERE org=? AND status='pending' AND quote IN
                   (SELECT quote FROM deadlines WHERE org=? AND expires_at<=?)""",
                (now, org, org, now),
            )
            rows = sql(
                """SELECT r.quote, r.step, r.due, q.customer FROM reminders r
                          JOIN quotes q USING (org, quote)
                          WHERE r.org=? AND r.status='pending' AND r.due<=?
                            AND NOT EXISTS (SELECT 1 FROM pauses p
                               WHERE p.org=r.org AND p.quote=r.quote AND p.ended_at IS NULL)
                            AND q.state='open' AND NOT EXISTS
                              (SELECT 1 FROM opt_outs o
                               WHERE o.org=q.org AND o.customer=q.customer)
                          ORDER BY r.due, r.quote""",
                (org, now),
            ).fetchall()
            # Include earlier previews even if that quote is now closed. The same
            # write transaction covers the history lookup and the current batch.
            gap = sql("SELECT hours FROM contact_gaps WHERE org=?", (org,)).fetchone()
            waiting = set()
            if gap and rows and open_now:
                waiting = {
                    customer
                    for (customer,) in sql(
                        """SELECT q.customer FROM reminders r JOIN quotes q USING (org, quote)
                           WHERE r.org=? AND r.status='previewed' AND r.decided_at>?""",
                        (org, now - gap[0] * 3600),
                    )
                }
            # Both steps can now fall within a day. Only preview the latest due step.
            latest = {quote: step for quote, step, _, _ in rows}
            for quote, step, due, customer in rows:
                stale = now >= due + DAY or step != latest[quote]
                status = "expired" if stale else "previewed"
                if status == "previewed" and (not open_now or customer in waiting):
                    continue  # Keep the original due time so the age limit still applies.
                sql(
                    """UPDATE reminders SET status=?, decided_at=?
                       WHERE org=? AND quote=? AND step=?""",
                    (status, now, org, quote, step),
                )
                if status == "previewed":
                    previews.append((quote, step))
                    if gap:
                        waiting.add(customer)
        return previews

    def report_rows(self, org, *, at=None):
        """Read the original due times, independent of the office's pickup window."""
        check_id(org, "organization")
        now = timestamp(at if at is not None else datetime.now(timezone.utc))
        return self.db.execute(
            """WITH schedule AS (
                   SELECT q.org, q.quote, q.customer, q.state, r.step, r.due,
                          p.pause_id IS NOT NULL AS paused,
                          d.expires_at<=:now AS expired,
                          CASE WHEN r.status='pending' AND d.expires_at<=:now
                               THEN 'cancelled' ELSE r.status END AS status
                   FROM quotes q LEFT JOIN reminders r USING (org, quote)
                   LEFT JOIN deadlines d USING (org, quote)
                   LEFT JOIN pauses p ON p.org=q.org AND p.quote=q.quote AND p.ended_at IS NULL
                   WHERE q.org=:org
               )
               SELECT q.quote, q.customer,
                      CASE WHEN q.state='open' AND q.expired THEN 'expired'
                           WHEN q.state='open' AND q.paused THEN 'paused'
                           WHEN EXISTS (SELECT 1 FROM alternatives a
                               WHERE a.org=q.org AND a.quote=q.quote AND a.stopped)
                               THEN 'other_selected'
                           WHEN q.state='replied' THEN
                          (SELECT e.kind FROM events e
                           WHERE e.org=q.org AND e.quote=q.quote AND e.kind!='issued'
                           ORDER BY e.rowid LIMIT 1)
                      ELSE q.state END,
                      MAX(CASE WHEN q.step=1 THEN q.status END),
                      MAX(CASE WHEN q.step=2 THEN q.status END),
                      strftime('%Y-%m-%dT%H:%M:%SZ',
                               MIN(CASE WHEN q.status='pending' AND NOT q.paused THEN q.due END),
                               'unixepoch')
               FROM schedule q GROUP BY q.quote ORDER BY q.quote""",
            {"org": org, "now": now},
        )

    def write_report(self, org, stream, *, at=None):
        rows = self.report_rows(org, at=at)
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

    def write_booking_rate(self, org, stream, *, start, end, at):
        """Count quotes first received in [start, end) and booked by the cutoff."""
        check_id(org, "organization")
        first, limit, cutoff = map(timestamp, (start, end, at))
        if any(t.microsecond for t in (start, end, at)) or not first < limit <= cutoff:
            raise ValueError("Use whole seconds with start < end <= at")
        # A reply can stop reminders before the booking arrives. Read the
        # event history once, keeping retries and repeated bookings in one row.
        issued, booked = self.db.execute(
            """WITH history AS (
                   SELECT quote,
                          MIN(CASE WHEN kind='issued' THEN received_at END) AS issued_at,
                          MAX(kind='booked') AS booked
                   FROM events
                   WHERE org=? AND kind IN ('issued','booked') AND received_at<=?
                   GROUP BY quote
               )
               SELECT COUNT(*), COALESCE(SUM(booked), 0)
               FROM history WHERE issued_at>=? AND issued_at<?""",
            (org, cutoff, first, limit),
        ).fetchone()
        percent = ""
        if issued:
            percent = (Decimal(100 * booked) / issued).quantize(
                Decimal("0.01"), rounding=ROUND_HALF_UP
            )
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(
            (
                "from_utc",
                "until_utc_exclusive",
                "as_of_utc",
                "quotes",
                "booked",
                "booked_pct",
            )
        )
        times = [
            t.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
            for t in (start, end, at)
        ]
        writer.writerow((*times, issued, booked, percent))

    def _review_rows(self, org, now):
        check_id(org, "organization")
        # Use the actual pickup, even if the queue was closed at the due time.
        # An expired reminder is a missed check, distinct from an expired quote.
        return self.db.execute(
            """WITH review AS (
                   SELECT q.quote, q.customer,
                          CASE r.status WHEN 'expired' THEN 'missed_final'
                               ELSE 'no_reply' END AS reason,
                          r.decided_at + CASE r.status WHEN 'expired' THEN 0
                                              ELSE :day END AS ready
                   FROM quotes q JOIN reminders r USING (org, quote)
                   LEFT JOIN deadlines d USING (org, quote)
                   WHERE q.org=:org AND q.state='open' AND r.step=2
                     AND r.status IN ('expired', 'previewed')
                     AND NOT EXISTS (SELECT 1 FROM pauses p
                         WHERE p.org=q.org AND p.quote=q.quote AND p.ended_at IS NULL)
                     AND (d.expires_at IS NULL OR d.expires_at>:now)
               )
               SELECT quote, customer, reason,
                      strftime('%Y-%m-%dT%H:%M:%SZ', ready, 'unixepoch'), ready
               FROM review WHERE ready<=:now ORDER BY ready, quote""",
            {"org": org, "now": now, "day": DAY},
        )

    def write_review(self, org, stream, *, at):
        """List open quotes for staff inspection. Only a queue check can mark a miss."""
        rows = self._review_rows(org, timestamp(at))
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(REVIEW_COLUMNS)
        writer.writerows(row[:4] for row in rows)

    def write_handoff(self, org, stream, *, at, assignments, manager, escalate_hours=24):
        """Use the current CRM roster to name one reviewer per open item."""
        check_id(manager, "manager")
        if type(escalate_hours) is not int or not 1 <= escalate_hours <= 8760:
            raise ValueError("Use 1 to 8760 whole hours before escalation")
        now = timestamp(at)
        owners = {}
        for entry in assignments:
            if not isinstance(entry, (tuple, list)) or len(entry) != 4:
                raise ValueError("Expected office, quote, customer and staff IDs")
            office, quote, customer, staff = entry
            check_id(office, "organization")
            if office != org:
                continue
            check_id(quote, "quote")
            check_id(customer, "customer")
            check_id(staff, "staff")
            if owners.setdefault(quote, (customer, staff)) != (customer, staff):
                raise Conflict("Conflicting CRM assignments for one quote")

        rows = self._review_rows(org, now)
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow((*REVIEW_COLUMNS, "assigned_to", "reviewer", "route"))
        for quote, customer, reason, ready_utc, ready in rows:
            client, owner = owners.get(quote, (None, None))
            if client != customer:
                owner = None
                reviewer, route = manager, "unassigned"
            elif now - ready >= escalate_hours * 3600:
                reviewer, route = manager, "overdue"
            else:
                reviewer, route = owner, "assigned"
            writer.writerow((quote, customer, reason, ready_utc, owner, reviewer, route))

    def counts(self, org):
        check_id(org, "organization")
        return dict(
            self.db.execute(
                "SELECT status, COUNT(*) FROM reminders WHERE org=? GROUP BY status",
                (org,),
            )
        )
