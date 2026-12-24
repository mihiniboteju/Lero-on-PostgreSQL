#!/usr/bin/env python3
"""Load a checkpoint and score a held-out query's candidate plans.

Used to verify that the explicitly-tuned type-1 continuation checkpoint
loads and produces a usable score ordering on a held-out query.
"""
import argparse
import json
import os
import sys

LERO_DIR = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                        "..", "..", "..", "lero"))
sys.path.insert(0, LERO_DIR)
from model import LeroModelPairWise  # noqa: E402  (released)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model-dir", required=True)
    ap.add_argument("--corpus", required=True)
    ap.add_argument("--group", type=int, default=0)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    groups = []
    with open(args.corpus) as fh:
        for line in fh:
            line = line.strip()
            if line:
                groups.append([p for p in line.split("#####") if p])

    group = groups[args.group]
    costs = [json.loads(p)[0]["Plan"]["Total Cost"] for p in group]

    model = LeroModelPairWise(None)
    model.load(args.model_dir)
    fg = model._feature_generator
    feats, _ = fg.transform(group)
    scores = [float(p[0]) for p in model.predict(feats)]

    agree = disagree = 0
    for i in range(len(group)):
        for j in range(i + 1, len(group)):
            if abs(costs[i] - costs[j]) < 1e-9:
                continue
            if (costs[i] < costs[j]) == (scores[i] < scores[j]):
                agree += 1
            else:
                disagree += 1

    out = {
        "model_dir": args.model_dir,
        "group": args.group,
        "candidates": len(group),
        "rows": [{"index": i, "postgres_total_cost": costs[i],
                  "lero_score": scores[i]} for i in range(len(group))],
        "pairs": agree + disagree,
        "agree_with_cost": agree,
        "disagree": disagree,
        "agreement_rate": (agree / (agree + disagree)) if (agree + disagree) else None,
        "lowest_score_index": min(range(len(scores)), key=lambda i: scores[i]),
        "lowest_cost_index": min(range(len(costs)), key=lambda i: costs[i]),
    }
    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    with open(args.out, "w") as fh:
        json.dump(out, fh, indent=2)
    print(json.dumps({k: v for k, v in out.items() if k != "rows"}, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
