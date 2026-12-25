"""Keep the one-page QA example in sync with its published evidence."""

import csv
import json
import unittest
from pathlib import Path


EXAMPLE = Path(__file__).parent / "booking" / "edges"


class PageCheckTests(unittest.TestCase):
    def test_csv_matches_both_captures(self):
        with (EXAMPLE / "page-check.csv").open(encoding="utf-8", newline="") as f:
            rows = list(csv.DictReader(f, strict=True))
        reports = json.loads((EXAMPLE / "hidden" / "report.json").read_text())
        self.assertEqual([row["width_px"] for row in rows], ["390", "1440"])
        for row, report in zip(rows, reports, strict=True):
            flags = report["flags"]
            self.assertEqual(
                row,
                {
                    "width_px": str(report["width"]),
                    "height_px": str(report["height"]),
                    "page_overflow_px": str(report["extraPx"]),
                    "labels_checked": str(report["measured"]),
                    "labels_clipped": str(len({f["match"] for f in flags})),
                    "max_cut_px": str(max((f["outsidePx"] for f in flags), default=0)),
                    "result": report["status"],
                    "screenshot": "hidden/" + report["png"],
                },
            )
            self.assertTrue((EXAMPLE / row["screenshot"]).is_file())
