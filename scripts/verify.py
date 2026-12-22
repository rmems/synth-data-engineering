"""Replay the fixed public pilot and check every SQL row using input orders."""

import argparse
import json
import os
import shutil
import subprocess  # nosec B404: invokes Cargo for offline replay only
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
LINEAGE = "sqlite-completed-orders-v1"
SEEDS = (42, 314159)
EXPECTED_FILENAME = "expected.json"
TRACE_NAMES = ("dropped-customers", "misattributed", "repaired")


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path, record):
    path.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8", newline="\n")


def reference(candidate):
    counts = dict.fromkeys(candidate["customer_ids"], 0)
    for order in candidate["orders"]:
        if order["status"] == "completed":
            counts[order["customer_id"]] += 1
    return [
        {"customer_id": customer_id, "completed_orders": count}
        for customer_id, count in sorted(counts.items())
    ]


def verify_identity(candidate, replay, seed):
    require(
        candidate["format"] == "sqlite-repair-candidate/1", "unknown candidate format"
    )
    require(replay["format"] == "sqlite-repair-replay/1", "unknown replay format")
    for record in (candidate, replay):
        require(
            record["lineage"] == LINEAGE and record["seed"] == seed,
            "record identity mismatch",
        )
        require(record["sqlite_version"] == "3.54.1", "unexpected SQLite version")
    require(
        candidate["split"] == "public-development",
        "public fixture must stay out of holdouts",
    )


def verify_zero_order_controls(orders):
    require(
        all(order["customer_id"] != 1 for order in orders),
        "customer 1 must have no orders",
    )
    customer_2_orders = [order for order in orders if order["customer_id"] == 2]
    require(
        customer_2_orders
        and all(order["status"] == "canceled" for order in customer_2_orders),
        "customer 2 must have at least one order and all must be canceled",
    )


def verify_traces(candidate, replay, expected):
    zero_ids = {row["customer_id"] for row in expected if row["completed_orders"] == 0}
    require(zero_ids == {1, 2}, "zero-count controls changed")
    traces = replay["traces"]
    require(
        tuple(trace["variant"] for trace in traces) == TRACE_NAMES,
        "unexpected variants",
    )
    faulty, shifted, repaired = traces
    require(
        faulty["query"] == candidate["faulty_query"],
        "candidate query differs from trace",
    )
    require(
        repaired["rows"] == expected,
        "repair differs from independently counted input rows",
    )
    require(
        faulty["rows"]
        == [row for row in expected if row["customer_id"] not in zero_ids],
        "LEFT JOIN negative control must omit the zero-count customers",
    )
    verify_shifted_counts(candidate, shifted["rows"], expected)


def verify_shifted_counts(candidate, rows, expected):
    require(
        [row["customer_id"] for row in rows] == candidate["customer_ids"],
        "same-total control must include every customer",
    )
    counts = Counter(
        order["customer_id"] - 1
        for order in candidate["orders"]
        if order["status"] == "completed"
    )
    require(
        all(row["completed_orders"] == counts[row["customer_id"]] for row in rows),
        "same-total control must match the shifted join over candidate orders",
    )
    require(
        rows != expected
        and sum(row["completed_orders"] for row in rows)
        == sum(row["completed_orders"] for row in expected),
        "same-total control must disagree by customer and agree in aggregate",
    )


def verify(directory, seed):
    candidate = read_json(directory / "candidate.json")
    replay = read_json(directory / "replay.json")
    verify_identity(candidate, replay, seed)
    verify_zero_order_controls(candidate["orders"])
    expected = reference(candidate)
    verify_traces(candidate, replay, expected)
    return {
        "format": "sqlite-repair-expected/1",
        "lineage": LINEAGE,
        "seed": seed,
        "rows": expected,
        "rejections": {
            "dropped-customers": "missing zero-count customers 1 and 2",
            "misattributed": "incorrect per-customer counts despite matching grand total",
        },
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--write-snapshots",
        action="store_true",
        help="create new fixture directories only",
    )
    args = parser.parse_args()
    cargo = find_cargo()
    fixtures = ROOT / "fixtures"
    snapshots = {seed: fixtures / f"seed-{seed}" for seed in SEEDS}
    if args.write_snapshots:
        require(
            all(not directory.exists() for directory in snapshots.values()),
            "snapshot directories must be absent",
        )

        fixtures.mkdir(exist_ok=True)

    with TemporaryDirectory(
        dir=fixtures if args.write_snapshots else None
    ) as temporary:
        staged = {}
        for seed, snapshot in snapshots.items():
            runs = [run_seed(cargo, temporary, seed, repeat) for repeat in (1, 2)]
            compare_runs(runs, snapshot, seed, args.write_snapshots)
            staged[snapshot] = runs[0]
            print(json.dumps(read_json(runs[0] / EXPECTED_FILENAME), sort_keys=True))

        if args.write_snapshots:
            publish_snapshots(staged)


def find_cargo():
    # Preserve relative PATH lookup from the Cargo child's working directory.
    search_path = os.pathsep.join(str(ROOT / entry) for entry in os.get_exec_path())
    cargo = shutil.which("cargo", path=search_path)
    if cargo is None:
        raise SystemExit("Cargo must be installed and available on PATH")
    return Path(cargo).absolute()


def run_seed(cargo, temporary, seed, repeat):
    directory = Path(temporary) / f"{seed}-{repeat}"
    # Cargo comes from the operator's PATH. Fixture input cannot select the
    # executable or flags, and argv is passed without a shell.
    # nosemgrep: dangerous-subprocess-use-audit
    subprocess.run(  # nosec B603
        [
            cargo,
            "run",
            "--quiet",
            "--locked",
            "--offline",
            "--",
            str(seed),
            directory,
        ],
        cwd=ROOT,
        check=True,
    )
    write_json(directory / EXPECTED_FILENAME, verify(directory, seed))
    return directory


def canonical_json(path):
    return json.dumps(read_json(path), sort_keys=True)


def compare_runs(runs, snapshot, seed, write_snapshots):
    for name in ("candidate.json", "replay.json", EXPECTED_FILENAME):
        first, second = (canonical_json(run / name) for run in runs)
        require(first == second, f"seed {seed} has nondeterministic {name}")
        if not write_snapshots:
            require(
                canonical_json(snapshot / name) == first, f"seed {seed} changed {name}"
            )


def publish_snapshots(staged):
    published = []
    try:
        for snapshot, directory in staged.items():
            directory.rename(snapshot)
            published.append((snapshot, directory))
    except OSError:
        for snapshot, directory in reversed(published):
            snapshot.rename(directory)
        raise


if __name__ == "__main__":
    main()
