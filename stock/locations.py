"""Replay one stock feed across warehouses. No network calls or messages."""

import argparse
import csv
import sqlite3
import sys
from contextlib import closing
from datetime import datetime, timedelta, timezone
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
TIMED_READINGS = (
    ("15:00", {"North": 8, "South": 6}, {"North": "14:59", "South": "15:00"}),
    ("15:10", {"North": 0, "South": 2}, {"North": "15:03", "South": "15:09"}),
    ("15:12", {"North": 0, "South": 2}, {"North": "15:12", "South": "15:11"}),
    ("15:14", {"North": 0, "South": 1}, {"North": "15:13", "South": "15:14"}),
)


def utc_text(stamp):
    try:
        if isinstance(stamp, datetime) and stamp.utcoffset() is not None:
            return stamp.astimezone(timezone.utc).isoformat(timespec="microseconds")
    except (OverflowError, ValueError):
        # Some feeds use a minimum date as a placeholder for "never sampled".
        return None
    return None


def reject_sample(checked, sampled, max_age, units, last):
    """A recent poll can contain old data for just one warehouse."""
    if not sampled:
        return "missing sample time"
    age = checked - datetime.fromisoformat(sampled)
    if age < timedelta(0):
        return "future sample"
    if age > timedelta(seconds=max_age):
        return "stale"
    if last:
        last_units, last_time = last
        if sampled < last_time:
            return "older sample"
        if sampled == last_time and units is not None and units != last_units:
            return "conflicting sample"
    return None


def check(
    path, sku, when, counts, thresholds, *, sampled_at=None, max_age_seconds=None
):
    """Commit a whole SKU snapshot and return newly triggered locations."""
    utc = utc_text(when)
    if utc is None:
        raise ValueError("Check time needs a time zone")
    timed = max_age_seconds is not None or sampled_at is not None
    if timed and (
        type(max_age_seconds) is not int
        or not 0 <= max_age_seconds <= timedelta.max // timedelta(seconds=1)
        or not isinstance(sampled_at, dict)
        or sampled_at.keys() - thresholds.keys()
    ):
        raise ValueError("Supply sample times by location and a whole age in seconds")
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
    snapshot = {}
    for site, limit in thresholds.items():
        units = counts.get(site)
        if type(units) is not int or not 0 <= units < 2**63:
            units = None
        sampled = utc_text(sampled_at.get(site)) if timed else None
        snapshot[site] = units, limit, sampled, max_age_seconds

    alerts = {}
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("""CREATE TABLE IF NOT EXISTS stock_by_location (
            sku TEXT NOT NULL, utc TEXT NOT NULL, location TEXT NOT NULL,
            units INTEGER, reorder_at INTEGER NOT NULL, result TEXT NOT NULL,
            reported_units INTEGER, sampled_utc TEXT, max_age_seconds INTEGER,
            PRIMARY KEY (sku, utc, location))""")
        if not has_sample_times(db):
            db.execute(
                "ALTER TABLE stock_by_location ADD COLUMN reported_units INTEGER"
            )
            db.execute("ALTER TABLE stock_by_location ADD COLUMN sampled_utc TEXT")
            db.execute(
                "ALTER TABLE stock_by_location ADD COLUMN max_age_seconds INTEGER"
            )
        db.execute(
            "CREATE INDEX IF NOT EXISTS last_unit_count ON stock_by_location "
            "(sku, location, utc) WHERE units IS NOT NULL"
        )
        saved = {
            site: (units, limit, sampled, age)
            for site, units, limit, sampled, age in db.execute(
                "SELECT location, COALESCE(reported_units, units), reorder_at, "
                "sampled_utc, max_age_seconds FROM stock_by_location "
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
            rules = {
                site: (limit, age)
                for site, limit, age in db.execute(
                    "SELECT location, reorder_at, max_age_seconds FROM stock_by_location "
                    "WHERE sku=? AND utc=?",
                    (sku, latest),
                )
            }
            requested = {k: (v, max_age_seconds) for k, v in thresholds.items()}
            if rules != requested:
                raise ValueError("Use a new history for different locations or limits")
        for site, (units, limit, sampled, age) in sorted(snapshot.items()):
            last = db.execute(
                "SELECT units, sampled_utc FROM stock_by_location WHERE sku=? AND location=? "
                "AND units IS NOT NULL ORDER BY utc DESC LIMIT 1",
                (sku, site),
            ).fetchone()
            reason = reject_sample(when, sampled, age, units, last) if timed else None
            # Preserve the rejected count for the audit trail and exact retries.
            # Only accepted counts can become the next comparison baseline.
            accepted = None if reason else units
            result = reason or inventory_change(last[0] if last else None, units, limit)
            db.execute(
                "INSERT INTO stock_by_location (sku, utc, location, units, reorder_at, "
                "result, reported_units, sampled_utc, max_age_seconds) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (sku, utc, site, accepted, limit, result, units, sampled, age),
            )
            if result in ("low stock", "out of stock"):
                alerts[site] = result
    return alerts


def has_sample_times(db):
    return any(
        column[1] == "sampled_utc"
        for column in db.execute("PRAGMA table_info(stock_by_location)")
    )


def export(path, stream):
    writer = csv.writer(stream, lineterminator="\n")
    header = ["checked_utc", "sku", "location", "units", "reorder_at", "result"]
    with closing(sqlite3.connect(path)) as db:
        db.execute("BEGIN")
        extra = ""
        if (
            has_sample_times(db)
            and db.execute(
                "SELECT 1 FROM stock_by_location WHERE max_age_seconds IS NOT NULL LIMIT 1"
            ).fetchone()
        ):
            extra = ", COALESCE(reported_units, units), sampled_utc, max_age_seconds"
            header += ["reported_units", "sampled_utc", "max_age_seconds"]
        writer.writerow(header)
        rows = db.execute(
            "SELECT utc, sku, location, units, reorder_at, result" + extra + " "
            "FROM stock_by_location ORDER BY utc, sku, location"
        )
        for utc, *values in rows:
            stamp = datetime.fromisoformat(utc).isoformat().replace("+00:00", "Z")
            if extra and values[-2]:
                sampled = datetime.fromisoformat(values[-2])
                values[-2] = sampled.isoformat().replace("+00:00", "Z")
            writer.writerow([stamp, *values])


def replay(path, *, freshness=False):
    def at(hhmm):
        return datetime.fromisoformat(f"2026-12-01T{hhmm}:00+00:00")

    previews = []
    rows = TIMED_READINGS if freshness else ((t, c, {}) for t, c in READINGS)
    for hhmm, counts, times in rows:
        when = at(hhmm)
        options = {}
        if freshness:
            options = dict(
                sampled_at={site: at(time) for site, time in times.items()},
                max_age_seconds=300,
            )
        alerts = check(path, PRODUCT, when, counts, THRESHOLDS, **options)
        for site, result in alerts.items():
            previews.append(
                f"{site} · {result.capitalize()} · {NAME}\n"
                f"{PRODUCT} · {counts[site]} left · Reorder at {THRESHOLDS[site]}"
                f" · {when:%Y-%m-%d %H:%M} UTC\n{LINK}"
            )
    return previews


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--freshness", action="store_true", help="skip counts over five minutes old"
    )
    parser.add_argument("--history", action="store_true", help="print the CSV instead")
    args = parser.parse_args()
    with TemporaryDirectory() as folder:
        database = Path(folder) / "locations.db"
        alerts = replay(database, freshness=args.freshness)
        if args.history:
            export(database, sys.stdout)
        else:
            print(*alerts, sep="\n\n")
