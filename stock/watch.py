"""Replay fictional stock checks locally. No network requests or Telegram messages."""

import argparse
import csv
import sqlite3
import sys
from contextlib import closing
from dataclasses import dataclass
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
TARGET = 2500
PRICE_READINGS = (
    ("11:00", {"available": True, "cents": 2800}),
    ("11:05", {"available": False, "cents": 2400}),
    ("11:10", {"available": True, "cents": 2500}),
    ("11:15", {"cents": 2450}),
    ("11:20", {"available": True, "cents": 2450}),
    ("11:25", {"available": True, "cents": 2300}),
)
DISCOUNT_READINGS = (
    ("12:00", {"available": True, "cents": 4000}),
    ("12:05", {"available": True, "cents": 2801}),
    ("12:10", {"available": False, "cents": 2700}),
    ("12:15", {"cents": 2800}),
    ("12:20", {"available": True, "cents": 2800}),
    ("12:25", {"available": True, "cents": 2600}),
)


@dataclass(frozen=True)
class Discount:
    reference_cents: int
    min_percent: int

    def __post_init__(self):
        if (
            type(self.reference_cents) is not int
            or not 0 < self.reference_cents < 2**63
        ):
            raise ValueError("Reference needs a positive price in cents")
        if type(self.min_percent) is not int or not 1 <= self.min_percent <= 100:
            raise ValueError("Minimum discount needs a whole percent from 1 to 100")

    def qualifies(self, cents):
        # Compare cents directly. A rounded percentage can trigger a cent early.
        return 100 * cents <= (100 - self.min_percent) * self.reference_cents


def classify(previous, available, cents, below_cents, discount=None):
    if available is None or cents is None:
        return "incomplete"
    if previous is None:
        return "baseline"
    was_available, old_price = previous
    if discount is not None:
        if not available:
            return "sold out"
        if not discount.qualifies(cents):
            return "discount too small"
        if was_available and discount.qualifies(old_price):
            return "still discounted"
        return "minimum discount met"
    if below_cents is None:
        if was_available == available:
            return "same stock"
        return "restocked" if available else "sold out"
    if not available:
        return "sold out"
    if cents >= below_cents:
        return "at or above target"
    if was_available and old_price < below_cents:
        return "still below target"
    return "in stock below target"


def observe(path, sku, when, item, *, below_cents=None, discount=None):
    """Detect entry into the chosen in-stock condition for one product."""
    if discount is not None and (
        not isinstance(discount, Discount) or below_cents is not None
    ):
        raise ValueError("Choose either a Discount or a price target")
    if below_cents is not None and (
        type(below_cents) is not int or not 0 < below_cents < 2**63
    ):
        raise ValueError("Target needs a positive price in cents")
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
        db.execute(
            """CREATE TABLE IF NOT EXISTS targets (
                   sku TEXT PRIMARY KEY, below_cents INTEGER NOT NULL
               )"""
        )
        db.execute(
            """CREATE TABLE IF NOT EXISTS discounts (
                   sku TEXT PRIMARY KEY, reference_cents INTEGER NOT NULL,
                   min_percent INTEGER NOT NULL
               )"""
        )
        latest, saved_target = db.execute(
            """SELECT max(utc), (SELECT below_cents FROM targets WHERE sku=?)
               FROM history WHERE sku=?""",
            (sku, sku),
        ).fetchone()
        saved_discount = db.execute(
            "SELECT reference_cents, min_percent FROM discounts WHERE sku=?", (sku,)
        ).fetchone()
        rule = (discount.reference_cents, discount.min_percent) if discount else None
        if latest is None:
            if rule:
                db.execute("INSERT INTO discounts VALUES (?, ?, ?)", (sku, *rule))
            elif below_cents is not None:
                db.execute("INSERT INTO targets VALUES (?, ?)", (sku, below_cents))
        elif saved_target != below_cents or saved_discount != rule:
            raise ValueError("Use a new history for a different rule")

        existing = db.execute(
            "SELECT available, cents FROM history WHERE sku=? AND utc=?", (sku, utc)
        ).fetchone()
        if existing:
            if existing != (available, cents):
                raise ValueError("Conflicting retry")
            return False

        if latest and utc < latest:
            raise ValueError("Out-of-order check")
        previous = db.execute(
            """SELECT available, cents FROM history WHERE sku=?
               AND available IS NOT NULL AND cents IS NOT NULL
               ORDER BY utc DESC LIMIT 1""",
            (sku,),
        ).fetchone()
        result = classify(previous, available, cents, below_cents, discount)
        db.execute(
            "INSERT INTO history VALUES (?, ?, ?, ?, ?)",
            (sku, utc, available, cents, result),
        )
        return result in {"restocked", "in stock below target", "minimum discount met"}


def price(cents):
    return f"{cents // 100}.{cents % 100:02d}" if cents is not None else ""


def export(path, stream):
    writer = csv.writer(stream, lineterminator="\n")
    with closing(sqlite3.connect(path)) as db:
        db.execute("BEGIN")
        # Keep the existing CSV layout for histories without discount rules.
        rules = {}
        if db.execute("SELECT 1 FROM sqlite_master WHERE name='discounts'").fetchone():
            rules = {
                sku: [price(ref), percent]
                for sku, ref, percent in db.execute(
                    "SELECT sku, reference_cents, min_percent FROM discounts"
                )
            }
        header = ["checked_utc", "sku", "in_stock", "price_usd", "result"]
        if rules:
            header.extend(["reference_usd", "min_percent_off"])
        writer.writerow(header)
        rows = db.execute(
            "SELECT utc, sku, available, cents, result FROM history ORDER BY utc, sku"
        )
        for utc, sku, available, cents, result in rows:
            stamp = datetime.fromisoformat(utc).isoformat().replace("+00:00", "Z")
            state = {None: "", 1: "yes", 0: "no"}[available]
            row = [stamp, sku, state, price(cents), result]
            if rules:
                row.extend(rules.get(sku, ["", ""]))
            writer.writerow(row)


def replay(path, *, price_alert=False, discount_alert=False):
    if price_alert and discount_alert:
        raise ValueError("Choose one alert rule")
    previews = []
    readings = PRICE_READINGS if price_alert else READINGS
    target = TARGET if price_alert else None
    headline = f"In stock below USD {price(target)}" if price_alert else "Back in stock"
    discount = None
    if discount_alert:
        readings = DISCOUNT_READINGS
        discount = Discount(4000, 30)
        reference = price(discount.reference_cents)
        headline = f"At least {discount.min_percent}% off USD {reference}"
    for hhmm, item in readings:
        when = datetime.fromisoformat(f"2026-12-01T{hhmm}:00+00:00")
        if observe(path, PRODUCT, when, item, below_cents=target, discount=discount):
            previews.append(
                f"{headline} · {NAME}\n"
                f"USD {price(item['cents'])} · {when:%Y-%m-%d %H:%M} UTC\n{LINK}"
            )
            # Retry the exact event after closing and reopening the file.
            if observe(
                path, PRODUCT, when, item, below_cents=target, discount=discount
            ):
                raise RuntimeError("Duplicate preview")
    return previews


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--history", action="store_true")
    rule = parser.add_mutually_exclusive_group()
    rule.add_argument("--price", action="store_true", help="try the USD 25 price alert")
    rule.add_argument("--discount", action="store_true", help="try 30%% off USD 40")
    args = parser.parse_args()
    with TemporaryDirectory() as folder:
        path = Path(folder) / "shop.db"
        alerts = replay(path, price_alert=args.price, discount_alert=args.discount)
        if args.history:
            export(path, sys.stdout)
        else:
            print(*alerts, sep="\n\n")
