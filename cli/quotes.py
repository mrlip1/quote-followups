"""Read fictional quotes as JSON Lines and print open IDs in input order."""

import json
import sys


def main():
    pending = []
    for number, line in enumerate(sys.stdin.buffer, 1):
        try:
            row = json.loads(line.decode("utf-8"))
        except ValueError:
            print(f"line {number}: invalid JSON", file=sys.stderr)
            return 2
        if (
            not isinstance(row, dict)
            or not isinstance(row.get("id"), str)
            or not row["id"].isascii()
            or not row["id"].isdigit()
            or row.get("status") not in ("open", "closed")
        ):
            print(f"line {number}: invalid quote", file=sys.stderr)
            return 2
        if row["status"] == "open":
            pending.append(row["id"])
    print(f"Open quotes: {len(pending)}", file=sys.stderr)
    print(json.dumps(pending))
    return 0


if __name__ == "__main__":
    sys.exit(main())
