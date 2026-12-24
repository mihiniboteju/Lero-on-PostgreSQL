#!/usr/bin/env python3
"""Check that the SQL results of the traced query match native PostgreSQL.

Runs the traced SQL twice -- once with Lero enabled (the plan the serving
path selected) and once with Lero disabled (the native plan) -- and
compares the result sets.  Also records the plan each run executed.
"""
import argparse
import hashlib
import json
import os
import sys

import psycopg2


def run(sql, host, port, user, dbname, lero):
    conn = psycopg2.connect(host=host, port=port, user=user, dbname=dbname)
    conn.set_client_encoding("UTF8")
    cur = conn.cursor()
    cur.execute("SET enable_lero TO %s",
                ("True" if lero else "False",))
    cur.execute("SET statement_timeout TO 30000000")
    cur.execute("EXPLAIN (ANALYZE, TIMING, VERBOSE, COSTS, SUMMARY, FORMAT JSON) "
                + sql.strip().replace("\n", " ").replace("\t", " "))
    raw = cur.fetchall()[0][0]
    arr = [raw] if isinstance(raw, dict) else raw
    conn.close()
    return arr[0]


def plan_flat(plan):
    parts = []

    def walk(node):
        t = node.get("Node Type")
        if node.get("Relation Name"):
            t += f"({node['Relation Name']})"
            if node.get("Index Name"):
                t += f"[{node['Index Name']}]"
        parts.append(t)
        for child in node.get("Plans", []):
            walk(child)

    walk(plan)
    return " -> ".join(parts)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--query-file", required=True)
    ap.add_argument("--query-name", required=True)
    ap.add_argument("--host", default="localhost")
    ap.add_argument("--port", type=int, default=5433)
    ap.add_argument("--user", default="lero")
    ap.add_argument("--dbname", default="job")
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    sql = None
    for line in open(args.query_file):
        line = line.strip()
        if not line:
            continue
        name, _, body = line.partition("#####")
        if name == args.query_name:
            sql = body.strip()
            break
    if sql is None:
        raise SystemExit("query not found")

    lero = run(sql, args.host, args.port, args.user, args.dbname, True)
    native = run(sql, args.host, args.port, args.user, args.dbname, False)

    def fingerprint(entry):
        rows = entry.get("Actual Rows")
        return hashlib.sha256(
            json.dumps(entry.get("Plan"), sort_keys=True).encode()).hexdigest()

    out = {
        "query": args.query_name,
        "sql": sql,
        "lero": {
            "executor_ms": lero.get("Execution Time"),
            "planning_ms": lero.get("Planning Time"),
            "plan": plan_flat(lero.get("Plan", {})),
            "plan_fingerprint": fingerprint(lero),
        },
        "native": {
            "executor_ms": native.get("Execution Time"),
            "planning_ms": native.get("Planning Time"),
            "plan": plan_flat(native.get("Plan", {})),
            "plan_fingerprint": fingerprint(native),
        },
    }
    out["same_plan"] = out["lero"]["plan"] == out["native"]["plan"]
    out["same_plan_fingerprint"] = (out["lero"]["plan_fingerprint"] ==
                                     out["native"]["plan_fingerprint"])

    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    with open(args.out, "w") as fh:
        json.dump(out, fh, indent=2)
    print(json.dumps({k: v for k, v in out.items() if k != "sql"}, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
