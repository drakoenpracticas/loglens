import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
CLI = ROOT / "loglens.py"


class LogLensCliTests(unittest.TestCase):
    def run_cli(self, *args, data=None):
        return subprocess.run(
            [sys.executable, "-X", "utf8", str(CLI), *map(str, args)],
            input=data,
            text=True,
            encoding="utf-8",
            capture_output=True,
            check=False,
        )

    def test_sample_file_report(self):
        result = self.run_cli(ROOT / "examples" / "application.jsonl")
        self.assertEqual(result.returncode, 0)
        self.assertIn("- Valid records: 5", result.stdout)
        self.assertIn("| WARNING | 1 |", result.stdout)
        self.assertIn("| CRITICAL | 1 |", result.stdout)
        self.assertIn("| web | 3 | 1 |", result.stdout)
        self.assertIn("| worker | 2 | 1 |", result.stdout)
        self.assertNotIn("Synthetic retry scheduled", result.stdout)

    def test_stdin_malformed_lines_and_unknown_fields(self):
        data = '\nnot JSON\n[]\n{"level":null}\n{"level":"mystery","service":"api"}\n'
        loose = self.run_cli("-", data=data)
        strict = self.run_cli("-", "--strict", data=data)
        self.assertEqual(loose.returncode, 0)
        self.assertEqual(strict.returncode, 1)
        self.assertEqual(strict.stdout, loose.stdout)
        self.assertIn("- Invalid records: 2", loose.stdout)
        self.assertIn("- Blank lines: 1", loose.stdout)
        self.assertIn("| UNKNOWN | 2 |", loose.stdout)
        self.assertIn("| (unspecified) | 1 | 0 |", loose.stdout)

    def test_minimum_level_filters_tables_but_counts_all_input(self):
        data = '\n'.join((
            '{"level":"debug","service":"filtered"}', '{"level":"warn","service":"api"}',
            '{"level":"fatal","service":"worker"}', '{"service":"unknown"}', 'not JSON',
        ))
        result = self.run_cli("-", "--min-level", "warn", "--strict", data=data)
        self.assertEqual(result.returncode, 1)
        self.assertIn("- Valid records: 4", result.stdout)
        self.assertIn("- Filtered records: 2", result.stdout)
        self.assertIn("| WARNING | 1 |", result.stdout)
        self.assertIn("| CRITICAL | 1 |", result.stdout)
        self.assertIn("| worker | 1 | 1 |", result.stdout)
        for label in ("| DEBUG |", "| UNKNOWN |", "| filtered |", "| unknown |"):
            self.assertNotIn(label, result.stdout)

    def test_service_filter_combines_with_level_and_timeline(self):
        result = self.run_cli(
            ROOT / "examples" / "application.jsonl", "--service", " web ",
            "--min-level", "WARNING", "--timeline",
        )
        self.assertEqual(result.returncode, 0)
        self.assertIn("- Valid records: 5", result.stdout)
        self.assertIn("- Filtered records: 4", result.stdout)
        self.assertIn("| web | 1 | 1 |", result.stdout)
        self.assertIn("| 2026-12-04T19:00Z | 1 |", result.stdout)
        self.assertNotIn("| worker |", result.stdout)

    def test_service_filter_is_exact_and_strict_still_validates_input(self):
        result = self.run_cli(
            "-", "--service", "API", "--strict",
            data='{"service":"api","level":"ERROR"}\ninvalid\n',
        )
        self.assertEqual(result.returncode, 1)
        self.assertIn("- Filtered records: 1", result.stdout)
        self.assertIn("| (no records) | 0 | 0 |", result.stdout)

    def test_service_filter_handles_missing_and_rejects_empty_argument(self):
        result = self.run_cli("-", "--service", "(unspecified)", data='{}\n{"service":"api"}\n')
        self.assertEqual(result.returncode, 0)
        self.assertIn("| (unspecified) | 1 | 0 |", result.stdout)
        invalid = self.run_cli("-", "--service", "  ", data="")
        self.assertEqual(invalid.returncode, 2)
        self.assertIn("service name must not be empty", invalid.stderr)

    def test_unknown_is_not_a_valid_filter_threshold(self):
        result = self.run_cli("-", "--min-level", "UNKNOWN", data="")
        self.assertEqual(result.returncode, 2)
        self.assertIn("choose a severity", result.stderr)

    def test_timeline_normalizes_offsets_and_keeps_bad_timestamps_separate(self):
        data = '\n'.join((
            '{"level":"error","timestamp":"2026-12-05T00:15:00+02:00"}',
            '{"level":"fatal","timestamp":"2026-12-04T22:43:59Z"}',
            '{"level":"error","timestamp":"2026-12-04T20:01:00-03:00"}',
            '{"level":"error","timestamp":"2026-12-04T23:10:01"}',
            '{"level":"error","timestamp":"broken"}',
            '{"level":"error","timestamp":"0001-01-01T00:00:00+01:00"}',
            '{"level":"warning","timestamp":"2026-12-04T22:43:59Z"}',
        ))
        default = self.run_cli("-", data=data)
        self.assertNotIn("Failures by UTC hour", default.stdout)
        result = self.run_cli("-", "--timeline", data=data)
        self.assertEqual(result.returncode, 0)
        self.assertIn("| 2026-12-04T22:00Z | 2 |", result.stdout)
        self.assertIn("| 2026-12-04T23:00Z | 1 |", result.stdout)
        self.assertIn("| (missing or invalid timestamp) | 3 |", result.stdout)
        combined = self.run_cli("-", "--timeline", "--min-level", "CRITICAL", data=data)
        self.assertIn("| 2026-12-04T22:00Z | 1 |", combined.stdout)
        self.assertIn("| (missing or invalid timestamp) | 0 |", combined.stdout)
        self.assertNotIn("T23:00Z", combined.stdout)

    def test_create_file_and_escape_service(self):
        with tempfile.TemporaryDirectory() as tmp:
            destination = Path(tmp) / "summary.md"
            result = self.run_cli("-", "-o", destination, data='{"service":"a|b <img>"}\n')
            self.assertEqual(result.returncode, 0)
            self.assertEqual(result.stdout, "")
            self.assertIn(r"| a\|b &lt;img&gt; |", destination.read_text(encoding="utf-8"))

    def test_same_file_is_not_overwritten(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "events.jsonl"
            original = b'{"service":"web"}\n'
            source.write_bytes(original)
            alias = Path(tmp) / "alias"
            os.link(source, alias)
            for path in (source, alias):
                result = self.run_cli(source, "-o", path)
                self.assertEqual(result.returncode, 2)
                self.assertIn("different files", result.stderr)
                self.assertEqual(source.read_bytes(), original)

    def test_empty_input_and_missing_file(self):
        empty = self.run_cli("-", data="")
        self.assertEqual(empty.returncode, 0)
        self.assertIn("| (no records) | 0 | 0 |", empty.stdout)
        with tempfile.TemporaryDirectory() as tmp:
            missing = self.run_cli(Path(tmp) / "missing.jsonl")
        self.assertEqual(missing.returncode, 2)
        self.assertIn("loglens:", missing.stderr)

    def test_strict_json_and_non_scalar_label(self):
        data = '{"not-json":NaN}\n{"service":"a\\ud800b"}\n'
        result = self.run_cli("-", "--strict", data=data)
        self.assertEqual(result.returncode, 1)
        self.assertIn("- Invalid records: 1", result.stdout)
        self.assertIn("| a?b | 1 | 0 |", result.stdout)


if __name__ == "__main__":
    unittest.main()
