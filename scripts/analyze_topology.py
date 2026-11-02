"""Graph topology of HI-Small_Trans.csv at several row-count cut-offs.

Reads the CSV once (no database) and, at each cut-off, measures how much
multi-hop structure a benchmark on the first N rows would actually have.
Cut-offs are prefixes because scripts/prepare_data.py takes the first N rows.

Accounts are identified as bank:account. "Edges" are distinct directed
account pairs, excluding self-transfers.

Usage: python scripts/analyze_topology.py [--samples 500] [--cap 50000]
Writes results/topology/topology_metrics.json and prints a summary.
"""

import argparse
import csv
import json
import random
import time
from array import array
from collections import deque
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "data" / "HI-Small_Trans.csv"
OUTPUT = ROOT / "results" / "topology" / "topology_metrics.json"

CHECKPOINTS = [100_000, 500_000, 1_000_000]  # plus the full file
DEGREE_BUCKETS = [(0, 0), (1, 1), (2, 5), (6, 20), (21, 100), (101, 10**12)]
HOPS = (2, 3, 4)


def bucket_label(lo, hi):
    if lo == hi:
        return str(lo)
    return f"{lo}+" if hi >= 10**12 else f"{lo}-{hi}"


def percentile(sorted_vals, p):
    if not sorted_vals:
        return 0
    return sorted_vals[min(len(sorted_vals) - 1, int(len(sorted_vals) * p))]


def degree_stats(deg):
    out = {bucket_label(lo, hi): 0 for lo, hi in DEGREE_BUCKETS}
    for d in deg:
        for lo, hi in DEGREE_BUCKETS:
            if lo <= d <= hi:
                out[bucket_label(lo, hi)] += 1
                break
    n = len(deg)
    s = sorted(deg)
    return {
        "share_by_degree": {k: round(v / n, 4) for k, v in out.items()},
        "p50": percentile(s, 0.50),
        "p90": percentile(s, 0.90),
        "p99": percentile(s, 0.99),
        "p999": percentile(s, 0.999),
        "max": s[-1] if s else 0,
    }


def largest_wcc(n, sources, targets):
    """Size of the largest weakly connected component (union-find)."""
    parent = list(range(n))

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for a, b in zip(sources, targets):
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[ra] = rb
    sizes = {}
    for x in range(n):
        r = find(x)
        sizes[r] = sizes.get(r, 0) + 1
    return max(sizes.values()) if sizes else 0


def reach(offsets, targets, start, max_hops, cap):
    """Accounts reachable within 1..max_hops hops (cumulative, start excluded).
    Stops counting at `cap` to bound the cost on dense graphs."""
    seen = {start}
    frontier = [start]
    counts = []
    capped = False
    for _ in range(max_hops):
        nxt = []
        if not capped:
            for u in frontier:
                for i in range(offsets[u], offsets[u + 1]):
                    v = targets[i]
                    if v not in seen:
                        seen.add(v)
                        nxt.append(v)
                if len(seen) - 1 >= cap:
                    capped = True
                    break
        counts.append(min(len(seen) - 1, cap))
        frontier = nxt
    return counts, capped


def analyze(label, rows, self_rows, laundering_rows, laundering_non_self, tmin, tmax,
            keys, pairs, samples, cap, rng):
    t0 = time.perf_counter()
    n = len(keys)

    # Build a compact adjacency list (CSR) from the distinct pairs.
    sorted_pairs = sorted(pairs)
    sources = array("i", (p >> 32 for p in sorted_pairs))
    targets = array("i", (p & 0xFFFFFFFF for p in sorted_pairs))
    del sorted_pairs
    out_deg = [0] * n
    in_deg = [0] * n
    for a, b in zip(sources, targets):
        out_deg[a] += 1
        in_deg[b] += 1
    offsets = array("q", [0]) * (n + 1)
    for i in range(n):
        offsets[i + 1] = offsets[i] + out_deg[i]

    active_out = [i for i in range(n) if out_deg[i] > 0]
    wcc = largest_wcc(n, sources, targets)

    # Reachability from a random sample of accounts that send to someone else.
    starts = rng.sample(active_out, min(samples, len(active_out)))
    per_hop = {h: [] for h in HOPS}
    capped = 0
    for s in starts:
        counts, was_capped = reach(offsets, targets, s, max(HOPS), cap)
        capped += was_capped
        for h in HOPS:
            per_hop[h].append(counts[h - 1])

    reach_stats = {}
    for h in HOPS:
        vals = sorted(per_hop[h])
        k = len(vals) or 1
        reach_stats[f"{h}_hops"] = {
            "p50": percentile(vals, 0.50),
            "p90": percentile(vals, 0.90),
            "p99": percentile(vals, 0.99),
            "max": vals[-1] if vals else 0,
            "share_ge_10": round(sum(v >= 10 for v in vals) / k, 4),
            "share_ge_100": round(sum(v >= 100 for v in vals) / k, 4),
            "share_ge_1000": round(sum(v >= 1000 for v in vals) / k, 4),
        }

    top_out = sorted(range(n), key=lambda i: out_deg[i], reverse=True)[:10]
    top_in = sorted(range(n), key=lambda i: in_deg[i], reverse=True)[:10]
    edges = len(targets)

    result = {
        "label": label,
        "rows": rows,
        "time_span": [tmin, tmax],
        "self_transfer_rows": self_rows,
        "self_transfer_ratio": round(self_rows / rows, 4),
        "laundering_rows": laundering_rows,
        "laundering_non_self_rows": laundering_non_self,
        "accounts": n,
        "accounts_with_out_edges": len(active_out),
        "accounts_with_out_edges_share": round(len(active_out) / n, 4),
        "directed_pairs": edges,
        "avg_out_degree_all_accounts": round(edges / n, 3),
        "largest_wcc_accounts": wcc,
        "largest_wcc_share": round(wcc / n, 4),
        "out_degree": degree_stats(out_deg),
        "in_degree": degree_stats(in_deg),
        "top_out_hubs": [[keys[i], out_deg[i]] for i in top_out],
        "top_in_hubs": [[keys[i], in_deg[i]] for i in top_in],
        "reach_sample_size": len(starts),
        "reach_cap": cap,
        "reach_starts_capped": capped,
        "reach_from_active_accounts": reach_stats,
        "analysis_seconds": round(time.perf_counter() - t0, 1),
    }
    print(f"[{label}] rows={rows:,} accounts={n:,} pairs={edges:,} "
          f"self={result['self_transfer_ratio']:.1%} wcc={result['largest_wcc_share']:.1%} "
          f"reach3_p50={reach_stats['3_hops']['p50']} reach4_p90={reach_stats['4_hops']['p90']} "
          f"({result['analysis_seconds']}s)", flush=True)
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--samples", type=int, default=500, help="start accounts for reachability")
    parser.add_argument("--cap", type=int, default=50_000, help="stop BFS after this many accounts")
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()

    ids, keys, pairs = {}, [], set()
    rows = self_rows = laundering = laundering_non_self = 0
    tmin, tmax = "9999", "0000"
    results = []
    checkpoints = list(CHECKPOINTS)
    t0 = time.perf_counter()

    with SOURCE.open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.reader(f)
        next(reader)
        for r in reader:
            rows += 1
            ts = r[0]
            tmin = min(tmin, ts)
            tmax = max(tmax, ts)
            src, dst = r[1] + ":" + r[2], r[3] + ":" + r[4]
            a = ids.get(src)
            if a is None:
                a = ids[src] = len(keys)
                keys.append(src)
            b = ids.get(dst)
            if b is None:
                b = ids[dst] = len(keys)
                keys.append(dst)
            is_laundering = r[10] == "1"
            laundering += is_laundering
            if a == b:
                self_rows += 1
            else:
                laundering_non_self += is_laundering
                pairs.add((a << 32) | b)

            if checkpoints and rows == checkpoints[0]:
                checkpoints.pop(0)
                results.append(analyze(f"first_{rows // 1000}k", rows, self_rows, laundering,
                                       laundering_non_self, tmin, tmax, keys, pairs,
                                       args.samples, args.cap, random.Random(args.seed)))

    results.append(analyze("full", rows, self_rows, laundering, laundering_non_self, tmin, tmax,
                           keys, pairs, args.samples, args.cap, random.Random(args.seed)))

    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(json.dumps({"source": SOURCE.name, "params": vars(args), "results": results}, indent=2))
    print(f"\nTotal {time.perf_counter() - t0:.0f}s. Metrics: {OUTPUT}")


if __name__ == "__main__":
    main()
