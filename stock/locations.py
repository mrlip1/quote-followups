"""Replay one stock feed across warehouses. No network calls or messages."""

import argparse
import csv
import sqlite3
import sys
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory

from .watch import LINK, NAME, PRODUCT, inventory_change

THRESHOLDS = {"North": 3, "South": 2}
READINGS = (
    ("14:00", {"North": 8, "South": 12}),
    ("14:05", {"North": 3, "South": 12}),
    ("14:10", {"North": 3, "South": 11}),
    ("14:15", {"North": 0, "South": 9}),
    ("14:20", {"South": 2}),
)


def check(path, sku, when, counts, thresholds):
    """Commit a whole SKU snapshot and return newly triggered locations."""
    if when.utcoffset() is None:
        raise ValueError("Check time needs a time zone")
    if not thresholds or counts.keys() - thresholds.keys():
        raise ValueError("Check the configured locations")
    for key in (sku, *thresholds):
        if (
            not isinstance(key, str)
            or not key.isprintable()
            or not key.strip()
            or key != key.strip()
            or key.startswith(("=", "+", "-", "@"))
        ):
            raise ValueError("A product code and location IDs are required")
    for limit in thresholds.values():
        if type(limit) is not int or not 0 < limit < 2**63:
            raise ValueError("Reorder points must be positive whole numbers")
    utc = when.astimezone(timezone.utc).isoformat(timespec="microseconds")
    snapshot = {}
    for site, limit in thresholds.items():
        units = counts.get(site)
        if type(units) is not int or not 0 <= units < 2**63:
            units = None
        snapshot[site] = units, limit

    alerts = {}
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("""CREATE TABLE IF NOT EXISTS stock_by_location (
            sku TEXT NOT NULL, utc TEXT NOT NULL, location TEXT NOT NULL,
            units INTEGER, reorder_at INTEGER NOT NULL, result TEXT NOT NULL,
            PRIMARY KEY (sku, utc, location))""")
        db.execute(
            "CREATE INDEX IF NOT EXISTS last_unit_count ON stock_by_location "
            "(sku, location, utc) WHERE units IS NOT NULL"
        )
        saved = {
            site: (units, limit)
            for site, units, limit in db.execute(
                "SELECT location, units, reorder_at FROM stock_by_location "
                "WHERE sku=? AND utc=?",
                (sku, utc),
            )
        }
        if saved:
            if snapshot != saved:
                raise ValueError("Conflicting retry")
            return {}
        latest = db.execute(
            "SELECT MAX(utc) FROM stock_by_location WHERE sku=?", (sku,)
        ).fetchone()[0]
        if latest:
            if latest > utc:
                raise ValueError("Out-of-order check")
            rules = dict(
                db.execute(
                    "SELECT location, reorder_at FROM stock_by_location "
                    "WHERE sku=? AND utc=?",
                    (sku, latest),
                )
            )
            if thresholds != rules:
                raise ValueError("Use a new history for different locations or limits")
        for site, (units, limit) in sorted(snapshot.items()):
            last = db.execute(
                "SELECT units FROM stock_by_location WHERE sku=? AND location=? "
                "AND units IS NOT NULL ORDER BY utc DESC LIMIT 1",
                (sku, site),
            ).fetchone()
            result = inventory_change(last[0] if last else None, units, limit)
            db.execute(
                "INSERT INTO stock_by_location VALUES (?, ?, ?, ?, ?, ?)",
                (sku, utc, site, units, limit, result),
            )
            if result in ("low stock", "out of stock"):
                alerts[site] = result
    return alerts


def export(path, stream):
    writer = csv.writer(stream, lineterminator="\n")
    writer.writerow(["checked_utc", "sku", "location", "units", "reorder_at", "result"])
    with closing(sqlite3.connect(path)) as db:
        rows = db.execute(
            "SELECT utc, sku, location, units, reorder_at, result "
            "FROM stock_by_location ORDER BY utc, sku, location"
        )
        for utc, *values in rows:
            stamp = datetime.fromisoformat(utc).isoformat().replace("+00:00", "Z")
            writer.writerow([stamp, *values])


def replay(path):
    previews = []
    for hhmm, counts in READINGS:
        when = datetime.fromisoformat(f"2026-12-01T{hhmm}:00+00:00")
        for site, result in check(path, PRODUCT, when, counts, THRESHOLDS).items():
            previews.append(
                f"{site} · {result.capitalize()} · {NAME}\n"
                f"{PRODUCT} · {counts[site]} left · Reorder at {THRESHOLDS[site]}"
                f" · {when:%Y-%m-%d %H:%M} UTC\n{LINK}"
            )
    return previews


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--history", action="store_true", help="print the CSV instead")
    args = parser.parse_args()
    with TemporaryDirectory() as folder:
        database = Path(folder) / "locations.db"
        alerts = replay(database)
        if args.history:
            export(database, sys.stdout)
        else:
            print(*alerts, sep="\n\n")
