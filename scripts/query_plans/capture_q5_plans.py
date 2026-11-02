"""Capture Q5 (whole graph) plans on the full dataset.

Exact query text from benchmarks/run_benchmark.py. Same connection settings as the
custom-plan run (Q5 has no parameters, so plan_cache_mode does not matter here).
2 warm-up runs, then 5 unprofiled timed runs per engine, then EXPLAIN / PROFILE.

Run from the repo root:  .venv/Scripts/python.exe scripts/query_plans/capture_q5_plans.py
Writes to results/query_plan_analysis/outputs/postgres/ and outputs/neo4j/.
"""
import statistics
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "benchmarks"))
import run_benchmark as rb  # noqa: E402
import psycopg  # noqa: E402
from neo4j import GraphDatabase  # noqa: E402

OUT = ROOT / "results" / "query_plan_analysis" / "outputs"
PG = ("host=127.0.0.1 port=5433 dbname=financial_network_full user=research "
      f"password={rb.PG_PASSWORD} options='-c plan_cache_mode=force_custom_plan'")
NEO = "bolt://127.0.0.1:7688"
Q = rb.QUERIES["q5_top_fan_out"]
WARMUP, TIMED = 2, 5


def lines(p, depth=0, out=None):
    out = [] if out is None else out
    a = p.get("args", {})
    out.append(f"{'  ' * depth}{p['operatorType']:<34} est={a.get('EstimatedRows', 0):>12.1f} "
               f"rows={p.get('rows', 0):>9} dbHits={p.get('dbHits', 0):>9} "
               f"mem={a.get('Memory', '')!s:>10}  {a.get('Details', '')}")
    for c in p.get("children", []):
        lines(c, depth + 1, out)
    return out


def hits(p):
    return p.get("dbHits", 0) + sum(hits(c) for c in p.get("children", []))


def timed(fn):
    ts = []
    for i in range(WARMUP + TIMED):
        t = time.perf_counter()
        fn()
        ts.append((time.perf_counter() - t) * 1000)
    return statistics.median(ts[WARMUP:])


with psycopg.connect(PG, autocommit=True) as pg, \
     GraphDatabase.driver(NEO, auth=rb.NEO4J_AUTH) as drv, drv.session(database="neo4j") as neo:
    pg_res = rb.normalize(rb.run_pg(pg.cursor(), Q["sql"], {}))
    neo_res = rb.normalize(rb.run_neo(neo, Q["cypher"], {}))
    print("identical:", pg_res == neo_res)
    for a, b in zip(pg_res, neo_res):
        print(f"  {a}   {b}")
    pg_ms = timed(lambda: pg.execute(Q["sql"]).fetchall())
    neo_ms = timed(lambda: neo.run(Q["cypher"]).consume())
    print(f"unprofiled median ms: postgres {pg_ms:.0f}, neo4j {neo_ms:.0f}")
    pg_plan = "\n".join(r[0] for r in pg.execute("EXPLAIN (ANALYZE, BUFFERS, VERBOSE, SETTINGS) " + Q["sql"]))
    s = neo.run("PROFILE " + Q["cypher"]).consume()
    p = s.profile
    neo_plan = "\n".join([f"runtime={p['args'].get('runtime')} total_dbHits={hits(p)} "
                          f"profiled_consumed_after_ms={s.result_consumed_after} "
                          f"global_memory_bytes={p['args'].get('GlobalMemory')}"] + lines(p))
    (OUT / "postgres" / "postgres_q5.txt").write_text(f"-- q5_top_fan_out (whole graph)\n{Q['sql']}\n\n{pg_plan}\n")
    (OUT / "neo4j" / "neo4j_q5.txt").write_text(f"// q5_top_fan_out (whole graph)\nPROFILE {Q['cypher']}\n\n{neo_plan}\n")
    print(pg_plan)
    print(neo_plan)
