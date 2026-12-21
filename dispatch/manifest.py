"""Check and print dispatch sheets for a six-shipment example. No network or solver."""

import argparse
import csv
import re
import sys
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

DEPOT = (0, 0)
CAPACITY = 8
PROPOSED = {"A": ["D-101", "D-105", "D-103"], "B": ["D-104", "D-102", "D-106"]}


def load(rows):
    orders = {}
    original = {}
    for row in rows:
        shipment = row["shipment"]
        if not re.fullmatch(r"D-[0-9]{3}", shipment) or shipment in orders:
            raise ValueError(f"Invalid or repeated shipment ID: {shipment}")
        crates = int(row["crates"])
        if crates < 1 or row["original_trip"] not in ("A", "B"):
            raise ValueError(f"Invalid quantity or trip for {shipment}")
        orders[shipment] = ((int(row["x"]), int(row["y"])), crates)
        original.setdefault(row["original_trip"], []).append(shipment)
    if not orders:
        raise ValueError("No orders")
    return orders, original


def distance(start, end):
    squared = sum((a - b) ** 2 for a, b in zip(start, end, strict=True))
    return Decimal(squared).sqrt().quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def check(orders, trips):
    """Validate every shipment and both return legs before releasing any rows."""
    visits = [shipment for route in trips.values() for shipment in route]
    if sorted(visits) != sorted(orders):
        raise ValueError("A shipment is missing, repeated or unknown")
    rows = []
    for trip, route in trips.items():
        remaining = sum(orders[s][1] for s in route)
        if not route or remaining > CAPACITY:
            raise ValueError(
                f"Check trip {trip}: load {remaining}, capacity {CAPACITY}"
            )
        location = DEPOT
        total = Decimal("0.00")
        rows.append((trip, 0, "DEPOT", 0, remaining, total, total))
        for step, shipment in enumerate([*route, "DEPOT"], 1):
            dest, crates = (DEPOT, 0) if shipment == "DEPOT" else orders[shipment]
            leg = distance(location, dest)
            total += leg
            remaining -= crates
            rows.append((trip, step, shipment, crates, remaining, leg, total))
            location = dest
    return rows


def write_csv(rows, output, trip=None):
    writer = csv.writer(output, lineterminator="\n")
    writer.writerow(
        ["trip", "step", "shipment", "drop", "on_board", "leg_units", "trip_units"]
    )
    writer.writerows(row for row in rows if trip is None or row[0] == trip)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--trip", choices=("A", "B"), help="print one trip only")
    parser.add_argument("--original", action="store_true", help="before the swap")
    args = parser.parse_args()
    with Path(__file__).with_name("orders.csv").open(encoding="utf-8", newline="") as f:
        orders, original = load(csv.DictReader(f))
    rows = check(orders, original if args.original else PROPOSED)
    write_csv(rows, sys.stdout, args.trip)


if __name__ == "__main__":
    main()
