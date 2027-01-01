"""Emit ETL task packs and score returned rows offline."""

import argparse
import platform
import subprocess
from collections import Counter
from pathlib import Path

from verify import ROOT, read_json, require
from verify_blinded import canonical, digest

FIXTURES = ROOT / "fixtures" / "etl"
RESPONSE_FORMAT = "etl-row-response/1"
FAMILIES = {
    "as-of-arrivals-v1": (
        "public-development",
        (201, 202),
        "Events are [event_id, account_id, event_time]. Versions are "
        "[account_id, effective_time, arrival_time, value]. For each event, use "
        "the same account's latest effective_time at or before event_time, "
        "among versions arriving at or before cutoff. Break effective-time "
        "ties by latest arrival_time. Return [event_id, value], with null "
        "when no version qualifies.",
    ),
    "duplicate-reconciliation-v1": (
        "held-out-rehearsal",
        (301, 302),
        "Updates are [key, revision, sequence, value]. For each listed key, "
        "choose the highest revision and, within that revision, the highest "
        "sequence. Identical retries yield one row. Return [key, value], "
        "with null when no update matches. Ignore unlisted keys.",
    ),
}


def load_tasks():
    tasks = read_json(FIXTURES / "tasks.json")
    expected = {
        str(seed): (family, split, seed)
        for family, (split, seeds, _) in FAMILIES.items()
        for seed in seeds
    }
    require(tasks.keys() == expected.keys(), "fixture seed set changed")
    for seed, fixture in tasks.items():
        identity = fixture["family"], fixture["split"], fixture["seed"]
        require(identity == expected[seed], f"unexpected lineage for seed {seed}")
    return tasks


def prompt(fixture):
    task = {
        "format": "etl-row-task/1",
        "family": fixture["family"],
        "split": fixture["split"],
        "seed": fixture["seed"],
        "allowed_inputs": fixture["inputs"],
        "instruction": FAMILIES[fixture["family"]][2],
        "return_contract": (
            f"Return format '{RESPONSE_FORMAT}', the supplied task_sha256, "
            "and rows with one pair per output key in any order. "
            "You may include proposed_sql as text."
        ),
    }
    return {"task": task, "task_sha256": digest(task)}


def as_of_rows(inputs):
    rows = []
    for event, account, event_time in inputs["events"]:
        candidates = [
            (effective, arrival, value)
            for owner, effective, arrival, value in inputs["versions"]
            if owner == account and effective <= event_time and arrival <= inputs["cutoff"]
        ]
        winner = max(candidates, key=lambda version: version[:2], default=None)
        rows.append([event, winner[2] if winner else None])
    return rows


def reconciled_rows(inputs):
    latest = {}
    for key, revision, sequence, value in inputs["updates"]:
        current = latest.get(key)
        if current is None or (revision, sequence) > current[:2]:
            latest[key] = (revision, sequence, value)
    return [[key, latest[key][2] if key in latest else None] for key in inputs["keys"]]


ORACLES = {
    "as-of-arrivals-v1": as_of_rows,
    "duplicate-reconciliation-v1": reconciled_rows,
}


def valid_row(row):
    return (
        isinstance(row, list) and len(row) == 2 and type(row[0]) is int
        and (row[1] is None or type(row[1]) is int)
    )


def verdict(response, task_sha256, expected):
    if not isinstance(response, dict) or response.get("format") != RESPONSE_FORMAT:
        return "unverified", "missing or unsupported response format"
    binding = response.get("task_sha256")
    if not isinstance(binding, str):
        return "unverified", "missing task digest"
    if binding != task_sha256:
        return "rejected", "task digest mismatch"
    if not isinstance(response.get("proposed_sql", ""), str):
        return "unverified", "proposed_sql must be text"
    rows = response.get("rows")
    if not isinstance(rows, list) or not all(map(valid_row, rows)):
        return "unverified", "missing or invalid rows"
    return compare_rows(rows, expected)


def compare_rows(rows, expected):
    returned_counts = dict(Counter(map(tuple, rows)))
    expected_counts = dict(Counter(map(tuple, expected)))
    if returned_counts == expected_counts:
        return "passed", "all key/value rows match with multiplicity"
    keys = {key for key, _ in rows}
    if len(keys) != len(rows):
        return "rejected", "duplicate output key"
    if keys != {key for key, _ in expected}:
        return "rejected", "missing or unexpected output keys"
    return "rejected", "per-key values differ"


def evidence(fixture, response, revision, case):
    binding = prompt(fixture)["task_sha256"]
    reference = ORACLES[fixture["family"]](fixture["inputs"])
    status, reason = verdict(response, binding, reference)
    record = {
        "format": "etl-row-evidence/1",
        "case": case,
        "family": fixture["family"],
        "split": fixture["split"],
        "seed": fixture["seed"],
        "source_repository": "rmems/synth-data-engineering",
        "source_revision": revision,
        "environment": f"{platform.python_implementation()} {platform.python_version()}",
        "rights_reference": "docs/etl-handoff.md#provenance",
        "fixture_sha256": digest(fixture),
        "input_sha256": digest(fixture["inputs"]),
        "task_sha256": binding,
        "proposal_sha256": digest(response),
        "returned_rows_sha256": digest(response.get("rows")) if isinstance(response, dict) else None,
        "reference_rows_sha256": digest(reference),
        "status": status,
        "reason": reason,
    }
    if case != "standalone-response":
        record.update(origin="simulated", model_identity=None)
    return {**record, "verifier_evidence_sha256": digest(record)}


def simulated(fixture, **fields):
    return {
        "format": RESPONSE_FORMAT,
        "task_sha256": prompt(fixture)["task_sha256"],
        "origin": "simulated",
        **fields,
    }


def rehearsal_cases(fixture, correct, wrong, other_split):
    return (
        ("correct-permutation", simulated(fixture, rows=correct, proposed_sql="intentionally invalid SQL"),
         "passed", "all key/value rows match with multiplicity"),
        ("same-total-false-success", simulated(fixture, rows=wrong, claimed_success=True),
         "rejected", "per-key values differ"),
        ("join-fanout", simulated(fixture, rows=correct + correct[-1:]),
         "rejected", "duplicate output key"),
        ("dropped-unmatched", simulated(fixture, rows=[row for row in correct if row[1] is not None]),
         "rejected", "missing or unexpected output keys"),
        ("cross-split", simulated({**fixture, "split": other_split}, rows=correct),
         "rejected", "task digest mismatch"),
        ("sql-only", simulated(fixture, proposed_sql="SELECT 1"),
         "unverified", "missing or invalid rows"),
    )


def rehearsal(tasks, revision):
    proposals = read_json(FIXTURES / "proposals.json")
    require(proposals.keys() == tasks.keys(), "proposal seed set changed")
    report = {
        family: {"counts": dict.fromkeys(("passed", "rejected", "unverified"), 0), "cases": []}
        for family in FAMILIES
    }
    for seed, fixture in tasks.items():
        proposal = proposals[seed]
        require(proposal["task_sha256"] == prompt(fixture)["task_sha256"],
                f"seed {seed} authored proposals target a different task")
        correct = proposal["correct"]
        wrong = proposal["false-success"]
        reference = ORACLES[fixture["family"]](fixture["inputs"])
        require(correct != reference, f"seed {seed} must permute the reference")
        require(
            Counter(value for _, value in correct) == Counter(value for _, value in wrong),
            f"seed {seed} must preserve the value multiset",
        )
        other = next(task for task in tasks.values() if task["split"] != fixture["split"])
        cases = rehearsal_cases(fixture, correct, wrong, other["split"])
        group = report[fixture["family"]]
        for case, response, status, reason in cases:
            result = evidence(fixture, response, revision, case)
            require((result["status"], result["reason"]) == (status, reason), f"{seed}: {result}")
            group["counts"][status] += 1
            group["cases"].append(result)
    return report


def score_file(fixture, path, revision):
    try:
        result = evidence(fixture, read_json(path), revision, "standalone-response")
    except (OSError, ValueError, RecursionError):
        result = {"status": "unverified", "reason": "unreadable or invalid JSON response"}
    print(canonical(result))
    return {"passed": 0, "rejected": 1, "unverified": 2}[result["status"]]


def main():
    tasks = load_tasks()
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--task", choices=tasks)
    modes.add_argument("--score", nargs=2, metavar=("SEED", "RESPONSE_JSON"))
    args = parser.parse_args()
    if args.task:
        print(canonical(prompt(tasks[args.task])))
        return 0

    revision = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    if args.score:
        seed, path = args.score
        if seed not in tasks:
            parser.error(f"seed must be one of {', '.join(tasks)}")
        return score_file(tasks[seed], Path(path), revision)

    first = canonical(rehearsal(tasks, revision))
    second = canonical(rehearsal(load_tasks(), revision))
    require(first == second, "repeated ETL rehearsal differed")
    print(first)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
