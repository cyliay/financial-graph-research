# Full dataset, account-specific Postgres plans

Re-run of `results/full_5m/default_plan` on 2026-11-02 with one change: the Postgres connection sets `plan_cache_mode = force_custom_plan` (through the `PG_DSN` options). Postgres then plans each query for the actual start account, instead of switching to one generic plan after 5 runs.

Everything else is identical to `default_plan`:

- Benchmark script and SQL and Cypher queries (byte-identical to the baseline copy)
- The 25 start accounts (`start_accounts.csv` matches)
- Run counts: 10 timed runs and 3 warm-ups per account, 20 timed runs for Q5
- Databases and Neo4j settings

Both engines returned identical results on every query and every account. Files follow the `default_plan` layout.

## Results (median ms)

| Query | Group | Postgres | Neo4j | Postgres in `default_plan` (generic plan) |
|---|---|---:|---:|---:|
| Q1: outgoing transfers | random | 1.10 | 4.09 | 0.59 |
| | hub | 9.36 | 26.1 | 9.96 |
| Q2: reach ≤2 hops | random | 1.05 | 3.82 | 0.63 |
| | hub | 88.5 | 15.1 | 84.8 |
| Q3: reach ≤3 hops | random | 1.20 | 3.06 | 0.69 |
| | hub | 138 | 24.7 | 149 |
| Q4: 3-account cycles | random | 1.73 | 2.87 | 0.83 |
| | hub | **2.43** | 144 | **1,517** |
| Q5: top 10 by distinct receivers | whole graph | 5,172 | 2,179 | 4,865 |

## What this shows

- **Q4 on hubs was a planner effect.** With account-specific plans, Postgres takes 2.4 ms against Neo4j's 144 ms (p95 5.9 ms, down from 12,686 ms). All five hubs have 0 cycles. [`../../query_plan_analysis/reports/q4.md`](../../query_plan_analysis/reports/q4.md) explains why from the execution plans: the account-specific plan starts from the hub's few incoming transfers and stops early.
- **Q2 and Q3 on hubs didn't change.** Neo4j stays about 6× faster on multi-hop reach from hubs.
- **Random accounts cost Postgres about 0.5 ms more per query.** Postgres now plans every execution, which takes about as long as the query itself. Postgres still beats Neo4j on random accounts, by a smaller margin.
- **Q5 didn't change:** Neo4j is 2.4× faster.

## Run-to-run noise

The setting doesn't affect Neo4j, yet its Q4 hub median moved from 225 to 144 ms between the two runs. Its other medians moved by up to about 15%. Treat differences of that size between runs as noise.

## Which run to use

Each run favours Postgres in a different place:

- **This run (account-specific plans)** shows what each query costs on its own.
- **`default_plan` (default settings)** shows what an application using psycopg's defaults would actually see.

For hub queries, use this run. For random accounts, the 0.5 ms planning cost is part of the result either way, so note it when comparing.

The caveats from `default_plan` still apply: 5 hubs, two of them much bigger than the rest; a 1 GB page cache against a 1.3 GB store; one machine with one client.
