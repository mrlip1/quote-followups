"""One fictional calendar day. All times are minutes after midnight."""

import argparse
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier


def initialize(path):
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        db.execute(
            """CREATE TABLE IF NOT EXISTS visits (
                   request TEXT PRIMARY KEY NOT NULL,
                   start INTEGER NOT NULL, finish INTEGER NOT NULL,
                   buffer INTEGER NOT NULL DEFAULT 0,
                   cancelled INTEGER NOT NULL DEFAULT 0
               )"""
        )
        if "buffer" not in {row[1] for row in db.execute("PRAGMA table_info(visits)")}:
            db.execute(
                "ALTER TABLE visits ADD COLUMN buffer INTEGER NOT NULL DEFAULT 0"
            )
        db.execute(
            """CREATE TABLE IF NOT EXISTS moves (
                   original TEXT PRIMARY KEY NOT NULL,
                   replacement TEXT UNIQUE NOT NULL
               )"""
        )
        db.execute(
            """CREATE TABLE IF NOT EXISTS staff_blocks (
                   block_id TEXT PRIMARY KEY NOT NULL,
                   start INTEGER NOT NULL, finish INTEGER NOT NULL,
                   released INTEGER NOT NULL DEFAULT 0
               )"""
        )
        db.execute(
            """CREATE TABLE IF NOT EXISTS daily_limit (
                   id INTEGER PRIMARY KEY CHECK (id = 1),
                   max_visits INTEGER NOT NULL CHECK (max_visits > 0)
               )"""
        )


def set_daily_limit(path, max_visits):
    """Share one limit across services for this day. None removes the limit."""
    if max_visits is not None and (type(max_visits) is not int or max_visits <= 0):
        raise ValueError("Use a positive visit count or None")
    with closing(sqlite3.connect(path)) as db, db:
        if max_visits is None:
            db.execute("DELETE FROM daily_limit")
        else:
            db.execute(
                """INSERT INTO daily_limit VALUES (1, ?)
                   ON CONFLICT(id) DO UPDATE SET max_visits=excluded.max_visits""",
                (max_visits,),
            )


def _check_id(request):
    if not isinstance(request, str) or not request.strip():
        raise ValueError("Missing request ID")


def _overlaps(db, start, busy_until, exclude=None):
    return db.execute(
        """SELECT 1 FROM visits WHERE cancelled=0
           AND request IS NOT :exclude AND start < :end AND finish + buffer > :start
           UNION ALL
           SELECT 1 FROM staff_blocks WHERE released=0
           AND start < :end AND finish > :start LIMIT 1""",
        {"exclude": exclude, "end": busy_until, "start": start},
    ).fetchone()


def block_time(path, block_id, start, finish):
    """Close a free interval to bookings. Existing visits and cleanup take priority."""
    _check_id(block_id)
    if (
        type(start) is not int
        or type(finish) is not int
        or not 0 <= start < finish <= 1440
    ):
        raise ValueError("The block must fit in one day")
    with closing(sqlite3.connect(path, timeout=5)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        previous = db.execute(
            "SELECT start, finish, released FROM staff_blocks WHERE block_id=?",
            (block_id,),
        ).fetchone()
        if previous:
            if previous[:2] != (start, finish):
                raise ValueError("This block ID already has different times")
            return "released" if previous[2] else "already blocked"
        if _overlaps(db, start, finish):
            return "unavailable"
        db.execute(
            "INSERT INTO staff_blocks (block_id, start, finish) VALUES (?, ?, ?)",
            (block_id, start, finish),
        )
        return "blocked"


def release_time(path, block_id):
    """Release a staff block and keep its ID so a late retry cannot close it again."""
    _check_id(block_id)
    with closing(sqlite3.connect(path)) as db, db:
        changed = db.execute(
            "UPDATE staff_blocks SET released=1 WHERE block_id=? AND released=0",
            (block_id,),
        )
        return changed.rowcount == 1


def reserve(path, request, start, finish, *, buffer=0):
    """Keep the customer's finish time separate from the staff's next free minute."""
    _check_id(request)
    if (
        type(start) is not int
        or type(finish) is not int
        or type(buffer) is not int
        or buffer < 0
        or not 0 <= start < finish
        or finish + buffer > 1440
    ):
        raise ValueError("The visit and its nonnegative buffer must fit in one day")
    with closing(sqlite3.connect(path, timeout=5)) as db, db:
        # Hold the writer lock from the availability check through the insert.
        db.execute("BEGIN IMMEDIATE")
        previous = db.execute(
            "SELECT start, finish, buffer, cancelled FROM visits WHERE request=?",
            (request,),
        ).fetchone()
        if previous:
            if previous[:3] != (start, finish, buffer):
                raise ValueError("This request ID already has different times")
            return "cancelled" if previous[3] else "already booked"
        # Even non-overlapping visits can compete for the last booking of the day.
        if db.execute(
            """SELECT 1 FROM daily_limit
               WHERE max_visits <= (SELECT COUNT(*) FROM visits WHERE cancelled=0)"""
        ).fetchone():
            return "daily limit"
        if _overlaps(db, start, finish + buffer):
            return "unavailable"
        db.execute(
            "INSERT INTO visits (request, start, finish, buffer) VALUES (?, ?, ?, ?)",
            (request, start, finish, buffer),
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
            "SELECT start, finish, buffer FROM visits WHERE request=? AND cancelled=0",
            (original,),
        ).fetchone()
        if not visit:
            return "inactive"
        if start == visit[0]:
            return "unchanged"
        old_start, old_finish, buffer = visit
        finish = start + old_finish - old_start
        if finish + buffer > 1440:
            raise ValueError("The visit or its buffer would end after midnight")
        if _overlaps(db, start, finish + buffer, exclude=original):
            return "unavailable"
        db.execute("UPDATE visits SET cancelled=1 WHERE request=?", (original,))
        db.execute(
            "INSERT INTO visits (request, start, finish, buffer) VALUES (?, ?, ?, ?)",
            (replacement, start, finish, buffer),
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


def replay_buffer(path):
    initialize(path)
    print(
        "10:00–10:50   Visit A + 10 min cleanup     ",
        reserve(path, "A", 600, 650, buffer=10),
    )
    print("10:50–11:20   During cleanup               ", reserve(path, "B", 650, 680))
    print("11:00–11:30   After cleanup                ", reserve(path, "B", 660, 690))
    print(
        "10:05–10:55   Move A, cleanup until 11:05  ", reschedule(path, "A", "C", 605)
    )
    print(
        "10:00–10:50   Original time for A          ",
        reserve(path, "A", 600, 650, buffer=10),
    )
    print(
        "11:30–12:20   Move A, cleanup until 12:30  ", reschedule(path, "A", "D", 690)
    )
    print("12:20–12:50   During the moved cleanup     ", reserve(path, "E", 740, 770))
    print("12:30–13:00   Next possible visit          ", reserve(path, "E", 750, 780))


def replay_limit(path):
    initialize(path)
    set_daily_limit(path, 2)
    block_time(path, "lunch", 720, 780)
    print("11:00   Existing session          ", reserve(path, "A", 660, 710, buffer=10))
    print("13:00   One person                ", reserve(path, "B", 780, 830, buffer=10))
    print("14:00   Two people                ", reserve(path, "C", 840, 940, buffer=20))
    print("10:00   Move the 11:00 session    ", reschedule(path, "A", "D", 600))
    print("14:00   After moving              ", reserve(path, "C", 840, 940, buffer=20))
    if not cancel(path, "D"):
        raise RuntimeError("Cancellation failed")
    print("14:00   After cancelling          ", reserve(path, "C", 840, 940, buffer=20))


def replay_blocks(path):
    initialize(path)
    print(
        "11:00–11:50   Visit A + 10 min cleanup    ",
        reserve(path, "A", 660, 710, buffer=10),
    )
    print(
        "11:55–13:00   Start lunch during cleanup  ",
        block_time(path, "lunch", 715, 780),
    )
    print(
        "12:00–13:00   Block lunch after cleanup   ",
        block_time(path, "lunch", 720, 780),
    )
    print("11:05–11:55   Move A, cleanup until 12:05 ", reschedule(path, "A", "B", 665))
    print(
        "11:00–11:50   Original time for A         ",
        reserve(path, "A", 660, 710, buffer=10),
    )
    print("12:30–13:00   Try to book during lunch    ", reserve(path, "C", 750, 780))
    print("13:00–13:30   Next possible visit         ", reserve(path, "D", 780, 810))
    if not release_time(path, "lunch"):
        raise RuntimeError("Could not reopen lunch")
    print("12:30–13:00   After reopening lunch       ", reserve(path, "C", 750, 780))
    print(
        "12:00–13:00   Retry the old block request ",
        block_time(path, "lunch", 720, 780),
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.set_defaults(run=replay)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--limit",
        dest="run",
        action="store_const",
        const=replay_limit,
        help="Limit total visits across services on one day",
    )
    mode.add_argument(
        "--buffer",
        dest="run",
        action="store_const",
        const=replay_buffer,
        help="Show a ten-minute cleanup",
    )
    mode.add_argument(
        "--blocks",
        dest="run",
        action="store_const",
        const=replay_blocks,
        help="Close and reopen a lunch break",
    )
    args = parser.parse_args()
    with TemporaryDirectory() as folder:
        args.run(Path(folder) / "day.db")
