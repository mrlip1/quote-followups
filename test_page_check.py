"""Verify the three CSV examples against the saved Chromium captures."""

import csv
import json
import struct
import unittest
from pathlib import Path


EXAMPLE = Path(__file__).parent / "booking" / "edges"


class PageCheckTests(unittest.TestCase):
    def check_pair(self, folder, csv_name):
        with (EXAMPLE / csv_name).open(encoding="utf-8", newline="") as f:
            rows = list(csv.DictReader(f, strict=True))
        reports = json.loads((EXAMPLE / folder / "report.json").read_text())
        self.assertEqual([row["width_px"] for row in rows], ["390", "1440"])
        for row, report in zip(rows, reports, strict=True):
            flags = report["flags"]
            overflow = report["scrollWidth"] - report["clientWidth"]
            self.assertEqual(overflow, report["extraPx"])
            self.assertEqual(report["status"], "REVIEW" if overflow or flags else "PASS")
            self.assertEqual(
                row,
                {
                    "width_px": str(report["width"]),
                    "height_px": str(report["height"]),
                    "client_width_px": str(report["clientWidth"]),
                    "scroll_width_px": str(report["scrollWidth"]),
                    "page_overflow_px": str(overflow),
                    "targets_checked": str(report["measured"]),
                    "targets_clipped": str(len({f["match"] for f in flags})),
                    "max_cut_px": str(max((f["outsidePx"] for f in flags), default=0)),
                    "result": report["status"],
                    "screenshot": folder + "/" + report["png"],
                    "utc": report["utc"],
                    "browser": report["browser"],
                },
            )
            image = (EXAMPLE / row["screenshot"]).read_bytes()
            self.assertEqual(image[:8], b"\x89PNG\r\n\x1a\n")
            width, height = struct.unpack_from(">II", image, 16)
            self.assertEqual(width, report["scrollWidth"])
            self.assertGreaterEqual(height, report["height"])
        self.assertEqual(rows[1]["result"], "PASS")
        return rows[0]

    def test_hidden_edges_despite_zero_page_overflow(self):
        row = self.check_pair("hidden", "page-check.csv")
        self.assertEqual(row["page_overflow_px"], "0")
        self.assertEqual(row["targets_clipped"], "2")
        self.assertEqual(row["max_cut_px"], "62")

    def test_wide_grid(self):
        row = self.check_pair("wide", "wide-check.csv")
        self.assertEqual(row["page_overflow_px"], "42")
        self.assertEqual(row["targets_clipped"], "2")

    def test_after_fix(self):
        row = self.check_pair("after", "after-check.csv")
        self.assertEqual(row["result"], "PASS")
        self.assertEqual(row["targets_clipped"], "0")
