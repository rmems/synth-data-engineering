# Factory reuse map

Source revision [db679c2785958aefe85ecf2042da043cf78a9253](https://github.com/rmems/synthetic-factory/tree/db679c2785958aefe85ecf2042da043cf78a9253). The SQLite pilot is fresh work for [Factory #567](https://github.com/rmems/synthetic-factory/issues/567). Historical extraction and candidate parity belong to [RM-2805](https://linear.app/rpd-34/issue/RM-2805).

| Pinned Factory paths | What to evaluate for reuse | Disposition |
| --- | --- | --- |
| `catalogs/tool-world-v1/CATALOG.json`, `pipelines/tool_world/catalog.py`, `pipelines/tool_world/pack.py` | Versioned catalog, pack digests, and manifest validation. The catalog pins browser, workspace, MCP and delegation packs. | Keep active in Factory. Assess a relational pack contract after shared export and admission are available. |
| `pipelines/tool_world/records.py`, `pipelines/tool_world/replay.py`, `pipelines/tool_world/run_files.py` | Rebuild the environment from pinned inputs and compare derived evidence with saved records. A relational adapter would need SQLite and schema pins plus independent per-key state checks. | Keep active in Factory. Defer any port pending parity for named candidates. |
| `tests/fixtures/tool-world-run/{RUN.json,candidates.jsonl,NOTES.md}`, `just/tool-world.just`, `pipelines/tool_world_cli.py` | Existing replay input and entry point. Use the original catalog, its pack files, the saved run and its policy identity. | Retain for historical replay. No records copied into the SQLite pilot. |

The source has an Apache-2.0 `LICENSE` and a `NOTICE` that distinguishes software attribution from research-only hosted-model outputs. The pinned catalog describes its packs as project-authored. Before extracting a specific historical candidate, verify candidate-level source and rights evidence, preserve the original catalog and frozen splits, and compare normalized records and replay verdicts at the pinned source and destination. No training or publication approval follows from a successful comparison.

## Source replay

From the pinned Factory source under Linux or WSL with Python 3.14, run:

~~~sh
python3.14 pipelines/tool_world_cli.py catalog-check --json
python3.14 pipelines/tool_world_cli.py replay tests/fixtures/tool-world-run --json
~~~

The source check resolved four catalog packs at catalog digest
`b7c793de2f6837cae392d5284766d89c898a694ce0998f4c19f2c7982319b54c` and replay agreed on 42 of 42 records. Include the repository schemas and pipeline modules when staging a minimal source checkout. The source snapshot loader requires POSIX open flags. This verifies the historical run in Factory; there is no destination implementation of those candidates to compare.
