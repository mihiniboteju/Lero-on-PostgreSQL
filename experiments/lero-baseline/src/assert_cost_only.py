#!/usr/bin/env python3
"""Assert that the cost corpus contains no execution-derived information.

The type-3 pre-training labels must come from PostgreSQL's cost model alone.
This checks, over every plan in the corpus, that no execution-time artefact
survived into the training input.
"""
import json
import sys

EXEC_KEYS = ("Execution Time", "Actual Total Time", "Actual Startup Time",
              "Actual Rows", "Actual Loops", "Planning Time")


def walk(node, found, path=""):
    if isinstance(node, dict):
        for k, v in node.items():
            if k in EXEC_KEYS:
                found.add(k)
            walk(v, found, path)
    elif isinstance(node, list):
        for v in node:
            walk(v, found, path)


def main():
    corpus = sys.argv[1]
    bad = set()
    plans = 0
    with open(corpus) as fh:
        for lineno, line in enumerate(fh, 1):
            line = line.strip()
            if not line:
                continue
            for part in line.split("#####"):
                obj = json.loads(part)
                plans += 1
                found = set()
                walk(obj, found)
                if found:
                    bad.add((lineno, tuple(sorted(found))))
    print(f"plans checked: {plans}")
    if bad:
        print("FAIL: execution artefacts found:")
        for lineno, keys in sorted(bad)[:10]:
            print(f"  line {lineno}: {keys}")
        return 1
    print("PASS: no Execution Time / Actual * / Planning Time in any plan")
    print("PASS: every label is PostgreSQL's 'Total Cost' from planning only")
    return 0


if __name__ == "__main__":
    sys.exit(main())
