# Full dataset import: 5,078,345 transactions

Imported 2026-11-02 into Postgres and Neo4j, isolated from the 100k baseline. All validation checks pass (`validation.json`). The benchmarks run on this data are in [`../default_plan/`](../default_plan/README.md) and [`../custom_plan/`](../custom_plan/README.md).

## Where the data lives

| | 100k baseline (unchanged) | Full dataset |
|---|---|---|
| Postgres | database `financial_network` | database `financial_network_full`, same container |
| Neo4j | `financial-neo4j`, volume `neo4j_data`, bolt `7687` | `financial-neo4j-full`, volume `neo4j_full_data`, bolt `7688`, browser `7475` |

`neo4j-full` is behind a compose profile, so `docker compose up` still starts only the baseline services. Start it with `docker compose --profile full up -d neo4j-full`. It uses the same image and memory settings as the baseline Neo4j: 2 GB heap, 1 GB page cache, 4 GB container limit.

To point the unchanged benchmark at the full data later, set `PG_DSN` (`dbname=financial_network_full`) and `NEO4J_URI=bolt://127.0.0.1:7688`.

## How it was built

| Step | Script | Result |
|---|---|---|
| Prepare CSV | `scripts/prepare_full_data.py` runs the unchanged `prepare_data.py` with no row limit | `data/transactions_full.csv`, 5,078,345 rows, sha256 `427d6bed…f97481`. Its first 100,000 rows are byte-identical to `transactions_100k.csv`. |
| Postgres | `bash postgres/full_5m/run_import.sh` | 1 min 51 s, 882 MB |
| Neo4j accounts | `neo4j/full_5m/01_load_accounts.cypher` | 2 min 32 s |
| Neo4j transfers | `neo4j/full_5m/02_load_transfers.cypher` | 9 min 11 s; store 1.3 GB, transaction logs 2.1 GB |

- **Postgres:** schema, `COPY` and indexes run as one transaction, so a failure leaves nothing behind. The CSV streams in through `psql`'s stdin, with no copy inside the container. Indexes come from the unchanged `postgres/baseline_100k/02_create_indexes.sql`, built after the load.
- **Neo4j:** the scripts are copies of the 100k ones. Only the filename, container name and expected counts changed. Batches commit every 10,000 rows. The two uniqueness constraints plus `MERGE` mean a re-run after a failure completes the load without duplicates.

## One schema difference from the baseline

In the full database, `amount_received` and `amount_paid` are `NUMERIC(20,6)` instead of `NUMERIC(18,2)` (`postgres/full_5m/01_create_schema.sql`). Bitcoin amounts have 6 decimals. With `(18,2)`, Postgres would round them while Neo4j keeps them, and the two engines would hold different values. 145,670 `amount_paid` values have more than 2 decimals and are now stored exactly. The baseline schema and data are unchanged.

## Validation

Expected values are computed from the CSV, independently of both databases.

| Check | Expected | Postgres | Neo4j |
|---|---:|---:|---:|
| Transactions | 5,078,345 | ✓ | ✓ |
| Unique transaction IDs (1 to 5,078,345) | 5,078,345 | ✓ | ✓ |
| Accounts (`bank:account`) | 515,088 | ✓ | ✓ |
| Self-transfers | 591,212 | ✓ | ✓ |
| Laundering transactions | 5,177 | ✓ | ✓ |
| Sum of `amount_paid` | 22,899,645,860,702.71 | exact | within 1e-12 ¹ |
| Sum of `amount_received` | 30,412,817,094,323.87 | exact | within 1e-12 ¹ |

Also checked:

- **1,000 random transactions** compared field by field across the two engines (accounts, time, amounts, currencies, format, laundering flag): 0 mismatches.
- **Neo4j:** no account without a transfer; only the `Account` label and the `TRANSFER` type; both uniqueness constraints present.
- **Postgres:** primary key plus both traversal indexes present.
- **100k baseline:** Postgres still has 100,000 rows; Neo4j still has 81,352 accounts and 100,000 transfers.

¹ Neo4j's totals are about 4 lower out of 2.3 × 10¹³. The stored values are correct: their exact sum matches the CSV. Neo4j adds 5 million 64-bit floats one at a time, and a plain Python float sum gives the identical number. The benchmark compares per-account sums rounded to 2 decimals, which stay far below this error range.

## Before benchmarking

- **Disk:** C: has about 3 GB free after the import. Neo4j caps its transaction logs at 2 GB (`2 days 2G`), so they won't keep growing. Still, benchmark output and any re-import need headroom.
- **Memory:** with both Neo4j containers and Postgres up, the project uses about 4.5 GB of the 8 GB Docker has. Stop `financial-neo4j` while benchmarking the full data.
- **Page cache:** the full Neo4j store is 1.3 GB, against a 1 GB page cache. `results/topology/topology_report.md` recommends about 2 GB for a fair benchmark. This is a decision to make before benchmarking.
- **Start accounts and parallel transfers:** `results/topology/topology_report.md` also recommends picking start accounts by reach and handling parallel `TRANSFER` relationships. Neither was changed here.
