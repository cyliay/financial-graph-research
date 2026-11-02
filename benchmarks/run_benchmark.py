"""Time the same graph queries on Postgres and Neo4j.

Each query is written once in SQL and once in Cypher with the same meaning.
The script first checks that both databases return the same answer, then
times them and writes raw timings and a summary to results/.

Usage:  python benchmarks/run_benchmark.py [--repeats 10] [--accounts 20]
"""

import argparse
import csv
import os
import statistics
import time
from datetime import datetime
from pathlib import Path

import psycopg
from neo4j import GraphDatabase

ROOT = Path(__file__).resolve().parents[1]
RESULTS = ROOT / "results"


def _load_dotenv(path=ROOT / ".env"):
    """Put KEY=VALUE lines from the repo's .env into os.environ (existing variables win)."""
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                key, value = line.split("=", 1)
                os.environ.setdefault(key.strip(), value.strip())


def _require(name):
    value = os.getenv(name)
    if not value:
        raise SystemExit(f"{name} is not set. Copy .env.example to .env and fill it in.")
    return value


_load_dotenv()
PG_PASSWORD = _require("POSTGRES_PASSWORD")
NEO4J_PASSWORD = _require("NEO4J_PASSWORD")

PG_DSN = os.getenv(
    "PG_DSN",
    "host=127.0.0.1 port=5433 dbname=financial_network "
    f"user=research password={PG_PASSWORD}",
)
NEO4J_URI = os.getenv("NEO4J_URI", "bolt://127.0.0.1:7687")
NEO4J_AUTH = (os.getenv("NEO4J_USER", "neo4j"), NEO4J_PASSWORD)

# Each query: per_account=True runs once per sampled start account,
# per_account=False is a whole-graph query run on its own.
QUERIES = {
    "q1_account_summary": {
        "per_account": True,
        "sql": """
            SELECT count(*), coalesce(sum(amount_paid), 0)
            FROM transactions
            WHERE from_bank = %(bank)s AND from_account = %(acct)s
        """,
        "cypher": """
            MATCH (a:Account {account_key: $key})-[t:TRANSFER]->()
            RETURN count(t), coalesce(sum(t.amount_paid), 0)
        """,
    },
    "q2_reach_2_hops": {
        "per_account": True,
        "sql": """
            WITH h1 AS (
                SELECT DISTINCT to_bank AS b, to_account AS a FROM transactions
                WHERE from_bank = %(bank)s AND from_account = %(acct)s
            ), h2 AS (
                SELECT DISTINCT t.to_bank, t.to_account FROM transactions t
                JOIN h1 ON t.from_bank = h1.b AND t.from_account = h1.a
            )
            SELECT count(*) FROM (SELECT * FROM h1 UNION SELECT * FROM h2) r(b, a)
            WHERE (r.b, r.a) <> (%(bank)s, %(acct)s)
        """,
        "cypher": """
            MATCH (a:Account {account_key: $key})-[:TRANSFER*1..2]->(b)
            WHERE b <> a
            RETURN count(DISTINCT b)
        """,
    },
    "q3_reach_3_hops": {
        "per_account": True,
        "sql": """
            WITH h1 AS (
                SELECT DISTINCT to_bank AS b, to_account AS a FROM transactions
                WHERE from_bank = %(bank)s AND from_account = %(acct)s
            ), h2 AS (
                SELECT DISTINCT t.to_bank AS b, t.to_account AS a FROM transactions t
                JOIN h1 ON t.from_bank = h1.b AND t.from_account = h1.a
            ), h3 AS (
                SELECT DISTINCT t.to_bank, t.to_account FROM transactions t
                JOIN h2 ON t.from_bank = h2.b AND t.from_account = h2.a
            )
            SELECT count(*) FROM (
                SELECT * FROM h1 UNION SELECT * FROM h2 UNION SELECT * FROM h3
            ) r(b, a)
            WHERE (r.b, r.a) <> (%(bank)s, %(acct)s)
        """,
        "cypher": """
            MATCH (a:Account {account_key: $key})-[:TRANSFER*1..3]->(b)
            WHERE b <> a
            RETURN count(DISTINCT b)
        """,
    },
    "q4_cycles_3": {
        "per_account": True,
        "sql": """
            SELECT count(*) FROM (
                SELECT DISTINCT t1.to_bank, t1.to_account, t2.to_bank, t2.to_account
                FROM transactions t1
                JOIN transactions t2
                  ON t2.from_bank = t1.to_bank AND t2.from_account = t1.to_account
                JOIN transactions t3
                  ON t3.from_bank = t2.to_bank AND t3.from_account = t2.to_account
                WHERE t1.from_bank = %(bank)s AND t1.from_account = %(acct)s
                  AND t3.to_bank = %(bank)s AND t3.to_account = %(acct)s
                  AND (t1.to_bank, t1.to_account) <> (%(bank)s, %(acct)s)
                  AND (t2.to_bank, t2.to_account) <> (%(bank)s, %(acct)s)
                  AND (t1.to_bank, t1.to_account) <> (t2.to_bank, t2.to_account)
            ) cycles
        """,
        "cypher": """
            MATCH (a:Account {account_key: $key})-[:TRANSFER]->(b)-[:TRANSFER]->(c)-[:TRANSFER]->(a)
            WHERE a <> b AND b <> c AND a <> c
            RETURN count(DISTINCT b.account_key + '|' + c.account_key)
        """,
    },
    "q5_top_fan_out": {
        "per_account": False,
        "sql": """
            SELECT from_bank || ':' || from_account AS k,
                   count(DISTINCT (to_bank, to_account)) AS n
            FROM transactions
            WHERE (from_bank, from_account) <> (to_bank, to_account)
            GROUP BY from_bank, from_account
            ORDER BY n DESC, (from_bank || ':' || from_account) COLLATE "C"
            LIMIT 10
        """,
        "cypher": """
            MATCH (a:Account)-[:TRANSFER]->(b)
            WHERE a <> b
            WITH a, count(DISTINCT b) AS n
            ORDER BY n DESC, a.account_key
            LIMIT 10
            RETURN a.account_key, n
        """,
    },
}


def normalize(rows):
    """Make Postgres and Neo4j results comparable (Decimal vs float, tuples vs lists)."""
    out = []
    for row in rows:
        out.append(tuple(round(float(v), 2) if isinstance(v, (int, float)) or hasattr(v, "as_tuple") else v
                         for v in row))
    return out


def run_pg(cur, sql, params):
    cur.execute(sql, params)
    return cur.fetchall()


def run_neo(session, cypher, params):
    return [tuple(r.values()) for r in session.run(cypher, params)]


def sample_accounts(cur, n):
    """Deterministic sample of accounts that send money to at least one other account."""
    cur.execute(
        """
        SELECT from_bank, from_account FROM transactions
        WHERE (from_bank, from_account) <> (to_bank, to_account)
        GROUP BY from_bank, from_account
        ORDER BY md5(from_bank || ':' || from_account)
        LIMIT %s
        """,
        (n,),
    )
    return cur.fetchall()


def hub_accounts(cur, n):
    """The n accounts that send money to the most distinct other accounts."""
    cur.execute(
        """
        SELECT from_bank, from_account FROM transactions
        WHERE (from_bank, from_account) <> (to_bank, to_account)
        GROUP BY from_bank, from_account
        ORDER BY count(DISTINCT (to_bank, to_account)) DESC, md5(from_bank || ':' || from_account)
        LIMIT %s
        """,
        (n,),
    )
    return cur.fetchall()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--repeats", type=int, default=10, help="timed runs per query per account")
    parser.add_argument("--accounts", type=int, default=20, help="number of random start accounts")
    parser.add_argument("--hubs", type=int, default=5, help="number of high-fan-out start accounts")
    parser.add_argument("--warmup", type=int, default=3, help="untimed runs before timing")
    args = parser.parse_args()

    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    raw_path = RESULTS / "raw" / f"benchmark_{stamp}.csv"
    summary_path = RESULTS / f"summary_{stamp}.csv"
    raw_path.parent.mkdir(parents=True, exist_ok=True)

    with psycopg.connect(PG_DSN, autocommit=True) as pg, \
         GraphDatabase.driver(NEO4J_URI, auth=NEO4J_AUTH) as driver, \
         driver.session(database="neo4j") as neo:
        cur = pg.cursor()
        groups = {
            "random": sample_accounts(cur, args.accounts),
            "hub": hub_accounts(cur, args.hubs),
        }
        print(f"Start accounts: {args.accounts} random + {args.hubs} hubs, "
              f"repeats: {args.repeats}, warmup: {args.warmup}\n")

        raw_rows, summary_rows = [], []

        jobs = []
        for name, q in QUERIES.items():
            if q["per_account"]:
                for group, accounts in groups.items():
                    params = [({"bank": b, "acct": a}, {"key": f"{b}:{a}"}) for b, a in accounts]
                    jobs.append((name, group, q, params, args.repeats))
            else:
                jobs.append((name, "whole graph", q, [({}, {})], args.repeats * 2))

        for name, group, q, param_sets, repeats in jobs:

            # 1. Same answer from both databases?
            mismatches = 0
            for pg_params, neo_params in param_sets:
                if normalize(run_pg(cur, q["sql"], pg_params)) != normalize(run_neo(neo, q["cypher"], neo_params)):
                    mismatches += 1

            # 2. Warm up, then time.
            timings = {"postgres": [], "neo4j": []}
            for engine in timings:
                for pg_params, neo_params in param_sets:
                    for i in range(args.warmup + repeats):
                        start = time.perf_counter()
                        if engine == "postgres":
                            run_pg(cur, q["sql"], pg_params)
                        else:
                            run_neo(neo, q["cypher"], neo_params)
                        ms = (time.perf_counter() - start) * 1000
                        if i >= args.warmup:
                            timings[engine].append(ms)
                            raw_rows.append([name, group, engine, neo_params.get("key", ""), round(ms, 3)])

            for engine, ms in timings.items():
                ms_sorted = sorted(ms)
                summary_rows.append([
                    name, group, engine, len(ms),
                    round(statistics.median(ms), 3),
                    round(ms_sorted[int(len(ms_sorted) * 0.95) - 1], 3),
                    round(statistics.mean(ms), 3),
                    mismatches,
                ])

            pg_med = statistics.median(timings["postgres"])
            neo_med = statistics.median(timings["neo4j"])
            check = "same results" if mismatches == 0 else f"{mismatches} MISMATCHES"
            print(f"{name:20} {group:12} postgres {pg_med:9.2f} ms   neo4j {neo_med:9.2f} ms   ({check})")

    with raw_path.open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["query", "start_group", "engine", "account_key", "ms"])
        w.writerows(raw_rows)

    with summary_path.open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["query", "start_group", "engine", "runs", "median_ms", "p95_ms", "mean_ms", "result_mismatches"])
        w.writerows(summary_rows)

    print(f"\nSummary: {summary_path}\nRaw:     {raw_path}")


if __name__ == "__main__":
    main()
