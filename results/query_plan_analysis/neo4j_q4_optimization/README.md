# Steering Neo4j's Q4 plan: start from incoming transfers

Experiment on the full 5M dataset (`financial-neo4j-full`, Neo4j 5.26.32 Community, slotted runtime). Benchmark queries, schema, indexes and results were not changed. The variants below exist only in `scripts/query_plans/neo4j_q4_hint_experiment.py`.

## Summary

- **Yes, Neo4j's Q4 plan can be steered, and direction is what matters.** Adding `USING JOIN ON b` to the unchanged Q4 pattern makes Neo4j walk two hops backward from the start account, and only one hop forward. On the five benchmark hubs, its median drops from 125–1,717 ms to **2.4–4.0 ms**, which is roughly Neo4j's fixed per-query overhead. The same plan comes from writing the pattern backwards with no hint.
- **The plans have the same kinds of operators.** Only the join point and which side gets expanded changed, so the speed-up comes from the traversal direction.
- **Results are identical:** all four variants match the original on 775 accounts. 748 of those have at least one cycle (up to 28), and the original's counts also match Postgres.
- **Non-hub accounts don't change:** cycle accounts, receive-heavy accounts and random accounts all stay within noise of the original (about 3–5 ms).

## Variants

All variants return `count(DISTINCT b.account_key + '|' + c.account_key)` and keep the original's three `WHERE` inequalities.

| Variant | Change from the original |
|---|---|
| `original` | none, as read from `benchmarks/run_benchmark.py` |
| `hint_join_on_b` | adds `USING JOIN ON b` after the unchanged `MATCH` |
| `reversed_pattern` | the same pattern written right-to-left, `(a)<-(c)<-(b)<-(a)`, no hint |
| `staged_backward` | three `MATCH` clauses in backward order, separated by a plain `WITH a, b, c` |
| `staged_backward_distinct` | the same, with `WITH DISTINCT` between stages |

**Why splitting into stages keeps the meaning:** a single `MATCH` requires its three relationships to be different, and split `MATCH` clauses don't enforce that. Here it doesn't matter. The `WHERE` clauses make `a`, `b` and `c` different accounts, so the relationships a→b, b→c and c→a always connect different pairs and can't be the same relationship. The correctness check below confirms this on real data.

**Options checked:** Neo4j 5's planner hints are `USING INDEX`, `USING SCAN` and `USING JOIN ON`. This experiment used the join hint, which Community accepted and followed. Runtime choices other than slotted (pipelined, parallel) are Enterprise-only and weren't tested.

## Did the direction change? (PROFILE, representative hub `070:100428978`)

**`original` (2 hops forward, 1 back):**

```
NodeHashJoin (a, c)
├ (a)<-[:TRANSFER]-(c)                     rows 150
└ (a)-[:TRANSFER]->(b)                     rows 20,497
  → (b)-[:TRANSFER]->(c)                   rows 349,304   dbHits 725,112
total dbHits 745,767
```

**`hint_join_on_b` (2 hops back, 1 forward):**

```
NodeHashJoin (a, b)
├ (a)-[:TRANSFER]->(b)                     rows 1         dbHits 4
└ (a)<-[:TRANSFER]-(c)                     rows 150
  → (c)<-[:TRANSFER]-(b)                   rows 0         dbHits 452
total dbHits 612
```

- **Direction:** with the hint, the two-hop side starts from the hub's 150 incoming transfers. None of those 75 senders ever receives money, so it ends with 0 rows, the same early stop that made Postgres fast (see [`../reports/q4.md`](../reports/q4.md)).
- **Outgoing side:** reads only 1 row (4 db hits). The 20,497 outgoing transfers are never read.
- **Operators:** the same types in the same structure as the original: index seek, three `Expand(All)`, `Filter`s, one `NodeHashJoin`, `EagerAggregation`.
- **Pattern written backwards:** `reversed_pattern` produces exactly this plan, with identical db hits on every profiled account.

| PROFILE | `original` | `hint_join_on_b` / `reversed_pattern` | `staged_backward` | `staged_backward_distinct` |
|---|---:|---:|---:|---:|
| `070:100428978` dbHits / largest intermediate | 745,767 / 349,304 | 612 / 150 | 745,767 / 349,304 | 380 / 150 |
| `070:100428660` (biggest hub) | 6,317,116 / 3,055,671 | 4,416 / 1,084 | 6,317,116 / 3,055,671 | 2,761 / 1,084 |
| `0222:811D80C30` (28 cycles) | 825 / 525 | 1,176 / 492 | 825 / 525 | 2,083 / 391 |
| `0040836:80F47A310` (receive-heavy) | 12 / 2 | 6 / 2 | 12 / 2 | 845 / 183 |

**Plain stages don't steer the planner.** `staged_backward` gets a plan identical to the original: same operators, same join on `(a, c)`, same db hits. A plain `WITH a, b, c` doesn't stop the planner from reordering the pattern. Adding `DISTINCT` does fix the order, giving a fully backward plan with `Distinct` and a final `Expand(Into)`. That variant changes more than direction, though, so it isn't the clean test.

## Correctness

| Accounts checked | With cycles | Mismatches |
|---:|---:|---:|
| 775 (5 hubs, 20 random, 2 receive-heavy, all 748 cycle accounts) | 748 (1–28 cycles) | **0** |

- **Variants vs original:** every variant equals the original on every account.
- **Original vs Postgres:** the original's count also equals an independent Postgres count over distinct account pairs (`correctness.json`).

## Timings (median of 10 runs after 3 warm-ups, ms)

| Account | original | hint_join_on_b | reversed_pattern | staged_backward | staged_backward_distinct |
|---|---:|---:|---:|---:|---:|
| hub `070:100428978` (representative) | 155.3 | **2.43** | 2.38 | 143.9 | 2.49 |
| hub `070:100428660` (biggest) | 1,717.4 | **4.01** | 3.91 | 1,551.8 | 3.39 |
| hub `070:1004286A8` | 961.0 | **2.83** | 2.82 | 862.1 | 3.07 |
| hub `070:1004286F0` | 155.9 | **2.91** | 2.63 | 133.7 | 2.30 |
| hub `070:1004289C0` | 124.8 | **2.36** | 2.31 | 106.6 | 4.25 |
| cycle accounts (5, pooled) | 4.81 | 4.41 | 4.34 | 4.63 | 4.79 |
| receive-heavy (2, pooled) | 4.21 | 4.56 | 3.88 | 3.87 | 4.57 |
| random benchmark accounts (20, pooled) | 2.72 | 2.78 | 2.70 | 2.62 | 2.69 |

- **Floor:** steered hub times are at Neo4j's per-query floor. A bare `RETURN 1` takes about 2.3 ms through the driver, as measured in the baseline.
- **Comparison with Postgres:** these are now in the same range as Postgres with account-specific plans, 2.0–5.9 ms per hub (`results/full_5m/custom_plan`). These runs weren't interleaved, so they aren't a head-to-head result.
- **Noise:** non-hub differences of ±1 ms between variants are run-to-run noise. Each variant runs as separate query text, with its own cached plan.

## Direction or other operators? (confirmed)

1. **The speed-up is from direction.**
   - `hint_join_on_b` changes only the join variable.
   - `reversed_pattern` changes only the written order.
   - Both produce plans with the original's operator types and structure, and both cut hub db hits by about 1,200–1,400×.
2. **The same operators with the original's direction are just as slow.** `staged_backward` ended up with the original plan, and its timings match the original's (within about 10%).
3. **Removing duplicates isn't needed for the speed-up.** `staged_backward_distinct` adds `Distinct` and `Expand(Into)`. It is no faster on hubs than the hint version, and does more work on small accounts (845 vs 6 db hits on the receive-heavy account).

## Hypotheses (not tested)

- **Why the outgoing side stopped after 1 row:** the hash join appears to stop reading the outgoing side once the backward side turns out empty. That fits the 1-row, 4-db-hit count, but Neo4j's join implementation wasn't checked.
- **The hint is a fixed choice, not one adapted to each account.** It helps whenever the start account's incoming side is small and its senders receive few transfers, as for every hub here. An account with heavy two-hop incoming traffic and few outgoing transfers would be slower with the hint. The two most receive-heavy non-hub accounts here (157 and 135 incoming transfers) show no slowdown, but the data has no account that tests the opposite extreme.
- **Why Neo4j picks forward on its own:** it estimates about 9.9 rows for every first hop and 87.5 for the second, in both directions, with nothing tied to the start node's own degree. So it has no reason to prefer the backward walk.

## Files

| File | Contents |
|---|---|
| `scripts/query_plans/neo4j_q4_hint_experiment.py` (repo root) | Variant definitions, PROFILE capture, correctness check and timing; writes the files below |
| `experiment_output.txt` | Console output of the run |
| `plans/*.txt` | PROFILE of each variant on 4 accounts |
| `correctness.json` | Accounts checked, variants, mismatches (empty) |
| `timings.csv` | Every timed run (variant × account × 10) |
