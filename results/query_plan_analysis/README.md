# Query plan analysis (full 5M dataset)

Why each benchmark query is faster in one engine, from Postgres `EXPLAIN (ANALYZE, BUFFERS)` and Neo4j `PROFILE`. The queries analysed are the unchanged ones from `benchmarks/run_benchmark.py`.

| Write-up | Question | Main finding |
|---|---|---|
| [`q4.md`](reports/q4.md) | Q4 (3-account cycles): why Postgres takes 2.4 ms against Neo4j's 144 ms | Postgres starts from the hub's incoming transfers; Neo4j expands outgoing transfers first |
| [`q2_q3.md`](reports/q2_q3.md) | Q2/Q3 (reach in 2 and 3 hops): Neo4j's about 6× lead on hubs | Mostly Postgres's sort-based de-duplication; on Q3, also extra re-expansion |
| [`q5.md`](reports/q5.md) | Q5 (top 10 by distinct receivers): Neo4j's 2.2× lead | Postgres's `count(DISTINCT ROW(...))` sort; Postgres reads the data faster |
| [`neo4j_q4_optimization/`](neo4j_q4_optimization/README.md) | Can Neo4j's Q4 plan be steered? | Yes: `USING JOIN ON b` reverses the direction, and hub times fall to 2.4–4 ms |

## Q1 (outgoing transfers): benchmarked, not plan-analysed

No Q1 plans were captured, so this section reports measurements and an untested explanation. It contains no plan evidence.

| Q1 median (ms) | Postgres | Neo4j |
|---|---:|---:|
| Random accounts ([`default_plan`](../full_5m/default_plan/README.md) / [`custom_plan`](../full_5m/custom_plan/README.md)) | 0.59 / 1.10 | 3.79 / 4.09 |
| Hub accounts (`default_plan` / `custom_plan`) | 9.96 / 9.36 | 24.7 / 26.1 |

- **Random accounts (measured):** Neo4j is about 3 ms slower. That matches its fixed per-query driver overhead, which shows on every query for small accounts (see [`baseline_100k`](../baseline_100k/README.md)). Nothing here is specific to Q1.
- **Plan caching (measured):** hub times barely differ between the default and account-specific Postgres plans. So Q1 has none of the plan-caching effect seen on Q4.
- **Hub accounts (hypothesis, no plans captured):** Postgres is 2.5–2.8× faster. A likely cause:
  - **Postgres:** walks `transactions_from_idx` and reads each matching row for `amount_paid`.
  - **Neo4j:** expands every outgoing `TRANSFER` relationship and reads its `amount_paid` property.
  - **To confirm:** capture both plans the same way `capture_q4_plans.py` does.

## Files

Raw evidence is in [`outputs/`](outputs/): Postgres plans in [`outputs/postgres/`](outputs/postgres/), Neo4j plans in [`outputs/neo4j/`](outputs/neo4j/), and diagnostic outputs in [`outputs/diagnostics/`](outputs/diagnostics/). The scripts that produce it are in [`scripts/query_plans/`](../../scripts/query_plans/).

| File in `outputs/` | Contents | Produced by `scripts/query_plans/` |
|---|---|---|
| `postgres/postgres_q4_*.txt`, `neo4j/neo4j_q4_*.txt` | Q4 plans on two hubs | `capture_q4_plans.py` |
| `postgres/postgres_q4_070_100428978_generic_plan.txt` | Q4 under Postgres's generic plan | a separate run (see `reports/q4.md`) |
| `postgres/postgres_q2_*`, `postgres/postgres_q3_*`, `neo4j/neo4j_q2_*`, `neo4j/neo4j_q3_*` | Q2/Q3 plans on two hubs | `capture_q2_q3_plans.py` |
| `diagnostics/diagnose_q2_q3_output.txt` | Q2/Q3 diagnostics | `diagnose_q2_q3.py` |
| `postgres/postgres_q5.txt`, `neo4j/neo4j_q5.txt` | Q5 plans | `capture_q5_plans.py` |
| `diagnostics/diagnose_q5_output.txt` | Q5 stage costs | `diagnose_q5.py` |

The Q4 hint experiment's outputs are in `neo4j_q4_optimization/`, produced by `neo4j_q4_hint_experiment.py`.

Run every script from the repo root, for example `.venv/Scripts/python.exe scripts/query_plans/capture_q4_plans.py`, with `postgres` and `neo4j-full` up. Each script's header gives its exact command. Hub `070:100428978` is the representative hub and `070:100428660` the biggest.
