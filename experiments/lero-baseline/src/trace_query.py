#!/usr/bin/env python3
"""Trace one query from SQL to execution through the Lero serving path.

For a single multi-join query this records, per candidate plan:

  * the cardinality settings / policy that produced it (the swing-factor
    variant of the original join cardinalities),
  * what changed against the default plan (join order, join method, scan),
  * the physical plan fingerprint,
  * PostgreSQL's own ``Total Cost`` for that plan,
  * the Lero score the server assigned to it,
  * whether the serving path selected it,
  * the measured execution time when the plan was executed.

It also separates the three kinds of work the request causes:
  * foreground selection   -- one planning request that returns a plan,
  * planner calls          -- the extra planning the Lero hook performs while
                              exploring candidates,
  * training executions    -- none here; this trace executes nothing beyond
                              the candidates it times explicitly.
"""
import argparse
import json
import os
import socket
import sys
import time

import psycopg2

LERO_DIR = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                        "..", "..", "..", "lero"))
sys.path.insert(0, LERO_DIR)
from utils import get_tree_signature  # noqa: E402  (released)

SEP = "#####"
MSG_END = "*LERO_END*"


# --------------------------------------------------------------------------
# Lero server protocol (as used by the released server.py)
# --------------------------------------------------------------------------
def lero_request(host, port, payload, timeout=120):
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.settimeout(timeout)
    sock.connect((host, port))
    sock.sendall(bytes(json.dumps(payload) + MSG_END, "utf-8"))
    chunks = []
    while True:
        buf = sock.recv(65536)
        if not buf:
            break
        chunks.append(buf)
        if MSG_END.encode() in b"".join(chunks):
            break
    sock.close()
    raw = b"".join(chunks).decode("utf-8")
    return json.loads(raw.split(MSG_END)[0])


def lero_load_model(host, port, model_path):
    reply = lero_request(host, port, {"msg_type": "load",
                                       "model_path": model_path})
    return reply


# --------------------------------------------------------------------------
# database helpers
# --------------------------------------------------------------------------
def connect(args):
    conn = psycopg2.connect(host=args.host, port=args.port,
                            user=args.user, dbname=args.dbname)
    conn.set_client_encoding("UTF8")
    return conn


def explain(conn, sql, settings=()):
    cur = conn.cursor()
    for s in settings:
        cur.execute(s)
    cur.execute("SET statement_timeout TO 30000000")
    cur.execute("EXPLAIN (COSTS TRUE, FORMAT JSON) " +
                sql.strip().replace("\n", " ").replace("\t", " "))
    row = cur.fetchall()[0][0]
    arr = [row] if isinstance(row, dict) else row
    return arr[0]


def execute_and_time(conn, sql, settings=()):
    """Execute the SQL under EXPLAIN ANALYZE and return the measured plan.

    Returns (rows, client_seconds, server_execution_ms, executed_plan).
    """
    cur = conn.cursor()
    for s in settings:
        cur.execute(s)
    cur.execute("SET statement_timeout TO 30000000")
    t0 = time.time()
    cur.execute("EXPLAIN (ANALYZE, TIMING, VERBOSE, COSTS, SUMMARY, FORMAT JSON) "
                + sql.strip().replace("\n", " ").replace("\t", " "))
    row = cur.fetchall()[0][0]
    arr = [row] if isinstance(row, dict) else row
    client_s = time.time() - t0
    return arr, client_s, arr[0].get("Execution Time"), arr[0].get("Plan")


def structure(plan):
    out = []

    def walk(node):
        out.append({"node": node.get("Node Type"),
                    "relation": node.get("Relation Name"),
                    "index": node.get("Index Name"),
                    "rows": node.get("Plan Rows"),
                    "total_cost": node.get("Total Cost"),
                    "startup_cost": node.get("Startup Cost")})
        for child in node.get("Plans", []):
            walk(child)

    walk(plan)
    return out


def flat(plan):
    """Readable one-line rendering of a plan tree."""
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
    ap.add_argument("--data-dir", required=True)
    ap.add_argument("--dump-card", required=True)
    ap.add_argument("--lero-host", default="localhost")
    ap.add_argument("--lero-port", type=int, default=14567)
    ap.add_argument("--model-dir", required=True)
    ap.add_argument("--pg-log", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--execute", action="store_true",
                    help="also execute each candidate to measure its time")
    args = ap.parse_args()

    sql = None
    with open(args.query_file) as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            name, body = line.split(SEP, 1)
            if name == args.query_name:
                sql = body.strip()
                break
    if sql is None:
        raise SystemExit(f"query {args.query_name} not found in {args.query_file}")

    out = {"query_name": args.query_name, "sql": sql,
           "model_dir": args.model_dir,
           "model_loaded_at": None}

    # ---- load the checkpoint into the running server -------------------
    reply = lero_load_model(args.lero_host, args.lero_port,
                             os.path.abspath(args.model_dir))
    out["model_loaded_at"] = reply
    print("model load reply:", reply)

    # ---- 1. the foreground request, Lero enabled ----------------------
    if os.path.exists(args.dump_card):
        os.truncate(args.dump_card, 0)
    log_before = os.path.getsize(args.pg_log)

    conn = connect(args)
    t0 = time.time()
    sel = explain(conn, sql, ["SET enable_lero TO True"])
    foreground_s = time.time() - t0
    conn.close()

    selected_plan = sel["Plan"]
    out["foreground_request"] = {
        "client_seconds": foreground_s,
        "selected_total_cost": selected_plan["Total Cost"],
        "selected_plan": flat(selected_plan),
        "selected_structure": structure(selected_plan),
        "selected_signature": str(get_tree_signature(selected_plan)),
    }

    # ---- 2. count the planner calls the hook made ----------------------
    with open(args.pg_log, errors="replace") as fh:
        fh.seek(log_before)
        log_tail = fh.read()
    samples = []
    for m in __import__("re").finditer(
            r"(\d+)-th plan's latency is ([0-9.eE+-]+)", log_tail):
        samples.append({"sample": int(m.group(1)),
                        "score": float(m.group(2))})
    best_idx = None
    m = __import__("re").search(r"best plan is (\d+)", log_tail)
    if m:
        best_idx = int(m.group(1))
    out["planner_calls"] = {
        "candidate_plans_produced": len(samples),
        "samples": samples,
        "server_selected_sample_index": best_idx,
    }
    print(f"planner calls produced {len(samples)} candidate plans; "
          f"server selected sample {best_idx}")

    # ---- 3. candidates recorded by the server --------------------------
    with open(args.dump_card) as fh:
        dump = fh.read()
    cands = []
    for line in dump.strip().splitlines():
        if not line.strip():
            continue
        cards, _, score = line.rpartition(";")
        cands.append({"cards": cards.strip(), "server_score": score.strip()})
    out["server_candidates"] = len(cands)

    # ---- 4. replay each candidate, planning only ----------------------
    # The server's "best plan is N" index counts *every* plan the hook
    # produced, including repeats, while the card dump keeps one row per
    # *distinct* tree signature.  The two are different index spaces, so
    # selection is identified by the score minimum, not by index equality.
    best_score = min((s["score"] for s in samples), default=None)
    rows = []
    default_sig = str(get_tree_signature(selected_plan))
    for i, cand in enumerate(cands):
        card_file = f"lero_trace_{args.query_name}_{i}.txt"
        card_path = os.path.join(args.data_dir, card_file)
        # The card file must exist for the whole candidate lifetime: the
        # released read_from_fspn_join_estimate() dereferences the FILE*
        # without a NULL check and segfaults the backend if it is missing.
        try:
            with open(card_path, "w") as fh:
                fh.write("\n".join(cand["cards"].split()))
            conn = connect(args)
            arr = explain(conn, sql,
                           ["SET lero_joinest_fname TO '%s'" % card_file])
            conn.close()

            plan = arr["Plan"]
            sig = str(get_tree_signature(plan))
            rec = {
                "candidate": i,
                "cardinality_settings": cand["cards"],
                "lero_score": float(cand["server_score"]),
                "postgres_total_cost": plan["Total Cost"],
                "plan": flat(plan),
                "structure": structure(plan),
                "signature": sig,
                "same_structure_as_selected": (sig == default_sig),
                "selected_by_lero": (best_score is not None and
                                     abs(float(cand["server_score"]) -
                                         best_score) < 1e-9),
                "plan_node_count": len(structure(plan)),
            }

            if args.execute:
                # A fresh session is required: join_est_no is a per-backend
                # counter that is never reset, so a second EXPLAIN in the
                # same session would consume the next join estimates and
                # plan something else.
                conn = connect(args)
                try:
                    ex_arr, client_s, server_ms, ex_plan = execute_and_time(
                        conn, sql, ["SET lero_joinest_fname TO '%s'" % card_file])
                finally:
                    conn.close()
                rec["execution"] = {
                    "client_seconds": client_s,
                    "server_execution_ms": server_ms,
                    "executed_plan": flat(ex_plan) if ex_plan else None,
                    "executed_matches_planned": (
                        str(get_tree_signature(ex_plan)) == sig
                        if ex_plan else None),
                }
        finally:
            if os.path.exists(card_path):
                os.remove(card_path)
        rows.append(rec)

    out["candidates"] = rows
    out["counts"] = {
        "server_candidates": len(cands),
        "planner_calls": len(samples),
        "unique_structures": len(cands),
        "duplicate_samples": len(samples) - len(cands),
        "training_executions": 0,
        "foreground_selections": 1,
        "candidates_executed": sum(1 for r in rows if "execution" in r),
    }

    # ---- 5. the selected plan really executed -------------------------
    if args.execute:
        conn = connect(args)
        try:
            native_arr, native_s, native_ms, native_plan = execute_and_time(
                conn, sql, ["SET enable_lero TO False"])
            out["native_execution"] = {
                "client_seconds": native_s,
                "server_execution_ms": native_ms,
                "plan": flat(native_plan) if native_plan else None,
            }
        finally:
            conn.close()

    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    with open(args.out, "w") as fh:
        json.dump(out, fh, indent=2)
    print("wrote", args.out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
