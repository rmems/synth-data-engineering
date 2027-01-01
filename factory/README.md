# Python packages from Synthetic Factory

This directory owns `cei`, `csv_mill`, `db`, `dbm`, `dpr`, `gql`, `ntp`, `search`, `sir` for tabular ingestion, database migration, pipeline repair, query performance, notebooks and search indexing. The shared runtime, catalogs, schemas and test helpers live in [Synthetic Factory](https://github.com/rmems/synthetic-factory). Use the assembly command below to import the packages with their original paths.

## Test local changes

Run from the root of this repository on Linux or WSL with Git and Python 3.15. Point `factory` at a local Factory checkout containing [the assembly command](https://github.com/rmems/synthetic-factory/blob/37aaf255e2235ef93d322c29f95c059fe5f10555/scripts/assemble_domains.py) from [Factory #581](https://github.com/rmems/synthetic-factory/pull/581). The command runs offline.

```sh
set -eu
factory=../synthetic-factory
work=$(mktemp -d)
python3.15 "$factory/scripts/assemble_domains.py" --only synth-data-engineering --working-tree "$PWD" --out "$work/replay" --test
```

Run Python imports and CLIs from `$work/replay`. Edit files here under `factory/pipelines` and `factory/tests`, then create a fresh checkout to rerun. The assembler checks for missing and extra Python files before it runs tests. It prints the digest of your working files. Use only trusted edits.

## Check the original import

The initial 113 Python files matched [Factory 94f7a20a](https://github.com/rmems/synthetic-factory/tree/94f7a20a1a437fe615a89a53b3aed39b3e8902cc) byte for byte. The digest of their paths and contents was `935c285d774c4efe06556416153391bf51b74f208c0314b9bf45992c8bfad1fe`. For the pinned test, replace `--working-tree "$PWD"` with `--repos ..` when this clone is named `synth-data-engineering` and contains the locked Git commit. The pinned run reads committed files and verifies their digest.

If your Factory clone has `origin/legacy-mill-lane`, the assembler copies that ref for historical checks. The [replay guide](https://github.com/rmems/synthetic-factory/blob/37aaf255e2235ef93d322c29f95c059fe5f10555/docs/domain-sources.md) explains the optional AST fixtures. The [license](LICENSE) and [notice](NOTICE) apply here. Catalog restrictions remain in force. Replay grants no training or publication rights.
