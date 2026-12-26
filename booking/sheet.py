"""Replay one day of booking events against a pretend Google Sheets tab."""

import csv
import sqlite3
import sys
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

from booking import slots


def initialize(path):
    """Enable the log on an empty calendar, before accepting bookings."""
    slots.initialize(path)
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        db.execute(
            """CREATE TABLE IF NOT EXISTS sheet_log (
                   seq INTEGER PRIMARY KEY, request TEXT NOT NULL,
                   event TEXT NOT NULL, start INTEGER NOT NULL,
                   finish INTEGER NOT NULL, buffer INTEGER NOT NULL,
                   sent INTEGER NOT NULL DEFAULT 0,
                   UNIQUE(request, event)
               )"""
        )
        if db.execute(
            """SELECT 1 FROM visits v WHERE NOT EXISTS
               (SELECT 1 FROM sheet_log WHERE request=v.request AND event='booked')"""
        ).fetchone():
            raise ValueError("Start with a new calendar or reconcile existing visits")
        # Both writes commit together. The worker never holds this lock during I/O.
        for event, change in (
            ("booked", "INSERT ON visits"),
            (
                "cancelled",
                "UPDATE OF cancelled ON visits WHEN OLD.cancelled=0 AND NEW.cancelled=1",
            ),
        ):
            db.execute(
                f"""CREATE TRIGGER IF NOT EXISTS log_{event} AFTER {change}
                    BEGIN
                        INSERT INTO sheet_log(request, event, start, finish, buffer)
                        VALUES (NEW.request, '{event}', NEW.start, NEW.finish, NEW.buffer);
                    END"""
            )


def clock(minutes):
    return f"{minutes // 60:02}:{minutes % 60:02}"


def flush(path, update):
    """Send one batch. Leave it pending on an exception or incomplete readback."""
    with closing(sqlite3.connect(path)) as db:
        batch = db.execute(
            """SELECT seq, request, event, start, finish, buffer
               FROM sheet_log WHERE sent=0 ORDER BY seq LIMIT 100"""
        ).fetchall()
    if not batch:
        return 0
    first, last = batch[0][0], batch[-1][0]
    if last - first + 1 != len(batch):
        raise ValueError("Reconcile the gap in the booking log")
    # Row one is a header. A retry reuses each event's original row, even
    # if a previous write succeeded and only the response went missing.
    target = f"Bookings!A{first + 1}:E{last + 1}"
    values = [
        [request, event, clock(start), clock(finish), clock(finish + buffer)]
        for _, request, event, start, finish, buffer in batch
    ]
    reply = update(
        range=target,
        valueInputOption="RAW",
        body={"majorDimension": "ROWS", "values": values},
        includeValuesInResponse=True,
    )
    if (
        reply.get("updatedRange") != target
        or reply.get("updatedData", {}).get("values") != values
    ):
        raise ValueError("Unconfirmed booking log write")
    with closing(sqlite3.connect(path)) as db, db:
        changed = db.execute(
            "UPDATE sheet_log SET sent=1 WHERE seq BETWEEN ? AND ? AND sent=0",
            (first, last),
        )
        return changed.rowcount


def replay(path, output):
    initialize(path)
    sheet = {}
    report = csv.writer(output, lineterminator="\n")
    report.writerow(["step", "active_bookings", "awaiting_confirmation", "sheet_rows"])

    def count(step):
        with closing(sqlite3.connect(path)) as db:
            (active,) = db.execute(
                "SELECT COUNT(*) FROM visits WHERE cancelled=0"
            ).fetchone()
            (pending,) = db.execute(
                "SELECT COUNT(*) FROM sheet_log WHERE sent=0"
            ).fetchone()
        report.writerow([step, active, pending, len(sheet)])

    def update(**request):
        if failure == "offline":
            raise ConnectionError("Sheet unreachable")
        target = request["range"]
        start = int(target.split(":")[0].split("!A")[1])
        values = request["body"]["values"]
        for row, cells in enumerate(values, start):
            sheet[row] = cells
        if failure == "lost reply":
            raise TimeoutError("Write succeeded but the reply was lost")
        return {"updatedRange": target, "updatedData": {"values": values}}

    slots.reserve(path, "B-41", 780, 830, buffer=10)
    slots.reserve(path, "B-41", 780, 830, buffer=10)
    for failure in ("offline", "lost reply"):
        try:
            flush(path, update)
        except (ConnectionError, TimeoutError):
            count(failure)
    failure = None
    initialize(path)
    flush(path, update)
    count("retry after restart")
    slots.reserve(path, "B-42", 840, 890, buffer=10)
    flush(path, update)
    count("second appointment")


if __name__ == "__main__":
    with TemporaryDirectory() as folder:
        replay(Path(folder) / "day.db", sys.stdout)
