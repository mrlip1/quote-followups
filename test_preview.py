import csv
import json
import subprocess
import sys
import unittest
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory

from preview import LIMIT, replay

ROOT = Path(__file__).resolve().parent
SAMPLE = ROOT / "events" / "sample.json"
EXPECTED = (ROOT / "events" / "preview.csv").read_text()


def run(path):
    return subprocess.run(
        [sys.executable, "-B", str(ROOT / "preview.py"), str(path)],
        check=False,
        capture_output=True,
        text=True,
        timeout=10,
    )


class CRMPreview(unittest.TestCase):
    def setUp(self):
        self.doc = json.loads(SAMPLE.read_text())
        self.events = self.doc["events"]

    def rows(self):
        return {row["quote"]: row for row in csv.DictReader(StringIO(replay(self.doc)))}

    def test_public_command_and_csv(self):
        output = run(SAMPLE)
        self.assertEqual((output.returncode, output.stderr), (0, ""))
        self.assertEqual(output.stdout, EXPECTED)
        rows = self.rows()
        self.assertEqual(len(rows), 4)
        self.assertEqual(
            [k for k, row in rows.items() if row["reminder_1"] == "previewed"],
            ["Q-502"],
        )
        self.assertEqual(rows["Q-502"]["next_due_utc"], "2026-12-04T09:00:00Z")

    def test_custom_fields_and_redelivery(self):
        for canonical, external in self.doc["fields"].items():
            name = f"test_{canonical}"
            self.doc["fields"][canonical] = name
            for event in self.events:
                if external in event:
                    event[name] = event.pop(external)
        self.assertEqual(replay(self.doc), EXPECTED)
        self.events.pop(4)
        self.assertEqual(replay(self.doc), EXPECTED)

    def test_move_reply_to_second_quote(self):
        self.events[5]["estimateId"] = "Q-502"
        rows = self.rows()
        self.assertEqual(rows["Q-501"]["reminder_1"], "previewed")
        self.assertEqual(rows["Q-502"]["follow_up"], "replied")

    def test_opt_out_stops_all_open_quotes_for_one_customer(self):
        self.events[5:] = [dict(self.events[-1], contactId="C01")]
        rows = self.rows()
        self.assertEqual(rows["Q-501"]["follow_up"], "opted_out")
        self.assertEqual(rows["Q-502"]["reminder_2"], "cancelled")
        self.assertEqual(rows["Q-504"]["reminder_1"], "previewed")

    def test_no_permission(self):
        self.events[1]["canRemind"] = self.events[4]["canRemind"] = False
        self.assertEqual(self.rows()["Q-502"]["follow_up"], "no_consent")
        for value in (None, 1, "true", "false", []):
            with (
                self.subTest(value=value),
                self.assertRaisesRegex(ValueError, "Event 2"),
            ):
                self.events[1]["canRemind"] = value
                replay(self.doc)

    def test_timing(self):
        self.doc["check_at"] = "2026-12-02T08:59:59Z"
        self.assertEqual(self.rows()["Q-502"]["reminder_1"], "pending")
        self.doc["check_at"] = "2026-12-04T09:00:00Z"
        row = self.rows()["Q-502"]
        self.assertEqual(
            (row["reminder_1"], row["reminder_2"]), ("expired", "previewed")
        )
        for at in ("2026-12-01T09:19:59Z", "2026-12-02T09:00:00", None):
            with self.subTest(at=at), self.assertRaises(ValueError):
                self.doc["check_at"] = at
                replay(self.doc)
        self.doc["check_at"] = "2026-12-02T09:00:00Z"
        self.events.reverse()
        with self.assertRaisesRegex(ValueError, "Event 2"):
            replay(self.doc)

    def test_reject_ambiguous_or_unexpected_fields(self):
        self.doc["fields"]["event"] = "estimateId"
        with self.assertRaises(ValueError):
            replay(self.doc)
        self.doc["fields"]["event"] = "eventId"
        for change in (
            {"estimateId": "Q-501"},
            {"extra": "no"},
            {"action": "unknown"},
            {"contactId": "=1+1"},
            {"canRemind": False},
        ):
            with (
                self.subTest(change=change),
                self.assertRaisesRegex(ValueError, "Event 8"),
            ):
                replay(
                    dict(self.doc, events=self.events[:-1] + [self.events[-1] | change])
                )

    def test_no_partial_csv_or_customer_details_on_failure(self):
        self.events[-1]["eventId"] = "E2"
        self.events[-1]["contactId"] = "PrivateCustomer"
        with TemporaryDirectory() as folder:
            path = Path(folder) / "events.json"
            for raw in (
                json.dumps(self.doc),
                json.dumps(dict(self.doc, events=[None])),
                SAMPLE.read_text().replace('"action":', '"action":1,"action":', 1),
                SAMPLE.read_text() + " " * LIMIT,
                "{",
            ):
                path.write_text(raw)
                result = run(path)
                self.assertEqual(result.returncode, 2)
                self.assertEqual(result.stdout, "")
                self.assertNotIn("PrivateCustomer", result.stderr)
                self.assertNotIn("Traceback", result.stderr)
