import csv
import subprocess
import sys
import unittest
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory

from lead_check import LIMIT, report

ROOT = Path(__file__).resolve().parent
SAMPLE = ROOT / "leads"
CUTOFF = "2026-12-02T12:00:00Z"
SOURCE = (SAMPLE / "events.csv").read_bytes()
HEAD = b"event,lead,kind,at\n"
FIRST = b"A,0042,opened,2026-12-01T00:00:00Z\n"


def read(raw, cutoff=CUTOFF):
    parsed = csv.DictReader(StringIO(report(raw, cutoff)))
    return {r["lead"]: r for r in parsed}


def summary(raw, cutoff=CUTOFF):
    parsed = csv.DictReader(StringIO(report(raw, cutoff, summary=True)))
    return {r["measure"]: int(r["leads"]) for r in parsed}


def command(path, *options):
    return subprocess.run(
        [
            sys.executable,
            "-IB",
            "lead_check.py",
            str(path),
            "--as-of",
            CUTOFF,
            *options,
        ],
        cwd=ROOT,
        check=False,
        text=True,
        capture_output=True,
        timeout=10,
    )


class LeadCheck(unittest.TestCase):
    def test_public_files_and_commands(self):
        for filename, flags in [("review.csv", []), ("totals.csv", ["--summary"])]:
            result = command(SAMPLE / "events.csv", *flags)
            self.assertEqual((result.returncode, result.stderr), (0, ""))
            self.assertEqual(result.stdout, (SAMPLE / filename).read_text())
        self.assertEqual(
            summary(SOURCE),
            {
                "opened": 7,
                "replied": 5,
                "delivered": 3,
                "replied_after_delivery": 2,
                "replied_without_delivery": 3,
                "closed_gap": 1,
                "check_estimate": 1,
                "check_delivery": 1,
            },
        )
        self.assertEqual(
            [r["result"] for r in read(SOURCE).values()],
            [
                "check_estimate",
                "check_delivery",
                "delivered",
                "no_reply",
                "closed",
                "delivered",
                "delivered",
            ],
        )

    def test_delivery_at_cutoff_leaves_only_one_review(self):
        later = "2026-12-02T12:00:01Z"
        self.assertEqual(read(SOURCE, later)["L-102"]["result"], "delivered")
        self.assertEqual(summary(SOURCE, later)["replied_without_delivery"], 2)
        self.assertEqual(summary(SOURCE, later)["check_delivery"], 0)
        self.assertEqual(summary(SOURCE, later)["check_estimate"], 1)
        self.assertEqual(summary(SOURCE, later)["replied_after_delivery"], 2)

    def test_reversal_retries_and_line_endings(self):
        body = SOURCE.splitlines()[1:]
        copy = b"\xef\xbb\xbf" + HEAD + b"\r\n".join(reversed(body + body))
        self.assertEqual(report(copy, CUTOFF), report(SOURCE, CUTOFF))

    def test_delivery_without_send_and_reply_at_same_second(self):
        raw = (
            HEAD
            + FIRST
            + (
                b"B,0042,delivered,2026-12-02T12:00:00Z\n"
                b"C,0042,replied,2026-12-02T12:00:00Z\n"
                b"D,42,opened,2026-12-02T12:00:00Z\n"
            )
        )
        counts = summary(raw)
        self.assertEqual(counts["delivered"], 1)
        self.assertEqual(counts["replied"], 1)
        self.assertEqual(counts["replied_after_delivery"], 0)
        self.assertEqual(set(read(raw)), {"0042", "42"})

    def test_replies_before_and_after_first_delivery(self):
        row = read(SOURCE)["L-106"]
        self.assertEqual(row["first_reply_at"], "2026-12-01T09:35:00Z")
        self.assertEqual(row["first_reply_after_delivery_at"], "2026-12-01T09:45:00Z")
        self.assertEqual(summary(SOURCE)["replied"], 5)

    def test_no_leads_yet(self):
        early = "2026-11-30T00:00:00Z"
        self.assertEqual(read(SOURCE, early), {})
        self.assertEqual(set(summary(SOURCE, early).values()), {0})

    def test_invalid_data(self):
        for extra in (
            b"A,0042,replied,2026-12-01T01:00:00Z",
            b"B,0042,opened,2026-12-01T00:00:00Z",
            b"B,0042,sent,2026-11-30T10:00:00Z",
            b"B,0043,replied,2026-12-01T01:00:00Z",
            b"B,0042,opened,2026-12-01T01:00:00Z,extra",
            b"B,0042,called,2026-12-01T01:00:00Z",
            b"B,0042,sent,2026-11-31T10:00:00Z",
            b"B,0042,sent,2026-11-30T10:00:00+00:00",
            b"B,=1+2,opened,2026-12-01T01:00:00Z",
            b"B,,opened,2026-12-01T01:00:00Z",
        ):
            with self.subTest(extra=extra), self.assertRaises(ValueError):
                report(HEAD + FIRST + extra, CUTOFF)
        for raw in (HEAD, FIRST, b" " * (LIMIT + 1), HEAD + FIRST * 10001):
            with self.assertRaises(ValueError):
                report(raw, CUTOFF)
        self.assertEqual(summary(HEAD + FIRST * 10000)["opened"], 1)

    def test_bad_inputs_never_print_partial_data(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "sample.csv"
            for bad in (b"private-value", b'"unterminated', b"\xff"):
                path.write_bytes(SOURCE + bad)
                result = command(path)
                self.assertEqual((result.returncode, result.stdout), (2, ""))
                self.assertNotIn("private-value", result.stderr)
                self.assertNotIn("Traceback", result.stderr)
