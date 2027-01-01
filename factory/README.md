# Factory code for synth-data-engineering

This directory owns the Python implementation and regression tests for tabular ingestion, database migration, pipeline repair, query performance, notebooks and search indexing. The packages are `cei`, `csv_mill`, `db`, `dbm`, `dpr`, `gql`, `ntp`, `search`, `sir`.

The 113 Python files came unchanged from [Synthetic Factory at 94f7a20a](https://github.com/rmems/synthetic-factory/tree/94f7a20a1a437fe615a89a53b3aed39b3e8902cc). Their paths below this directory match the original paths. Factory supplies the shared Python runtime, catalogs, schemas and test helpers. The [Apache license](LICENSE) and [notice](NOTICE) apply to this directory. The original data restrictions still apply. Replay gives no training or publication permission.

## Run the 39 test modules offline

Use Python 3.15 on Linux or WSL. From this repository's root, point `factory` at a local full clone with the pinned commit. The commands create a separate temporary checkout and copy this repository's Python code over the historical version. Local edits to the Python files are included.

```sh
set -eu
factory=../synthetic-factory
work=$(mktemp -d)
git clone --quiet --no-hardlinks --no-checkout "$factory" "$work/replay"
git -C "$work/replay" checkout --quiet --detach 94f7a20a1a437fe615a89a53b3aed39b3e8902cc
cp -R factory/pipelines factory/tests "$work/replay/"
(
    cd "$work/replay"
    PYTHONPATH=.:tests python3.15 -B -m unittest -q -b test_cei test_cei_catalog_branches test_cei_cli_branches \
        test_cei_plant_indices test_cei_public_branches test_csv \
        test_csv_catalog_validation test_csv_close_errors test_csv_metadata_contract \
        test_csv_mill_branches test_csv_output_transaction test_csv_parent_binding \
        test_csv_publication_boundaries test_csv_regressions test_csv_review_boundaries \
        test_csv_serialization_boundaries test_csv_source_boundaries test_csv_stage_integrity \
        test_db_catalog test_db_cli test_db_cli_loop \
        test_db_episode_serialization test_db_refusals test_dbm \
        test_dbm_cli_branches test_dpr test_gql \
        test_ntp test_ntp_ast_helpers test_ntp_catalog_refusals \
        test_search test_search_catalog_ast test_search_catalog_bind \
        test_sir test_sir_branches test_sir_catalog_integrity \
        test_sir_import_identity test_sir_review_regressions test_sir_source_syntax
)
```

For a source-only comparison, run `git -C "$work/replay" diff --exit-code -- pipelines tests` after the first import. Optional archive checks need Factory's `origin/legacy-mill-lane` or local AST fixtures. Never run historical publisher scripts. Use [Factory's domain assembly command](https://github.com/rmems/synthetic-factory/blob/main/docs/domain-sources.md) to test the current integration against the other repositories.
