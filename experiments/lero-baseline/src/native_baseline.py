#!/usr/bin/env python3
"""Native PostgreSQL comparison on the held-out SQL, with Lero disabled.

Runs the same held-out SQL on the same build with ``enable_lero = False``
and records, separately:

  * executor time (PostgreSQL's own ``Execution Time``),
  * client time (wall clock around the round trip),
  * result rows,
  * planning time.

Cache preparation, exploration time and retraining time are reported from
the driver's own logs rather than folded into these numbers.
"""
import argparse
import json
import os
import sys
import time

import psycopg2


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--query-path", required=True)
    ap.add_argument("--host", default="localhost")
    ap.add_argument("--port", type=int, default=5433)
    ap.add_argument("--user", default="lero")
    ap.add_argument("--dbname", default="job")
    ap.add_argument("--repeats", type=int, default=3)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    queries = []
    for line in open(args.query_path):
        line = line.strip()
        if not line:
            continue
        name, _, sql = line.partition("#####")
        queries.append((name, sql.strip()))

    rows = []
    for name, sql in queries:
        rec = {"query": name, "runs": []}
        for _ in range(args.repeats):
            conn = psycopg2.connect(host=args.host, port=args.port,
                                    user=args.user, dbname=args.dbname)
            conn.set_client_encoding("UTF8")
            cur = conn.cursor()
            # Lero disabled on the same build.
            cur.execute("SET enable_lero TO False")
            cur.execute("SET statement_timeout TO 30000000")
            t0 = time.time()
            cur.execute("EXPLAIN (ANALYZE, TIMING, VERBOSE, COSTS, SUMMARY, "
                        "FORMAT JSON) " +
                        sql.replace("\n", " ").replace("\t", " "))
            raw = cur.fetchall()[0][0]
            arr = [raw] if isinstance(raw, dict) else raw
            client_s = time.time() - t0
            rec["runs"].append({
                "executor_ms": arr[0].get("Execution Time"),
                "planning_ms": arr[0].get("Planning Time"),
                "client_seconds": client_s,
                "rows": len(arr[0].get("Plan", {}).get("Plans", [])),
                "root_node": arr[0].get("Plan", {}).get("Node Type"),
            })
            conn.close()
        ex = [r["executor_ms"] for r in rec["runs"]
              if r["executor_ms"] is not None]
        rec["executor_ms_min"] = min(ex) if ex else None
        rec["executor_ms_median"] = sorted(ex)[len(ex) // 2] if ex else None
        rec["client_seconds_min"] = min(r["client_seconds"]
                                        for r in rec["runs"])
        rows.append(rec)
        print(f"{name}: executor min {rec['executor_ms_min']} ms, "
              f"median {rec['executor_ms_median']} ms, "
              f"client min {rec['client_seconds_min']:.3f} s")

    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    with open(args.out, "w") as fh:
        json.dump({"config": vars(args), "queries": rows}, fh, indent=2)
    print("wrote", args.out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
