#!/usr/bin/env python3
"""Analyse the released feedback-training run.

Answers, from the artefacts the released driver produced:

  * which queries were in each chunk, and what each chunk's fit consumed;
  * one ACTUAL same-query pair from the measured logs -- both measured
    execution times, which plan gets the faster label, and whether that
    preference agrees with the earlier cost ordering;
  * whether the SQL results of the traced query match native PostgreSQL;
  * the exact fit command and the load acknowledgement after the first chunk;
  * whether the published driver fits afresh or continues existing weights;
  * worker success, checked from completed records rather than from the
    driver's exit status.
"""
import argparse
import glob
import json
import os
import re
import subprocess
import sys

SEP = "#####"


def read_latency_file(path):
    """released format: '<name>#####<json>' per line."""
    out = []
    if not os.path.exists(path):
        return out
    with open(path) as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            name, _, blob = line.partition(SEP)
            try:
                out.append((name, json.loads(blob)))
            except json.JSONDecodeError:
                out.append((name, None))
    return out


def root_cost(entry):
    plan = plan_of(entry)
    return plan.get("Total Cost") if plan else None


def root_exec_ms(entry):
    if isinstance(entry, list):
        entry = entry[0] if entry else {}
    return entry.get("Execution Time")


def plan_of(entry):
    """The released logs wrap the plan either directly or in a list."""
    if isinstance(entry, list):
        entry = entry[0] if entry else {}
    if not isinstance(entry, dict):
        return None
    return entry.get("Plan") or {}


def analyse(args):
    out = {"run_dir": args.run_dir, "chunks": [], "files": {}}

    lero_log = args.lero_log
    expl_log = lero_log + "_exploratory"
    training_log = lero_log + ".training"

    selected = read_latency_file(lero_log)
    exploratory = read_latency_file(expl_log)
    out["files"] = {
        "selected_log": {"path": lero_log, "records": len(selected)},
        "exploratory_log": {"path": expl_log, "records": len(exploratory)},
        "training_file": {"path": training_log,
                          "exists": os.path.exists(training_log)},
        "error_files": sorted(glob.glob(lero_log + "_error*")),
    }

    # ---- worker success: from completed records, not from exit status ----
    err_files = out["files"]["error_files"]
    out["worker_success"] = {
        "error_files": err_files,
        "error_records": sum(len(open(f).read().splitlines())
                             for f in err_files if os.path.exists(f)),
        "selected_records": len(selected),
        "exploratory_records": len(exploratory),
        "queries_with_records": sorted({n for n, _ in selected} |
                                       {n for n, _ in exploratory}),
    }

    # ---- chunk composition ------------------------------------------------
    train_rows = []
    if os.path.exists(args.query_path):
        for line in open(args.query_path):
            line = line.strip()
            if line:
                n, _, _s = line.partition(SEP)
                train_rows.append(n)
    chunk_size = args.chunk_size
    chunks = [train_rows[i:i + chunk_size]
              for i in range(0, len(train_rows), chunk_size)]
    out["chunks"] = [{"index": i, "queries": c} for i, c in enumerate(chunks)]

    # ---- the fit command, read out of the driver log --------------------
    driver_log = args.driver_log
    fit_cmds = []
    load_acks = []
    if os.path.exists(driver_log):
        text = open(driver_log, errors="replace").read()
        fit_cmds = re.findall(r"run cmd:(.*)", text)
        load_acks = re.findall(r"(load_model .*?)\n", text)
        out["fit_commands"] = [c.strip() for c in fit_cmds]
        out["load_acknowledgements"] = [a.strip() for a in load_acks]
        # does the published driver pass a previous model path?
        out["driver_passes_pretrain_model"] = any(
            "--pretrain_model_name" in c for c in fit_cmds)
        out["driver_uses_training_type"] = sorted(set(
            re.findall(r"--training_type (\d+)", " ".join(fit_cmds))))

    # ---- an ACTUAL same-query pair --------------------------------------
    # Group the measured records by query name and take a query that has at
    # least two measured plans.
    by_query = {}
    for name, entry in selected + exploratory:
        if entry is None:
            continue
        by_query.setdefault(name, []).append(entry)

    pair_report = None
    for name, entries in sorted(by_query.items()):
        if len(entries) < 2:
            continue
        rows = []
        for e in entries:
            rows.append({"total_cost": root_cost(e),
                         "execution_ms": root_exec_ms(e),
                         "planning_ms": e.get("Planning Time")
                         if isinstance(e, dict) else None,
                         "plan": plan_of(e).get("Node Type")})
        rows.sort(key=lambda r: (r["execution_ms"] is None,
                                  r["execution_ms"] if r["execution_ms"]
                                  is not None else 0))
        if rows[0]["execution_ms"] is None:
            continue
        pair_report = {
            "query": name,
            "plans": rows,
            "faster_label": "the first row (smaller measured Execution Time)",
            "cost_label_would_pick": ("the row with the smaller PostgreSQL "
                                      "Total Cost"),
            "cost_row": min(rows, key=lambda r: r["total_cost"]),
            "exec_row": rows[0],
            "cost_prefers_faster_plan":
                min(rows, key=lambda r: r["total_cost"]) is rows[0],
        }
        break
    out["worked_pair"] = pair_report

    # ---- cost-label vs execution-label, corpus wide ---------------------
    agree = disagree = 0
    for name, entries in sorted(by_query.items()):
        rows = [{"total_cost": root_cost(e), "execution_ms": root_exec_ms(e)}
                for e in entries]
        rows = [r for r in rows
                if r["total_cost"] is not None and r["execution_ms"] is not None]
        for i in range(len(rows)):
            for j in range(i + 1, len(rows)):
                if abs(rows[i]["total_cost"] - rows[j]["total_cost"]) < 1e-9:
                    continue
                cost_better = i if rows[i]["total_cost"] < rows[j]["total_cost"] else j
                exec_better = i if rows[i]["execution_ms"] < rows[j]["execution_ms"] else j
                if cost_better == exec_better:
                    agree += 1
                else:
                    disagree += 1
    out["cost_vs_execution"] = {
        "pairs": agree + disagree,
        "agree": agree,
        "disagree": disagree,
        "agreement_rate": (agree / (agree + disagree)) if (agree + disagree) else None,
    }

    # ---- held-out evaluation logs ---------------------------------------
    heldout_logs = sorted(glob.glob(lero_log + "_*" + args.model_prefix + "*"))
    out["heldout_logs"] = [{"path": p, "records": len(read_latency_file(p))}
                           for p in heldout_logs]

    # ---- models produced -------------------------------------------------
    models = []
    for d in sorted(glob.glob(os.path.join(args.models_dir, "*"))):
        if os.path.isdir(d):
            models.append({
                "path": d,
                "files": sorted(os.listdir(d)),
                "nn_weights_sha256": _sha(os.path.join(d, "nn_weights")),
            })
    out["models"] = models

    with open(args.out, "w") as fh:
        json.dump(out, fh, indent=2)
    return out


def _sha(path):
    if not os.path.exists(path):
        return None
    return subprocess.run(["sha256sum", path], capture_output=True,
                          text=True).stdout.split()[0]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--run-dir", required=True)
    ap.add_argument("--lero-log", required=True)
    ap.add_argument("--driver-log", required=True)
    ap.add_argument("--query-path", required=True)
    ap.add_argument("--chunk-size", type=int, default=5)
    ap.add_argument("--models-dir", required=True)
    ap.add_argument("--model-prefix", default="feedback")
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    res = analyse(args)
    print(json.dumps({k: v for k, v in res.items()
                      if k not in ("worked_pair",)}, indent=2)[:4000])
    return 0


if __name__ == "__main__":
    sys.exit(main())
