"""Replay one office's fictional CRM events in memory and print one CSV snapshot."""

import argparse
import json
import re
import sys
from datetime import datetime, timezone
from io import StringIO
from pathlib import Path

from followup import Ledger

FIELDS = {"event", "kind", "customer", "quote", "received_at", "consent"}
LIMIT = 1024 * 1024


def unique_keys(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate field in JSON")
        result[key] = value
    return result


def utc(value):
    if not isinstance(value, str) or not re.fullmatch(
        r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z", value
    ):
        raise ValueError("Use UTC timestamps like 2026-12-01T09:00:00Z")
    return datetime.fromisoformat(value[:-1]).replace(tzinfo=timezone.utc)


def replay(doc):
    if not isinstance(doc, dict) or doc.keys() != {"fields", "events", "check_at"}:
        raise ValueError("Expected fields, events and check_at")
    fields = doc["fields"]
    if (
        not isinstance(fields, dict)
        or fields.keys() != FIELDS
        or not all(isinstance(k, str) and k.strip() for k in fields.values())
        or len(set(fields.values())) != len(FIELDS)
    ):
        raise ValueError("Map all six fields to distinct names")
    events = doc["events"]
    if not isinstance(events, list) or not 1 <= len(events) <= 1000:
        raise ValueError("Provide 1 to 1,000 events")
    check_at = utc(doc["check_at"])
    previous = None
    with Ledger(":memory:") as ledger:
        for number, row in enumerate(events, 1):
            if not isinstance(row, dict):
                raise TypeError(f"Event {number}. Expected a JSON object")
            try:
                kind = row.get(fields["kind"])
                required = FIELDS - {"consent", "quote"}
                if kind != "opted_out":
                    required.add("quote")
                if kind == "issued":
                    required.add("consent")
                if row.keys() != {fields[key] for key in required}:
                    raise ValueError("Check the fields for this event type")
                consent = row.get(fields["consent"])
                if kind == "issued" and type(consent) is not bool:
                    raise ValueError("Use true or false for consent")
                at = utc(row[fields["received_at"]])
                if at > check_at or (previous and at < previous):
                    raise ValueError("Use receipt order through check_at")
                previous = at
                ledger.record(
                    "demo",
                    row[fields["event"]],
                    kind,
                    row[fields["customer"]],
                    row.get(fields["quote"]),
                    at=at,
                    consent=consent,
                )
            except ValueError as err:
                raise ValueError(f"Event {number}. {err}") from err
        ledger.preview_due("demo", at=check_at)
        stream = StringIO()
        ledger.write_report("demo", stream, at=check_at)
        return stream.getvalue()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sample", type=Path)
    args = parser.parse_args()
    try:
        with args.sample.open("rb") as source:
            raw = source.read(LIMIT + 1)
        if len(raw) > LIMIT:
            raise ValueError("Sample exceeds 1 MiB")
        sample = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=unique_keys)
        report = replay(sample)
    except (OSError, UnicodeError, RecursionError, json.JSONDecodeError):
        parser.error("Use a readable UTF-8 JSON file")
    except (ValueError, TypeError) as err:
        parser.error(str(err))
    sys.stdout.write(report)


if __name__ == "__main__":
    main()
