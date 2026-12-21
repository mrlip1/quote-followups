"""One fictional calendar day. All times are minutes after midnight."""

import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier


def initialize(path):
    with closing(sqlite3.connect(path)) as db:
        db.execute(
            """CREATE TABLE IF NOT EXISTS visits (
                   request TEXT PRIMARY KEY NOT NULL,
                   start INTEGER NOT NULL, finish INTEGER NOT NULL,
                   cancelled INTEGER NOT NULL DEFAULT 0
               )"""
        )


def reserve(path, request, start, finish):
    """Return a result only after the transaction commits."""
    if not isinstance(request, str) or not request.strip():
        raise ValueError("Missing request ID")
    if (
        type(start) is not int
        or type(finish) is not int
        or not 0 <= start < finish <= 1440
    ):
        raise ValueError("Choose a positive interval within the day")
    with closing(sqlite3.connect(path, timeout=5)) as db, db:
        # Hold the writer lock from the availability check through the insert.
        db.execute("BEGIN IMMEDIATE")
        previous = db.execute(
            "SELECT start, finish, cancelled FROM visits WHERE request=?", (request,)
        ).fetchone()
        if previous:
            if previous[:2] != (start, finish):
                raise ValueError("This request ID already has different times")
            return "cancelled" if previous[2] else "already booked"
        overlap = db.execute(
            """SELECT 1 FROM visits
               WHERE cancelled=0 AND start < ? AND finish > ? LIMIT 1""",
            (finish, start),
        ).fetchone()
        if overlap:
            return "unavailable"
        db.execute(
            "INSERT INTO visits (request, start, finish) VALUES (?, ?, ?)",
            (request, start, finish),
        )
        return "confirmed"


def cancel(path, request):
    with closing(sqlite3.connect(path)) as db, db:
        changed = db.execute(
            "UPDATE visits SET cancelled=1 WHERE request=? AND cancelled=0", (request,)
        )
        return changed.rowcount == 1


def simultaneous(path):
    ready = Barrier(2, timeout=5)

    def submit(request):
        ready.wait()
        return reserve(path, request, 600, 660)

    with ThreadPoolExecutor(2) as pool:
        return dict(zip(("A", "B"), pool.map(submit, ("A", "B")), strict=True))


def replay(path):
    initialize(path)
    results = simultaneous(path)
    if sorted(results.values()) != ["confirmed", "unavailable"]:
        raise RuntimeError("Unexpected result for competing requests")
    with closing(sqlite3.connect(path)) as db:
        [(winner,)] = db.execute("SELECT request FROM visits WHERE cancelled=0")
    if results[winner] != "confirmed":
        raise RuntimeError("The confirmation does not match the saved visit")
    print("10:00–11:00   Two simultaneous requests    1 confirmed, 1 unavailable")
    print("10:00–11:00   Retry after reopening       ", reserve(path, winner, 600, 660))
    print("10:45–11:15   Partial overlap             ", reserve(path, "C", 645, 675))
    print("11:00–11:30   Adjacent appointment        ", reserve(path, "D", 660, 690))
    if not cancel(path, winner):
        raise RuntimeError("Cancellation failed")
    print("10:00–11:00   Retry cancelled request     ", reserve(path, winner, 600, 660))
    print("10:00–11:00   New request after cancel    ", reserve(path, "E", 600, 660))


if __name__ == "__main__":
    with TemporaryDirectory() as folder:
        replay(Path(folder) / "day.db")
