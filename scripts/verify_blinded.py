"""Produce blinded SQLite tasks and verify recorded row results offline."""

import argparse
import hashlib
import json
from collections import Counter
from pathlib import Path

from verify import LINEAGE, ROOT, SEEDS, read_json, reference, require

FORMAT = "sqlite-repair-response/1"
SPLIT = "public-development"
SOURCE_REVISION = "0679786ed1df108c050e96a132c12ebf52c72e02"
FIXTURES = ROOT / "fixtures"
RESPONSES = FIXTURES / "blinded"
ROW_KEYS = {"customer_id", "completed_orders"}
NEGATIVE_CASES = {
    "lost-zero": "missing zero-count customer",
    "same-total-swap": "per-customer counts differ",
    "duplicate-row": "duplicate customer rows",
}


def canonical(record):
    return json.dumps(record, sort_keys=True, separators=(",", ":"), allow_nan=False)


def digest(record):
    return hashlib.sha256(canonical(record).encode("utf-8")).hexdigest()


def load_candidate(seed):
    candidate = read_json(FIXTURES / f"seed-{seed}" / "candidate.json")
    require(
        (candidate["format"], candidate["lineage"], candidate["split"], candidate["seed"])
        == ("sqlite-repair-candidate/1", LINEAGE, SPLIT, seed),
        "unexpected source fixture identity",
    )
    return candidate


def blinded_task(candidate):
    # Allowlist the prompt fields. The reference and SQL replay stay outside it.
    task = {
        "format": "sqlite-repair-task/1",
        "family": LINEAGE,
        "split": SPLIT,
        "seed": candidate["seed"],
        "sqlite_version": candidate["sqlite_version"],
        "instruction": candidate["task"],
        "schema_sql": candidate["schema_sql"],
        "faulty_query": candidate["faulty_query"],
        "allowed_inputs": {
            "customer_ids": candidate["customer_ids"],
            "orders": [
                {key: order[key] for key in ("id", "customer_id", "status")}
                for order in candidate["orders"]
            ],
        },
        "return_contract": (
            f"Return one JSON object with format '{FORMAT}', the supplied task_sha256, "
            "and rows, an array of objects with integer customer_id and completed_orders. "
            "Return one row per customer in any order. You may include proposed_sql as text."
        ),
    }
    return {"task": task, "task_sha256": digest(task)}


def row_has_integer_fields(row):
    if not isinstance(row, dict) or row.keys() != ROW_KEYS:
        return False
    return all(
        isinstance(row[key], int) and not isinstance(row[key], bool)
        for key in ROW_KEYS
    )


def count_row_pairs(rows):
    return Counter((row["customer_id"], row["completed_orders"]) for row in rows)


def compare_rows(rows, expected):
    returned = count_row_pairs(rows)
    wanted = count_row_pairs(expected)
    if returned == wanted:
        return "passed", "all customer/count rows match with multiplicity"

    customer_ids = {row["customer_id"] for row in rows}
    if len(customer_ids) != len(rows):
        return "rejected", "duplicate customer rows"
    zero_ids = {row["customer_id"] for row in expected if row["completed_orders"] == 0}
    if zero_ids - customer_ids:
        return "rejected", "missing zero-count customer"
    return "rejected", "per-customer counts differ"


def verdict(response, task_sha256, expected):
    if not isinstance(response, dict) or response.get("format") != FORMAT:
        return "unverified", "missing or unsupported response format"
    binding = response.get("task_sha256")
    if not isinstance(binding, str):
        return "unverified", "missing task digest"
    if binding != task_sha256:
        return "rejected", "task digest mismatch"
    if not isinstance(response.get("proposed_sql", ""), str):
        return "unverified", "proposed_sql must be text"

    rows = response.get("rows")
    if not isinstance(rows, list) or not all(map(row_has_integer_fields, rows)):
        return "unverified", "missing or invalid customer/count rows"
    return compare_rows(rows, expected)


def response_origin(response):
    if isinstance(response, dict) and response.get("origin") == "simulated":
        return "simulated"
    return "unspecified"


def evidence(candidate, task_sha256, case, response):
    expected = reference(candidate)
    status, reason = verdict(response, task_sha256, expected)
    record = {
        "format": "sqlite-repair-verifier-evidence/1",
        "case": case,
        "origin": response_origin(response),
        "seed": candidate["seed"],
        "family": LINEAGE,
        "split": SPLIT,
        "source_repository": "rmems/synth-data-engineering",
        "source_revision": SOURCE_REVISION,
        "rights_reference": "README.md#provenance-and-scope",
        "candidate_sha256": digest(candidate),
        "task_sha256": task_sha256,
        "proposal_sha256": digest(response),
        "reference_rows_sha256": digest(expected),
        "status": status,
        "reason": reason,
    }
    return {**record, "verifier_evidence_sha256": digest(record)}


def simulated_evidence(candidate, task_sha256, case, response):
    result = evidence(candidate, task_sha256, case, response)
    require(result["origin"] == "simulated", "missing simulated label")
    return result


def rehearsal():
    examples = read_json(RESPONSES / "demonstrations.json")
    negatives = read_json(RESPONSES / "negative-controls.json")
    report = {"demonstrations": [], "negative_controls": []}
    for seed, other_seed in zip(SEEDS, reversed(SEEDS), strict=True):
        candidate = load_candidate(seed)
        task_sha256 = blinded_task(candidate)["task_sha256"]
        example = examples[str(seed)]
        require(example["rows"] != reference(candidate), "demonstration must permute rows")
        result = simulated_evidence(candidate, task_sha256, "permuted-correct", example)
        report["demonstrations"].append(result)
        require(result["status"] == "passed", f"seed {seed} demonstration failed: {result}")

        controls = negatives[str(seed)]
        require(controls.keys() == NEGATIVE_CASES.keys(), "wrong negative controls")
        require(
            sum(row["completed_orders"] for row in controls["same-total-swap"]["rows"])
            == sum(row["completed_orders"] for row in example["rows"]),
            "the swap must preserve the grand total",
        )
        for name, response in (
            *controls.items(),
            ("other-seed", examples[str(other_seed)]),
        ):
            result = simulated_evidence(candidate, task_sha256, name, response)
            report["negative_controls"].append(result)
            reason = NEGATIVE_CASES.get(name, "task digest mismatch")
            require(
                (result["status"], result["reason"]) == ("rejected", reason),
                f"seed {seed} {name} failed: {result}",
            )

    statuses = Counter(
        result["status"] for group in report.values() for result in group
    )
    report["counts"] = {status: statuses[status] for status in ("passed", "rejected", "unverified")}
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--task", type=int, choices=SEEDS, metavar="SEED")
    mode.add_argument("--score", nargs=2, metavar=("SEED", "RESPONSE_JSON"))
    args = parser.parse_args()
    if args.task is not None:
        print(canonical(blinded_task(load_candidate(args.task))))
    elif args.score:
        seed_text, response_path = args.score
        if seed_text not in {str(seed) for seed in SEEDS}:
            parser.error(f"seed must be one of {SEEDS}")
        candidate = load_candidate(int(seed_text))
        task_sha256 = blinded_task(candidate)["task_sha256"]
        try:
            response = read_json(Path(response_path))
            result = evidence(candidate, task_sha256, "standalone-response", response)
        except (OSError, ValueError, RecursionError):
            result = {"status": "unverified", "reason": "unreadable or invalid JSON response"}
        print(canonical(result))
        return {"passed": 0, "rejected": 1, "unverified": 2}[result["status"]]
    else:
        print(canonical(rehearsal()))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
