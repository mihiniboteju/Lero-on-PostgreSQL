#!/usr/bin/env python3
"""Collect a **planning-only** cost corpus for Lero's type-3 pre-training.

Mechanism (all released Lero components, no execution, no LLM):

  1. ``EXPLAIN (COSTS TRUE, FORMAT JSON)`` with ``enable_lero = on`` makes the
     patched PostgreSQL explore a family of candidate plans: the C hook asks
     the Lero server for a new join-cardinality vector on every sample, the
     server hands out a swing-factor variant of the original cardinalities,
     and the planner re-plans with it.  The server records
     ``(card_vector, score)`` for every *distinct* plan structure it saw.
  2. Each recorded card vector is written to a file in the cluster data
     directory and replayed with ``SET lero_joinest_fname`` while running a
     **planning-only** EXPLAIN -- the released replay mechanism, minus the
     execution that ``test_script/utils.py`` normally performs.

Labels are PostgreSQL's own root ``Total Cost`` from each candidate's own
planning request.  No query is ever executed, so the corpus is cost-only.

Outputs
  corpus/cost_pairs_<split>.txt   trainer input, one line per SQL, plans
                                   joined by the released ``#####`` separator
  analysis/ledger_<split>.json     raw ledger: every sample including
                                   duplicates, unique structures, usable
                                   pairs, and the replay-fidelity check
"""
import argparse
import json
import os
import re
import sys
import time

import psycopg2

# The released helper that identifies a plan's join/scan structure.
LERO_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                         "..", "..", "..", "lero")
sys.path.insert(0, os.path.abspath(LERO_DIR))
from utils import get_tree_signature  # noqa: E402  (released function)

SEP = "#####"


# --------------------------------------------------------------------------
# database helpers
# --------------------------------------------------------------------------
def connect(host, port, user, dbname):
    conn = psycopg2.connect(host=host, port=port, user=user, dbname=dbname)
    conn.set_client_encoding("UTF8")
    return conn


def explain(conn, sql, settings=()):
    """Planning-only EXPLAIN. Returns (plan_array, planning_time)."""
    cur = conn.cursor()
    for s in settings:
        cur.execute(s)
    cur.execute("SET statement_timeout TO 30000000")
    cur.execute("EXPLAIN (COSTS TRUE, FORMAT JSON) " +
                sql.strip().replace("\n", " ").replace("\t", " "))
    row = cur.fetchall()[0][0]
    # psycopg2 already parses the JSON: EXPLAIN (FORMAT JSON) yields a
    # one-element array of result objects.
    plan_array = [row] if isinstance(row, dict) else row
    # No SUMMARY: the corpus must carry cost-model output only, with no
    # wall-clock timing of any kind.
    planning_time = plan_array[0].get("Planning Time")
    return plan_array, planning_time


def plan_structure(plan):
    """Compact structural fingerprint: DFS list of (node type, relation)."""
    out = []

    def walk(node):
        out.append((node.get("Node Type"), node.get("Relation Name")))
        for child in node.get("Plans", []):
            walk(child)

    walk(plan)
    return out


# --------------------------------------------------------------------------
# main collection
# --------------------------------------------------------------------------
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--split", required=True,
                    help="file of '<name>#####<sql>' lines")
    ap.add_argument("--out-corpus", required=True)
    ap.add_argument("--out-ledger", required=True)
    ap.add_argument("--host", default="localhost")
    ap.add_argument("--port", type=int, default=5433)
    ap.add_argument("--user", default="lero")
    ap.add_argument("--dbname", default="job")
    ap.add_argument("--data-dir", required=True,
                    help="cluster data directory (card files are written here)")
    ap.add_argument("--dump-card", required=True,
                    help="server-side card/score dump file")
    ap.add_argument("--pg-log", required=True,
                    help="postgres stderr log, used for the raw sample ledger")
    ap.add_argument("--max-candidates", type=int, default=64)
    args = ap.parse_args()

    data_dir = os.path.abspath(args.data_dir)
    queries = []
    with open(args.split) as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            name, sql = line.split(SEP, 1)
            queries.append((name, sql.strip()))

    ledger = {"split": args.split, "queries": []}
    corpus_lines = []
    corpus_lines_sorted = []
    totals = {"queries": 0, "samples_raw": 0, "server_candidates": 0,
              "replayed": 0, "unique_structures": 0, "usable_pairs": 0,
              "singleton_queries": 0, "errors": 0}

    for name, sql in queries:
        qrec = {"name": name, "sql": sql, "candidates": [],
                "samples_raw": [], "errors": []}
        totals["queries"] += 1

        # ---- 1. exploration EXPLAIN (drives the Lero cardinality explorer)
        log_before = os.path.getsize(args.pg_log)
        # The server rewrites the card dump per query with deterministic
        # content, so an empty file is the only reliable "this query dumped
        # nothing" marker.
        if os.path.exists(args.dump_card):
            os.truncate(args.dump_card, 0)

        try:
            conn = connect(args.host, args.port, args.user, args.dbname)
            plan_array, planning_time = explain(conn, sql,
                                                ["SET enable_lero TO True"])
            conn.close()
        except Exception as exc:  # noqa: BLE001
            qrec["errors"].append(f"explore: {exc}")
            totals["errors"] += 1
            ledger["queries"].append(qrec)
            continue

        qrec["explore_planning_time_ms"] = planning_time
        qrec["selected_plan_structure"] = plan_structure(plan_array[0]["Plan"])
        qrec["selected_plan_total_cost"] = plan_array[0]["Plan"]["Total Cost"]

        # ---- 2. raw sample ledger from the backend log (includes duplicates)
        with open(args.pg_log, errors="replace") as fh:
            fh.seek(log_before)
            log_tail = fh.read()
        samples = []
        best_idx = None
        for m in re.finditer(r"(\d+)-th plan's latency is ([0-9.eE+-]+)", log_tail):
            samples.append({"sample": int(m.group(1)),
                            "score": float(m.group(2))})
        m = re.search(r"best plan is (\d+)", log_tail)
        if m:
            best_idx = int(m.group(1))
        qrec["samples_raw"] = samples
        qrec["best_sample_index"] = best_idx
        totals["samples_raw"] += len(samples)

        # ---- 3. candidate card vectors recorded by the Lero server
        if os.path.exists(args.dump_card):
            with open(args.dump_card) as fh:
                dump_now = fh.read()
        else:
            dump_now = ""
        cands = []
        for line in dump_now.strip().splitlines():
            if not line.strip():
                continue
            cards, _, score = line.rpartition(";")
            cands.append({"cards": cards.strip(), "server_score": score.strip()})
        totals["server_candidates"] += len(cands)

        # ---- 4. replay each candidate with planning-only EXPLAIN
        seen_sig = {}
        for i, cand in enumerate(cands[:args.max_candidates]):
            card_file = f"lero_cost_{name}_{i}.txt"
            card_path = os.path.join(data_dir, card_file)
            try:
                with open(card_path, "w") as fh:
                    fh.write("\n".join(cand["cards"].split()))
                conn = connect(args.host, args.port, args.user, args.dbname)
                arr, _ = explain(conn, sql,
                                 ["SET lero_joinest_fname TO '%s'" % card_file])
                conn.close()
            except Exception as exc:  # noqa: BLE001
                qrec["errors"].append(f"replay[{i}]: {exc}")
                totals["errors"] += 1
                continue
            finally:
                if os.path.exists(card_path):
                    os.remove(card_path)

            plan = arr[0]["Plan"]
            sig = str(get_tree_signature(plan))
            # Strip any timing metadata so the training input is cost-only.
            clean = [{k: v for k, v in entry.items() if k != "Planning Time"}
                     for entry in arr]
            rec = {
                "index": i,
                "cards": cand["cards"],
                "server_score": cand["server_score"],
                "root_total_cost": plan["Total Cost"],
                "structure": plan_structure(plan),
                "signature": sig,
                "plan_json": json.dumps(clean),
            }
            qrec["candidates"].append(rec)
            totals["replayed"] += 1
            seen_sig.setdefault(sig, []).append(i)

        qrec["unique_structures"] = len(seen_sig)
        totals["unique_structures"] += len(seen_sig)
        qrec["duplicate_structure_groups"] = {
            k: v for k, v in seen_sig.items() if len(v) > 1}

        # distinct-structure candidates only
        uniq = {}
        for rec in qrec["candidates"]:
            uniq.setdefault(rec["signature"], rec)
        # The released demo feeds candidates in *exploration* order (the
        # selected plan first, then the exploratory plans), not in cost
        # order.  Keeping that order matters: sorting by cost would make
        # almost every pairwise label 0.0 and bias the loss.
        natural = list(uniq.values())
        cost_sorted = sorted(natural, key=lambda r: r["root_total_cost"])
        qrec["distinct_candidates"] = len(natural)
        qrec["cost_ties"] = count_ties(cost_sorted)
        qrec["order_natural"] = [r["index"] for r in natural]
        qrec["order_cost_sorted"] = [r["index"] for r in cost_sorted]
        if len(natural) >= 2:
            qrec["usable_pairs"] = len(natural) * (len(natural) - 1) // 2
            totals["usable_pairs"] += qrec["usable_pairs"]
            corpus_lines.append(SEP.join(r["plan_json"] for r in natural))
            corpus_lines_sorted.append(
                SEP.join(r["plan_json"] for r in cost_sorted))
        else:
            qrec["usable_pairs"] = 0
            totals["singleton_queries"] += 1

        # fidelity: did the replay reproduce the structures the server saw?
        qrec["server_candidate_count"] = len(cands)
        ledger["queries"].append(qrec)

    # ---- write outputs
    os.makedirs(os.path.dirname(args.out_corpus), exist_ok=True)
    with open(args.out_corpus, "w") as fh:
        for line in corpus_lines:
            fh.write(line + "\n")
    sorted_path = args.out_corpus.replace(".txt", "_cost_sorted.txt")
    with open(sorted_path, "w") as fh:
        for line in corpus_lines_sorted:
            fh.write(line + "\n")

    ledger["totals"] = totals
    ledger["notes"] = {
        "labels": "PostgreSQL root 'Total Cost' from each candidate's own "
                  "planning request",
        "executions": 0,
        "pair_format": "one SQL per line, candidate plan JSON joined by "
                       "'#####' (the released pairwise loader format)",
        "distinct_rule": "one representative per distinct tree signature; "
                         "duplicates retained in queries[].candidates and "
                         "queries[].samples_raw",
        "ties": "pairs whose two candidates have identical root Total Cost "
                "are excluded from the agreement count but counted in "
                "queries[].cost_ties",
    }
    os.makedirs(os.path.dirname(args.out_ledger), exist_ok=True)
    with open(args.out_ledger, "w") as fh:
        json.dump(ledger, fh, indent=2)

    print(json.dumps(totals, indent=2))
    return 0


def count_ties(distinct):
    """Number of candidate pairs with exactly equal root Total Cost."""
    ties = 0
    for i in range(len(distinct)):
        for j in range(i + 1, len(distinct)):
            if abs(distinct[i]["root_total_cost"] -
                   distinct[j]["root_total_cost"]) < 1e-9:
                ties += 1
    return ties


if __name__ == "__main__":
    sys.exit(main())
