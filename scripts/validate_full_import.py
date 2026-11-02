"""Validate the full-dataset import in Postgres and Neo4j against the CSV.

Expected values are computed from data/transactions_full.csv, independently of
both databases. Then each database is checked for transaction count, unique IDs,
account count, self-transfers, laundering rows and amount totals. A random sample
of transactions is compared field by field across the two engines. Finally the
100k databases are checked to be unchanged.

Run from the repo root, with postgres and neo4j-full up:
    .venv/Scripts/python.exe scripts/validate_full_import.py
Writes results/full_5m/import_validation/validation.json.
"""

import csv
import json
import random
import sys
from datetime import datetime
from decimal import Decimal
from pathlib import Path

import psycopg
from neo4j import GraphDatabase

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "benchmarks"))
from run_benchmark import NEO4J_PASSWORD, PG_PASSWORD  # noqa: E402  (reads .env)
CSV_PATH = ROOT / "data" / "transactions_full.csv"
OUTPUT = ROOT / "results" / "full_5m" / "import_validation" / "validation.json"

PG_FULL = f"host=127.0.0.1 port=5433 dbname=financial_network_full user=research password={PG_PASSWORD}"
PG_100K = f"host=127.0.0.1 port=5433 dbname=financial_network user=research password={PG_PASSWORD}"
NEO_FULL = "bolt://127.0.0.1:7688"
NEO_100K = "bolt://127.0.0.1:7687"
NEO_AUTH = ("neo4j", NEO4J_PASSWORD)

SAMPLE_SIZE = 1000
SEED = 42
# Neo4j stores amounts as 64-bit floats; Postgres as exact NUMERIC.
FLOAT_TOLERANCE = 1e-6


def expected_from_csv():
    accounts = set()
    exp = {"transactions": 0, "self_transfers": 0, "laundering": 0,
           "sum_amount_paid": Decimal(0), "sum_amount_received": Decimal(0),
           "min_id": None, "max_id": None}
    ids = set()
    with CSV_PATH.open(newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            tid = int(r["transaction_id"])
            ids.add(tid)
            src = r["from_bank"] + ":" + r["from_account"]
            dst = r["to_bank"] + ":" + r["to_account"]
            accounts.add(src)
            accounts.add(dst)
            exp["transactions"] += 1
            exp["self_transfers"] += src == dst
            exp["laundering"] += r["is_laundering"] == "1"
            exp["sum_amount_paid"] += Decimal(r["amount_paid"])
            exp["sum_amount_received"] += Decimal(r["amount_received"])
    exp["unique_ids"] = len(ids)
    exp["min_id"], exp["max_id"] = min(ids), max(ids)
    exp["accounts"] = len(accounts)
    return exp


def postgres_stats(conn):
    q = lambda sql: conn.execute(sql).fetchone()
    s = {}
    s["transactions"], s["unique_ids"], s["min_id"], s["max_id"] = q(
        "SELECT count(*), count(DISTINCT transaction_id), min(transaction_id), max(transaction_id) FROM transactions")
    s["accounts"] = q("""
        SELECT count(*) FROM (
            SELECT from_bank, from_account FROM transactions
            UNION SELECT to_bank, to_account FROM transactions) a""")[0]
    s["self_transfers"] = q(
        "SELECT count(*) FROM transactions WHERE from_bank = to_bank AND from_account = to_account")[0]
    s["laundering"] = q("SELECT count(*) FROM transactions WHERE is_laundering")[0]
    s["sum_amount_paid"], s["sum_amount_received"] = q(
        "SELECT sum(amount_paid), sum(amount_received) FROM transactions")
    s["amounts_with_more_than_2_decimals"] = q(
        "SELECT count(*) FROM transactions WHERE amount_paid <> round(amount_paid, 2)")[0]
    s["indexes"] = sorted(r[0] for r in conn.execute(
        "SELECT indexname FROM pg_indexes WHERE tablename = 'transactions'"))
    s["database_size"] = q("SELECT pg_size_pretty(pg_database_size(current_database()))")[0]
    return s


def neo4j_stats(session):
    one = lambda cypher: session.run(cypher).single()
    s = {}
    r = one("MATCH ()-[t:TRANSFER]->() RETURN count(t) AS n, count(DISTINCT t.transaction_id) AS u, "
            "min(t.transaction_id) AS lo, max(t.transaction_id) AS hi")
    s["transactions"], s["unique_ids"], s["min_id"], s["max_id"] = r["n"], r["u"], r["lo"], r["hi"]
    s["accounts"] = one("MATCH (a:Account) RETURN count(a) AS n")["n"]
    s["accounts_without_transfers"] = one(
        "MATCH (a:Account) WHERE NOT (a)-[:TRANSFER]-() RETURN count(a) AS n")["n"]
    s["self_transfers"] = one("MATCH (a:Account)-[t:TRANSFER]->(a) RETURN count(t) AS n")["n"]
    s["laundering"] = one("MATCH ()-[t:TRANSFER]->() WHERE t.is_laundering RETURN count(t) AS n")["n"]
    r = one("MATCH ()-[t:TRANSFER]->() RETURN sum(t.amount_paid) AS p, sum(t.amount_received) AS rcv")
    s["sum_amount_paid"], s["sum_amount_received"] = r["p"], r["rcv"]
    s["other_labels_or_types"] = one(
        "CALL db.labels() YIELD label WITH collect(label) AS l "
        "CALL db.relationshipTypes() YIELD relationshipType "
        "WITH l, collect(relationshipType) AS r RETURN l + r AS x")["x"]
    s["constraints"] = sorted(r["name"] for r in session.run("SHOW CONSTRAINTS YIELD name"))
    return s


def compare_sample(conn, session, max_id):
    ids = sorted(random.Random(SEED).sample(range(1, max_id + 1), SAMPLE_SIZE))
    pg = {r[0]: r[1:] for r in conn.execute("""
        SELECT transaction_id, from_bank || ':' || from_account, to_bank || ':' || to_account,
               transaction_time, amount_received, receiving_currency, amount_paid,
               payment_currency, payment_format, is_laundering
        FROM transactions WHERE transaction_id = ANY(%s)""", (ids,))}
    neo = {r["id"]: r["row"] for r in session.run("""
        UNWIND $ids AS id
        MATCH (s:Account)-[t:TRANSFER {transaction_id: id}]->(r:Account)
        RETURN id, [s.account_key, r.account_key, t.transaction_time, t.amount_received,
                    t.receiving_currency, t.amount_paid, t.payment_currency,
                    t.payment_format, t.is_laundering] AS row""", ids=ids)}
    mismatches = []
    for tid in ids:
        a, b = pg.get(tid), neo.get(tid)
        if a is None or b is None:
            mismatches.append({"id": tid, "missing_in": "postgres" if a is None else "neo4j"})
            continue
        b = list(b)
        b[2] = b[2].to_native()  # neo4j LocalDateTime -> datetime
        for i, (x, y) in enumerate(zip(a, b)):
            same = abs(float(x) - y) <= FLOAT_TOLERANCE if isinstance(x, Decimal) else x == y
            if not same:
                mismatches.append({"id": tid, "field": i, "postgres": str(x), "neo4j": str(y)})
    return {"sample_size": len(ids), "seed": SEED, "mismatches": mismatches}


def check(name, got, want, tolerance=None):
    if tolerance is not None:
        ok = abs(float(got) - float(want)) <= tolerance
    else:
        ok = got == want
    print(f"  {'OK ' if ok else 'FAIL'} {name}: {got} (expected {want})")
    return ok


def main():
    print("Computing expected values from the CSV ...", flush=True)
    exp = expected_from_csv()

    with psycopg.connect(PG_FULL) as conn:
        print("Querying Postgres (financial_network_full) ...", flush=True)
        pg = postgres_stats(conn)
        with GraphDatabase.driver(NEO_FULL, auth=NEO_AUTH) as drv, drv.session(database="neo4j") as ses:
            print("Querying Neo4j (neo4j-full) ...", flush=True)
            neo = neo4j_stats(ses)
            sample = compare_sample(conn, ses, exp["max_id"])

    with psycopg.connect(PG_100K) as conn:
        pg100 = conn.execute("SELECT count(*), count(DISTINCT transaction_id) FROM transactions").fetchone()
    try:
        with GraphDatabase.driver(NEO_100K, auth=NEO_AUTH) as drv, drv.session(database="neo4j") as ses:
            neo100 = [ses.run("MATCH (a:Account) RETURN count(a) AS n").single()["n"],
                      ses.run("MATCH ()-[t:TRANSFER]->() RETURN count(t) AS n").single()["n"]]
    except Exception as e:  # the 100k Neo4j may be stopped to save memory
        neo100 = f"not reachable: {type(e).__name__}"

    # Postgres sums NUMERIC exactly. Neo4j adds 5M doubles one by one, which loses
    # a few units at a total of ~2e13 (verified: a naive Python float sum gives the
    # identical result, while the exact sum of the stored doubles matches the CSV).
    # So allow a relative error of 1e-12 for Neo4j totals.
    rel_tol = 1e-12
    ok = True
    for engine, s in (("Postgres", pg), ("Neo4j", neo)):
        print(f"\n{engine}")
        for key in ("transactions", "unique_ids", "min_id", "max_id", "accounts",
                    "self_transfers", "laundering"):
            ok &= check(key, s[key], exp[key])
        for key in ("sum_amount_paid", "sum_amount_received"):
            tol = 0 if engine == "Postgres" else float(exp[key]) * rel_tol
            ok &= check(key, s[key], exp[key], tolerance=tol)
    print("\nNeo4j extras")
    ok &= check("accounts_without_transfers", neo["accounts_without_transfers"], 0)
    ok &= check("labels_and_types", sorted(neo["other_labels_or_types"]), ["Account", "TRANSFER"])
    ok &= check("constraints", neo["constraints"], ["account_key_unique", "transfer_id_unique"])
    print("\nPostgres extras")
    ok &= check("indexes", pg["indexes"],
                ["transactions_from_idx", "transactions_pkey", "transactions_to_idx"])
    print(f"  info amounts_with_more_than_2_decimals (kept, not rounded): "
          f"{pg['amounts_with_more_than_2_decimals']}")
    print(f"\nCross-engine sample: {sample['sample_size']} transactions, "
          f"{len(sample['mismatches'])} mismatches")
    ok &= not sample["mismatches"]
    print(f"\n100k databases: Postgres {list(pg100)}, Neo4j {neo100}")
    ok &= list(pg100) == [100000, 100000]
    if isinstance(neo100, list):
        ok &= neo100 == [81352, 100000]

    report = {
        "validated_at": datetime.now().isoformat(timespec="seconds"),
        "csv": str(CSV_PATH.relative_to(ROOT)),
        "expected_from_csv": exp,
        "postgres_full": pg,
        "neo4j_full": neo,
        "cross_engine_sample": sample,
        "baseline_100k": {"postgres_rows_and_unique_ids": list(pg100), "neo4j_accounts_and_transfers": neo100},
        "all_checks_passed": bool(ok),
    }
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(json.dumps(report, indent=2, default=str))
    print(f"\n{'ALL CHECKS PASSED' if ok else 'SOME CHECKS FAILED'}. Written {OUTPUT.relative_to(ROOT)}")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
