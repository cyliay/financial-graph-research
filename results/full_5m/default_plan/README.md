# Full dataset: 5.08M transactions, Postgres vs Neo4j

> **See also `results/full_5m/custom_plan/`:** the same run with account-specific Postgres plans. It removes the Q4 hub effect described below (1,517 ms → 2.43 ms).

Run on 2026-11-02 with the unchanged benchmark script, queries and start-account selection from `baseline_100k`, pointed at the full databases (see `results/full_5m/import_validation/`). Both engines returned identical results on every query and every account.

## Files

| File | Contents |
|---|---|
| `summary.csv` | Median, p95 and mean time per query, start group and engine, plus a result-mismatch count |
| `timings_raw.csv` | Every timed run (2,040 rows) |
| `start_accounts.csv` | The 20 random and 5 hub start accounts used |
| `config.json` | Run settings, versions, memory limits, dataset checksum |
| `run_benchmark.py` | Copy of the benchmark script as run (identical to the baseline copy) |

## Results (median ms)

| Query | Group | Postgres | Neo4j | Baseline 100k (PG / Neo4j) |
|---|---|---:|---:|---:|
| Q1: outgoing transfers | random | 0.59 | 3.79 | 0.82 / 3.30 |
| | hub | 9.96 | 24.7 | 0.71 / 2.97 |
| Q2: reach ≤2 hops | random | 0.63 | 3.39 | 0.68 / 3.25 |
| | hub | 84.8 | 15.2 | 1.21 / 3.68 |
| Q3: reach ≤3 hops | random | 0.69 | 3.24 | 1.03 / 4.47 |
| | hub | 149 | 25.6 | 1.83 / 5.47 |
| Q4: 3-account cycles | random | 0.83 | 3.03 | 1.38 / 4.59 |
| | hub | 1,517 ² | 225 | 0.96 / 3.05 |
| Q5: top 10 by distinct receivers | whole graph | 4,865 | 2,205 | 40.7 / 59.6 |

## What changed from the baseline

- **Random start accounts still do almost no work.** Their medians barely moved, and Postgres still wins by about 3 ms, which is Neo4j's per-query driver overhead.
- **Hubs now do real work.** The largest hub has 168,672 outgoing transfers and reaches 50,414 accounts within 3 hops. On the traversals (Q2, Q3) Neo4j is 5–6× faster.
- **Q5 (whole graph)** flipped: Neo4j is 2.2× faster on 5M rows, while Postgres was faster on 100k.

## Read before comparing

1. **² Postgres hub numbers include a planner side effect, worst on Q4.** psycopg prepares a statement after 5 runs of the same query, and Postgres then switches to one generic plan for all accounts. For Q4 on the biggest hub, a plan built for the account takes 6–13 ms, but the generic plan takes about 12,900 ms (tested directly). The benchmark measures the generic plan. With account-specific plans, Postgres would beat Neo4j's 225 ms on Q4 hubs by a wide margin. Q2 and Q3 hub timings match one-off runs (biggest hub: about 550 ms and 1,450 ms either way), so they are unaffected. Q1 on the biggest hub ran about 2× slower in the benchmark than once (240 vs 115 ms); the cause wasn't tested. The baseline had the same setting, but at 100k rows it made no visible difference.
2. **Hub medians are taken over only 5 accounts**, and two of them are far bigger than the rest (168k and 103k transfers, against about 20k for the others). The p95 values in `summary.csv` mostly reflect those two.
3. **Neo4j's 1 GB page cache is smaller than its 1.3 GB store.** This is the same setting as the baseline, kept for comparability. It may slow Neo4j on cold paths.
4. **Single machine, one client, warm caches.** The unrelated `mita-ai` containers were also running.
