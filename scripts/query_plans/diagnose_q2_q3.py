"""Diagnostics for the Q2/Q3 analysis (representative hub 070:100428978).

Nothing here changes the benchmark queries. It uses:
  1. the database collation,
  2. the unchanged Q2/Q3 SQL with session settings (enable_sort = off) to see how much
     of the time is sort-based de-duplication,
  3. an isolated test that sorts the same hop-2 rows under the database collation vs "C",
  4. counts of the relationships each engine must read, to compare with Neo4j dbHits.

Run from the repo root (prints to the screen; this saves the recorded output):
    .venv/Scripts/python.exe scripts/query_plans/diagnose_q2_q3.py > results/query_plan_analysis/outputs/diagnostics/diagnose_q2_q3_output.txt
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

DSN = ("host=127.0.0.1 port=5433 dbname=financial_network_full user=research "
       f"password={rb.PG_PASSWORD} options='-c plan_cache_mode=force_custom_plan'")
BANK, ACCT = "070", "100428978"


def exec_ms(pg, sql, n=7):
    ts = []
    for _ in range(n):
        plan = "\n".join(r[0] for r in pg.execute("EXPLAIN (ANALYZE) " + sql))
        ts.append(float(re.search(r"Execution Time: ([\d.]+)", plan).group(1)))
    return statistics.median(ts[2:]), plan


with psycopg.connect(DSN, autocommit=True) as pg:
    print("collation:", pg.execute("SELECT datcollate, datlocprovider FROM pg_database WHERE datname = current_database()").fetchone())
    lit = lambda q: rb.QUERIES[q]["sql"].replace("%(bank)s", f"'{BANK}'").replace("%(acct)s", f"'{ACCT}'")

    print("\n-- 2. unchanged SQL, execution time (median of 5 after 2 warm-ups)")
    for q in ("q2_reach_2_hops", "q3_reach_3_hops"):
        base, _ = exec_ms(pg, lit(q))
        pg.execute("SET enable_sort = off")
        nosort, plan = exec_ms(pg, lit(q))
        pg.execute("RESET enable_sort")
        ops = sorted(set(re.findall(r"(HashAggregate|HashSetOp|Sort|Unique|Merge Append|Append)\b", plan)))
        print(f"{q}: default {base:.1f} ms | enable_sort=off {nosort:.1f} ms  (operators then: {ops})")

    print("\n-- 3. isolated sort of the hop-2 rows (30,366 rows)")
    pg.execute(f"""CREATE TEMP TABLE hop2 AS
        WITH h1 AS (SELECT DISTINCT to_bank AS b, to_account AS a FROM transactions
                    WHERE from_bank = '{BANK}' AND from_account = '{ACCT}')
        SELECT t.to_bank, t.to_account FROM transactions t JOIN h1 ON t.from_bank = h1.b AND t.from_account = h1.a
        WHERE (t.to_bank, t.to_account) <> ('{BANK}', '{ACCT}')""")
    pg.execute("ANALYZE hop2")
    print("rows:", pg.execute("SELECT count(*) FROM hop2").fetchone()[0])
    for label, sql in (
        ("ORDER BY, database collation", "SELECT DISTINCT to_bank, to_account FROM hop2 ORDER BY 1, 2"),
        ('ORDER BY, COLLATE "C"', 'SELECT DISTINCT to_bank COLLATE "C", to_account COLLATE "C" FROM hop2 ORDER BY 1, 2'),
    ):
        pg.execute("SET enable_hashagg = off")
        ms, _ = exec_ms(pg, sql)
        pg.execute("RESET enable_hashagg")
        print(f"{label:32} sort+unique {ms:.1f} ms")

    print("\n-- 4. relationships to read (transfers out of each expanded account)")
    r = pg.execute(f"""
        WITH h1 AS (SELECT DISTINCT to_bank b, to_account a FROM transactions WHERE from_bank='{BANK}' AND from_account='{ACCT}'),
        h2 AS (SELECT DISTINCT t.to_bank b, t.to_account a FROM transactions t JOIN h1 ON t.from_bank=h1.b AND t.from_account=h1.a),
        new2 AS (SELECT * FROM h2 EXCEPT SELECT * FROM h1 EXCEPT SELECT '{BANK}', '{ACCT}'),
        deg AS (SELECT from_bank b, from_account a, count(*) n FROM transactions GROUP BY 1, 2)
        SELECT (SELECT count(*) FROM transactions WHERE from_bank='{BANK}' AND from_account='{ACCT}'),
               (SELECT count(*) FROM h1), (SELECT coalesce(sum(n),0) FROM deg JOIN h1 USING (b, a)),
               (SELECT count(*) FROM h2), (SELECT coalesce(sum(n),0) FROM deg JOIN h2 USING (b, a)),
               (SELECT count(*) FROM new2), (SELECT coalesce(sum(n),0) FROM deg JOIN new2 USING (b, a))
    """).fetchone()
    names = ["hub out-transfers", "h1 accounts", "out-transfers of h1", "h2 accounts (SQL frontier, hop 3)",
             "out-transfers of h2", "accounts first reached at hop 2 (BFS frontier, hop 3)", "out-transfers of those"]
    for n, v in zip(names, r):
        print(f"{n:55} {v:>8}")
