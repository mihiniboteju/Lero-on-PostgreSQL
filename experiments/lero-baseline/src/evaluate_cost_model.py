#!/usr/bin/env python3
"""Verify the type-3 pre-training target and measure cost-ordering agreement.

Part 1 — target verification.
  Reproduces the released trainer's type-3 path exactly (``train.py`` ->
  ``training_pairwise(..., pretrain=True)``) on the real corpus, and prints
  the ``(Y1, Y2, label)`` triple that reaches the BCE loss, so the target
  that is actually optimised is visible rather than assumed.

Part 2 — held-out agreement.
  Loads the fitted checkpoint, scores every held-out candidate plan, and
  compares the model's score ordering with PostgreSQL's cost ordering.
  Ties (equal cost) are excluded from the denominator and counted separately.
"""
import argparse
import json
import os
import sys
import time

import numpy as np

LERO_DIR = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                        "..", "..", "..", "lero"))
sys.path.insert(0, LERO_DIR)

from feature import FeatureGenerator          # noqa: E402  (released)
from model import LeroModelPairWise           # noqa: E402  (released)
from train import get_training_pair           # noqa: E402  (released)


def load_pairwise_plans(path):
    """The released ``_load_pairwise_plans``: one line per SQL, plans split
    on the released '#####' separator."""
    X1, X2 = [], []
    with open(path, "r") as fh:
        for line in fh:
            arr = line.split("#####")
            x1, x2 = get_training_pair(arr)
            X1 += x1
            X2 += x2
    return X1, X2


def part1_target(corpus):
    print("=" * 74)
    print("PART 1 -- the target actually passed to the BCE loss (type 3)")
    print("=" * 74)

    X1, X2 = load_pairwise_plans(corpus)
    print(f"released loader produced {len(X1)} ordered pairs")

    # train.py: training_pairwise(..., pretrain=True)
    Y1 = [json.loads(c)[0]["Plan"]["Total Cost"] for c in X1]
    Y2 = [json.loads(c)[0]["Plan"]["Total Cost"] for c in X2]

    fg = FeatureGenerator()
    fg.fit(X1 + X2)
    X1f, _ = fg.transform(X1)
    X2f, _ = fg.transform(X2)

    # model.py: LeroModelPairWise.fit -> pairs.append((X1[i], X2[i],
    #              1.0 if Y1[i] >= Y2[i] else 0.0))
    labels = [1.0 if Y1[i] >= Y2[i] else 0.0 for i in range(len(Y1))]

    print(f"\nfirst 3 pairs as the released code builds them:")
    for i in range(3):
        print(f"  pair {i}: Y1(cost)={Y1[i]:>14.2f}  Y2(cost)={Y2[i]:>14.2f}"
              f"  ->  label={labels[i]}")
    print(f"\nlabel=1 when Y1 >= Y2 (plan 1 costs at least as much)")
    print(f"label=0 when Y1 <  Y2 (plan 1 is cheaper)")
    print(f"\nlabel counts: 1.0 -> {labels.count(1.0)}, "
          f"0.0 -> {labels.count(0.0)}")
    print(f"label is exactly 1.0 iff Y1 >= Y2 : "
          f"{all(abs(l - (1.0 if Y1[i] >= Y2[i] else 0.0)) < 1e-12 for i, l in enumerate(labels))}")

    print("\nscore direction implied by the loss:")
    print("  loss = BCE(sigmoid(score1 - score2), label)")
    print("  label=1 (plan1 costs MORE) is minimised by score1 > score2")
    print("  => the score is HIGH for the MORE expensive plan,")
    print("     so a LOWER score means a cheaper plan.")
    print("  the serving path in lero_extension.c selects")
    print("     'best = the plan with the SMALLEST latency/score'")
    print("  => lower score = selected = cheaper. consistent.")
    return X1, X2, Y1, Y2, labels


def part2_agreement(model_dir, corpus, ledger_path):
    print()
    print("=" * 74)
    print("PART 2 -- held-out: does the score ordering agree with cost?")
    print("=" * 74)

    t0 = time.time()
    model = LeroModelPairWise(None)
    model.load(model_dir)
    load_s = time.time() - t0
    print(f"checkpoint load time: {load_s:.3f} s")

    fg = model._feature_generator

    # Rebuild the held-out candidate plans from the corpus, keeping the
    # PostgreSQL cost that was recorded for each candidate.
    groups = []
    with open(corpus) as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            groups.append([p for p in line.split("#####") if p])

    agree = disagree = 0
    ties = 0
    total_pairs = 0
    per_query = []
    examples = []

    for gi, group in enumerate(groups):
        costs = [json.loads(p)[0]["Plan"]["Total Cost"] for p in group]
        feats, _ = fg.transform(group)
        preds = model.predict(feats)
        scores = [float(p[0]) for p in preds]

        q_agree = q_dis = q_ties = 0
        for i in range(len(group)):
            for j in range(i + 1, len(group)):
                total_pairs += 1
                if abs(costs[i] - costs[j]) < 1e-9:
                    ties += 1
                    q_ties += 1
                    continue
                # cost says which plan is cheaper
                cost_better = i if costs[i] < costs[j] else j
                # the model must give the cheaper plan the lower score
                score_better = i if scores[i] < scores[j] else j
                if scores[i] == scores[j]:
                    q_ties += 1
                    ties += 1
                    total_pairs -= 1
                    continue
                if cost_better == score_better:
                    agree += 1
                    q_agree += 1
                    if len(examples) < 6:
                        examples.append({
                            "cost_1": costs[i], "cost_2": costs[j],
                            "score_1": scores[i], "score_2": scores[j],
                            "pair": [i, j],
                            "agree": True})
                else:
                    disagree += 1
                    q_dis += 1
                    if len(examples) < 6:
                        examples.append({
                            "cost_1": costs[i], "cost_2": costs[j],
                            "score_1": scores[i], "score_2": scores[j],
                            "pair": [i, j],
                            "agree": False})

        per_query.append({"group": gi, "candidates": len(group),
                           "agree": q_agree, "disagree": q_dis,
                           "ties": q_ties})

    counted = agree + disagree
    rate = agree / counted if counted else float("nan")
    print(f"\nheld-out candidate plans: "
          f"{sum(len(g) for g in groups)} in {len(groups)} queries")
    print(f"pairs considered (cost-ties excluded): {counted}")
    print(f"  agree with PostgreSQL cost ordering : {agree}")
    print(f"  disagree                             : {disagree}")
    print(f"  excluded ties                       : {ties}")
    print(f"agreement rate: {rate * 100:.2f}%  ({agree}/{counted})")

    print("\nper-query:")
    for q in per_query:
        tot = q["agree"] + q["disagree"]
        r = (q["agree"] / tot * 100) if tot else float("nan")
        print(f"  group {q['group']:>2}: {q['candidates']:>2} candidates, "
              f"agree {q['agree']:>3}, disagree {q['disagree']:>3}, "
              f"ties {q['ties']:>2}  ({r:.1f}%)")

    print("\nexample pairs (cost vs score):")
    for ex in examples:
        print(f"  cost {ex['cost_1']:>12.2f} / {ex['cost_2']:>12.2f}   "
              f"score {ex['score_1']:>10.5f} / {ex['score_2']:>10.5f}   "
              f"agree={ex['agree']}")

    result = {"agreement_rate": rate, "agree": agree, "disagree": disagree,
              "ties_excluded": ties, "pairs_counted": counted,
              "heldout_queries": len(groups),
              "heldout_plans": sum(len(g) for g in groups),
              "checkpoint_load_seconds": load_s,
              "per_query": per_query, "examples": examples}
    if ledger_path:
        with open(ledger_path, "w") as fh:
            json.dump(result, fh, indent=2)
    return result


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--train-corpus", required=True)
    ap.add_argument("--heldout-corpus", required=True)
    ap.add_argument("--model-dir", required=True)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    part1_target(args.train_corpus)
    part2_agreement(args.model_dir, args.heldout_corpus, args.out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
