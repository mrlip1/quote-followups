"""Exercise the sample with pipes, without importing either command."""

import json
import subprocess
import sys
import unittest
from difflib import unified_diff
from pathlib import Path

SAMPLE = Path(__file__).resolve().parent / "cli"


def export(data, command="quotes.py"):
    result = subprocess.run(
        [sys.executable, "-IBS", str(SAMPLE / command)],
        input=data,
        capture_output=True,
        timeout=5,
    )
    return result.returncode, result.stdout, result.stderr


class QuoteCommand(unittest.TestCase):
    def test_original_failures_are_reproducible(self):
        broken = b'Open quotes: 2\n["42", "42"]\n'
        self.assertEqual(
            export((SAMPLE / "quotes.jsonl").read_bytes(), "before.py"),
            (0, broken, b""),
        )
        self.assertEqual(
            export((SAMPLE / "truncated.txt").read_bytes(), "before.py"),
            (0, broken, b"line 3: invalid JSON\n"),
        )

    def test_pipe_gets_json_and_only_json(self):
        status, output, log = export((SAMPLE / "quotes.jsonl").read_bytes())
        self.assertEqual((status, log), (0, b"Open quotes: 2\n"))
        self.assertEqual(json.loads(output), ["0042", "42"])

    def test_ids_are_text_even_if_they_look_like_numbers(self):
        data = b'{"id":"00","status":"open"}\r\n{"id":"0","status":"open"}'
        self.assertEqual(export(data), (0, b'["00", "0"]\n', b"Open quotes: 2\n"))

    def test_truncated_export_never_emits_a_partial_list(self):
        self.assertEqual(
            export((SAMPLE / "truncated.txt").read_bytes()),
            (2, b"", b"line 3: invalid JSON\n"),
        )

    def test_no_open_quotes_is_a_success(self):
        for data in (b"", b'{"id":"0042","status":"closed"}\n'):
            with self.subTest(data=data):
                self.assertEqual(export(data), (0, b"[]\n", b"Open quotes: 0\n"))

    def test_invalid_data_stays_out_of_both_streams(self):
        for line, reason in (
            (b'{"id":42,"status":"open"}', b"invalid quote"),
            (b'{"id":"01","status":"pending"}', b"invalid quote"),
            (b"null", b"invalid quote"),
            (b"\xff", b"invalid JSON"),
        ):
            with self.subTest(line=line):
                self.assertEqual(export(line), (2, b"", b"line 1: " + reason + b"\n"))

    def test_patch_matches_both_versions(self):
        before = (SAMPLE / "before.py").read_text().splitlines(keepends=True)
        after = (SAMPLE / "quotes.py").read_text().splitlines(keepends=True)
        diff = unified_diff(before, after, "a/quotes.py", "b/quotes.py", n=2)
        self.assertEqual("".join(diff), (SAMPLE / "fix.patch").read_text())


if __name__ == "__main__":
    unittest.main()
