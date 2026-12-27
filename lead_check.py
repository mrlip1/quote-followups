"""Find leads with a reply and no confirmed quote delivery in one CRM export."""

import argparse
import csv
import re
import sys
from collections import Counter, defaultdict
from datetime import datetime
from io import StringIO
from pathlib import Path

LIMIT = 1024 * 1024
HEADER = ["event", "lead", "kind", "at"]
KINDS = {"opened", "replied", "sent", "delivered", "closed"}
ID = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9_.-]{0,63}")
FIELDS = [
    "lead",
    "result",
    "opened_at",
    "first_reply_at",
    "first_sent_at",
    "first_delivery_at",
    "first_reply_after_delivery_at",
    "closed_at",
]


def utc(value):
    """Canonical second-resolution UTC strings sort chronologically."""
    if not re.fullmatch(
        r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z", value
    ):
        raise ValueError("Use UTC timestamps like 2026-12-01T09:00:00Z")
    try:
        datetime.fromisoformat(value[:-1])
    except ValueError:
        raise ValueError("Invalid calendar date or time") from None
    return value


def events(raw, as_of):
    if len(raw) > LIMIT:
        raise ValueError("CSV exceeds 1 MiB")
    reader = csv.reader(StringIO(raw.decode("utf-8-sig"), newline=""), strict=True)
    if next(reader, []) != HEADER:
        raise ValueError("Expected event,lead,kind,at")
    seen = {}
    by_lead = defaultdict(lambda: defaultdict(list))
    for number, row in enumerate(reader, 1):
        if number > 10_000:
            raise ValueError("CSV exceeds 10,000 data rows")
        if len(row) != 4 or not all(ID.fullmatch(v) for v in row[:2]):
            raise ValueError(f"Invalid columns or ID in record {number}")
        event, lead, kind, at = row
        if kind not in KINDS:
            raise ValueError(f"Unknown event kind in record {number}")
        if event in seen:
            if row != seen[event]:
                raise ValueError(f"Conflicting event ID in record {number}")
            continue
        seen[event] = row
        if utc(at) <= as_of:
            by_lead[lead][kind].append(at)
    if not seen:
        raise ValueError("Missing data rows")
    return by_lead


def classify(history):
    first = {kind: min(times) for kind, times in history.items()}
    if len(history.get("opened", [])) != 1 or first["opened"] != min(first.values()):
        raise ValueError(
            "Each lead needs one opening event before or at its first activity"
        )
    delivery = first.get("delivered", "")
    after = min(
        (t for t in history.get("replied", []) if delivery and t > delivery), default=""
    )
    if delivery:
        result = "delivered"
    elif "closed" in first:
        result = "closed"
    elif "replied" not in first:
        result = "no_reply"
    elif "sent" in first:
        result = "check_delivery"
    else:
        result = "check_estimate"
    return {
        "result": result,
        "opened_at": first["opened"],
        "first_reply_at": first.get("replied", ""),
        "first_sent_at": first.get("sent", ""),
        "first_delivery_at": delivery,
        "first_reply_after_delivery_at": after,
        "closed_at": first.get("closed", ""),
    }


def totals(rows):
    counts = Counter()
    for row in rows:
        counts["opened"] += 1
        if row["first_reply_at"]:
            counts["replied"] += 1
        if row["first_reply_after_delivery_at"]:
            counts["replied_after_delivery"] += 1
        if row["first_delivery_at"]:
            counts["delivered"] += 1
        elif row["first_reply_at"]:
            counts["replied_without_delivery"] += 1
            counts["closed_gap" if row["closed_at"] else row["result"]] += 1
    return counts


def report(raw, as_of, *, summary=False):
    groups = events(raw, utc(as_of))
    rows = [{"lead": lead, **classify(groups[lead])} for lead in sorted(groups)]
    output = StringIO()
    if summary:
        counts = totals(rows)
        writer = csv.writer(output, lineterminator="\n")
        writer.writerow(["as_of", "measure", "leads"])
        for measure in (
            "opened",
            "replied",
            "delivered",
            "replied_after_delivery",
            "replied_without_delivery",
            "closed_gap",
            "check_estimate",
            "check_delivery",
        ):
            writer.writerow([as_of, measure, counts[measure]])
    else:
        details = csv.DictWriter(output, fieldnames=FIELDS, lineterminator="\n")
        details.writeheader()
        details.writerows(rows)
    return output.getvalue()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("csv", type=Path)
    parser.add_argument(
        "--as-of", required=True, help="Inclusive UTC cutoff in whole seconds"
    )
    parser.add_argument("--summary", action="store_true", help="Count distinct leads")
    args = parser.parse_args()
    try:
        with args.csv.open("rb") as source:
            result = report(source.read(LIMIT + 1), args.as_of, summary=args.summary)
    except (OSError, UnicodeError, csv.Error):
        parser.error("Use a readable UTF-8 CSV")
    except ValueError as err:
        parser.error(str(err))
    sys.stdout.write(result)


if __name__ == "__main__":
    main()
