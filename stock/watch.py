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
REORDER_AT = 3
INVENTORY_READINGS = (
    ("13:00", {"units": 8}),
    ("13:05", {"units": 3}),
    ("13:10", {"units": 2}),
    ("13:15", {}),
    ("13:20", {"units": 0}),
    ("13:25", {"units": 0}),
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


def inventory_change(previous, units, reorder_at):
    if units is None:
        return "incomplete"
    if previous is None:
        return "baseline"
    if units == 0:
        return "out of stock" if previous else "still empty"
    if units > reorder_at:
        return "above reorder point"
    if previous > reorder_at:
        return "low stock"
    return "within reorder range"


def has_counts(db):
    return any(row[1] == "units" for row in db.execute("PRAGMA table_info(history)"))


def observe(path, sku, when, item, *, below_cents=None, discount=None, reorder_at=None):
    """Record a check and indicate whether to preview an alert for this SKU."""
    if reorder_at is not None:
        if type(reorder_at) is not int or not 0 < reorder_at < 2**63:
            raise ValueError("Reorder point needs a positive whole unit count")
        if below_cents is not None or discount is not None:
            raise ValueError("Choose one alert rule")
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
    units = None
    if reorder_at is not None:
        # Count on hand is authoritative. A price or availability flag alone
        # cannot establish a stock level, especially a sellout.
        count = item.get("units") if isinstance(item, dict) else None
        if type(count) is int and 0 <= count < 2**63:
            units = count
        available = units > 0 if units is not None else None
        cents = None

    with closing(sqlite3.connect(path)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        db.execute(
            """CREATE TABLE IF NOT EXISTS history (
                   sku TEXT NOT NULL, utc TEXT NOT NULL, available INTEGER,
                   cents INTEGER, result TEXT NOT NULL, units INTEGER,
                   reorder_at INTEGER, PRIMARY KEY (sku, utc)
               )"""
        )
        if not has_counts(db):
            db.execute("ALTER TABLE history ADD COLUMN units INTEGER")
            db.execute("ALTER TABLE history ADD COLUMN reorder_at INTEGER")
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
        latest, saved_reorder, saved_target = db.execute(
            """SELECT utc, reorder_at, below_cents
               FROM history LEFT JOIN targets USING (sku)
               WHERE sku=? ORDER BY utc DESC LIMIT 1""",
            (sku,),
        ).fetchone() or (None, None, None)
        saved_discount = db.execute(
            "SELECT reference_cents, min_percent FROM discounts WHERE sku=?", (sku,)
        ).fetchone()
        rule = (discount.reference_cents, discount.min_percent) if discount else None
        if latest is None:
            if rule:
                db.execute("INSERT INTO discounts VALUES (?, ?, ?)", (sku, *rule))
            elif below_cents is not None:
                db.execute("INSERT INTO targets VALUES (?, ?)", (sku, below_cents))
        elif (saved_target, saved_discount, saved_reorder) != (
            below_cents,
            rule,
            reorder_at,
        ):
            raise ValueError("Use a new history for a different rule")

        existing = db.execute(
            "SELECT available, cents, units FROM history WHERE sku=? AND utc=?",
            (sku, utc),
        ).fetchone()
        if existing:
            if existing != (available, cents, units):
                raise ValueError("Conflicting retry")
            return False

        if latest and utc < latest:
            raise ValueError("Out-of-order check")
        previous = db.execute(
            """SELECT available, cents, units FROM history WHERE sku=?
               AND result <> 'incomplete'
               ORDER BY utc DESC LIMIT 1""",
            (sku,),
        ).fetchone()
        if reorder_at is not None:
            result = inventory_change(previous and previous[2], units, reorder_at)
        else:
            result = classify(
                previous and previous[:2], available, cents, below_cents, discount
            )
        db.execute(
            """INSERT INTO history (sku, utc, available, cents, result, units, reorder_at)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (sku, utc, available, cents, result, units, reorder_at),
        )
        return result in {
            "restocked",
            "in stock below target",
            "minimum discount met",
            "low stock",
            "out of stock",
        }


def price(cents):
    return f"{cents // 100}.{cents % 100:02d}" if cents is not None else ""


def export(path, stream):
    writer = csv.writer(stream, lineterminator="\n")
    with closing(sqlite3.connect(path)) as db:
        db.execute("BEGIN")
        # Retain the original format when optional rules are absent.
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
        counts = (
            has_counts(db)
            and db.execute(
                "SELECT 1 FROM history WHERE reorder_at IS NOT NULL LIMIT 1"
            ).fetchone()
        )
        if counts:
            header.extend(["units", "reorder_at"])
        writer.writerow(header)
        rows = db.execute(
            "SELECT utc, sku, available, cents, result"
            + (", units, reorder_at" if counts else "")
            + " FROM history ORDER BY utc, sku"
        )
        for utc, sku, available, cents, result, *inventory in rows:
            stamp = datetime.fromisoformat(utc).isoformat().replace("+00:00", "Z")
            state = {None: "", 1: "yes", 0: "no"}[available]
            row = [stamp, sku, state, price(cents), result]
            if rules:
                row.extend(rules.get(sku, ["", ""]))
            row.extend(inventory)
            writer.writerow(row)


def replay(path, *, price_alert=False, discount_alert=False, inventory_alert=False):
    if sum((price_alert, discount_alert, inventory_alert)) > 1:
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
    if inventory_alert:
        readings = INVENTORY_READINGS
    rule = {
        "below_cents": target,
        "discount": discount,
        "reorder_at": REORDER_AT if inventory_alert else None,
    }
    for hhmm, item in readings:
        when = datetime.fromisoformat(f"2026-12-01T{hhmm}:00+00:00")
        if observe(path, PRODUCT, when, item, **rule):
            if inventory_alert:
                headline = "Low stock" if item["units"] else "Out of stock"
                detail = f"{PRODUCT} · {item['units']} left · Reorder at {REORDER_AT}"
            else:
                detail = f"USD {price(item['cents'])}"
            previews.append(
                f"{headline} · {NAME}\n{detail} · {when:%Y-%m-%d %H:%M} UTC\n{LINK}"
            )
            # Retry the exact event after closing and reopening the file.
            if observe(path, PRODUCT, when, item, **rule):
                raise RuntimeError("Duplicate preview")
    return previews


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--history", action="store_true")
    rule = parser.add_mutually_exclusive_group()
    rule.add_argument("--price", action="store_true", help="try the USD 25 price alert")
    rule.add_argument("--discount", action="store_true", help="try 30%% off USD 40")
    rule.add_argument(
        "--inventory", action="store_true", help="flag low and empty stock"
    )
    args = parser.parse_args()
    with TemporaryDirectory() as folder:
        path = Path(folder) / "shop.db"
        alerts = replay(
            path,
            price_alert=args.price,
            discount_alert=args.discount,
            inventory_alert=args.inventory,
        )
        if args.history:
            export(path, sys.stdout)
        else:
            print(*alerts, sep="\n\n")
