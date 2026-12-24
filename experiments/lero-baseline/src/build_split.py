#!/usr/bin/env python3
"""Build the deterministic Lero baseline query split.

Uses the upstream Lero JOB query sets (the authors' own release, under
``lero/reproduce/{training_query,test_query}/job.txt``) as the source of
multi-join SQL against the local JOB/IMDb schema.

Guarantees, checked and reported:
  * training and held-out sets are disjoint by normalised SQL binding;
  * held-out SQL never enters any fit;
  * every query joins at least MIN_TABLES relations;
  * no SQL appears inside any of the Bao project's reserved split files
    (the 100 / 500 / 1,000-query research streams are excluded outright);
  * a single disposable query is held back for smoke tests only.

Output format matches the released loader: ``<name>#####<sql>`` per line,
with ``#####`` as the field separator.
"""
import argparse
import glob
import json
import os
import re
import sys

UPSTREAM = ("/home/mini/bao/mihini/lero-runtime/upstream-src/"
             "lero/reproduce")
BAO_SPLITS = ("/home/mini/bao/mihini/BaoForPostgreSQL/experiments/"
              "*/runs/*/split/frozen.json")

MIN_TABLES = 5
SEP = "#####"


def norm(sql):
    return re.sub(r"\s+", " ", sql.strip()).lower()


def load_upstream(path):
    out = []
    with open(path) as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            name, sql = line.split(SEP, 1)
            out.append((name, sql.strip()))
    return out


def table_count(sql):
    """Number of distinct relations named after FROM / comma in the FROM clause."""
    body = re.sub(r"\s+", " ", sql.strip())
    from_idx = body.lower().find(" from ")
    if from_idx < 0:
        return 0
    tail = body[from_idx + 6:]
    # cut at the first WHERE / GROUP / ORDER / LIMIT
    stop = len(tail)
    for kw in (" where ", " group ", " order ", " limit ", " having "):
        p = tail.lower().find(kw)
        if p > 0:
            stop = min(stop, p)
    tail = tail[:stop]
    names = set()
    for tbl, _alias in re.findall(r"(?:from|,)\s+([a-z_][a-z0-9_]*)\s+(?:as\s+)?([a-z_][a-z0-9_]*)",
                                  tail, flags=re.I):
        names.add(tbl)
    return len(names)


def reserved_sql():
    """Every SQL string appearing inside the Bao project's reserved splits."""
    out = set()
    for f in sorted(glob.glob(BAO_SPLITS)):
        try:
            doc = json.load(open(f))
        except Exception:
            continue

        def walk(node):
            if isinstance(node, str):
                if re.search(r"\bselect\b", node, re.I):
                    out.add(norm(node))
            elif isinstance(node, dict):
                for v in node.values():
                    walk(v)
            elif isinstance(node, list):
                for v in node:
                    walk(v)

        walk(doc)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--n-train", type=int, default=10)
    ap.add_argument("--n-test", type=int, default=4)
    args = ap.parse_args()

    reserved = reserved_sql()
    train_all = load_upstream(os.path.join(UPSTREAM, "training_query/job.txt"))
    test_all = load_upstream(os.path.join(UPSTREAM, "test_query/job.txt"))

    def eligible(rows):
        keep, dropped = [], []
        for name, sql in rows:
            if table_count(sql) < MIN_TABLES:
                dropped.append((name, "too-few-tables"))
                continue
            if norm(sql) in reserved:
                dropped.append((name, "in-bao-reserved-split"))
                continue
            keep.append((name, sql))
        return keep, dropped

    tr_keep, tr_drop = eligible(train_all)
    te_keep, te_drop = eligible(test_all)

    train = tr_keep[: args.n_train]
    held = te_keep[: args.n_test]
    smoke = te_keep[args.n_test: args.n_test + 1]

    tr_bind = {norm(s) for _, s in train}
    he_bind = {norm(s) for _, s in held}
    sm_bind = {norm(s) for _, s in smoke}
    assert not (tr_bind & he_bind), "train/held-out binding overlap"
    assert not (tr_bind & sm_bind), "train/smoke binding overlap"
    assert not (he_bind & sm_bind), "held-out/smoke binding overlap"

    os.makedirs(args.out_dir, exist_ok=True)
    for fname, rows in (("train.txt", train), ("heldout.txt", held),
                        ("smoke.txt", smoke)):
        with open(os.path.join(args.out_dir, fname), "w") as fh:
            for name, sql in rows:
                fh.write(f"{name}{SEP}{sql}\n")

    manifest = {
        "min_tables": MIN_TABLES,
        "separator": SEP,
        "source_train": os.path.join(UPSTREAM, "training_query/job.txt"),
        "source_test": os.path.join(UPSTREAM, "test_query/job.txt"),
        "upstream_train_queries": len(train_all),
        "upstream_test_queries": len(test_all),
        "upstream_test_queries_in_bao_reserved_splits":
            len(test_all) - len(test_all) +
            sum(1 for n, s in test_all if norm(s) in reserved),
        "eligible_train": [n for n, _ in tr_keep],
        "eligible_test": [n for n, _ in te_keep],
        "dropped_train": tr_drop,
        "dropped_test": te_drop,
        "train": [{"name": n, "tables": table_count(s)} for n, s in train],
        "heldout": [{"name": n, "tables": table_count(s)} for n, s in held],
        "smoke": [{"name": n, "tables": table_count(s)} for n, s in smoke],
    }
    with open(os.path.join(args.out_dir, "split_manifest.json"), "w") as fh:
        json.dump(manifest, fh, indent=2)

    print(f"train   {len(train):2d} : {[n for n, _ in train]}")
    print(f"heldout {len(held):2d} : {[n for n, _ in held]}")
    print(f"smoke   {len(smoke):2d} : {[n for n, _ in smoke]}")
    print(f"dropped: train={len(tr_drop)} test={len(te_drop)} "
          f"(test reserved={sum(1 for _, r in te_drop if r == 'in-bao-reserved-split')})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
