# Baseline: 100k transactions, Postgres vs Neo4j

Run on 2026-11-02. This is the reference point before moving to the full 5M dataset.

## Files

| File | Contents |
|---|---|
| `summary.csv` | Median, p95 and mean time per query, start group and engine, plus a result-mismatch count |
| `timings_raw.csv` | Every timed run (2,040 rows) |
| `start_accounts.csv` | The 20 random and 5 hub start accounts used |
| `config.json` | Run settings, software versions, memory limits, dataset checksum |
| `run_benchmark.py` | Copy of the benchmark script as run. It holds all five SQL and Cypher queries |
| `charts/` | Median latency chart, drawn by `scripts/plot_baseline.py` |

These live elsewhere in the repo:

- **Dataset:** `data/transactions_100k.csv`. It is git-ignored, so `config.json` records its checksum. Regenerate it with `scripts/prepare_data.py`, which takes the first 100,000 rows of `HI-Small_Trans.csv`.
- **Postgres:** run in order `postgres/baseline_100k/01_create_schema.sql`, `postgres/baseline_100k/02_create_indexes.sql`, `postgres/baseline_100k/03_load_transactions.sql`.
- **Neo4j:** run in order `neo4j/baseline_100k/01_load_accounts.cypher`, `neo4j/baseline_100k/02_load_transfers.cypher`.

Each script's header has the exact commands to run it. The original accounts and Postgres rows were loaded by hand. `01_load_accounts.cypher` and `03_load_transactions.sql` were written afterwards and checked against the loaded data: they give identical rows and the same 81,352 accounts.

## Results (median ms, random start accounts)

| Query | Postgres | Neo4j |
|---|---:|---:|
| Q1: account's outgoing transfers | 0.82 | 3.30 |
| Q2: accounts reachable in ≤2 hops | 0.68 | 3.25 |
| Q3: accounts reachable in ≤3 hops | 1.03 | 4.47 |
| Q4: 3-account cycles through account | 1.38 | 4.59 |
| Q5: top 10 accounts by distinct receivers (whole graph) | 40.7 | 59.6 |

Both engines returned identical results on every query and every account. Hub-group numbers are in `summary.csv`.

![Median query time per query, Postgres vs Neo4j](charts/median_latency.svg)

Regenerate with `.venv/Scripts/python.exe scripts/plot_baseline.py`.

## Limitations: read before comparing

- **73.6% of the transactions are self-transfers** (73,603 of 100,000, mostly `Reinvestment`). Only 16,136 distinct account-to-account pairs remain.
- **Chronological sampling bias.** The sample is the first 100k rows of the file, which covers only Sept 1, 2022, 00:00–00:29. It contains just 5 laundering transactions, and no multi-day patterns.
- **The traversal queries do almost no work.** Most random start accounts reach only 1 account within 3 hops, and none of the sampled accounts is part of a 3-account cycle. Only one "hub" (`070:100428660`, 886 receivers) reaches more than about 10 accounts. The other four hubs reach 4–11 accounts.
- **Neo4j's numbers are mostly per-query overhead.** A bare `RETURN 1` takes about 2.3 ms through the Python driver. The heaviest traversal needs about 2 ms on the server. This baseline compares round-trip costs, not graph traversal performance.
- **Single machine, warm caches, one client.** These results don't cover concurrency or cold-cache runs.

See `results/topology/topology_report.md` for why the full dataset is the meaningful next step.
