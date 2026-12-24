# Lero baseline — progress log

Study: run the authors' Lero implementation (fork of `AlibabaIncubator/Lero-on-PostgreSQL`)
against its own patched PostgreSQL backend, trace one learning cycle, and report
where the released code behaves as the paper describes.

Constraints held throughout:
- **Zero LLM calls.** No generated labels, no saved teacher answers.
- **Lero only** — no Bao, no other optimizer, no external planner.
- The reserved 100-, 500- and 1,000-query research streams of the Bao project are
  **excluded**; this study uses the upstream Lero JOB query sets and a locally
  constructed cost-labelled corpus.

Full write-up: [../reports/lero-baseline.md](../reports/lero-baseline.md)

---

## Stage 0 — fork and layout — **COMPLETE**

| Item | Value |
| --- | --- |
| Fork URL | `git@github.com:mihiniboteju/Lero-on-PostgreSQL.git` |
| Upstream URL | `git@github.com:AlibabaIncubator/Lero-on-PostgreSQL.git` |
| Fork parent (verified via API) | `AlibabaIncubator/Lero-on-PostgreSQL` |
| Local root | `/home/mini/bao/mihini/Lero-on-PostgreSQL` |
| Pinned commit | `c22591ea962763d3eac11b56fc231a636ca337b6` ("rename", 2022-08-31) |
| `origin` / `upstream` | fork / authors' repo ✅ |
| Runtime root (outside both repos) | `/home/mini/bao/mihini/lero-runtime` |

Fork created through the GitHub REST API; parent verified. `gh` was absent and
was installed to `~/.local/bin/gh`; the device flow was completed on the user's
own account `mihiniboteju` — the SSH key alone cannot create a fork, because the
API needs a token.

`HANDOFF.md`, this log and `reports/lero-baseline.md` all live under the **Lero
fork** at the same relative paths. The existing `BaoForPostgreSQL` checkout and
its PostgreSQL 12 service were not modified.

---

## Stage 1 — PostgreSQL 13.1 + Lero patch — **COMPLETE**

| Item | Value |
| --- | --- |
| Source | `postgresql-13.1.tar.bz2` from ftp.postgresql.org |
| Patch | `0001-init-lero.patch`, SHA-256 `0839f2a6…70909e0` |
| `git apply --check` | clean, 12 files |
| Install prefix / data dir | `lero-runtime/pg` / `lero-runtime/data` |
| Port | **5433** (native PostgreSQL 12 on 5432 untouched) |
| `SELECT version()` | `PostgreSQL 13.1 on x86_64-pc-linux-gnu` |
| `SHOW data_directory` | `/home/mini/bao/mihini/lero-runtime/data` |
| Lero GUCs present | `enable_lero`, `lero_joinest_fname`, `lero_server_host`, `lero_server_port` |

Upstream settings applied: `geqo = off`, `max_parallel_workers = 0`,
`max_parallel_workers_per_gather = 0`, `listen_addresses = 'localhost'`.

**No compatibility patch was needed.** `bison` and `flex` are absent from the
host, but PostgreSQL 13.1 ships pre-generated `gram.c`/`scan.c`.
`--without-readline --without-icu` were passed because those development
headers are missing; neither matters to Lero. `contrib` was built so the
restored database's `pg_buffercache` extension would load.

**Upstream defect found:** `read_from_fspn_join_estimate()` in the patched
`costsize.c` calls `fscanf(fp, …)` with **no NULL check** — a missing card
file **segfaults the backend** (observed `signal 11`). The card file must
exist for the whole lifetime of a request that names it.

---

## Stage 2 — dataset and Python environment — **COMPLETE**

| Item | Value |
| --- | --- |
| Dataset | local **JOB/IMDb** (21 tables) from the Bao project |
| Dump / restore | `lero-runtime/imdb.dump` (1.28 GB) → database `job`, **0 errors** |
| Row counts | `cast_info` 36.2 M, `movie_info` 14.8 M, `movie_keyword` 4.5 M, `title` 2.5 M |
| Python | `lero-runtime/venv` (3.8.20) |
| Packages | torch 1.5.0+cpu, numpy 1.24.4, joblib 1.4.2, psycopg2-binary 2.9.10, scikit-learn 1.3.2 |

**Why this dataset:** JOB/IMDb is the authors' own research workload — upstream
ships `lero/reproduce/{training_query,test_query}/job.txt` and the `imdb_pw`
checkpoint — so the upstream query bindings are directly usable and the held-out
split can be made by SQL binding. `/usr/bin/python3.8` exists on the host, so
the released driver's hard-coded `python3.8` resolves to the isolated venv.

### Query split (`src/build_split.py`)

| Set | Count | Queries |
| --- | --- | --- |
| Training | 10 | `q0 q1 q2 q3 q5 q7 q8 q9 q12 q14` |
| Held-out | 4 | `10a.sql 10b.sql 10c.sql 11a.sql` |
| Smoke (disposable) | 1 | `11b.sql` |

Asserted by the builder: the three sets are **disjoint by normalised SQL
binding**; every query joins ≥ 5 relations; **no SQL from the Bao reserved
splits is used** — of the 113 upstream JOB test queries, **35 are inside the
Bao reserved splits** and were dropped (plus 22 training queries with fewer
than 5 relations). The upstream *training* file has **zero** overlap with the
reserved streams. Held-out SQL never enters any fit.

---

## Stage 3 — server handshake — **COMPLETE**

The released `lero/server.py` was started from `lero/` with the isolated
`server.conf` (`Port = 14567`, `ListenOn = localhost`, **no `ModelPath`**). It
logs `Listening on localhost port 14567` and **no** `Load model` line — it
starts **untrained**, `server.model = None`.

- **Lero enabled:** the hook ran, produced candidate plans
  (`WARNING: N-th plan's latency is …`) and logged `best plan is 0`; the
  server wrote its cardinality/score dump.
- **Lero disabled:** the same database returned an ordinary PostgreSQL plan
  with no server traffic.

---

## Stage 4 — offline cost-based pre-training (type 3) — **COMPLETE**

**The release has no synthetic plan generator and no pre-training corpus** —
only checkpoints (`imdb_pw`, `stats_pw`, `tpch_pw`) and `stats_db.sql`. The
paper's corpus was therefore **constructed locally** using released Lero
components only: the released cardinality explorer was driven by a planning-only
EXPLAIN with `enable_lero = on`, and each recorded cardinality vector was
replayed with `SET lero_joinest_fname` using a **planning-only** EXPLAIN.

| Split | Queries | Raw samples | Candidates | Distinct | Pairs | Ties |
| --- | --- | --- | --- | --- | --- | --- |
| Training | 10 | 400 | 129 | 129 | **862** | 0 |
| Held-out | 4 | 125 | 33 | 33 | **126** | 3 |

**Labels** are PostgreSQL's root `Total Cost` from each candidate's own
planning request. `src/assert_cost_only.py` verifies over all 162 plans that no
`Execution Time` / `Actual *` / `Planning Time` survives — **zero executions**
were used to build the corpus.

**Order matters:** the released loader builds ordered pairs with label
`1.0 iff Y1 >= Y2`. Cost-sorted order collapses the labels to 2 / 860; the
released exploration order gives a balanced **430 / 432**. The corpus uses the
exploration order; the cost-sorted variant is kept for comparison.

### The fit

````sh
cd "$L/lero"
python train.py --training_type 3 --training_data "$RUN/corpus/cost_pairs_train.txt" \
                --model_name "$RUN/models/lero_cost_model"
````

| Measurement | Value |
| --- | --- |
| Pairs to the loss | 862 |
| Fit time (100 epochs, CPU) | **147.1 s** |
| Model load time | 0.003 s |
| `nn_weights` SHA-256 | `343d05fdc7d2a955c82d0c070bc159ce0b66e1cb1de025f1dc7e43b5fbe469e7` |
| `input_feature_dim` | 37 |

**Target verified from the code** (not assumed): the type-3 triple reaching the
BCE loss is `Y1 = Total Cost`, `Y2 = Total Cost`, `label = 1.0 iff Y1 >= Y2`
(430 × 1.0, 432 × 0.0). Type 4 (cost-derived ranks) was not used.

**Score direction:** `BCE(sigmoid(s1 − s2), label)` with `label = 1` when plan 1
**costs more** is minimised by `s1 > s2` → the score is **high for the more
expensive plan**; the C hook selects `min(latency)` → **lower score = cheaper
plan = selected**. The two halves agree.

### Did it learn the starting teacher?

Held-out planning-only pairs, cost ties excluded: **88 agree, 35 disagree,
3 ties** → **agreement rate 71.54 %** (per query 76.2 / 73.3 / 77.8 / 61.9 %).

### Do the shipped checkpoints show the paper's pre-training? — **NO**

The paper (§3.2) specifies pre-training precisely: randomly generate plans
with different join orders and predicates, randomly set each sub-plan's
cardinality, feed them into the native cost model **without executing** them,
and derive the estimated plan costs as labels — so that `PlanEmb(P)` ≈
`PlanCost(P)` and Lero boots up behaving like the native optimizer.

**The release has the objective but not the procedure.** Type 3 / type 4 are
literally named "pre-training" in `train.py` and implement exactly that
objective. But the **synthetic generator, the corpus and the configuration
are absent** — not in the working tree and **not in the repository's entire
history** (3 commits; the only `random`/`shuffle` in the code is the
DataLoader's `shuffle=True`). The README's ordinary demo calls type 1, and the
"Re-produce" section just loads a shipped checkpoint.

**The three shipped checkpoints do not behave like cost-pre-trained models.**
Two independent signals:

**(a) Feature normalizer.** `FeatureGenerator.fit` adds an `Execution Time`
entry **only if** the training plan JSONs contain an `Execution Time` field —
impossible for the paper's no-execution pre-training corpus.

| Checkpoint | `input_feature_dim` | normalizer keys | `Execution Time` key? |
| --- | --- | --- | --- |
| `imdb_pw` (upstream) | 39 | Execution Time, Plan Rows, Startup Cost, Total Cost | **yes** |
| `stats_pw` (upstream) | 26 | Execution Time, Plan Rows, Startup Cost, Total Cost | **yes** |
| `tpch_pw` (upstream) | 26 | Execution Time, Plan Rows, Startup Cost, Total Cost | **yes** |
| `lero_cost_model` (type 3, here) | 37 | Plan Rows, Startup Cost, Total Cost | **no** |
| `feedback_1` (type 1, here) | 37 | Execution Time, Plan Rows, Startup Cost, Total Cost | yes |

Dimension confirms provenance: `dim = 18 + #relations` → 21 for `imdb_pw`
(IMDb), 8 for `stats_pw` (STATS), 8 for `tpch_pw` (TPC-H).

**(b) Functional test** (`src/check_checkpoint_kind.py`, 29 same-query pairs
over the 10 training queries, where each plan has both a cost and a measured
execution time):

| Checkpoint | agrees with **cost** order | agrees with **execution-time** order |
| --- | --- | --- |
| `imdb_pw` (upstream, in-domain) | 37.9 % | 53.3 % |
| `stats_pw` (upstream) | 51.7 % | 33.3 % |
| `tpch_pw` (upstream) | 34.5 % | 50.0 % |
| `lero_cost_model` (type 3, here) | **93.1 %** | 43.3 % |
| `lero_cost_tuned_type1` (type 1 continuing it) | 37.9 % | **96.7 %** |
| `feedback_1` (type 1, here) | 37.9 % | **96.7 %** |

The released type-3 path demonstrably works — fitted on a cost-only corpus it
reproduces the cost ordering on 93.1 % of training pairs (71.5 % held-out,
above). The shipped checkpoints do not show that behaviour.

*Caveat:* `stats_pw` and `tpch_pw` are out-of-domain for these JOB queries, so
their functional numbers are weak evidence and the normalizer argument carries
them. `imdb_pw` is the in-domain checkpoint and the strongest single evidence.

This bears on Stage 7: the paper's §6.5 says a **cold-start** comparator can
be worse than PostgreSQL for its first ~200 queries. If the shipped checkpoints
were fitted on execution-time labels rather than the paper's cost-based
pre-training, the released demo effectively starts without the paper's
bootstrap — consistent with Lero being slower than native on all four
held-out queries here.

---

## Stage 5 — one traced query — **COMPLETE**

Query `q1` (8 relations), artefact `analysis/trace_q1.json`.

| Count | Value |
| --- | --- |
| Foreground selection | 1 |
| Planner calls | **35** |
| Distinct structures | 16 (duplicate samples 19) |
| Training executions | 0 |
| Active checkpoint | `models/lero_cost_model` |

The candidate count is **not** a fixed constant. The server's `best plan is 34`
index counts every plan including repeats, while the card dump keeps one row
per distinct signature — different index spaces, so selection was identified by
the score minimum.

**The critical measurement:**

| Plan | PG cost | Lero score | Measured execution |
| --- | --- | --- | --- |
| **Selected by Lero** | 54 792.91 | 13.79351 | **1 428 / 1 407 / 1 367 ms** |
| Native PostgreSQL | — | — | **17.7 / 17.9 / 18.3 ms** |
| Best executed candidate | 57 653.27 | 37.89334 | 21.2 ms |

Lero chose the plan its cost model liked most — and that plan is ≈**80×**
slower than native. Result check (`analysis/result_check_q1.json`): Lero
591.4 ms / native 121.9 ms executor, different plans, same aggregate result.

---

## Stage 6 — one real feedback update — **COMPLETE**

```sh
cd "$L/lero/test_script"
python train_model.py --algo lero --query_path "$RUN/sql/train.txt" \
  --test_query_path "$RUN/sql/heldout.txt" --query_num_per_chunk 5 --topK 3 \
  --pool_num 1 --model_prefix feedback \
  --output_query_latency_file "$RUN/logs/feedback/lero.log"
```

Exit **0**. Chunks: `q0 q1 q2 q3 q5` then `q7 q8 q9 q12 q14`.

**The fit command and load acknowledgement:**

```
run cmd: cd ../ && python3.8 train.py --training_data .../lero.log.training \
         --model_name feedback_0 --training_type 1
Training data set size = 15
load_model {"msg_type": "load", "model_path": ".../lero/feedback_0"}
b'{"msg_type": "succ"}'
```

**The published driver fits afresh** — no `--pretrain_model_name`, so each
chunk starts from random weights. **Chunk 1's fit includes chunk 0's examples**
(15 → 30 pairs), because the grouped training file is appended to rather than
replaced. **`feedback_0` served chunk 2**; `feedback_1` was loaded only after
chunk 2 finished.

**Explicit continuation, demonstrated separately:**
`train.py --training_type 1 --training_data .../lero.log.training
--pretrain_model_name .../lero_cost_model --model_name .../lero_cost_tuned_type1`
→ 30 pairs, 6.12 s, loads and scores a held-out query (12/21 = 57.1 %
cost-agreement on held-out group 0).

**An actual same-query pair (q0):**

| PG cost | Measured execution (ms) | |
| --- | --- | --- |
| 78 058.99 | **148.313** | ← execution label |
| 74 653.81 | 186.224 | |
| 65 370.01 | 193.332 | ← cost label |

**Cost label vs execution label, corpus-wide:** 29 pairs, 10 agree, 19 disagree
→ **34.5 %**.

**Worker success** (from completed records, not the exit status — the driver
uses `apply_async` without `.get()`): 10 selected + 20 exploratory records, all
10 queries present, **0** `*_error` files, **0** error records.

**Checkpoint lineage**

| Checkpoint | Produced by | Pairs | Fit time | SHA-256 (`nn_weights`) | Served |
| --- | --- | --- | --- | --- | --- |
| `lero_cost_model` | type 3, cost corpus | 862 | 147.1 s | `343d05fd…e469e7` | the §5 trace |
| `feedback_0` | type 1, chunk 0 | 15 | 3.28 s | `21e40e25…f9f787` | chunk 2 |
| `feedback_1` | type 1, chunks 0+1 | 30 | 7.88 s | `93067a48…a302526` | held-out evaluation |
| `lero_cost_tuned_type1` | type 1 continuing the cost model | 30 | 6.12 s | `ba45b86e…71271b1` | demonstration only |

**Upstream defect found:** `train_model.py:load_model` builds the path as
`os.path.abspath(LERO_SERVER_PATH + model_name)`. An **absolute**
`--model_prefix` resolves to a non-existent path, and a prefix **containing a
slash** breaks the held-out evaluation log path. Only a slash-free relative
prefix works — the run above uses `feedback`.

---

## Stage 7 — held-out native comparison — **COMPLETE**

Native PostgreSQL, same build, same cluster, `enable_lero = False`, 3 repeats:

| Query | Native executor (ms) | Lero `feedback_0` | Lero `feedback_1` |
| --- | --- | --- | --- |
| `10a.sql` | **542.8** | 786.0 | 786.0 |
| `10b.sql` | **334.8** | 760.3 | 760.3 |
| `10c.sql` | **3 407.5** | 3 807.2 | 3 759.6 |
| `11a.sql` | **29.5** | 63.8 | 53.6 |

Native planning 1.3–2.6 ms; the Lero path 99–166 ms (the hook plans the query
up to 35 times). Lero is slower on every held-out query, and `feedback_0` and
`feedback_1` give identical executor times on three of four — the update barely
moved the selection. Executor and client times, cache preparation, exploration
time and retraining time are reported separately, not folded together.

This four-query comparison illustrates behaviour; it cannot establish
convergence or reproduce the paper's speedups.

---

## Stage 8 — report — **COMPLETE**

[reports/lero-baseline.md](../reports/lero-baseline.md) — reproduction commands
with working directories, code map, the worked query and plan pair,
cost-label vs execution-label examples, timing tables, checkpoint lineage, links
to raw artefacts, and the paper / released code / locally observed table with
each stage marked verified or blocked.

### Blocked

| Item | Cause |
| --- | --- |
| The paper's synthetic pre-training corpus | **Not present in the release.** A locally constructed, cost-only corpus was used and the difference is labelled throughout. |
| The paper's speedup claim | The paper's setup (TPC-H scale 1, its own splits, GPU) is out of scope for a small functionality study; the 4-query comparison cannot settle it. |
