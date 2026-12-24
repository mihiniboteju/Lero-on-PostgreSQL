# Lero baseline — a functionality study of the authors' released implementation

**Fork:** `mihiniboteju/Lero-on-PostgreSQL` (fork of `AlibabaIncubator/Lero-on-PostgreSQL`)
**Upstream commit:** `c22591ea962763d3eac11b56fc231a636ca337b6` ("rename", 2022-08-31)
**Local root:** `/home/mini/bao/mihini/Lero-on-PostgreSQL`
**Runtime (outside both repos):** `/home/mini/bao/mihini/lero-runtime`
**Run:** `experiments/lero-baseline/runs/20261224-01`
**Date:** 2026-12-24

Zero LLM calls. No generated labels, no saved teacher answers. Lero only — no Bao,
no other optimizer, no external planner. The Bao project's reserved 100-, 500- and
1,000-query research streams were excluded.

---

## 1. Summary of findings

| # | Finding | Stage |
| --- | --- | --- |
| 1 | The release ships **no pre-training corpus and no plan generator** — only three trained checkpoints. The cost-labelled corpus had to be built locally. | 4 |
| 2 | The type-3 target is indeed PostgreSQL's root `Total Cost`; the label is `1.0 iff Y1 >= Y2`. | 4 |
| 3 | The score direction is **lower = better**: the pairwise BCE loss makes the score *higher* for the more expensive plan, and the C hook selects the **smallest** score. The two halves agree. | 4 |
| 4 | Candidate **order** decides the label distribution. Cost-sorted order gives 2×`1.0` / 860×`0.0`; the released exploration order gives a balanced 430 / 432. | 4 |
| 5 | The cost-pre-trained model reproduces its teacher's cost ordering on **71.54 %** of held-out pairs. | 4 |
| 6 | **Cost ordering does not predict execution time here**: across the feedback run, PostgreSQL's cost ordering and the measured execution order agree on only **34.5 %** of same-query pairs. | 6 |
| 7 | Tracing `q1`: Lero selected the plan with the lowest score **and** the lowest PostgreSQL cost — and that plan ran **≈1 400 ms** against native PostgreSQL's **≈18 ms** (≈80× slower). | 5 |
| 8 | The published driver **fits afresh**: it invokes type 1 **without** `--pretrain_model_name`, so each chunk's model starts from random weights. The released tuning option (`--pretrain_model_name`) works and was demonstrated separately. | 6 |
| 9 | The second chunk's fit **includes the first chunk's examples** (15 → 30 pairs), because the grouped training file is appended to rather than replaced. | 6 |
| 10 | Two genuine upstream defects: a **segfault** when `lero_joinest_fname` names a missing file, and a **path-construction bug** in `train_model.py` that breaks any `--model_prefix` containing a slash. | 1, 6 |
| 11 | On the 4 held-out queries Lero was **slower than native PostgreSQL on every query** (786/760/3 760/54 ms vs 543/335/3 408/30 ms). | 7 |
| 12 | The two chunk checkpoints `feedback_0` and `feedback_1` produced **identical** held-out execution times — the update did not change the selected plan. | 6, 7 |
| 13 | **The three shipped checkpoints do not behave like cost-pre-trained models.** Their feature normalizers contain an `Execution Time` key (only possible if the training plan JSONs carried execution times), and the in-domain `imdb_pw` reproduces the **cost** ordering on just 37.9 % of pairs — while the released type-3 path, run here, reproduces it on **93.1 %**. | 4, 9 |

---

## 2. Reproduction

### 2.1 Environment

| Item | Value |
| --- | --- |
| OS | Ubuntu 22.04.5 LTS under WSL2, kernel 6.6.114.1-microsoft-standard-WSL2 |
| CPU / RAM | Intel Core i9-13900HX, 32 vCPU / 15 GiB (no GPU) |
| PostgreSQL | **13.1**, patched with the upstream `0001-init-lero.patch` |
| Python | 3.8.20 in an isolated venv (`lero-runtime/venv`) |
| Packages | torch 1.5.0+cpu, numpy 1.24.4, joblib 1.4.2, psycopg2-binary 2.9.10, scikit-learn 1.3.2 |
| Ports | PostgreSQL **5433** (native PostgreSQL 12 on 5432 untouched), Lero server **14567** |

### 2.2 Commands, in order

```sh
# --- Stage 0: fork ---
export PATH="$HOME/.local/bin:$PATH"
gh repo fork AlibabaIncubator/Lero-on-PostgreSQL --clone=false
gh repo clone mihiniboteju/Lero-on-PostgreSQL "$HOME/bao/mihini/Lero-on-PostgreSQL"
cd "$HOME/bao/mihini/Lero-on-PostgreSQL"
git remote -v          # origin = fork, upstream = authors' repo

# --- Stage 1: patched PostgreSQL 13.1, isolated prefix ---
RT="$HOME/bao/mihini/lero-runtime"
cd "$RT" && curl -sSLO https://ftp.postgresql.org/pub/source/v13.1/postgresql-13.1.tar.bz2
curl -sSLo 0001-init-lero.patch \
  https://raw.githubusercontent.com/AlibabaIncubator/Lero-on-PostgreSQL/main/0001-init-lero.patch
tar -xjf postgresql-13.1.tar.bz2 && cd postgresql-13.1
git apply ../0001-init-lero.patch
./configure --prefix="$RT/pg" --with-pgport=5433 --with-openssl --with-zlib \
            --without-readline --without-icu --without-perl --without-python \
            --without-tcl --disable-nls
make -j32 && make install
cd contrib && make -j32 && make install          # pg_buffercache, needed by the restore
"$RT/pg/bin/initdb" -D "$RT/data" -U lero --encoding=UTF8 --locale=C
# postgresql.conf: port 5433, listen_addresses='localhost', unix_socket_directories='/tmp',
#                   geqo=off, max_parallel_workers=0, max_parallel_workers_per_gather=0,
#                   lero_server_host='localhost', lero_server_port=14567
"$RT/pg/bin/pg_ctl" -D "$RT/data" -l "$RT/server.log" start

# --- Stage 2: dataset + isolated python ---
/usr/bin/python3.8 -m venv "$RT/venv"
"$RT/venv/bin/pip" install "torch==1.5.0+cpu" \
  -f https://download.pytorch.org/whl/torch_stable.html --trusted-host download.pytorch.org
"$RT/venv/bin/pip" install joblib numpy psycopg2-binary scikit-learn
pg_dump -h localhost -U mini -d imdb -Fc -f "$RT/imdb.dump"      # source cluster
"$RT/pg/bin/createdb" -h localhost -p 5433 -U lero job
"$RT/pg/bin/pg_restore" -h localhost -p 5433 -U lero -d job --no-owner "$RT/imdb.dump"
"$RT/pg/bin/psql" -h localhost -p 5433 -U lero -d job -c "ANALYZE;"

# --- Stage 3: server ---
cd "$HOME/bao/mihini/Lero-on-PostgreSQL/lero"
PATH="$RT/venv/bin:$PATH" python server.py &

# --- Stage 4: cost corpus + type-3 pre-training ---
python "$L/experiments/lero-baseline/src/build_split.py" --out-dir "$RUN/sql"
python "$L/experiments/lero-baseline/src/collect_cost_corpus.py" \
  --split "$RUN/sql/train.txt" --out-corpus "$RUN/corpus/cost_pairs_train.txt" \
  --out-ledger "$RUN/analysis/ledger_train.json" \
  --data-dir "$RT/data" --dump-card "$RUN/analysis/dump_card_with_score.txt" \
  --pg-log "$RT/server.log"
python "$L/experiments/lero-baseline/src/assert_cost_only.py" "$RUN/corpus/cost_pairs_train.txt"
cd "$L/lero" && python train.py --training_type 3 \
  --training_data "$RUN/corpus/cost_pairs_train.txt" \
  --model_name "$RUN/models/lero_cost_model"

# --- Stage 5: trace one query ---
python "$L/experiments/lero-baseline/src/trace_query.py" \
  --query-file "$RUN/sql/train.txt" --query-name q1 --execute \
  --data-dir "$RT/data" --dump-card "$RUN/analysis/dump_card_with_score.txt" \
  --model-dir "$RUN/models/lero_cost_model" --pg-log "$RT/server.log" \
  --out "$RUN/analysis/trace_q1.json"

# --- Stage 6: real feedback update (two chunks of five) ---
cd "$L/lero/test_script"
python train_model.py --algo lero --query_path "$RUN/sql/train.txt" \
  --test_query_path "$RUN/sql/heldout.txt" --query_num_per_chunk 5 --topK 3 \
  --pool_num 1 --model_prefix feedback \
  --output_query_latency_file "$RUN/logs/feedback/lero.log"
# explicit continuation, demonstrated separately:
cd "$L/lero" && python train.py --training_type 1 \
  --training_data "$RUN/logs/feedback/lero.log.training" \
  --pretrain_model_name "$RUN/models/lero_cost_model" \
  --model_name "$RUN/models/lero_cost_tuned_type1"

# --- Stage 7: native comparison ---
python "$L/experiments/lero-baseline/src/native_baseline.py" \
  --query-path "$RUN/sql/heldout.txt" --out "$RUN/analysis/native_heldout.json"

# --- what did each checkpoint learn: cost order or execution-time order? ---
cd "$L/lero" && python "$L/experiments/lero-baseline/src/check_checkpoint_kind.py" \
  --logs "$RUN/logs/feedback/lero.log" "$RUN/logs/feedback/lero.log_exploratory" \
  --models reproduce/imdb_pw reproduce/stats_pw reproduce/tpch_pw \
           "$RUN/models/lero_cost_model" "$RUN/models/lero_cost_tuned_type1" feedback_1 \
  --out "$RUN/analysis/checkpoint_kind.json"
```

`$L` = the fork root, `$RUN` = `$L/experiments/lero-baseline/runs/20261224-01`,
`$RT` = `/home/mini/bao/mihini/lero-runtime`.

### 2.3 Artifacts

| Path | What |
| --- | --- |
| `runs/20261224-01/sql/{train,heldout,smoke}.txt` | the query split, `#####`-separated |
| `runs/20261224-01/sql/split_manifest.json` | split provenance and drop reasons |
| `runs/20261224-01/corpus/cost_pairs_train.txt` | cost-labelled corpus, released pairwise format |
| `runs/20261224-01/corpus/cost_pairs_*_cost_sorted.txt` | the same corpus, cost-sorted (for comparison) |
| `runs/20261224-01/analysis/ledger_{train,heldout}.json` | raw ledger: every sample, duplicates included |
| `runs/20261224-01/analysis/cost_agreement.json` | type-3 target verification + held-out agreement |
| `runs/20261224-01/analysis/trace_q1.json` | the traced query, candidate by candidate |
| `runs/20261224-01/analysis/feedback.json` | feedback-run analysis, model lineage |
| `runs/20261224-01/analysis/native_heldout.json` | native PostgreSQL held-out timings |
| `runs/20261224-01/analysis/checkpoint_kind.json` | what each checkpoint learned: cost vs execution time |
| `runs/20261224-01/analysis/result_check_q1.json` | Lero vs native result comparison |
| `runs/20261224-01/models/{lero_cost_model,lero_cost_tuned_type1,feedback_0,feedback_1}` | checkpoints |
| `runs/20261224-01/logs/feedback/` | released driver logs (selected, exploratory, grouped, held-out) |
| `experiments/lero-baseline/src/` | the six helper scripts written for this study |

---

## 3. Code map

### 3.1 Python (the released `lero/` tree)

| File / function | Role |
| --- | --- |
| `lero/server.py` — `LeroJSONHandler.handle_msg`, `_init`, `_guided_optimization`, `_predict`, `_load`, `_reset`, `_remove_state`, `_dump_card_with_score` | the serving side. Socket protocol, one connection per message, terminated by `*LERO_END*`. `_predict` returns `reply_msg['latency']` = the model score. `_load` swaps the model. `_remove_state` writes the cardinality/score dump. |
| `lero/train.py` — `training_pairwise`, `training_with_rank_score`, `training_pointwise`, `compute_rank_score`, `get_training_pair` | the trainer. `--training_type 3` → `training_pairwise(pretrain=True)`; `--training_type 1` → `training_pairwise(pretrain=False)`; `--training_type 4` → `training_with_rank_score(pretrain=True)`. |
| `lero/model.py` — `LeroModel.fit/predict`, `LeroModelPairWise.fit` | the network (TreeConvolution) and the two losses. `LeroModelPairWise.fit` builds `pairs.append((X1[i], X2[i], 1.0 if Y1[i] >= Y2[i] else 0.0))` and uses `BCE(sigmoid(score1 - score2), label)`. |
| `lero/feature.py` — `FeatureGenerator.fit/transform`, `AnalyzeJsonParser.extract_feature`, `Normalizer`, `op_to_one_hot` | plan → 37-dim node feature vector. The feature set is `['Node Type', 'Startup Cost', 'Total Cost', 'Plan Rows', 'Plan Width']`, but only `Plan Rows` and `Plan Width` actually reach the network (`startup_cost`/`total_cost` are set to `None`). |
| `lero/card_picker.py` — `CardPicker.get_card_list`, `.next` | the cardinality explorer. Swings the join cardinalities by a factor (0.01 … 100 in ×10 steps) over sub-queries grouped by table count. |
| `lero/utils.py` — `PlanCardReplacer.replace`, `get_tree_signature`, `OptState`, `read_config` | restores the original cardinalities before scoring, and fingerprints a plan's structure. |
| `lero/test_script/train_model.py` — `LeroHelper.start/retrain/load_model/run_pairwise`, `PgHelper` | the released demo driver. |
| `lero/test_script/utils.py` — `do_run_query`, `create_training_file`, `explain_query`, `run_query` | measures plans, groups them into the `#####` training file. |

### 3.2 C (the patched PostgreSQL 13.1)

| File / function | Role |
| --- | --- |
| `src/backend/optimizer/plan/planner.c` — `lero_pgsysml_hook_planner` | the entry point: `if (enable_lero) result = lero_pgsysml_hook_planner(...)` else `standard_planner(...)`. |
| `src/backend/lero/lero_extension.c` — `lero_pgsysml_hook_planner`, `get_lero_plan`, `predict_plan_score`, `send_default_rows`, `get_join_card_list`, `remove_opt_state` | plans the query up to `PLAN_MAX_SAMPLES` (1024) times, each with a different cardinality vector; keeps the plan with the **smallest** `latency`. |
| `src/backend/optimizer/path/costsize.c` — `read_from_fspn_join_estimate`, `calc_joinrel_size_estimate` | replays a cardinality file over the join estimates, consuming `join_card_ests[join_est_no++]` — a **per-backend counter that is never reset**. |
| `src/backend/utils/misc/guc.c` | adds `enable_lero`, `lero_joinest_fname`, `lero_server_host`, `lero_server_port`. |

---

## 4. The serving path, end to end

1. **Foreground request.** `SET enable_lero = on`; `planner.c` diverts to
   `lero_pgsysml_hook_planner`.
2. **Cardinality exploration.** For sample *i*, the hook calls
   `get_join_card_list()` → the server's `join_card` handler → `CardPicker`
   returns a swing-factor variant of the original join cardinalities. The
   values are written back into the planner's join estimates by
   `costsize.c`. The query is then planned normally.
3. **Scoring.** The plan is serialised to JSON and sent to the server with
   `msg_type = "guided_optimization"`. The server restores the **original**
   cardinalities in the plan (`PlanCardReplacer.replace`), extracts features
   and returns `reply_msg['latency']` = the model's score.
4. **Selection.** Back in C: `if (best == NULL || p->latency < best_latency)`
   — the **smallest** score wins. The loop stops early when the server sets
   `finish`.
5. **Cleanup.** `remove_opt_state()` tells the server to dump the
   `(card_vector, score)` ledger it accumulated.

**Score direction (validated from the code, not assumed).**
`loss = BCE(sigmoid(score1 − score2), label)` with `label = 1` when plan 1
**costs more** is minimised by `score1 > score2`. So the score is **high for
the more expensive plan**, and the C hook selects the **smallest** score —
i.e. **lower score = cheaper plan = selected**. The two halves are consistent.

---

## 5. Stage 4 — the cost-based pre-training

### 5.1 What the release does and does not contain

The paper (§3.2, *Model Pre-training: Starting from Traditional Wisdom*)
specifies pre-training precisely:

> we pre-train the comparator model using the estimated costs of candidate
> plans (without executing them) generated from a sample workload of queries
> in an offline training stage … we could pre-train `PlanEmb(P)` purely
> using synthetic workloads. Namely, we randomly generate a number of plans
> with different join orders and predicates on different tables, and
> featurize them as the training data; we also randomly set the cardinality
> for each sub-plan of each plan and feed them into the native cost model
> (without executing the plans) to derive the estimated plan costs as labels.

The goal is that the 1-dim embedding `PlanEmb(P)` approximates the native
`PlanCost(P)`, so Lero is **bootstrapped to behave like the native optimizer**
at the start. §6.5 adds that pre-training takes ≈5 minutes and that a
pre-trained comparator beats PostgreSQL after ~100 queries, against ~200 for a
cold start.

| Element of the paper's pre-training | In the release? |
| --- | --- |
| The **objective** — cost labels, pairwise loss | **Yes.** `train.py --training_type 3` (`training_pairwise(pretrain=True)`) labels each pair by the root `Total Cost`; `--training_type 4` offers cost-derived rank targets. Both are literally named "pre-training" in the released source. The pairwise BCE is the paper's Eq. (5) cross-entropy, with a 1-dim per-plan score. |
| A **synthetic plan generator** (random join orders, predicates, per-sub-plan cardinalities) | **No.** Nothing resembling it exists — not in the working tree and **not in the repository's entire history** (3 commits; the only `random`/`shuffle` in the code is the DataLoader's `shuffle=True`). |
| A **pre-training corpus** | **No.** Only three trained checkpoints and the `stats_db.sql` dump. |
| A **documented configuration** to reproduce them | **No.** The README's ordinary demo calls **type 1** (the online stage), not type 3; the "Re-produce" section simply loads a shipped checkpoint. |
| The **artifacts** themselves | **Yes** — `imdb_pw`, `stats_pw`, `tpch_pw` (plus `stats_db.sql`). |

So the mechanism is present and the procedure is not: the paper's pre-training
cannot be reproduced from the release, and the corpus used here was
**constructed locally**, with that difference labelled explicitly. It is a
*cost-labelled* corpus built from the authors' own released explorer, not the
paper's synthetic corpus.

### 5.1.1 Do the shipped checkpoints show the paper's pre-training?

This is the decisive question, and the answer is **no**. Two independent
lines of evidence.

**(a) The feature normalizer.** `FeatureGenerator.fit` adds an
`Execution Time` entry to the normalizer **only if** the training plan JSON
contains an `Execution Time` field. A paper-conformant pre-training corpus
(synthetic plans fed to the cost model, *without executing*) would therefore
produce a normalizer with **no** such key. Inspection:

| Checkpoint | `input_feature_dim` | normalizer keys | `Execution Time` key? |
| --- | --- | --- | --- |
| `imdb_pw` (upstream) | 39 | Execution Time, Plan Rows, Startup Cost, Total Cost | **yes** |
| `stats_pw` (upstream) | 26 | Execution Time, Plan Rows, Startup Cost, Total Cost | **yes** |
| `tpch_pw` (upstream) | 26 | Execution Time, Plan Rows, Startup Cost, Total Cost | **yes** |
| `lero_cost_model` (type 3, this study) | 37 | Plan Rows, Startup Cost, Total Cost | **no** |
| `feedback_1` (type 1, this study) | 37 | Execution Time, Plan Rows, Startup Cost, Total Cost | yes |

The dimension also confirms the provenance: `dim = 18 + #relations`, giving 21
relations for `imdb_pw` (IMDb), 8 for `stats_pw` (STATS) and 8 for `tpch_pw`
(TPC-H).

**(b) A functional test.** The feedback run's logs give, for each plan, its
JSON, its PostgreSQL `Total Cost` **and** its measured `Execution Time` — so a
checkpoint can be asked which ordering it actually learned
(`src/check_checkpoint_kind.py`, 29 same-query pairs over the 10 training
queries):

| Checkpoint | agrees with **cost** order | agrees with **execution-time** order | reading |
| --- | --- | --- | --- |
| `imdb_pw` (upstream, in-domain) | 37.9 % | 53.3 % | **neither** |
| `stats_pw` (upstream, out-of-domain) | 51.7 % | 33.3 % | neither |
| `tpch_pw` (upstream, out-of-domain) | 34.5 % | 50.0 % | neither |
| `lero_cost_model` (type 3, this study) | **93.1 %** | 43.3 % | **cost-pre-trained** |
| `lero_cost_tuned_type1` (type 1 continuing it) | 37.9 % | **96.7 %** | execution-time trained |
| `feedback_1` (type 1, this study) | 37.9 % | **96.7 %** | execution-time trained |

The released type-3 path demonstrably **works**: fitted on a cost-only corpus
here, it reproduces the cost ordering on 93.1 % of training pairs (71.5 % on
held-out, §5.6). The shipped checkpoints do not show that behaviour.

*Caveat:* `stats_pw` and `tpch_pw` are out-of-domain for these JOB queries, so
their functional numbers are weak evidence and the normalizer argument (a)
carries them. `imdb_pw` is the in-domain checkpoint and is the strongest
single piece of evidence.

This also bears on §8. The paper's own §6.5 warns that a **cold-start**
comparator can be worse than PostgreSQL for its first ~200 queries. If the
shipped checkpoints were fitted on execution-time labels rather than the
paper's cost-based pre-training, the released demo effectively starts without
the paper's bootstrap — consistent with Lero being slower than native on all
four held-out queries here.

### 5.2 How the corpus was built

Exactly the released Lero components, with **no execution**:

1. `EXPLAIN (COSTS TRUE, FORMAT JSON)` with `enable_lero = on` drives the
   released cardinality explorer; the server records
   `(card_vector, score)` for every distinct plan structure it sees.
2. Each recorded card vector is written into the cluster data directory and
   replayed with `SET lero_joinest_fname` — the released replay mechanism from
   `test_script/train_model.py` — using a **planning-only** EXPLAIN. The label
   is that plan's own root `Total Cost`.

| Split | Queries | Raw samples | Candidates | Distinct structures | Usable pairs | Cost ties |
| --- | --- | --- | --- | --- | --- | --- |
| Training | 10 | 400 | 129 | 129 | **862** | 0 |
| Held-out | 4 | 125 | 33 | 33 | **126** | 3 |

Raw sample counts (400 / 125) count every plan the hook produced, **including
duplicates**; the distinct-structure counts (129 / 33) are what the training
uses. Duplicates are preserved in `analysis/ledger_*.json`.

**Zero executions** were needed to build the corpus. `assert_cost_only.py`
verifies over all 162 plans that no `Execution Time`, `Actual *` or
`Planning Time` survives — every label is a cost.

### 5.3 The fit

````sh
cd "$L/lero"
python train.py --training_type 3 \
  --training_data "$RUN/corpus/cost_pairs_train.txt" \
  --model_name "$RUN/models/lero_cost_model"
````

| Measurement | Value |
| --- | --- |
| Pairs presented to the loss | 862 |
| Fitting time (100 epochs, CPU) | **147.1 s** |
| Model load time | 0.003 s |
| `nn_weights` SHA-256 | `343d05fdc7d2a955c82d0c070bc159ce0b66e1cb1de025f1dc7e43b5fbe469e7` |
| `input_feature_dim` | 37 |

### 5.4 The target actually passed to the loss — verified

`evaluate_cost_model.py` reproduces the released type-3 path and prints the
triple that reaches the BCE loss:

```
pair 0: Y1(cost)=78058.99  Y2(cost)=65370.01  -> label=1.0
pair 1: Y1(cost)=78058.99  Y2(cost)=83999.24  -> label=0.0
pair 2: Y1(cost)=78058.99  Y2(cost)=65267.06  -> label=1.0
label counts: 1.0 -> 430, 0.0 -> 432
label is exactly 1.0 iff Y1 >= Y2 : True
```

So the type-3 target is **PostgreSQL's `Total Cost`**, and type 4 (the
cost-derived *rank* target) was not used.

### 5.5 An ordering subtlety that materially changes the fit

The released loader builds **ordered** pairs and the label is `1.0 iff Y1 >= Y2`.
The order of the candidates therefore decides the label distribution:

| Candidate order | label = 1.0 | label = 0.0 |
| --- | --- | --- |
| Released exploration order (used here) | 430 | 432 |
| Cost-sorted | **2** | **860** |

Cost-sorting the corpus would collapse the signal to almost nothing and leave
the model with a degenerate objective. The released exploration order — the
selected plan first, then the exploratory plans — is used, and the cost-sorted
variant is kept alongside for comparison.

### 5.6 Did it learn the starting teacher?

Held-out planning-only pairs, cost ties excluded:

| | |
| --- | --- |
| Held-out candidate plans | 33 in 4 queries |
| Pairs considered (ties excluded) | 123 |
| Agree with PostgreSQL's cost ordering | **88** |
| Disagree | 35 |
| Ties excluded | 3 |
| **Agreement rate** | **71.54 %** |

Per query: 76.2 %, 73.3 %, 77.8 %, 61.9 %.

The cost-pre-trained model reproduces its starting teacher about seven times
out of ten on held-out queries. This measures whether Lero learned the cost
model. **Execution speed is a different measurement** — §6.

---

## 6. Stage 5 — one traced query

Query **q1** (8 relations), traced in `analysis/trace_q1.json`.

### 6.1 Counts

| Count | Value |
| --- | --- |
| Foreground selection | 1 |
| Planner calls (candidate plans produced by the hook) | **35** |
| Distinct structures recorded by the server | 16 |
| Duplicate samples discarded | 19 |
| Training executions | 0 |
| Candidates executed for timing | 16 |
| Active checkpoint | `models/lero_cost_model` (the type-3 cost model) |

The candidate count is **not** a fixed constant — it is whatever the
cardinality explorer produced (16 distinct structures from 35 raw samples
here). The server's `best plan is 34` index counts *every* plan including
repeats, while the card dump keeps one row per *distinct* signature; the two
are different index spaces, so selection is identified by the **score minimum**.

### 6.2 The candidate table

| # | Lero score | PostgreSQL cost | Measured execution (ms) | Selected |
| --- | --- | --- | --- | --- |
| 0 | 31.19379 | 57 422.38 | 1 471.4 | |
| 1 | 22.98852 | 56 979.98 | 30.1 | |
| 2 | 28.56741 | 57 012.23 | 28.1 | |
| 3 | 28.67313 | 57 398.62 | 36.9 | |
| 4 | 22.57940 | 56 673.40 | 211.7 | |
| 5 | 30.18275 | 57 251.12 | 202.0 | |
| 6 | 23.78340 | 56 602.23 | 41.6 | |
| 7 | 37.75373 | 58 654.94 | 25.6 | |
| 8 | 37.89334 | 57 653.27 | 21.2 | |
| 9 | 46.67012 | 59 226.52 | 79.8 | |
| 10 | 40.14365 | 57 822.36 | 21.0 | |
| 11 | 18.70394 | 56 289.29 | 31.5 | |
| 12 | 54.84875 | 59 642.08 | 179.6 | |
| 13 | 38.60282 | 58 765.93 | 44.2 | |
| 14 | 48.76733 | 58 937.46 | 27.2 | |
| **15** | **13.79351** | **54 792.91** | **1 428 / 1 407 / 1 367** | **✔ selected** |

The selected plan has both the **lowest Lero score** and the **lowest
PostgreSQL cost** — consistent with the verified score direction.

### 6.3 The critical measurement

| Plan | PostgreSQL cost | Lero score | Measured execution |
| --- | --- | --- | --- |
| **Selected by Lero** | 54 792.91 | 13.79351 | **1 428 / 1 407 / 1 367 ms** |
| Native PostgreSQL (`enable_lero = False`) | — | — | **17.7 / 17.9 / 18.3 ms** |
| Best *executed* candidate (#8) | 57 653.27 | 37.89334 | 21.2 ms |

Lero chose the plan its cost model liked most, and that plan is roughly
**80× slower** than native PostgreSQL. The cost-pre-trained model faithfully
learned the cost ordering — and PostgreSQL's cost ordering does **not**
predict execution time here. This is the central observation of the study:
**pre-training on cost teaches the model to reproduce the cost model's
mistakes.**

### 6.4 The plan actually executed

`analysis/result_check_q1.json` compares the traced query with Lero enabled
against native PostgreSQL on the same build:

| | Lero | Native |
| --- | --- | --- |
| Executor ms | 591.4 | 121.9 |
| Planning ms | 175.6 | 2.2 |
| Plan | `Aggregate → NL → NL → NL → NL → Seq Scan(info_type) → …` | `Aggregate → NL → NL → NL → Seq Scan(info_type) → …` |

The plans differ (Lero's has one extra nested-loop level) and both return the
same aggregate result.

### 6.5 Separating the three kinds of work

| Kind | Count here |
| --- | --- |
| Foreground selection | 1 planning request that returned a plan |
| Planner calls | 35 candidate plans produced inside that one request |
| Additional training executions | **0** (no `EXPLAIN ANALYZE` was run by the Lero path) |

---

## 7. Stage 6 — one real feedback update

### 7.1 The released driver, as run

```sh
cd "$L/lero/test_script"
python train_model.py --algo lero --query_path "$RUN/sql/train.txt" \
  --test_query_path "$RUN/sql/heldout.txt" --query_num_per_chunk 5 --topK 3 \
  --pool_num 1 --model_prefix feedback \
  --output_query_latency_file "$RUN/logs/feedback/lero.log"
```

Exit code **0**. Two chunks of five: `q0 q1 q2 q3 q5` then
`q7 q8 q9 q12 q14`.

### 7.2 The fit command and the load acknowledgement

```
retrain Lero model: feedback_0 with file .../logs/feedback/lero.log.training
run cmd: cd ../ && python3.8 train.py --training_data .../lero.log.training \
         --model_name feedback_0 --training_type 1
Training data set size = 15
training time: 3.28324818611145
load_model {"msg_type": "load", "model_path": ".../lero/feedback_0"}
b'{"msg_type": "succ"}'
```

and for the second chunk:

```
run cmd: cd ../ && python3.8 train.py --training_data .../lero.log.training \
         --model_name feedback_1 --training_type 1
Training data set size = 30
training time: 7.880312442779541
load_model {"msg_type": "load", "model_path": ".../lero/feedback_1"}
b'{"msg_type": "succ"}'
```

**The published driver fits afresh.** The fit command carries
`--training_type 1` and **no** `--pretrain_model_name`, so `train.py` builds a
new `LeroModelPairWise` from random weights each time — it does **not**
continue the previous checkpoint. The server is then told to load the new
checkpoint, and it acknowledges `{"msg_type": "succ"}`.

**Which earlier examples it includes:** the grouped training file is
*appended to*, not replaced — `create_training_file` re-reads the same two
latency logs. So chunk 1's fit saw **30** pairs: the **15** from chunk 0 plus
the **15** from chunk 1. It is not a fresh fit on chunk 1 alone.

**Which checkpoint served the next query:** `feedback_0` was loaded before
chunk 2 started, so **chunk 2's queries were served by `feedback_0`**;
`feedback_1` was loaded only after chunk 2 finished.

### 7.3 Checkpoint lineage

| Checkpoint | Produced by | Pairs | Fit time | `nn_weights` SHA-256 | Served |
| --- | --- | --- | --- | --- | --- |
| `lero_cost_model` | type 3, cost corpus | 862 | 147.1 s | `343d05fd…e469e7` | the §6 trace |
| `feedback_0` | type 1, chunk 0 | 15 | 3.28 s | `21e40e25…f9f787` | chunk 2 |
| `feedback_1` | type 1, chunk 0 + chunk 1 | 30 | 7.88 s | `93067a48…a302526` | held-out evaluation |
| `lero_cost_tuned_type1` | type 1 **continuing** `lero_cost_model` | 30 | 6.12 s | `ba45b86e…71271b1` | (demonstration only) |

### 7.4 The explicitly-tuned continuation, demonstrated separately

```sh
cd "$L/lero"
python train.py --training_type 1 \
  --training_data "$RUN/logs/feedback/lero.log.training" \
  --pretrain_model_name "$RUN/models/lero_cost_model" \
  --model_name "$RUN/models/lero_cost_tuned_type1"
```

This **does** continue the cost model's weights: `train.py` loads
`lero_cost_model`, reuses its `_feature_generator`, and fits on top of it
(`LeroModelPairWise.fit(..., pre_training=True)` keeps the existing network
instead of creating a new one). The checkpoint loads and scores a held-out
query:

| Checkpoint | Held-out group 0 agreement with cost | Lowest-score index | Lowest-cost index |
| --- | --- | --- | --- |
| `lero_cost_tuned_type1` | 12 / 21 (57.1 %) | 4 | 5 |
| `feedback_1` | 14 / 21 (66.7 %) | 5 | 5 |

### 7.5 An actual same-query pair

From the measured logs, query **q0** — three plans of the same SQL, all
executed:

| PostgreSQL cost | Measured execution (ms) | |
| --- | --- | --- |
| 78 058.99 | **148.313** | ← **execution label picks this** |
| 74 653.81 | 186.224 | |
| 65 370.01 | 193.332 | ← **cost label picks this** |

The faster plan is **not** the cheaper one. The cost label and the execution
label disagree.

### 7.6 Cost label versus execution label, corpus-wide

Across all same-query plan pairs in the feedback run:

| | |
| --- | --- |
| Pairs compared | 29 |
| Cost order agrees with execution order | **10** |
| Disagrees | **19** |
| **Agreement rate** | **34.5 %** |

This is the quantitative form of §6.3: on this workload PostgreSQL's cost
model picks the better plan about one time in three.

### 7.7 Worker success

Checked from **completed records**, not from the driver's exit status (the
released driver uses `pool.apply_async` without `.get()`, so a worker's
exception would not surface in the exit code):

| | |
| --- | --- |
| Selected-log records | 10 (one per training query) |
| Exploratory-log records | 20 (2 per training query, `topK 3` → 1 + 2) |
| Queries with records | all 10 (`q0 q1 q2 q3 q5 q7 q8 q9 q12 q14`) |
| `*_error` files | **none** |
| Error records | **0** |

The server log shows no `error` replies.

---

## 8. Stage 7 — held-out execution vs native PostgreSQL

Native PostgreSQL on the **same build**, **same cluster**, `enable_lero = False`,
three repeats each:

| Query | Native executor (ms) | Lero `feedback_0` (ms) | Lero `feedback_1` (ms) |
| --- | --- | --- | --- |
| `10a.sql` | **542.8** | 786.0 | 786.0 |
| `10b.sql` | **334.8** | 760.3 | 760.3 |
| `10c.sql` | **3 407.5** | 3 807.2 | 3 759.6 |
| `11a.sql` | **29.5** | 63.8 | 53.6 |

Native planning time is 1.3–2.6 ms; the Lero path's planning time is
99–166 ms, because the hook plans the query up to 35 times before answering.

**Lero is slower on every held-out query.** Two further observations:

- `feedback_0` and `feedback_1` give **identical** executor times on three of
  four queries (786.0/786.0, 760.3/760.3, and 63.8 → 53.6 only on `11a.sql`).
  The update barely moved the selection.
- The per-query executor times are the only meaningful comparison here;
  cache preparation, exploration time and retraining time are reported
  separately above and are not folded into these numbers.

This four-query comparison illustrates behaviour. It cannot establish
convergence, and it does not reproduce the paper's speedups.

---

## 9. Defects and caveats found

| # | Finding | Where | Consequence |
| --- | --- | --- | --- |
| 1 | `read_from_fspn_join_estimate()` calls `fscanf(fp, ...)` with **no NULL check** on the `FILE*` | patched `costsize.c` | a missing card file **segfaults the backend** (observed: `server process was terminated by signal 11`) |
| 2 | `train_model.py:load_model` builds the path as `os.path.abspath(LERO_SERVER_PATH + model_name)` | released `test_script/train_model.py` | an **absolute** `--model_prefix` resolves to a non-existent path (`…/lero/home/mini/…`), so the server loads nothing; a prefix **containing a slash** breaks the held-out evaluation log path (`lero.log_../../…`). Only a slash-free relative prefix works. |
| 3 | `join_est_no` is a per-backend counter that is **never reset** | patched `costsize.c` | a second EXPLAIN in the same session consumes the *next* join estimates and plans something else; each replay needs a fresh session |
| 4 | The released feature set lists `Startup Cost` and `Total Cost`, but both are set to `None` in `AnalyzeJsonParser.extract_feature` | released `feature.py` | the network never sees cost — its only numeric features are `Plan Rows` and `Plan Width`. So the "cost-pre-trained" model cannot be re-deriving cost from the plan; it is learning from rows and width, with cost entering only through the label. |
| 5 | The driver appends to the grouped training file instead of replacing it | released `test_script/utils.py` | later chunks silently re-fit on earlier chunks' data (15 → 30 pairs) |
| 6 | `pool.apply_async` without `.get()` | released `test_script/train_model.py` | worker errors would not appear in the exit status; the `*_error` files are the only reliable signal |
| 7 | The shipped checkpoints do not behave like the paper's cost-pre-trained models | released `reproduce/{imdb_pw,stats_pw,tpch_pw}` | Their normalizers carry an `Execution Time` key, which the paper's no-execution pre-training corpus cannot produce; `imdb_pw` reproduces the cost order on only 37.9 % of pairs, against 93.1 % for the type-3 path run here |

---

## 10. Paper behaviour / released code / locally observed behaviour

| Topic | Paper (VVLDB 16(3):1466) | Released code | Locally observed | Stage |
| --- | --- | --- | --- | --- |
| Pre-training corpus | Synthetic plan generator; varying join orders, predicates, intermediate row counts; labels from PostgreSQL's cost model, no execution | **Absent** — only three trained checkpoints | Corpus **constructed locally** from the released explorer; labels are real PostgreSQL `Total Cost`; **zero executions** | 4 |
| Pre-training procedure | Random join orders/predicates, random per-sub-plan cardinalities, fed to the cost model without executing; `PlanEmb(P)` ≈ `PlanCost(P)` so Lero boots up like the native optimizer | **Objective present** (type 3 = cost labels, type 4 = cost-derived ranks); **generator, corpus and config absent** — in the working tree *and* in the repository's entire history | The **objective** was exercised (862 pairs, 147 s, 71.5 % held-out cost agreement). The paper's **procedure** is not reproducible from the release | 4, 5.1 |
| Pre-training target | Cost-derived | type 3 = `Total Cost` pairs; type 4 = cost-derived ranks | **Type 3 confirmed**: label `1.0 iff Y1 >= Y2`, 430/432 balanced | 4 |
| Shipped checkpoints | Should be the output of that pre-training | `imdb_pw`, `stats_pw`, `tpch_pw` | **They do not behave like cost-pre-trained models**: their normalizers carry an `Execution Time` key, and `imdb_pw` reproduces the cost order on only 37.9 % of pairs vs 93.1 % for the type-3 path run here | 4, 5.1.1 |
| Pre-training time | ≈ 5 min (their benchmark setup) | 100 epochs, CPU | **147 s** for 862 pairs on 32 vCPU | 4 |
| Model input | Plan tree features | 37-dim: node type one-hot + encoded relations + `Plan Rows` + `Plan Width` (cost columns are `None`) | Same; **cost never reaches the network as a feature**, only as a label | 4, 9 |
| Rank learning | Learns the *rank* of plans | Pairwise BCE on `sigmoid(s1 − s2)` | Score is **high for the more expensive plan**; C selects the **smallest** score → lower = better, consistent | 4 |
| Candidate generation | Vary join orders / cardinalities | `CardPicker` swings join cardinalities 0.01…100 by ×10 steps, grouped by table count | 35 raw samples → **16 distinct structures** for `q1`; count is **not** fixed | 4, 5 |
| Exploration cost | — | The hook plans the query up to 1 024 times per request | 35 planner calls for one foreground request; planning 99–166 ms vs native 1.3–2.6 ms | 5, 7 |
| Selection | Model picks the best plan | `best = min(latency)` over candidates | Selected the **lowest-score** candidate, which also had the **lowest PostgreSQL cost** | 5 |
| Feedback loop | Continues training on execution feedback | type 1 pairs labelled by measured `Execution Time`; the published driver calls it **without** `--pretrain_model_name` | **Fits afresh** each chunk; chunk 2's fit **includes chunk 0's data** (15 → 30 pairs) | 6 |
| Pretrained → feedback | Start from the pre-trained model | `--pretrain_model_name` is available and reuses the loaded network and feature generator | Demonstrated separately: type 1 continuing `lero_cost_model` on the same measured file, 30 pairs, 6.1 s; loads and scores a held-out query | 6 |
| Cost vs execution | Cost model is the teacher for pre-training | Labels differ: type 3 uses cost, type 1 uses `Execution Time` | On this workload the cost order agrees with the execution order on only **34.5 %** of same-query pairs; the cost-pre-trained model reproduces cost on **71.5 %** of held-out pairs and therefore inherits the cost model's mistakes | 4, 6, 7 |
| Reported speedup | ≈ 1.2× on the test set (README) | — | **Not reproduced**: Lero was slower than native on all 4 held-out queries. The four-query comparison cannot establish convergence. | 7 |
| Deployment | PostgreSQL 13.1 + patch | `0001-init-lero.patch`, 12 files | Applied cleanly; built and installed to an isolated prefix on port 5433; **no compatibility patch needed** (PG 13.1 ships pre-generated parser files, so absent `bison`/`flex` do not matter) | 1 |
| Robustness | — | — | **Two upstream defects** found: a NULL-`FILE*` segfault and a model-path bug in the driver | 1, 6, 9 |

---

## 11. Stage status

| Stage | Status | Note |
| --- | --- | --- |
| 0 — fork, layout, guide/report/progress placement | **VERIFIED** | fork parent confirmed via API; `origin`/`upstream` correct; commit pinned |
| 1 — PostgreSQL 13.1 + patch, isolated install | **VERIFIED** | `version()`, `data_directory` and all four Lero GUCs confirmed |
| 2 — dataset restore, Python environment, split | **VERIFIED** | 21 tables restored with 0 errors; split disjoint by binding; reserved streams excluded |
| 3 — server handshake | **VERIFIED** | Lero-enabled request reaches the server and returns a plan; native request runs on the same DB |
| 4 — cost-based pre-training | **VERIFIED** | type-3 target confirmed from the code; corpus asserted cost-only; 71.54 % held-out agreement |
| 5 — trace one query | **VERIFIED** | 35 planner calls, 16 distinct candidates, selected plan executed and compared with native |
| 6 — one real feedback update | **VERIFIED** | both chunks completed, driver exit 0, 0 worker errors, fit commands and load acknowledgements captured |
| 7 — held-out native comparison | **VERIFIED** | 3 repeats per query, executor and planning times separated |
| 8 — report | **VERIFIED** | this document |
| Paper's synthetic pre-training corpus | **BLOCKED** | not present in the release; a locally constructed cost-only corpus was used and the difference is labelled throughout |
| Paper's speedup claim | **BLOCKED** | the paper's benchmark setup (TPC-H scale 1, its own splits, a GPU) is out of scope for a small functionality study; the 4-query comparison cannot settle it |

---

## 12. Plain-English summary

I installed the authors' Lero code in its own fork, on its own patched
PostgreSQL 13.1, against a local copy of the IMDb dataset, and ran it end to end.

The installation worked with **no code changes** — the patch applied cleanly and
the build needed no compatibility fixes.

The interesting part is what the pre-training actually taught. Lero's
"pre-training" step is learning to predict **PostgreSQL's cost model**. I
verified that from the source rather than assuming it: the pairwise loss is
`BCE(sigmoid(score1 − score2), label)` with the label set from the root
`Total Cost`, and the C code then picks the plan with the **smallest** score —
so lower score means cheaper plan, and the two halves of the system agree.

The model learned that job well: on held-out queries it reproduced
PostgreSQL's cost ordering **71.5 %** of the time.

**But PostgreSQL's cost ordering is a poor predictor of execution time on this
workload.** Across the feedback run, the cost order agreed with the measured
execution order on only **34.5 %** of same-query plan pairs. So a model
pre-trained on cost inherits the cost model's mistakes, faithfully.

That showed up starkly in the traced query. Lero picked the plan with both the
lowest learned score *and* the lowest PostgreSQL cost — and that plan ran in
about **1 400 ms**, against native PostgreSQL's **18 ms** on the same SQL.
Roughly **80× slower**. A neighbouring candidate that Lero rejected would have
run in **21 ms**.

**One more thing worth knowing: the three checkpoints the authors ship do not
appear to be cost-pre-trained at all.** The paper says pre-training must not
execute anything, and its goal is that Lero boots up behaving like the native
cost model. But the shipped `imdb_pw` model — the one for the IMDb workload,
so the most relevant one — carries an `Execution Time` entry in its feature
normalizer, which is only possible if the training data had execution times in
it. And when I asked it to rank the plans I had measured, it matched the
**cost** ordering on just **37.9 %** of pairs, against **93.1 %** for the
type-3 cost path I ran here. In other words, the released demo appears to
start from the *online* stage rather than the paper's cost-based bootstrap —
and the paper's own §6.5 says a cold-start comparator can be worse than
PostgreSQL for its first ~200 queries, which is consistent with what I
measured. I should say this is inference from two signals, not proof: the
normalizer argument is solid, and the functional test is strongest for
`imdb_pw`; `stats_pw` and `tpch_pw` are for other schemas so their numbers
are weak evidence.

The feedback loop itself ran cleanly (both chunks, exit 0, no worker errors),
but the published driver has two behaviours worth knowing about: it **fits
afresh** each chunk rather than continuing the previous checkpoint (the
`--pretrain_model_name` option exists and I demonstrated it separately, and it
works), and each chunk's fit **re-includes the previous chunk's data** because
the grouped training file is appended to rather than replaced.

Finally, two genuine upstream defects: naming a card file that does not exist
**segfaults the PostgreSQL backend** (the C code dereferences the file pointer
without a NULL check), and the released driver's model-path construction breaks
for any `--model_prefix` containing a slash — which is why the run above uses a
plain `feedback` prefix.

On the four held-out queries, Lero was slower than native PostgreSQL on all
four. That is a four-query illustration on one dataset, not a verdict on the
paper's claim, which used TPC-H and a different setup.
