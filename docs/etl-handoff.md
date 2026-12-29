# RM-2934 offline coordinator handoff

Use a clean checkout at the revision under review with Python 3.11 or later
and Git. Run `python -B scripts/verify_etl.py`. It loads the pinned fixtures,
checks all expected verdicts, repeats the rehearsal, and compares the two
canonical reports before writing the report to stdout.

| Family and exclusive split | Fixture seeds | Passed | Rejected | Unverified |
| --- | --- | ---: | ---: | ---: |
| `as-of-arrivals-v1`, public development | 201, 202 | 2 | 8 | 2 |
| `duplicate-reconciliation-v1`, held-out rehearsal | 301, 302 | 2 | 8 | 2 |

The temporal fixtures cover late arrivals, an inclusive arrival cutoff, exact
effective-time matches, future versions, and unmatched events. In both seeds,
an older effective version arrives later than the correct winner while still
meeting the cutoff. The
reconciliation fixtures cover competing revisions, sequence tie-breaks,
identical retries, unlisted keys, and unmatched keys. The last update for the
contested key is a lower-sequence update in seed 301 and a lower-revision
update in seed 302. The Python oracles
compute expected rows from raw tables and compare key/value pairs as multisets.
Proposals are stored separately and checked against the exact task digest.

Each seed exercises a correct permutation, a false success claim attached to
a same-total key swap, join fanout, a dropped unmatched output, a correct response bound to a task digest with only the split changed, and a SQL-only submission. The SQL-only submission is
unverified. SQL remains text in every case. The correct permutation even
includes deliberately invalid SQL to exercise row-only scoring.

Assignments apply to the whole versioned family, including every derived
proposal. The verifier validates the fixed roster and rejects a response
whose digest binds it to the other split. CI exercises prompt output and
response-file scoring for all seeds, including both shortcut outputs, split
tampering, SQL-only responses, malformed JSON, and missing response files.
The original fixture and verdict evidence can be replayed from
`3a17f6e71043f339dfc7aa8d9942dc698d6ea0b8`. The held-out rehearsal tests split enforcement.
Its fixtures and authored answers are visible in this repository, so exclude
this entire lineage from future blind evaluations and training.

## Provenance

All fixture tables and recorded proposals are freshly authored synthetic
examples for this repository. The proposals are simulated with no teacher
route, checkpoint, or provider. Their source is the Git checkout identified
in each evidence record. The rights reference establishes fixture origin and
scope for offline repository review. Route-specific training, redistribution,
and publication permission has not been established.

Evidence captures the Git revision, Python implementation/version, family,
split, seed, and SHA-256 digests of the fixture, allowed inputs, task,
proposal, returned rows, oracle rows, and verdict record. Digests use sorted,
compact UTF-8 JSON with ASCII escapes and no terminal newline. The verdict
digest excludes itself. Reproduce from a clean checkout so the reported Git
revision identifies the files in use.

## Factory readiness

| Shared Factory stage | Available for handoff | Blocking fields |
| --- | --- | --- |
| [#559 exporter](https://github.com/rmems/synthetic-factory/issues/559) | Fixture seed, versioned family, source revision, prompt and proposal hashes | Replay-verified `training_view`, tool action and observation trace, and dataset license |
| [#565 admission](https://github.com/rmems/synthetic-factory/issues/565) | Exclusive split, input binding, independent verdict and reasons, simulated provenance | Sealed environment and tool schema, bound terminal trajectory replay, route-specific rights, private holdout evidence |
| [#566 teacher handoff](https://github.com/rmems/synthetic-factory/issues/566) | Prompt-only task envelope and independently verifiable returned rows | Action schema and replay observations, actual checkpoint, provider evidence, native teacher artifact |

**Ready for offline review.** Development seeds 201 and 202 each have an
independently verified row-only demonstration for potential SFT and a same-task
preference pair against the rejected key swap for potential DPO. The row
oracle supports a binary reward for bound rows on fixed inputs. An unverified
response supplies no reward label. SQL correctness and trajectory quality
remain unmeasured. The held-out rehearsal contributes only split-control
evidence.

**Blocked for Factory admission.** Current evidence yields zero admitted
SFT, DPO, or reward records. The shared contracts above need compatible
evidence before transfer. Live teacher calls, spend, publication, and
downstream training remain separate owner-operated stages.
