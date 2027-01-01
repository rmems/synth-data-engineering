"""Exercise the public offline ETL CLI against pinned examples."""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from verify_etl import FIXTURES, RESPONSE_FORMAT, compare_rows, digest, read_json

CLI = Path(__file__).with_name("verify_etl.py")
EXPECTED_SEEDS = ("201", "202", "301", "302")


def run_cli(*args):
    return subprocess.run(
        [sys.executable, "-B", str(CLI), *args],
        capture_output=True,
        text=True,
        check=False,
    )


def arrival_only(inputs):
    rows = []
    for event, account, event_time in inputs["events"]:
        eligible = [
            (arrival, value)
            for owner, effective, arrival, value in inputs["versions"]
            if owner == account and effective <= event_time and arrival <= inputs["cutoff"]
        ]
        rows.append([event, max(eligible)[1] if eligible else None])
    return rows


def last_write(inputs):
    latest = {key: value for key, _, _, value in inputs["updates"]}
    return [[key, latest.get(key)] for key in inputs["keys"]]


class EtlCliTests(unittest.TestCase):
    def load_proposals(self, path):
        proposals = read_json(path)
        self.assertEqual(set(proposals), set(EXPECTED_SEEDS), "unexpected proposal seed roster")
        return proposals

    def check_score(self, seed, path, expected):
        result = run_cli("--score", seed, str(path))
        exit_code, status, reason = expected
        self.assertEqual(result.returncode, exit_code, result.stderr)
        evidence = json.loads(result.stdout)
        self.assertEqual((evidence["status"], evidence["reason"]), (status, reason))

    def test_incomplete_proposal_rosters_fail(self):
        complete = dict.fromkeys(EXPECTED_SEEDS, {})
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "proposals.json"
            for seed in EXPECTED_SEEDS:
                with self.subTest(omitted=seed):
                    incomplete = complete.copy()
                    del incomplete[seed]
                    path.write_text(json.dumps(incomplete), encoding="utf-8")
                    with self.assertRaisesRegex(AssertionError, "unexpected proposal seed roster"):
                        self.load_proposals(path)
            path.write_text("{}", encoding="utf-8")
            with self.assertRaisesRegex(AssertionError, "unexpected proposal seed roster"):
                self.load_proposals(path)

    def test_task_and_score(self):
        proposals = self.load_proposals(FIXTURES / "proposals.json")
        shortcuts = {
            "as-of-arrivals-v1": arrival_only,
            "duplicate-reconciliation-v1": last_write,
        }
        for seed in EXPECTED_SEEDS:
            proposal = proposals[seed]
            with self.subTest(seed=seed), tempfile.TemporaryDirectory() as directory:
                result = run_cli("--task", seed)
                self.assertEqual(result.returncode, 0, result.stderr)
                envelope = json.loads(result.stdout)
                self.assertEqual(envelope.keys(), {"task", "task_sha256"})
                task = envelope["task"]
                self.assertEqual(task.keys(), {
                    "format", "family", "split", "seed", "allowed_inputs",
                    "instruction", "return_contract",
                })
                self.assertEqual(task["seed"], int(seed))
                self.assertEqual(envelope["task_sha256"], digest(task))
                self.assertEqual(envelope["task_sha256"], proposal["task_sha256"])

                response = {
                    "format": RESPONSE_FORMAT,
                    "task_sha256": envelope["task_sha256"],
                }
                path = Path(directory) / "response.json"
                wrong_split = (
                    "held-out-rehearsal" if task["split"] == "public-development"
                    else "public-development"
                )
                shortcut_rows = shortcuts[task["family"]](task["allowed_inputs"])
                cases = (
                    ({"rows": proposal["correct"], "proposed_sql": "invalid SQL"},
                     0, "passed", "all key/value rows match with multiplicity"),
                    ({"rows": proposal["false-success"], "claimed_success": True},
                     1, "rejected", "per-key values differ"),
                    ({"rows": shortcut_rows}, 1, "rejected", "per-key values differ"),
                    ({"rows": proposal["correct"],
                      "task_sha256": digest({**task, "split": wrong_split})},
                     1, "rejected", "task digest mismatch"),
                    ({"proposed_sql": "SELECT 1"}, 2, "unverified", "missing or invalid rows"),
                )
                for fields, code, status, reason in cases:
                    with self.subTest(fields=fields):
                        path.write_text(json.dumps(response | fields), encoding="utf-8")
                        self.check_score(seed, path, (code, status, reason))
                path.write_text("{", encoding="utf-8")
                for invalid_path in (path, path.with_name("missing.json")):
                    self.check_score(
                        seed, invalid_path,
                        (2, "unverified", "unreadable or invalid JSON response"),
                    )


class RowComparisonTests(unittest.TestCase):
    def test_row_comparison_outcomes(self):
        expected = [[1, 23], [2, None]]
        cases = (
            (expected[::-1], ("passed", "all key/value rows match with multiplicity")),
            ([[1, None], [2, 23]], ("rejected", "per-key values differ")),
            (expected + expected[:1], ("rejected", "duplicate output key")),
            (expected[:1], ("rejected", "missing or unexpected output keys")),
        )
        for rows, verdict in cases:
            with self.subTest(rows=rows):
                self.assertEqual(compare_rows(rows, expected), verdict)


if __name__ == "__main__":
    unittest.main()
