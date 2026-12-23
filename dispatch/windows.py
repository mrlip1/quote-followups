"""Find a delivery order that respects the six sample time windows."""

import argparse
import csv
import re
import sys
from decimal import ROUND_CEILING, Decimal
from itertools import permutations
from pathlib import Path
from typing import NamedTuple

from dispatch.manifest import PROPOSED, check, load

HERE = Path(__file__).resolve().parent
DEPARTURE = 8 * 60
MINUTES_PER_UNIT = 5


class Stop(NamedTuple):
    trip: str
    shipment: str
    window: str
    arrival: str
    wait_min: int
    start: str
    leave: str
    drop: int
    on_board: int
    trip_units: Decimal


class ScheduleConflict(ValueError):
    """The chosen order misses a window or extends beyond the day."""


def minutes(value):
    if not re.fullmatch(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]", value or ""):
        raise ValueError(f"Expected HH:MM, got {value!r}")
    return int(value[:2]) * 60 + int(value[3:])


def clock(value):
    if not 0 <= value < 1440:
        raise ScheduleConflict("This example covers one day")
    return f"{value // 60:02d}:{value % 60:02d}"


def promises(rows, orders):
    windows = {}
    for row in rows:
        if any(
            not row.get(k) for k in ("shipment", "earliest", "latest", "unload_min")
        ):
            raise ValueError("Incomplete delivery window")
        key = row["shipment"]
        if key not in orders or key in windows:
            raise ValueError(f"Unknown or duplicate window for {key}")
        earliest, latest = minutes(row["earliest"]), minutes(row["latest"])
        service = int(row["unload_min"])
        if earliest > latest or service < 0:
            raise ValueError(f"Invalid window or unloading time for {key}")
        windows[key] = earliest, latest, service
    if windows.keys() != orders.keys():
        raise ValueError("Missing delivery window")
    return windows


def timetable(orders, trips, windows):
    """Check the whole plan before returning even the first stop."""
    result = []
    for trip, step, key, drop, load_left, leg, distance in check(orders, trips):
        if step == 0:
            leave = DEPARTURE
            continue
        travel = int((leg * MINUTES_PER_UNIT).to_integral_value(rounding=ROUND_CEILING))
        arrive = leave + travel
        if key == "DEPOT":
            start = leave = arrive
            window = ""
        else:
            early, late, unload = windows[key]
            start = max(arrive, early)
            if start > late:
                raise ScheduleConflict(
                    f"{key} at {clock(start)}, due by {clock(late)} "
                    f"({start - late} min late)"
                )
            leave = start + unload
            window = f"{clock(early)}-{clock(late)}"
        result.append(
            Stop(
                trip,
                key,
                window,
                clock(arrive),
                start - arrive,
                clock(start),
                clock(leave),
                drop,
                load_left,
                distance,
            )
        )
    return result


def plan(orders, trips, windows):
    """Reorder within each three-stop run. Keep the loads and drivers fixed."""
    if any(len(route) != 3 for route in trips.values()):
        raise ValueError("The sample supports three stops per trip")
    check(orders, trips)
    selected = {}
    for trip, ids in trips.items():
        cargo = {key: orders[key] for key in ids}
        options = []
        for sequence in permutations(ids):
            try:
                rows = timetable(cargo, {trip: sequence}, windows)
            except ScheduleConflict:
                continue
            options.append((rows[-1].trip_units, rows[-1].leave, sequence))
        if not options:
            raise ValueError(f"Trip {trip} cannot meet all windows with this load")
        selected[trip] = min(options)[2]
    return timetable(orders, selected, windows)


def write_schedule(rows, output, trip=None):
    writer = csv.writer(output, lineterminator="\n")
    writer.writerow(Stop._fields)
    writer.writerows(row for row in rows if trip is None or row.trip == trip)


def sample_schedule(check_only=False):
    with (HERE / "orders.csv").open(encoding="utf-8", newline="") as f:
        orders, _ = load(csv.DictReader(f))
    with (HERE / "windows.csv").open(encoding="utf-8", newline="") as f:
        windows = promises(csv.DictReader(f), orders)
    run = timetable if check_only else plan
    return run(orders, PROPOSED, windows)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--trip", choices=("A", "B"))
    parser.add_argument(
        "--check-only", action="store_true", help="check the shorter plan"
    )
    args = parser.parse_args()
    try:
        rows = sample_schedule(args.check_only)
    except ValueError as error:
        parser.exit(1, f"{error}\n")
    write_schedule(rows, sys.stdout, args.trip)


if __name__ == "__main__":
    main()
