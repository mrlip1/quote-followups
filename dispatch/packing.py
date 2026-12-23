"""Print a loading list and itemized drops for the timed example."""

import argparse
import csv
import re
import sys
from collections import Counter
from pathlib import Path

from dispatch.windows import DEPARTURE, HERE, clock, sample_schedule


def packing_rows(schedule, source):
    """Reconcile every shipment before releasing either driver's sheet."""
    stops = [s for s in schedule if s.shipment != "DEPOT"]
    items = {s.shipment: {} for s in stops}
    reader = csv.reader(source, strict=True)
    if next(reader, None) != ["shipment", "item", "crates"]:
        raise ValueError("Expected shipment,item,crates")
    for line in reader:
        if len(line) != 3:
            raise ValueError(f"Expected three fields on line {reader.line_num}")
        shipment, item, count = line
        if shipment not in items or not re.fullmatch(r"[A-Z][A-Z0-9_-]*", item):
            raise ValueError(f"Check shipment and item on line {reader.line_num}")
        if item in items[shipment]:
            raise ValueError(f"{shipment}: duplicate item {item}")
        if not re.fullmatch(r"[1-9][0-9]*", count):
            raise ValueError(f"{shipment}: expected a positive crate count for {item}")
        items[shipment][item] = int(count)

    loads = {}
    drops = {}
    for stop in stops:
        cargo = items[stop.shipment]
        actual = sum(cargo.values())
        if actual != stop.drop:
            raise ValueError(
                f"{stop.shipment}: expected {stop.drop} crates, item rows total {actual}"
            )
        loads.setdefault(stop.trip, Counter()).update(cargo)
        drops.setdefault(stop.trip, []).extend(
            (stop.trip, "DROP", stop.shipment, stop.start, item, qty)
            for item, qty in sorted(cargo.items())
        )

    rows = []
    for trip, load in loads.items():
        rows.extend(
            (trip, "LOAD", "DEPOT", clock(DEPARTURE), item, qty)
            for item, qty in sorted(load.items())
        )
        rows.extend(drops[trip])
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--trip", choices=("A", "B"))
    parser.add_argument("--items", type=Path, default=HERE / "items.csv")
    args = parser.parse_args()
    try:
        with args.items.open(encoding="utf-8-sig", newline="") as source:
            rows = packing_rows(sample_schedule(), source)
    except (ValueError, OSError, csv.Error) as error:
        parser.exit(1, f"{error}\n")
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow(["trip", "action", "shipment", "time", "item", "crates"])
    writer.writerows(row for row in rows if not args.trip or row[0] == args.trip)


if __name__ == "__main__":
    main()
