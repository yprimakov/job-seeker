import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import run_pipeline as rp  # noqa: E402


def stages(argv):
    return [s for s, _ in rp.build_plan(rp.parse_args(argv))]


class TestRunPipeline(unittest.TestCase):
    def test_full_plan_without_submit(self):
        self.assertEqual(stages(["--query", "a", "--query", "b"]),
                         ["scrape", "scrape", "process", "after", "after"])

    def test_submit_only_when_flagged(self):
        self.assertIn("submit", stages(["--query", "a", "--submit"]))
        self.assertNotIn("submit", stages(["--query", "a"]))

    def test_start_and_stop(self):
        self.assertEqual(stages(["--start-at", "process", "--stop-after", "process"]),
                         ["process"])

    def test_scrape_needs_query(self):
        with self.assertRaises(SystemExit):
            rp.parse_args([])

    def test_dry_run_runs_nothing(self):
        self.assertEqual(rp.main(["--query", "x", "--dry-run"]), 0)


if __name__ == "__main__":
    unittest.main()
