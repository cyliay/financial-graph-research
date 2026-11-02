"""Capture Q2 and Q3 plans on the full dataset: Postgres EXPLAIN (ANALYZE, BUFFERS) and Neo4j PROFILE.

Same method as capture_q4_plans.py (Q4): exact query text from benchmarks/run_benchmark.py,
Postgres as a prepared statement under force_custom_plan, 3 warm-up runs per query,
same two hubs. Also times 10 unprofiled runs per engine after the warm-ups.

Run from the repo root, with postgres and neo4j-full up:
    .venv/Scripts/python.exe scripts/query_plans/capture_q2_q3_plans.py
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
HUBS = ["070:100428978", "070:100428660"]
QUERIES = ["q2_reach_2_hops", "q3_reach_3_hops"]
WARMUP, TIMED = 3, 10


def neo_plan_lines(p, depth=0, out=None):
    out = [] if out is None else out
    a = p.get("args", {})
    out.append(f"{'  ' * depth}{p['operatorType']:<36} est={a.get('EstimatedRows', 0):>10.1f} "
               f"rows={p.get('rows', 0):>9} dbHits={p.get('dbHits', 0):>9} "
               f"mem={a.get('Memory', '')!s:>9}  {a.get('Details', '')}")
    for c in p.get("children", []):
        neo_plan_lines(c, depth + 1, out)
    return out


def total_hits(p):
    return p.get("dbHits", 0) + sum(total_hits(c) for c in p.get("children", []))


def timed(fn):
    ts = []
    for i in range(WARMUP + TIMED):
        t = time.perf_counter()
        fn()
        ts.append((time.perf_counter() - t) * 1000)
    return statistics.median(ts[WARMUP:])


with psycopg.connect(PG, autocommit=True) as pg, \
     GraphDatabase.driver(NEO, auth=rb.NEO4J_AUTH) as drv, drv.session(database="neo4j") as neo:
    for name in QUERIES:
        q = rb.QUERIES[name]
        sql = q["sql"].replace("%(bank)s", "$1").replace("%(acct)s", "$2")
        pg.execute(f"PREPARE {name}(text, text) AS {sql}")
        for key in HUBS:
            bank, acct = key.split(":")
            pg_res = rb.normalize(rb.run_pg(pg.cursor(), q["sql"], {"bank": bank, "acct": acct}))
            neo_res = rb.normalize(rb.run_neo(neo, q["cypher"], {"key": key}))
            pg_ms = timed(lambda: pg.execute(f"EXECUTE {name}('{bank}', '{acct}')").fetchall())
            neo_ms = timed(lambda: neo.run(q["cypher"], key=key).consume())
            pg_plan = "\n".join(r[0] for r in pg.execute(
                f"EXPLAIN (ANALYZE, BUFFERS, VERBOSE, SETTINGS) EXECUTE {name}('{bank}', '{acct}')"))
            s = neo.run("PROFILE " + q["cypher"], key=key).consume()
            prof = s.profile
            head = (f"runtime={prof['args'].get('runtime')} total_dbHits={total_hits(prof)} "
                    f"profiled_consumed_after_ms={s.result_consumed_after} "
                    f"global_memory_bytes={prof['args'].get('GlobalMemory')}")
            neo_plan = "\n".join([head] + neo_plan_lines(prof))
            slug = f"{name.split('_')[0]}_{key.replace(':', '_')}"
            (OUT / "postgres" / f"postgres_{slug}.txt").write_text(f"-- {name}, start account {key}\n{sql}\n\n{pg_plan}\n")
            (OUT / "neo4j" / f"neo4j_{slug}.txt").write_text(f"// {name}, start account {key}\nPROFILE {q['cypher']}\n\n{neo_plan}\n")
            print(f"\n######## {name} {key}: result postgres={pg_res} neo4j={neo_res} identical={pg_res == neo_res}")
            print(f"unprofiled median ms: postgres {pg_ms:.1f}, neo4j {neo_ms:.1f}")
            print(pg_plan)
            print(neo_plan)
