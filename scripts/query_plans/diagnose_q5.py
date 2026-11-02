"""Diagnostics for the Q5 analysis: cost of each stage, measured with separate
diagnostic queries over the same data. The benchmark query itself is not changed.

Postgres: median EXPLAIN ANALYZE execution time of 3 runs after 1 warm-up.
Neo4j: median wall time of 3 runs after 1 warm-up.
Run from the repo root (prints to the screen; this saves the recorded output):
    .venv/Scripts/python.exe scripts/query_plans/diagnose_q5.py > results/query_plan_analysis/outputs/diagnostics/diagnose_q5_output.txt
"""
import re
import statistics
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "benchmarks"))
import run_benchmark as rb  # noqa: E402
import psycopg  # noqa: E402
from neo4j import GraphDatabase  # noqa: E402

PG = f"host=127.0.0.1 port=5433 dbname=financial_network_full user=research password={rb.PG_PASSWORD}"
NOT_SELF = "(from_bank, from_account) <> (to_bank, to_account)"
PG_TESTS = [
    ("A. benchmark Q5 (unchanged)", rb.QUERIES["q5_top_fan_out"]["sql"], {}),
    ("B. scan + filter only: count(*)", f"SELECT count(*) FROM transactions WHERE {NOT_SELF}", {}),
    ("C. group by sender, count(*) (no DISTINCT)",
     f"SELECT from_bank, from_account, count(*) n FROM transactions WHERE {NOT_SELF} "
     "GROUP BY 1, 2 ORDER BY n DESC LIMIT 10", {}),
    ("D. Q5 with count(DISTINCT) keys in COLLATE \"C\"",
     f"SELECT from_bank, from_account, count(DISTINCT (to_bank COLLATE \"C\", to_account COLLATE \"C\")) n "
     f"FROM transactions WHERE {NOT_SELF} GROUP BY 1, 2 ORDER BY n DESC LIMIT 10", {}),
    ("E. distinct pairs (Unique on index order), then group",
     f"SELECT from_bank, from_account, count(*) n FROM (SELECT DISTINCT from_bank, from_account, to_bank, to_account "
     f"FROM transactions WHERE {NOT_SELF}) p GROUP BY 1, 2 ORDER BY n DESC LIMIT 10",
     {}),
]
NEO_TESTS = [
    ("A. benchmark Q5 (unchanged)", rb.QUERIES["q5_top_fan_out"]["cypher"]),
    ("B. expand + filter only: count(*)", "MATCH (a:Account)-[:TRANSFER]->(b) WHERE a <> b RETURN count(*)"),
    ("C. group by sender, count(*) (no DISTINCT)",
     "MATCH (a:Account)-[:TRANSFER]->(b) WHERE a <> b WITH a, count(*) AS n "
     "ORDER BY n DESC LIMIT 10 RETURN a.account_key, n"),
]

with psycopg.connect(PG, autocommit=True) as pg:
    print("Postgres")
    for label, sql, settings in PG_TESTS:
        for k, v in settings.items():
            pg.execute(f"SET {k} = '{v}'")
        ts, plan = [], ""
        for _ in range(4):
            plan = "\n".join(r[0] for r in pg.execute("EXPLAIN (ANALYZE) " + sql))
            ts.append(float(re.search(r"Execution Time: ([\d.]+)", plan).group(1)))
        pg.execute("RESET ALL")
        ops = sorted(set(re.findall(r"(HashAggregate|GroupAggregate|Incremental Sort|Sort|Unique|Gather|Index Only Scan|Seq Scan)", plan)))
        print(f"  {label:48} {statistics.median(ts[1:]):8.0f} ms   {ops}")

with GraphDatabase.driver("bolt://127.0.0.1:7688", auth=rb.NEO4J_AUTH) as d, d.session(database="neo4j") as s:
    print("Neo4j")
    for label, cy in NEO_TESTS:
        ts = []
        for _ in range(4):
            t = time.perf_counter()
            s.run(cy).consume()
            ts.append((time.perf_counter() - t) * 1000)
        print(f"  {label:48} {statistics.median(ts[1:]):8.0f} ms")
