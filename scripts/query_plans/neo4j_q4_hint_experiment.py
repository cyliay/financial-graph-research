"""Neo4j Q4 plan-steering experiment on the full dataset (neo4j-full, bolt 7688).

The original Q4 Cypher is read unchanged from benchmarks/run_benchmark.py. The variants
below are experimental copies; none of them is used by the benchmark.

Steps:
  1. PROFILE every variant on the two analysis hubs, one cycle account and one
     receive-heavy account -> plans/*.txt
  2. Correctness: every variant vs the original on all test accounts and on all
     accounts that have at least one 3-cycle (cycle counts also checked against Postgres).
  3. Timing: per account and variant, 3 warm-ups then 10 timed runs.
Outputs go to results/query_plan_analysis/neo4j_q4_optimization/: plans/, correctness.json,
timings.csv; the summary is printed (saved as experiment_output.txt).

Run from the repo root:
    .venv/Scripts/python.exe scripts/query_plans/neo4j_q4_hint_experiment.py > results/query_plan_analysis/neo4j_q4_optimization/experiment_output.txt
"""
import csv
import json
import statistics
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "benchmarks"))
import run_benchmark as rb  # noqa: E402
import psycopg  # noqa: E402
from neo4j import GraphDatabase  # noqa: E402

OUT = ROOT / "results" / "query_plan_analysis" / "neo4j_q4_optimization"
NEO = "bolt://127.0.0.1:7688"
PG = f"host=127.0.0.1 port=5433 dbname=financial_network_full user=research password={rb.PG_PASSWORD}"
WARMUP, TIMED = 3, 10

ORIGINAL = rb.QUERIES["q4_cycles_3"]["cypher"]
RETURN = "RETURN count(DISTINCT b.account_key + '|' + c.account_key)"
VARIANTS = {
    "original": ORIGINAL,
    # Same MATCH text as the original, plus a planner hint (the only change).
    "hint_join_on_b": ORIGINAL.replace("WHERE a <> b", "USING JOIN ON b\n            WHERE a <> b"),
    # Same pattern written in the reverse direction, no hint.
    "reversed_pattern": f"""
            MATCH (a:Account {{account_key: $key}})<-[:TRANSFER]-(c)<-[:TRANSFER]-(b)<-[:TRANSFER]-(a)
            WHERE a <> b AND b <> c AND a <> c
            {RETURN}""",
    # Fully backward in stages: transfers into a, transfers into c, then check a -> b.
    "staged_backward": f"""
            MATCH (a:Account {{account_key: $key}})<-[:TRANSFER]-(c)
            WHERE a <> c
            MATCH (c)<-[:TRANSFER]-(b)
            WHERE b <> c AND a <> b
            WITH a, b, c
            MATCH (a)-[:TRANSFER]->(b)
            {RETURN}""",
    # As staged_backward, but collapsing parallel transfers between stages.
    "staged_backward_distinct": f"""
            MATCH (a:Account {{account_key: $key}})<-[:TRANSFER]-(c)
            WHERE a <> c
            WITH DISTINCT a, c
            MATCH (c)<-[:TRANSFER]-(b)
            WHERE b <> c AND a <> b
            WITH DISTINCT a, b, c
            MATCH (a)-[:TRANSFER]->(b)
            {RETURN}""",
}

HUBS = ["070:100428978", "070:100428660", "070:1004286A8", "070:1004286F0", "070:1004289C0"]
CYCLE_ACCOUNTS = ["0222:811D80C30", "0118:811B6E170", "0121:8000E1590", "0044451:8115D1860", "0044565:8115D1B30"]
IN_HEAVY = ["0040836:80F47A310", "023833:8018859B0"]
PROFILE_ON = ["070:100428978", "070:100428660", "0222:811D80C30", "0040836:80F47A310"]

SQL_CYCLES = """
    WITH p AS (SELECT DISTINCT from_bank || ':' || from_account f, to_bank || ':' || to_account t
               FROM transactions WHERE (from_bank, from_account) <> (to_bank, to_account))
    SELECT p1.f, count(*) FROM p p1
    JOIN p p2 ON p2.f = p1.t
    JOIN p p3 ON p3.f = p2.t AND p3.t = p1.f
    WHERE p1.t <> p2.t AND p1.f <> p2.t
    GROUP BY p1.f"""


def plan_lines(p, d=0, out=None):
    out = [] if out is None else out
    a = p.get("args", {})
    out.append(f"{'  ' * d}{p['operatorType'].split('@')[0]:<24} est={a.get('EstimatedRows', 0):>9.1f} "
               f"rows={p.get('rows', 0):>9} dbHits={p.get('dbHits', 0):>9}  {a.get('Details', '')}")
    for c in p.get("children", []):
        plan_lines(c, d + 1, out)
    return out


def total_hits(p):
    return p.get("dbHits", 0) + sum(total_hits(c) for c in p.get("children", []))


def max_rows(p):
    return max([p.get("rows", 0)] + [max_rows(c) for c in p.get("children", [])])


def count(session, q, key):
    return session.run(q, key=key).single()[0]


def main():
    with psycopg.connect(PG, autocommit=True) as pg:
        random_accounts = [f"{b}:{a}" for b, a in rb.sample_accounts(pg.cursor(), 20)]
        pg.execute("SET work_mem = '256MB'")
        sql_cycles = dict(pg.execute(SQL_CYCLES).fetchall())
    print(f"accounts with >=1 cycle (Postgres, distinct pairs): {len(sql_cycles)}")

    with GraphDatabase.driver(NEO, auth=rb.NEO4J_AUTH) as drv, drv.session(database="neo4j") as s:
        # 1. PROFILE
        (OUT / "plans").mkdir(exist_ok=True)
        print("\nPROFILE summary")
        for key in PROFILE_ON:
            for name, q in VARIANTS.items():
                for _ in range(WARMUP):
                    s.run(q, key=key).consume()
                res = s.run("PROFILE " + q, key=key)
                value = res.single()[0]
                p = res.consume().profile
                (OUT / "plans" / f"{name}_{key.replace(':', '_')}.txt").write_text(
                    f"// {name}, start account {key}, result {value}\n{q}\n\n"
                    f"total_dbHits={total_hits(p)} largest_intermediate_rows={max_rows(p)}\n"
                    + "\n".join(plan_lines(p)) + "\n")
                print(f"  {key:20} {name:26} result={value:>3} dbHits={total_hits(p):>9} maxRows={max_rows(p):>9}")

        # 2. Correctness
        mismatches = []
        checked = sorted(set(HUBS + CYCLE_ACCOUNTS + IN_HEAVY + random_accounts + list(sql_cycles)))
        for key in checked:
            ref = count(s, ORIGINAL, key)
            if ref != sql_cycles.get(key, 0):
                mismatches.append({"account": key, "check": "original_vs_postgres",
                                   "neo4j": ref, "postgres": sql_cycles.get(key, 0)})
            for name, q in VARIANTS.items():
                if name == "original":
                    continue
                v = count(s, q, key)
                if v != ref:
                    mismatches.append({"account": key, "check": name, "original": ref, "variant": v})
        nonzero = sum(1 for k in checked if k in sql_cycles)
        (OUT / "correctness.json").write_text(json.dumps({
            "accounts_checked": len(checked), "accounts_with_nonzero_cycles": nonzero,
            "variants": list(VARIANTS), "mismatches": mismatches}, indent=2))
        print(f"\nCorrectness: {len(checked)} accounts ({nonzero} with cycles), {len(mismatches)} mismatches")

        # 3. Timing
        groups = [("hub", HUBS), ("cycle", CYCLE_ACCOUNTS), ("in_heavy", IN_HEAVY), ("random", random_accounts)]
        rows = []
        for group, keys in groups:
            for key in keys:
                for name, q in VARIANTS.items():
                    for i in range(WARMUP + TIMED):
                        t = time.perf_counter()
                        s.run(q, key=key).consume()
                        if i >= WARMUP:
                            rows.append([group, key, name, round((time.perf_counter() - t) * 1000, 3)])
        with (OUT / "timings.csv").open("w", newline="") as f:
            w = csv.writer(f)
            w.writerow(["group", "account_key", "variant", "ms"])
            w.writerows(rows)

    by = {}
    for g, k, v, ms in rows:
        by.setdefault((g, k), {}).setdefault(v, []).append(ms)
    print("\nMedian ms per account (10 runs)")
    print(f"  {'group':9}{'account':20}" + "".join(f"{v[:17]:>19}" for v in VARIANTS))
    for (g, k), d in by.items():
        if g != "random":
            print(f"  {g:9}{k:20}" + "".join(f"{statistics.median(d[v]):>19.2f}" for v in VARIANTS))
    print("\nMedian ms per group (all runs pooled)")
    for g, _ in groups:
        print(f"  {g:9}" + "".join(
            f"{v}={statistics.median([ms for gg, _, vv, ms in rows if gg == g and vv == v]):.2f}  " for v in VARIANTS))


if __name__ == "__main__":
    main()
