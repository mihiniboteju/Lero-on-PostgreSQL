#!/usr/bin/env python3
"""Decisive test: what did the SHIPPED checkpoint learn -- cost or execution time?

The paper (Sec. 3.2) says pre-training feeds synthetic plans into the
*native cost model* and derives labels from the estimated plan costs, so a
paper-style pre-trained model must order plans by PostgreSQL's Total Cost.

This takes the measured plans from the feedback run -- where each plan's
JSON, its PostgreSQL Total Cost and its measured Execution Time are all
available -- and asks the shipped checkpoint which ordering it reproduces:

  * cost-agreement  = pairs where the checkpoint's score order matches the
    Total Cost order,
  * exec-agreement  = pairs where it matches the measured Execution Time
    order.

The model whose order matches cost is cost-pre-trained; the model whose
order matches execution time was trained on the online stage.
"""
import argparse
import json
import os
import sys

LERO_DIR = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                        "..", "..", "..", "lero"))
sys.path.insert(0, LERO_DIR)
from model import LeroModelPairWise  # noqa: E402  (released)

SEP = "#####"


def load_measured(log_paths):
    """query name -> list of (plan_json_str, total_cost, execution_ms)."""
    out = {}
    for path in log_paths:
        if not os.path.exists(path):
            continue
        for line in open(path):
            line = line.strip()
            if not line:
                continue
            name, _, blob = line.partition(SEP)
            try:
                entry = json.loads(blob)
            except json.JSONDecodeError:
                continue
            if isinstance(entry, list):
                entry = entry[0] if entry else {}
            plan = entry.get("Plan")
            if not plan:
                continue
            cost = plan.get("Total Cost")
            exec_ms = entry.get("Execution Time")
            if cost is None or exec_ms is None:
                continue
            out.setdefault(name, []).append(
                (json.dumps(entry), float(cost), float(exec_ms)))
    return out


def agreement(scores, keys):
    """How often the score order matches the `keys` order."""
    agree = disagree = 0
    n = len(scores)
    for i in range(n):
        for j in range(i + 1, n):
            a, b = keys[i], keys[j]
            if abs(a - b) < 1e-9:
                continue
            key_better = i if a < b else j
            score_better = i if scores[i] < scores[j] else j
            if key_better == score_better:
                agree += 1
            else:
                disagree += 1
    return agree, disagree


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--logs", nargs="+", required=True)
    ap.add_argument("--models", nargs="+", required=True)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    measured = load_measured(args.logs)
    rows = []
    print(f"{'model':34s} {'cost-agree':>12s} {'exec-agree':>12s}  pairs")
    for mpath in args.models:
        model = LeroModelPairWise(None)
        model.load(mpath)
        fg = model._feature_generator
        c_ag = c_dis = e_ag = e_dis = 0
        for qname, items in sorted(measured.items()):
            if len(items) < 2:
                continue
            json_strs = [i[0] for i in items]
            costs = [i[1] for i in items]
            execs = [i[2] for i in items]
            feats, _ = fg.transform(json_strs)
            scores = [float(p[0]) for p in model.predict(feats)]
            a, d = agreement(scores, costs)
            c_ag += a
            c_dis += d
            a, d = agreement(scores, execs)
            e_ag += a
            e_dis += d
        pairs_c = c_ag + c_dis
        pairs_e = e_ag + e_dis
        rate_c = c_ag / pairs_c if pairs_c else float("nan")
        rate_e = e_ag / pairs_e if pairs_e else float("nan")
        rows.append({
            "model": mpath,
            "cost_pairs": pairs_c, "cost_agree": c_ag,
            "cost_agreement_rate": rate_c,
            "exec_pairs": pairs_e, "exec_agree": e_ag,
            "exec_agreement_rate": rate_e,
        })
        print(f"{os.path.basename(os.path.dirname(mpath)) or mpath:34s} "
              f"{rate_c * 100:11.1f}% {rate_e * 100:11.1f}%  {pairs_c}")

    out = {"measured_queries": {k: len(v) for k, v in measured.items()},
           "models": rows}
    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    with open(args.out, "w") as fh:
        json.dump(out, fh, indent=2)
    print("wrote", args.out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
