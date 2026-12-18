"""End-to-end tests: run the command exactly as a user would and check the output."""

import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from evbattery.cli import main

DATA = Path(__file__).resolve().parent.parent / "data"
CAPACITY_LOG = str(DATA / "sample_battery_log.csv")
SESSIONS_LOG = str(DATA / "sample_charging_sessions.csv")


def run(*args):
    """Run the CLI, capturing what it prints. Returns (exit code, stdout, stderr)."""
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = main(list(args))
    return code, out.getvalue(), err.getvalue()


class ReportTests(unittest.TestCase):
    def test_text_report(self):
        code, out, _ = run(CAPACITY_LOG, "--rated", "60")
        self.assertEqual(code, 0)
        self.assertIn("STATE OF HEALTH  : 92.8 %", out)
        self.assertIn("likely between", out)
        self.assertIn("2025-01-30", out)            # the sample's glitch is reported

    def test_charging_sessions_report(self):
        code, out, _ = run(SESSIONS_LOG, "--rated", "60")
        self.assertEqual(code, 0)
        self.assertIn("STATE OF HEALTH", out)

    def test_custom_threshold(self):
        _, out, _ = run(CAPACITY_LOG, "--rated", "60", "--threshold", "70")
        self.assertIn("worn-out line = 70 %", out)


class JsonTests(unittest.TestCase):
    def test_json_is_valid_and_complete(self):
        code, out, _ = run(CAPACITY_LOG, "--rated", "60", "--json")
        self.assertEqual(code, 0)
        data = json.loads(out)                       # fails if it isn't valid JSON
        self.assertEqual(data["current_soh"], 92.8)
        self.assertEqual(data["reading_count"], 37)
        self.assertEqual(len(data["date_range"]), 2)
        self.assertEqual(data["outliers"][0]["day"], "2025-01-30")
        self.assertIn("sqrt", data["model"]["formula"])

    def test_json_stays_clean_with_plot(self):
        with tempfile.TemporaryDirectory() as folder:
            chart = Path(folder) / "chart.svg"
            code, out, err = run(CAPACITY_LOG, "--json", "--plot", str(chart))
            self.assertEqual(code, 0)
            json.loads(out)                          # chart message must not pollute it
            self.assertIn("Chart saved", err)


class ChartTests(unittest.TestCase):
    def test_chart_file_is_written(self):
        with tempfile.TemporaryDirectory() as folder:
            chart = Path(folder) / "sub" / "chart.svg"
            code, out, _ = run(CAPACITY_LOG, "--rated", "60", "--plot", str(chart))
            self.assertEqual(code, 0)
            svg = chart.read_text(encoding="utf-8")
            self.assertTrue(svg.startswith("<svg"))
            self.assertIn("worn-out line", svg)
            self.assertIn("set aside as unusual", svg)


class ErrorTests(unittest.TestCase):
    def test_missing_file(self):
        code, out, err = run("no_such_file.csv")
        self.assertEqual(code, 1)
        self.assertIn("File not found", err)
        self.assertEqual(out, "")

    def test_bad_settings(self):
        code, _, err = run(CAPACITY_LOG, "--rated", "-5")
        self.assertEqual(code, 1)
        self.assertIn("Rated capacity", err)

    def test_version(self):
        out = io.StringIO()
        with redirect_stdout(out), self.assertRaises(SystemExit):
            main(["--version"])
        self.assertIn("ev-battery", out.getvalue())


if __name__ == "__main__":
    unittest.main()
