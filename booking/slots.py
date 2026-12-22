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
        db.execute(
            """CREATE TABLE IF NOT EXISTS moves (
                   original TEXT PRIMARY KEY NOT NULL,
                   replacement TEXT UNIQUE NOT NULL
               )"""
        )


def _check_id(request):
    if not isinstance(request, str) or not request.strip():
        raise ValueError("Missing request ID")


def _overlaps(db, start, finish, exclude=None):
    return db.execute(
        """SELECT 1 FROM visits WHERE cancelled=0
           AND request IS NOT ? AND start < ? AND finish > ? LIMIT 1""",
        (exclude, finish, start),
    ).fetchone()


def reserve(path, request, start, finish):
    """Return a result only after the transaction commits."""
    _check_id(request)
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
        if _overlaps(db, start, finish):
            return "unavailable"
        db.execute(
            "INSERT INTO visits (request, start, finish) VALUES (?, ?, ?)",
            (request, start, finish),
        )
        return "confirmed"


def reschedule(path, original, replacement, start):
    """Move a visit within the day, keeping its duration and retry history."""
    _check_id(original)
    _check_id(replacement)
    if original == replacement or type(start) is not int or not 0 <= start < 1440:
        raise ValueError("Use a fresh request ID and a start within the day")
    with closing(sqlite3.connect(path, timeout=5)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        prior = db.execute(
            """SELECT m.original, v.start, v.cancelled FROM visits v
               LEFT JOIN moves m ON m.replacement=v.request WHERE v.request=?""",
            (replacement,),
        ).fetchone()
        if prior:
            if prior[:2] != (original, start):
                raise ValueError("This request ID is already in use")
            return "cancelled" if prior[2] else "already moved"
        visit = db.execute(
            "SELECT start, finish FROM visits WHERE request=? AND cancelled=0",
            (original,),
        ).fetchone()
        if not visit:
            return "inactive"
        if start == visit[0]:
            return "unchanged"
        finish = start + visit[1] - visit[0]
        if finish > 1440:
            raise ValueError("The visit would end after midnight")
        if _overlaps(db, start, finish, exclude=original):
            return "unavailable"
        db.execute("UPDATE visits SET cancelled=1 WHERE request=?", (original,))
        db.execute(
            "INSERT INTO visits (request, start, finish) VALUES (?, ?, ?)",
            (replacement, start, finish),
        )
        db.execute("INSERT INTO moves VALUES (?, ?)", (original, replacement))
        return "moved"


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
    print("10:30–11:30   Move E into a busy slot     ", reschedule(path, "E", "F", 630))
    print("10:00–11:00   Original time for E         ", reserve(path, "E", 600, 660))
    print("11:30–12:30   Move E to a free slot       ", reschedule(path, "E", "G", 690))
    print("11:30–12:30   Retry after reopening       ", reschedule(path, "E", "G", 690))
    print("10:00–11:00   New request in the old slot ", reserve(path, "H", 600, 660))


if __name__ == "__main__":
    with TemporaryDirectory() as folder:
        replay(Path(folder) / "day.db")
