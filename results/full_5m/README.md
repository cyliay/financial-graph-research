# Full dataset benchmark (5,078,345 transactions)

Before benchmarking, [`import_validation/`](import_validation/README.md) checks that both databases hold the same 5,078,345 transactions as the CSV.

Then come two runs of the same benchmark. Queries, start accounts, run counts, databases and Neo4j settings are identical. Only Postgres plan caching differs.

| Run | Postgres `plan_cache_mode` | What Postgres does |
|---|---|---|
| [`default_plan/`](default_plan/README.md) | `auto` (default) | After 5 runs of a query on one connection, psycopg prepares it, and Postgres may reuse one generic plan for every account |
| [`custom_plan/`](custom_plan/README.md) | `force_custom_plan` | Plans each call for the actual start account |

The main effect is on Q4 on hub accounts. It takes 1,517 ms under the generic plan and 2.43 ms with account-specific plans, against Neo4j's 144 ms. Random accounts are slightly slower with account-specific plans, because every call is planned. Q2, Q3 and Q5 barely change. [`../query_plan_analysis/reports/q4.md`](../query_plan_analysis/reports/q4.md) explains why.
