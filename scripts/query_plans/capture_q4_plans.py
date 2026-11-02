"""Capture Q4 plans on the full dataset: Postgres EXPLAIN (ANALYZE, BUFFERS) and Neo4j PROFILE.

Uses the exact query text from benchmarks/run_benchmark.py. Postgres runs it as a
prepared statement under plan_cache_mode = force_custom_plan, as in
results/full_5m/custom_plan. Each query gets warm-up runs before the captured one.

Run from the repo root, with postgres and neo4j-full up:
    .venv/Scripts/python.exe scripts/query_plans/capture_q4_plans.py
Writes to results/query_plan_analysis/outputs/postgres/ and outputs/neo4j/.
"""
import sys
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
HUBS = ["070:100428978", "070:100428660"]  # representative hub, biggest hub
WARMUP = 3
Q = rb.QUERIES["q4_cycles_3"]
SQL = Q["sql"].replace("%(bank)s", "$1").replace("%(acct)s", "$2")


def neo_plan_lines(p, depth=0, out=None):
    out = [] if out is None else out
    a = p.get("args", {})
    ident = ",".join(p.get("identifiers", []))
    details = a.get("Details", "")
    out.append(f"{'  ' * depth}{p['operatorType']:<40} rows={p.get('rows', 0):>9} dbHits={p.get('dbHits', 0):>9} "
               f"time_ms={a.get('Time', 0) / 1e6:>8.2f}  {details}")
    for c in p.get("children", []):
        neo_plan_lines(c, depth + 1, out)
    return out


with psycopg.connect(PG, autocommit=True) as pg, \
     GraphDatabase.driver(NEO, auth=rb.NEO4J_AUTH) as drv, drv.session(database="neo4j") as neo:
    print("plan_cache_mode:", pg.execute("SHOW plan_cache_mode").fetchone()[0])
    pg.execute(f"PREPARE q4(text, text) AS {SQL}")
    for key in HUBS:
        bank, acct = key.split(":")
        # identical results
        pg_res = rb.normalize(rb.run_pg(pg.cursor(), Q["sql"], {"bank": bank, "acct": acct}))
        neo_res = rb.normalize(rb.run_neo(neo, Q["cypher"], {"key": key}))
        print(f"\n{key}: postgres={pg_res} neo4j={neo_res} identical={pg_res == neo_res}")

        for _ in range(WARMUP):
            pg.execute(f"EXECUTE q4('{bank}', '{acct}')").fetchall()
            neo.run(Q["cypher"], key=key).consume()
        pg_plan = "\n".join(r[0] for r in pg.execute(
            f"EXPLAIN (ANALYZE, BUFFERS, VERBOSE, SETTINGS) EXECUTE q4('{bank}', '{acct}')"))
        summary = neo.run("PROFILE " + Q["cypher"], key=key).consume()
        prof = summary.profile
        neo_plan = "\n".join([f"runtime={prof['args'].get('runtime')} planner={prof['args'].get('planner')} "
                              f"total_dbHits={prof['args'].get('DbHits', prof.get('dbHits'))} "
                              f"result_available_after_ms={summary.result_available_after} "
                              f"consumed_after_ms={summary.result_consumed_after} "
                              f"global_memory_bytes={prof['args'].get('GlobalMemory')}"]
                             + neo_plan_lines(prof))
        slug = key.replace(":", "_")
        (OUT / "postgres" / f"postgres_q4_{slug}.txt").write_text(f"-- Q4, start account {key}\n{SQL}\n\n{pg_plan}\n")
        (OUT / "neo4j" / f"neo4j_q4_{slug}.txt").write_text(f"// Q4, start account {key}\nPROFILE {Q['cypher']}\n\n{neo_plan}\n")
        print(pg_plan)
        print(neo_plan)
