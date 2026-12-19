# financial-graph-research

Postgres vs Neo4j on graph-style queries over financial transactions. The data is the IBM AML dataset (`HI-Small_Trans.csv`, 5,078,345 transactions), benchmarked on a 100k-row sample and on the full file.

## Findings

| Question | Answer | Details |
|---|---|---|
| Is a 100k sample meaningful? | No. Traversals do almost no work, and Neo4j's time is mostly driver overhead. | [`results/baseline_100k/`](results/baseline_100k/README.md), [`results/topology/`](results/topology/topology_report.md) |
| Full dataset, default settings | Postgres wins every random-account query and Q1 on hubs; Neo4j wins Q2–Q4 on hubs and Q5. Postgres's Q4 hub time is inflated by its generic plan. | [`results/full_5m/default_plan/`](results/full_5m/default_plan/README.md) |
| Full dataset, account-specific Postgres plans | Postgres Q4 on hubs falls from 1,517 to 2.4 ms. Random accounts cost Postgres about 0.5 ms more for planning; Q2, Q3 and Q5 barely change. | [`results/full_5m/custom_plan/`](results/full_5m/custom_plan/README.md) |
| Why each engine wins where it does | Planner choices (walking direction, de-duplication method, distinct counting), not raw traversal speed | [`results/query_plan_analysis/`](results/query_plan_analysis/README.md) |
| Can Neo4j's Q4 gap be closed? | Yes. Steering Neo4j to walk backward from the hub (`USING JOIN ON b`) cuts its Q4 hub times from 125–1,717 ms to 2.4–4.0 ms, the same range as Postgres | [`results/query_plan_analysis/neo4j_q4_optimization/`](results/query_plan_analysis/neo4j_q4_optimization/README.md) |

## Layout

| | Folder | Contents |
|---|---|---|
| **PostgreSQL** | [`postgres/`](postgres/) | [`baseline_100k/`](postgres/baseline_100k/): schema, indexes, load. [`full_5m/`](postgres/full_5m/): schema, load and `run_import.sh`, which reuses the 100k `02_create_indexes.sql` |
| **Neo4j** | [`neo4j/`](neo4j/) | [`baseline_100k/`](neo4j/baseline_100k/): account and transfer loads, which also create the uniqueness constraints. [`full_5m/`](neo4j/full_5m/): the same for the full dataset |
| **Shared** | [`benchmarks/`](benchmarks/) | `run_benchmark.py`: the five benchmarked queries, each as a SQL/Cypher pair, and the timing harness |
| | [`scripts/`](scripts/) | Data preparation, topology analysis, import validation, charts. `query_plans/`: plan capture, diagnostics, the Neo4j Q4 hint experiment |
| | [`results/`](results/) | All benchmark results and analyses (below) |
| | `compose.yaml` | Postgres 18, Neo4j 5.26 (100k) and `neo4j-full` (full dataset, `full` profile) |
| | `data/` | Datasets (git-ignored) |

```
results/
  topology/             How much graph structure each sample size has
  baseline_100k/        Benchmark on the first 100k rows
  full_5m/              Full dataset: import validation, then two benchmark runs differing only in Postgres plan caching:
    import_validation/  import times and checks that both databases match the CSV
    default_plan/       default settings (Postgres may switch to one generic plan)
    custom_plan/        account-specific Postgres plans (plan_cache_mode = force_custom_plan)
  query_plan_analysis/  Execution-plan findings for Q2–Q5; raw plans in outputs/postgres/ and outputs/neo4j/
```

Each run folder (for example `results/baseline_100k/` or `results/full_5m/custom_plan/`) holds its own README, settings (`config.json`), start accounts, raw timings, summary, and a copy of the benchmark script as run.

## Reproduce

All commands run from the repo root. The shell examples are Git Bash on Windows.

0. **Setup:**
   - **Python:** the runs used Python 3.14.7. Create the environment and install the pinned packages: psycopg, the neo4j driver, and matplotlib, which is used only for the charts.
     ```
     python -m venv .venv
     .venv/Scripts/python.exe -m pip install -r requirements.txt
     ```
   - **Credentials:** copy `.env.example` to `.env` and set the two passwords. Neo4j needs at least 8 characters.
1. **Data:** put `HI-Small_Trans.csv` (IBM AML dataset) in `data/`, then build the inputs:
   ```
   .venv/Scripts/python.exe scripts/prepare_data.py        # data/transactions_100k.csv
   .venv/Scripts/python.exe scripts/prepare_full_data.py   # data/transactions_full.csv
   ```
2. **Databases:** start them with `docker compose up -d`. For the full dataset, also run `docker compose --profile full up -d neo4j-full`.
3. **Load the 100k sample:**
   - **Postgres:** run `postgres/baseline_100k/01`–`03` in order.
   - **Neo4j:** run `neo4j/baseline_100k/01`–`02`.

   Each file's header has the exact command.
4. **Load the full dataset:**
   - **Postgres:** run `bash postgres/full_5m/run_import.sh`. It creates the separate database `financial_network_full`.
   - **Neo4j:** run `neo4j/full_5m/01`–`02` against `financial-neo4j-full`.
   - **Check:** run `scripts/validate_full_import.py`.
5. **Benchmark:** run `.venv/Scripts/python.exe benchmarks/run_benchmark.py`.
   - **100k:** this is the default, with no settings needed.
   - **Full dataset:** set `PG_DSN` (with `dbname=financial_network_full`) and `NEO4J_URI=bolt://127.0.0.1:7688`. The exact commands are in each run's `config.json`.
   - **Output:** goes to `results/summary_*.csv` and `results/raw/`. Both are git-ignored until you file them into a `results/<run>/` folder.

## Notes

- **Credentials:** database passwords live in `.env`, which is git-ignored. `compose.yaml` and the Python scripts read them from there, and `.env.example` lists the variables. The databases only listen on `127.0.0.1`. In the saved run records (each run folder's `run_benchmark.py` and `config.json`), the password is replaced by `<POSTGRES_PASSWORD>` or `<NEO4J_PASSWORD>`. Otherwise they are as run. The live `benchmarks/run_benchmark.py` reads the passwords from `.env` instead of having them written in.
- **Old paths in run records:** the saved run records name the folders as they were when the runs were made. `sql/` is now `postgres/baseline_100k/`, `sql/full/` is now `postgres/full_5m/`, `cypher/` is now `neo4j/baseline_100k/`, `cypher/full/` is now `neo4j/full_5m/`, `results/full_5m/` is now `results/full_5m/default_plan/`, `results/full_5m_custom_plan/` is now `results/full_5m/custom_plan/`, and `results/full_import/` is now `results/full_5m/import_validation/`.
- **Memory:** both Neo4j containers and Postgres together use about 4.5 GB. Stop `financial-neo4j` when working with the full dataset.
- **Schema difference:** the full-dataset schema stores amounts as `NUMERIC(20,6)`, while the 100k schema uses `NUMERIC(18,2)`. The full schema keeps Bitcoin amounts exact; see `results/full_5m/import_validation/`.
