"""Export the website's data from the repository's existing results.

Reads only, never writes outside docs/data/:
  - results/baseline_100k/, results/full_5m/default_plan/, results/full_5m/custom_plan/
    (summary.csv, config.json, start_accounts.csv)
  - results/topology/topology_metrics.json
  - results/full_5m/import_validation/validation.json
  - benchmarks/run_benchmark.py (the QUERIES dict is parsed, not executed,
    so no database connection or .env is needed)
  - docs/data/plan-facts.json (execution-plan figures transcribed from
    results/query_plan_analysis/reports/, each with its source file)

Writes docs/data/site-data.json and docs/data/site-data.js. The .js copy
sets window.FGL_DATA so the page also works when opened from disk.

Run from the repo root:
    .venv/Scripts/python.exe docs/tools/export_site_data.py
"""

import ast
import csv
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT_DIR = ROOT / "docs" / "data"

RUNS = {
    "100k": {
        "label": "100k sample",
        "path": "results/baseline_100k",
        "plan_mode": "default",
        "note": "First 100,000 rows. One run with default settings.",
    },
    "5m_default": {
        "label": "Full 5M, default plans",
        "path": "results/full_5m/default_plan",
        "plan_mode": "default",
        "note": "plan_cache_mode = auto: after 5 runs Postgres may reuse one generic plan.",
    },
    "5m_custom": {
        "label": "Full 5M, account-specific plans",
        "path": "results/full_5m/custom_plan",
        "plan_mode": "custom",
        "note": "plan_cache_mode = force_custom_plan: Postgres plans every call for its start account.",
    },
}

QUERY_META = {
    "q1_account_summary": ("Q1", "Outgoing transfers", "Count and sum one account's outgoing transfers."),
    "q2_reach_2_hops": ("Q2", "Reach within 2 hops", "Distinct accounts reachable in up to 2 transfers."),
    "q3_reach_3_hops": ("Q3", "Reach within 3 hops", "Distinct accounts reachable in up to 3 transfers."),
    "q4_cycles_3": ("Q4", "3-account cycles", "Money that leaves an account and returns through exactly two others."),
    "q5_top_fan_out": ("Q5", "Top 10 by distinct receivers", "Whole-graph scan: the 10 senders with the most distinct receivers."),
}


def read_csv(path):
    with path.open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def parse_queries():
    """Read the QUERIES literal from the benchmark script without running it."""
    tree = ast.parse((ROOT / "benchmarks" / "run_benchmark.py").read_text(encoding="utf-8"))
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(getattr(t, "id", None) == "QUERIES" for t in node.targets):
            return ast.literal_eval(node.value)
    raise SystemExit("QUERIES not found in benchmarks/run_benchmark.py")


def dedent(sql):
    lines = sql.strip("\n").splitlines()
    pad = min(len(l) - len(l.lstrip()) for l in lines if l.strip())
    return "\n".join(l[pad:] for l in lines)


def export_runs():
    runs = {}
    for key, meta in RUNS.items():
        folder = ROOT / meta["path"]
        config = json.loads((folder / "config.json").read_text(encoding="utf-8"))
        rows = []
        for r in read_csv(folder / "summary.csv"):
            rows.append({
                "query": r["query"],
                "group": r["start_group"],
                "engine": r["engine"],
                "runs": int(r["runs"]),
                "median_ms": float(r["median_ms"]),
                "p95_ms": float(r["p95_ms"]),
                "mean_ms": float(r["mean_ms"]),
                "mismatches": int(r["result_mismatches"]),
            })
        accounts = read_csv(folder / "start_accounts.csv")
        runs[key] = {
            **meta,
            "run_at": config.get("run_at"),
            "duration": config.get("benchmark", {}).get("duration"),
            "start_accounts": {
                g: sum(1 for a in accounts if a["start_group"] == g) for g in ("random", "hub")
            },
            "hub_accounts": [a["account_key"] for a in accounts if a["start_group"] == "hub"],
            "rows": rows,
        }
    return runs


def export_dataset():
    topo = json.loads((ROOT / "results/topology/topology_metrics.json").read_text(encoding="utf-8"))
    val = json.loads((ROOT / "results/full_5m/import_validation/validation.json").read_text(encoding="utf-8"))
    exp = val["expected_from_csv"]
    return {
        "full": {
            "transactions": exp["transactions"],
            "accounts": exp["accounts"],
            "self_transfers": exp["self_transfers"],
            "laundering": exp["laundering"],
            "validation_passed": val["all_checks_passed"],
            "cross_engine_sample": val["cross_engine_sample"]["sample_size"],
            "cross_engine_mismatches": len(val["cross_engine_sample"]["mismatches"]),
        },
        "topology": [
            {
                "label": r["label"],
                "rows": r["rows"],
                "accounts": r["accounts"],
                "self_transfer_ratio": r["self_transfer_ratio"],
                "largest_wcc_share": r["largest_wcc_share"],
                "directed_pairs": r["directed_pairs"],
                "max_out_degree": r["out_degree"]["max"],
            }
            for r in topo["results"]
        ],
    }


def export_method():
    cfg = json.loads((ROOT / "results/full_5m/default_plan/config.json").read_text(encoding="utf-8"))
    b, pg, neo, client = cfg["benchmark"], cfg["postgres"], cfg["neo4j"], cfg["client"]
    return {
        "random_accounts": b["random_accounts"],
        "hub_accounts": b["hub_accounts"],
        "warmup_runs": b["warmup_runs"],
        "timed_runs_per_account": b["timed_runs_per_account"],
        "timed_runs_whole_graph_query": b["timed_runs_whole_graph_query"],
        "timing": b["timing"],
        "postgres": {k: pg[k] for k in ("version", "shared_buffers", "mem_limit")},
        "neo4j": {k: neo[k] for k in ("version", "heap", "pagecache", "mem_limit")},
        "client": client,
    }


def main():
    queries = parse_queries()
    data = {
        "generated_by": "docs/tools/export_site_data.py",
        "dataset": export_dataset(),
        "runs": export_runs(),
        "queries": [
            {
                "id": qid,
                "code": QUERY_META[qid][0],
                "title": QUERY_META[qid][1],
                "summary": QUERY_META[qid][2],
                "per_account": q["per_account"],
                "sql": dedent(q["sql"]),
                "cypher": dedent(q["cypher"]),
            }
            for qid, q in queries.items()
        ],
        "method": export_method(),
        "plans": json.loads((OUT_DIR / "plan-facts.json").read_text(encoding="utf-8")),
    }
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    text = json.dumps(data, indent=1, ensure_ascii=False)
    (OUT_DIR / "site-data.json").write_text(text + "\n", encoding="utf-8")
    (OUT_DIR / "site-data.js").write_text(
        "// Generated by docs/tools/export_site_data.py. Do not edit by hand.\n"
        f"window.FGL_DATA = {text};\n", encoding="utf-8")
    n = sum(len(r["rows"]) for r in data["runs"].values())
    print(f"Wrote {n} benchmark rows, {len(data['queries'])} queries to docs/data/")


if __name__ == "__main__":
    main()
