"""Replay the fixed public pilot and check every SQL row using input orders."""

import argparse
import json
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
LINEAGE = "sqlite-completed-orders-v1"
SEEDS = (42, 314159)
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


def verify(directory, seed):
    candidate = read_json(directory / "candidate.json")
    replay = read_json(directory / "replay.json")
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
    orders = candidate["orders"]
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
    expected = reference(candidate)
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
    require(
        [row["customer_id"] for row in shifted["rows"]] == candidate["customer_ids"],
        "same-total control must include every customer",
    )
    require(
        shifted["rows"] != expected
        and sum(row["completed_orders"] for row in shifted["rows"])
        == sum(row["completed_orders"] for row in expected),
        "same-total control must disagree by customer and agree in aggregate",
    )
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
            runs = []
            for repeat in (1, 2):
                directory = Path(temporary) / f"{seed}-{repeat}"
                subprocess.run(
                    [
                        "cargo",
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
                expected = verify(directory, seed)
                write_json(directory / "expected.json", expected)
                runs.append(directory)

            for name in ("candidate.json", "replay.json", "expected.json"):
                first, second = (read_json(run / name) for run in runs)
                require(first == second, f"seed {seed} has nondeterministic {name}")
                if not args.write_snapshots:
                    require(
                        read_json(snapshot / name) == first,
                        f"seed {seed} changed {name}",
                    )
            staged[snapshot] = runs[0]
            print(json.dumps(expected, sort_keys=True))

        if args.write_snapshots:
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
