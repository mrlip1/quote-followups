"""Replay fictional stock checks locally. No network requests or Telegram messages."""

import argparse
import csv
import sqlite3
import sys
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory

PRODUCT = "MUG-12"
NAME = "Blue mug, 12 oz"
LINK = "https://shop.example/products/mug-12"
READINGS = (
    ("10:00", {"available": True, "cents": 2800}),
    ("10:05", {"cents": 2800}),
    ("10:10", {"available": True, "cents": 2800}),
    ("10:15", {"available": False, "cents": 2800}),
    ("10:20", {"available": True, "cents": 2450}),
    ("10:25", {"available": True, "cents": 2450}),
)


def observe(path, sku, when, item):
    """Return True once per detected restock. Each check reopens the database."""
    if when.tzinfo is None or when.utcoffset() is None:
        raise ValueError("Check time needs a time zone")
    utc = when.astimezone(timezone.utc).isoformat(timespec="microseconds")
    available = item.get("available") if isinstance(item, dict) else None
    cents = item.get("cents") if isinstance(item, dict) else None
    if type(available) is not bool:
        available = None
    if type(cents) is not int or not 0 <= cents < 2**63:
        cents = None

    with closing(sqlite3.connect(path)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        db.execute(
            """CREATE TABLE IF NOT EXISTS history (
                   sku TEXT NOT NULL, utc TEXT NOT NULL, available INTEGER,
                   cents INTEGER, result TEXT NOT NULL, PRIMARY KEY (sku, utc)
               )"""
        )
        existing = db.execute(
            "SELECT available, cents FROM history WHERE sku=? AND utc=?", (sku, utc)
        ).fetchone()
        if existing:
            if existing != (available, cents):
                raise ValueError("Conflicting retry")
            return False

        latest = db.execute(
            "SELECT max(utc) FROM history WHERE sku=?", (sku,)
        ).fetchone()[0]
        if latest and utc < latest:
            raise ValueError("Out-of-order check")
        previous = db.execute(
            """SELECT available FROM history WHERE sku=?
               AND available IS NOT NULL AND cents IS NOT NULL
               ORDER BY utc DESC LIMIT 1""",
            (sku,),
        ).fetchone()
        if available is None or cents is None:
            result = "incomplete"
        elif previous is None:
            result = "baseline"
        elif previous[0] == available:
            result = "same stock"
        elif available:
            result = "restocked"
        else:
            result = "sold out"
        db.execute(
            "INSERT INTO history VALUES (?, ?, ?, ?, ?)",
            (sku, utc, available, cents, result),
        )
        return result == "restocked"


def price(cents):
    return f"{cents // 100}.{cents % 100:02d}" if cents is not None else ""


def export(path, stream):
    writer = csv.writer(stream, lineterminator="\n")
    writer.writerow(["checked_utc", "sku", "in_stock", "price_usd", "result"])
    with closing(sqlite3.connect(path)) as db:
        rows = db.execute(
            "SELECT utc, sku, available, cents, result FROM history ORDER BY utc, sku"
        )
        for utc, sku, available, cents, result in rows:
            stamp = datetime.fromisoformat(utc).isoformat().replace("+00:00", "Z")
            state = {None: "", 1: "yes", 0: "no"}[available]
            writer.writerow([stamp, sku, state, price(cents), result])


def replay(path):
    previews = []
    for hhmm, item in READINGS:
        when = datetime.fromisoformat(f"2026-12-01T{hhmm}:00+00:00")
        if observe(path, PRODUCT, when, item):
            previews.append(
                f"Back in stock · {NAME}\n"
                f"USD {price(item['cents'])} · {when:%Y-%m-%d %H:%M} UTC\n{LINK}"
            )
            # Retry the exact event after closing and reopening the file.
            if observe(path, PRODUCT, when, item):
                raise RuntimeError("Duplicate preview")
    return previews


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--history", action="store_true")
    args = parser.parse_args()
    with TemporaryDirectory() as folder:
        path = Path(folder) / "shop.db"
        alerts = replay(path)
        if args.history:
            export(path, sys.stdout)
        else:
            print(*alerts, sep="\n\n")
