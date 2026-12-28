# synth-data-engineering

SQL, ETL workflows, and data repair belong here, with synthetic examples and checks for data correctness.

## Offline SQLite repair pilot

[Rust](src/main.rs) creates a fresh in-memory SQLite database from a fixed schema and seed, then runs three project-authored queries. The fixture includes a customer with no orders, a customer with only canceled orders, and customers with completed orders. The schema and all queries are under [sql/](sql/). Cargo locks bundled SQLite at 3.54.1, and replay checks the runtime version.

Run from the repository root with a Rust toolchain, a C compiler, and Python 3.11 or later.

```sh
cargo fetch --locked
cargo test --locked --offline
python scripts/verify.py
```

The fetch primes Cargo's cache. The remaining commands run offline. The Python verifier runs each pinned seed twice, compares parsed JSON against the committed snapshots, and calculates expected counts directly from the input rows without SQLite. Replay a single fixture into a new directory with `cargo run --locked --offline -- 42 target/replay-42`.

To create new snapshots, run `python scripts/verify.py --write-snapshots` with both `fixtures/seed-42` and `fixtures/seed-314159` absent. If an interruption during publication leaves just one directory, confirm it was created by that interrupted run, move it outside `fixtures/`, and retry with both paths absent. Keep any existing snapshots backed up before deliberately regenerating them.

Each seed directory contains a versioned `candidate.json` (schema, input rows, and faulty query), `replay.json` (SQL and actual rows for all three variants), and `expected.json` (independently calculated rows and rejection reasons).

| Seed | Expected counts for IDs 1–4 | Faulty LEFT JOIN output | Same-total wrong counts for IDs 1–4 |
| --- | --- | --- | --- |
| 42 | 0, 0, 5, 2 | 3 → 5, 4 → 2 | 0, 5, 2, 0 |
| 314159 | 0, 0, 2, 5 | 3 → 2, 4 → 5 | 0, 2, 5, 0 |

The faulty WHERE clause drops both zero-count customers. Moving the status predicate into the JOIN preserves them, and counting the matched order ID yields zero for an unmatched row. The shifted join key produces the right grand total of seven for both seeds while assigning completed orders to the wrong customers.

## Provenance and scope

Both seeds and every query variant belong to a single public development lineage, `sqlite-completed-orders-v1`. For each seed, the verifier checks the lineage in both the candidate and replay records and checks the public-development split in the candidate record. Exclude the entire lineage from scored holdouts, including future seeds and walkthroughs. This pilot creates zero holdout or training records. The rows are freshly generated from the checked-in code and schema. No external datasets, personal records, model calls, or Factory artifacts enter the fixture. Replay evidence grants no training or dataset release permissions.

Coverage is one read-only aggregate repair. No general-purpose solver or SQL runner is exposed. Replay runs only checked-in queries, with SQLite set to query-only after fixture load. Window functions, migrations, ETL, transaction-recovery tasks, and independent verification of future scored holdouts remain follow-up work.

See the [Factory reuse map](docs/factory-reuse.md). The teaching and downstream consumption trackers are [agoge-forger #240](https://github.com/rmems/agoge-forger/issues/240) and [porukka #253](https://github.com/rmems/porukka/issues/253).

## Blinded repair rehearsal

Run `python -B scripts/verify_blinded.py` from the repository root. It uses the two
existing Rust-generated input snapshots and the independent Python row counter.
The command emits a canonical JSON report with demonstrations, negative controls,
and counts. It has no dependencies beyond Python and executes no SQL. The
original Rust replay remains the entry point for executing the trusted variants.

- `python -B scripts/verify_blinded.py --task 42` produces the prompt envelope.
  Seed `314159` uses the same command with its seed. Share only that output
  with the solver. It contains the schema, allowed rows, faulty query and
  response contract.
- `fixtures/blinded/demonstrations.json` holds simulated authored responses in
  permuted row order. `fixtures/blinded/negative-controls.json` holds the paired
  missing-zero, same-total swap and duplicate-row responses. The verifier also
  tries the other seed's demonstration as a negative control.
- `python -B scripts/verify_blinded.py --score 42 response.json` scores one
  standalone response object from a local file. Exit codes are 0 for passed,
  1 for rejected and 2 for unverified. Any `proposed_sql` is inert text.

Two offline runs produced identical canonical reports for seeds `42` and
`314159`. Each run recorded **2 passed, 8 rejected and 0 unverified**. Each
seed's correct permutation passed. The four rejections per seed covered a
missing zero-count customer, a same-total swap, a duplicate row and a
response bound to the other seed.

The report is written to standard output. To save a local copy, redirect it
to `target/blinded-rehearsal.json` after creating `target/` if needed. That
directory is Git-ignored. The source snapshots and authored responses under
`fixtures/` are the versioned inputs.

The source fixture revision is `0679786ed1df108c050e96a132c12ebf52c72e02` in
`rmems/synth-data-engineering`. Evidence includes SHA-256 digests of the source
candidate, task object, proposal, independently counted rows and verdict
record. These use UTF-8 JSON with sorted keys, compact separators, ASCII
escapes and no trailing newline. The verdict digest covers all evidence fields,
including the simulated label when present in the response, before the digest
itself is appended. Other response origins are recorded as unspecified.
The [provenance and scope](#provenance-and-scope) section records the origin of
the toy rows. The entire family and all derived responses stay in public
development and are excluded from scored holdouts.

Exact row matching can support a future binary reward for the returned rows
on these fixed inputs. Evaluating the proposed SQL or its generalization
would require separate evidence. The shared Factory conventions for family,
split, source revision and input binding apply here. These artifacts have
no tool action or observation trace, `training_view`, provider identity or
route-specific rights evidence. They are producer-side fixtures, outside
the shared trajectory export, teacher transport and training admission.

## Offline ETL task packs

Run `python -B scripts/verify_etl.py` from a Git checkout with Python 3.11 or
later. It checks both versioned families twice against pinned fixtures and
compares canonical JSON reports. Use `--task 201` to emit a solver-facing task
and `--score 201 response.json` to verify a recorded response. Scoring exits 0
for passed, 1 for rejected, and 2 for unverified. Share only the task envelope
with a solver. See the [coordinator handoff](docs/etl-handoff.md) for split
assignments, replay evidence, and Factory compatibility.
