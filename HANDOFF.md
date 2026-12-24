# Bao experiment handoff

21 December 2026 · JOB/IMDb · Private PostgreSQL benchmark

The latest completed experiment is the **block-4 prefix diagnostic**. It replayed the first 12 arrivals of block 4 four times over three arms — 144 primary and 144 instrumented submissions — with the corrected activity observer and per-request device-read counters. The private PostgreSQL cluster is stopped. The live hint reuse pilot remains **INCONCLUSIVE**, and the 1,000-query confirmation reservation remains sealed. [Prefix report](reports/bao-timeout-prefix.md) · [Readiness record](experiments/bao-timeout-prefix/runs/diagnostic-20261221-03/analysis/readiness.json) · [Pilot decision](experiments/bao-live-hint-reuse/runs/live-20261220-01/pilot-decision.md)

## What we ran

| Experiment | Result | Where to start |
| --- | --- | --- |
| Earlier live warm starts | Three matched blocks and 15,000 arrivals. Rule, Qwen and Opus warm starts sometimes reached executor parity sooner than stock. Native PostgreSQL had the lowest total serving wall time in every block. | [Report](reports/bao-pretrained-1000-query-convergence-results.md) · [Run](warmstart/results/bao-pretrained-convergence/live-20261214) |
| Measured plan crossovers | Targeted acquisition improved first-100 executor time over random in all four blocks. The 16,000-arrival test found zero sustained offline-inclusive payback blocks against stock or native for either warm arm. | [Report](reports/bao-measured-plan-crossovers.md) · [Run](experiments/bao-measured-plan-crossovers/runs/live-20261216-01) |
| Reasoning LLM local plan discovery | Timed 24 bindings. MiniMax-M4 proposals found three meaningful wins beyond the standard menu. The matched comparison against deterministic proposal discovery was −54.5 ms and missed the screen for collecting LLM-generated student training data. | [Report](reports/llm-local-plan-discovery-24.md) · [Run](experiments/llm-local-plan-discovery-24/runs/live-20261217-01) |
| Mistake-weighted Bao | **FAIL.** Weighted Bao saved 0.753 pooled executor seconds versus ordinary warm start. Removing the largest favorable binding turned that into a 3.038 s loss. The 100-query pilot accepted 1,600 submissions. | [Report](reports/bao-mistake-weighted-start.md) · [Run](experiments/bao-mistake-weighted-start/runs/live-20261217-01) |
| Row-feedback Bao | **FAIL.** True row supervision improved held-out join-error prediction in all four seeds. Its chosen plans took 8.037 s longer than ordinary Bao and 4.066 s longer than shuffled supervision. Used 100 archived native traces and 1,278 node labels with zero new diagnostic executions. | [Report](reports/bao-row-feedback-start.md) · [Run](experiments/bao-row-feedback-start/runs/live-20261219-01) |
| Pairwise warm start | **FAIL.** The ranking loss improved archived held-out pair ordering from 80/108 to 84/108. Fresh choices took 2.988 s longer than ordinary Bao overall and 4.483 s longer on unseen families. All 800 choices and 525 timing requests were verified. | [Decision](experiments/bao-pairwise-start/runs/live-20261220-01/pilot-decision.md) · [Run](experiments/bao-pairwise-start/runs/live-20261220-01) |
| Idea 3 feature proposal with MiniMax | **INCONCLUSIVE.** At high reasoning effort, the request consumed all 8,192 completion tokens and returned an empty visible answer. The two archive controls chose always native. The 60 reserved SQL instances stayed unexecuted in this attempt. | [Report](reports/bao-llm-plan-features.md) · [Run](experiments/bao-llm-plan-features/runs/live-20261220-01) |
| Idea 3 feature proposal with Opus | **FAIL.** Claude Opus 5.5 via OpenRouter returned four validated formulas in one $0.313204 request. The follow-up used the original unexecuted 60. All four calibrated classifiers chose native throughout. Full-menu timing exposed 38.833 s of measured opportunity and 18 reliable winning bindings. There were 612 requests and one unresolved alternative cell. | [Report](reports/bao-llm-plan-features-opus.md) · [Run](experiments/bao-llm-plan-features/runs/opus-20261220-01) |
| Idea 3 cutoff recalibration | **FAIL** for H recalibration, HL recalibration and adding Opus features. On 60 fresh bindings, H-new lost 1.963 s versus H-old and HL-new lost 1.115 s versus HL-old. HL-new saved 0.849 s (+1.12%) versus H-new, below the 3% gate. Removing its biggest win leaves a 0.656 s loss. | [Report](reports/bao-llm-feature-calibration.md) · [Run](experiments/bao-llm-feature-calibration/runs/live-20261220-01) |
| Archive hint reuse audit | The corrected replay captured **10.610 of 15.866 available executor seconds** on the 60 fresh Run B bindings. Eight of ten nominations were reliable wins. Removing the largest gain left 6.116 s saved. An incomplete latest source menu triggered native fallback. | [Report](reports/bao-hint-reuse-audit.md) · [Corrected attempt](experiments/bao-hint-reuse-audit/runs/live-20261220-01/attempts/protocol-correction-01) |
| Live hint reuse pilot | **INCONCLUSIVE.** All 1,800 planned arrivals were accounted for. Archive-inclusive wall time fell 131.926 s (11.91%) versus native and 182.580 s (15.76%) versus same-history ordinary Bao, with positive savings in five of six blocks against each. Block 4 recorded one native-fallback timeout and 63 severe same-plan comparisons. The reverse-order block-4 diagnostic recorded zero reuse timeouts and zero severe reuse observations. | [Report](reports/bao-live-hint-reuse.md) · [Final timing-quality decision](experiments/bao-live-hint-reuse/runs/live-20261220-01/pilot-quality-decision.json) |
| Targeted hint slowdown retest | Across 69 flagged bindings and two controls, hint 0 on `job_variant:04369` was the only repeatable hint slowdown (median 0.417 s, 1.193× default). No repeatable severe hint slowdown or hinted timeout was found. Across 414 adjacent same-plan pairs, the first execution was slower in 387. Both context orders completed the original timeout binding `job_variant:06647`. | [Report](reports/bao-hint-slowdown-retest.md) · [Per-case findings](experiments/bao-hint-slowdown-retest/runs/diagnostic-20261221-01/analysis/verdicts.json) |
| Hint retests and the first-execution penalty | **Hold as inconclusive.** `job_variant:13260` showed a median hint penalty of 0.414 s that was not repeatable-severe; `job_variant:06528`'s 3.441 s reuse was a first-position artifact. The first execution was slower in 385 of 414 same-plan pairs. The extra warm-up improved an instrumented counter but not live timing, and a same-plan ratio above 2× remained on a held-out binding. | [Report](reports/bao-hint-order-effects.md) · [Readiness record](experiments/bao-hint-order-effects/runs/diagnostic-20261221-02/analysis/readiness.json) |
| Block-4 prefix diagnostic | **Hold as investigate.** Arrival 12 `job_variant:06647` completed in all four observations of the reuse arm, on the native plan, with the fallback to default and the physical identity verified each time. A statement timeout recurred at arrival 2 in the reuse arm of the first whole-arm order: 2,585 MB read physically from the device, 510 `IO:DataFileRead` wait samples, no lock wait and no CPU saturation. The dataset is 12 GB against about 6 GB of page cache and the frozen warm-up reads none of the prefix's relations. The original block-4 carried a sustained same-plan R/N ratio of 2.63, and 11.51 s × 2.63 sits on the 30 s cap. | [Report](reports/bao-timeout-prefix.md) · [Readiness record](experiments/bao-timeout-prefix/runs/diagnostic-20261221-03/analysis/readiness.json) |

The main [pairwise report file](reports/bao-pairwise-start.md) was effectively empty when this handoff was written. The [decision](experiments/bao-pairwise-start/runs/live-20261220-01/pilot-decision.md), [appendices](experiments/bao-pairwise-start/runs/live-20261220-01/appendices/index.md), [progress](progress/bao-pairwise-start.md) and [raw replay](experiments/bao-pairwise-start/runs/live-20261220-01/analysis/independent-replay.json) are intact. Its `analyze` command can regenerate the main report from the saved evidence.

## Where the next experiment starts

- **Hint reuse uses Run A only.** The original Opus archive contains 60 bindings, 59 complete menus and 17 complete menus with reliable alternative winners. The policy takes the latest matching source with different parameters. An incomplete latest source falls back to native even if an earlier source won. Same-history ordinary Bao in the live pilot trained on 200 distinct plan medians from the complete menus. Run B is prior evaluation and supplies exclusions and offline verification. [Source verification](experiments/bao-live-hint-reuse/runs/live-20261220-01/inputs/source-verification.json) · [Frozen live protocol](experiments/bao-live-hint-reuse/protocol.md)
- **Keep the original pilot and diagnostic clocks intact.** The machine-readable raw gate recorded FAIL. The final timing-quality review recorded INCONCLUSIVE after the block-4 diagnostic reduced reuse serving wall from 303.166 s to 128.955 s with zero timeouts or severe observations. The later retest recorded zero cancellations. It also found two isolated changed-plan observations above 2× on bindings outside the adjacent sample, `job_variant:06528` and `job_variant:13260`. Both stayed below 2× in the reverse-order prefixes. The exact cause of the original timeout and large timing drift remains unresolved. [Raw gate](experiments/bao-live-hint-reuse/runs/live-20261220-01/pilot-decision.json) · [Retest appendices](experiments/bao-hint-slowdown-retest/runs/diagnostic-20261221-01/appendices/index.md)
- **Confirmation requires a complete live pilot with a verified PASS.** If a reproducible benchmark fix is established, freeze it for every arm and repeat the entire 100-query, six-block, three-arm pilot as a new run. Keep all targeted and prefix trials separate from the primary pilot totals. The canonical 1,000-query reservation is in the `confirmation` field of the pairwise split, with 500 familiar and 500 unseen bindings. The live hint reuse split also records that 482 of those bindings have Run A template coverage. [Canonical reservation](experiments/bao-pairwise-start/runs/live-20261220-01/split/frozen.json) · [Live workload and schedule](experiments/bao-live-hint-reuse/runs/live-20261220-01/split/frozen.json)
- **Future splits need the new exposure records.** The original Opus A and fresh recalibration B workloads are exposed. Include the live pilot, smoke and conditioning SQL, interrupted attempts and all prefix retests when checking future eligibility. The retest reused pilot bindings. [Live serving attempts](experiments/bao-live-hint-reuse/runs/live-20261220-01/serving) · [Frozen retest cases and schedule](experiments/bao-hint-slowdown-retest/runs/diagnostic-20261221-01/manifest/cases.json)

### Earlier challenger ranking thread

The fresh standard menus offered **15.866 s** across 60 bindings, including 16 reliable wins in nine families. The HL top-ranked challenger was reliable on seven of those 16. With hindsight about when to switch, choosing only HL’s top challenger could capture **6.139 s**. A retrospectively chosen safe common cutoff captured **1.487 s**. H-new and HL-new selected two and three plans above 2× native respectively. Both kept native on all 30 family-held-out bindings. [Fresh ranking diagnosis](experiments/bao-llm-feature-calibration/runs/live-20261220-01/appendices/fresh-ranking.md)

H is the standard plus hand-designed logistic scorer. HL adds four Opus features covering nested-loop outer rows, aggregate estimated join rows, bitmap overfetch and the largest estimated sequential scan. Recalibration reused the scorer and transform artifacts and froze cutoffs of **0.60 for H** and **0.025 for HL** using 47 archived bindings. Families **9, 14 and 20** supplied the fresh held-out cohort. Their 13 archived rows stayed outside cutoff development. The original 60 were replayed after the new choice lock. [Cutoff and fold evidence](experiments/bao-llm-feature-calibration/runs/live-20261220-01/appendices/cutoffs.md)

## Directory map

```text
BaoForPostgreSQL/
├── experiments/<experiment-id>/
│   ├── guide.md, protocol.md, config/   Requested design and frozen rules
│   ├── src/                            Entry points, measurements, analysis
│   └── runs/<run-id>/
│       ├── manifest/, split/           Settings, hashes, seeds and exposure
│       ├── archive/ or data/           Verified inputs and source provenance
│       ├── models/, calibration/       Fitted assets and frozen policies
│       ├── teacher/                    Provider evidence where applicable
│       ├── choices/, timing/           Locked choices and accepted raw round ledgers
│       ├── serving/, adjacent/, prefix/ Live arm, adjacent trial and context traces
│       ├── attempts/                   Preserved retries and corrected archive replays
│       ├── analysis/, appendices/      Machine-readable metrics and Markdown evidence
│       └── pilot-decision.md           Per-run gate where applicable
├── reports/                            Measured experiment reports
├── progress/                           Dated run records and retry history
├── bao_server/, pg_extension/          Bao Python scorer and PostgreSQL extension
├── phase1/, warmstart/, coldstart/      Earlier data collection and serving work
└── bao_results.db                      Archived SQL and Phase 1 timing registry
```

The layout varies by experiment, especially the earlier serving runs. Start with the report and follow its run manifest. [Directory conventions](experiments/README.md) · [Historical warm-start results](warmstart/results) · [Registry loader](warmstart/shared_dataset.py)

## Reuse and verification

- **Timing and identity.** Reuse the crossover timing ledger, private cluster runner and literal-preserving SQL identity. Archive replay across the same recorded timings gives identical physical choices zero paired difference. Separate live executions can differ even with identical fingerprints. Record client cancellation waits and leave censored executor durations missing. [Timing ledger](experiments/bao-measured-plan-crossovers/src/acquire.py) · [Cluster runner](experiments/bao-measured-plan-crossovers/src/run.py) · [SQL identity](experiments/bao-measured-plan-crossovers/src/split.py)
- **Hint reuse implementation.** Start from the corrected archive matcher and policy, the live request and provenance checks, and the retest's balanced mode order. The retest uses N for native, D for the reuse path with default settings, and H for the reuse path with the original decision. Session-wide block counters and endpoint Linux samples do not establish the cause of an individual delay. [Matcher](experiments/bao-hint-reuse-audit/src/hr_match.py) · [Live inputs and lookup](experiments/bao-live-hint-reuse/src/lhr_inputs.py) · [Live serving](experiments/bao-live-hint-reuse/src/lhr_serve.py) · [Retest runner](experiments/bao-hint-slowdown-retest/src/retest.py)
- **Training data.** The discovery run supplies 24 bindings with 88 distinct standard-menu plan medians. Its 132 exported pairs also include locally proposed alternatives. [Verified menu-A importer](experiments/bao-mistake-weighted-start/src/inputs.py) · [Primary timing manifest](experiments/llm-local-plan-discovery-24/runs/live-20261217-01/timing/complete.json)
- **Feature studies.** Reuse the [pre-execution feature evaluator](experiments/bao-llm-plan-features/src/lf_features.py), [logistic scoring and calibration](experiments/bao-llm-plan-features/src/lf_models.py), and [cutoff and ranking diagnostics](experiments/bao-llm-feature-calibration/src/fc_metrics.py). The Opus run contains the fixed H and HL artifacts, [exact formulas](experiments/bao-llm-plan-features/runs/opus-20261220-01/teacher/formulas-frozen.json), and [model hashes](experiments/bao-llm-plan-features/runs/opus-20261220-01/models/complete.json).
- **Environment.** Work from the Bao root with `.venv/bin/python`. The existing private cluster is `/tmp/bao-c1000-imdb-20261214`, database `imdb`, Unix socket at the cluster path on port `55433`. The reference is PostgreSQL 12.22 with 2 GiB shared buffers, 64 MiB `work_mem`, one client, a 30 s statement cap, and JIT, GEQO, parallel query and autovacuum disabled. The runner restarts PostgreSQL and uses reward-free warm-ups. The file cache persists. If the cluster is missing, recover it using the dump identity and settings in the [environment manifest](experiments/bao-llm-feature-calibration/runs/live-20261220-01/manifest/frozen.json) and verify before timing.
- **Run boundaries.** Use new run and attempt IDs, and preserve raw and rejected records. Inventory prior executed queries and the reservation before freezing a fresh split. Freeze rules, models and choices before scored execution. Keep executor medians, client wait and startup costs explicit. Gate any integration or live test using its own authorized protocol.
- **Local state and providers.** The recorded commit is `3536800a0e5127b4be8d05e7399ac9bd5d4f5b42`. The checkout has local modifications and untracked research artifacts. Preserve them and consult each run’s source hashes. The Opus feature proposal used `anthropic/claude-opus-5.5` through OpenRouter. The recalibration and all three hint reuse studies made zero new LLM calls. [Opus entry point](experiments/bao-llm-plan-features/src/run-opus.sh)

### Offline replay commands

Run from the repository root. These commands use saved evidence. For the live pilot, `verify` reproduces the original raw FAIL and the independent verifier checks the separate final INCONCLUSIVE decision and report.

```bash
cluster=/tmp/bao-c1000-imdb-20261214
audit=experiments/bao-hint-reuse-audit
audit_run="$audit/runs/live-20261220-01/attempts/protocol-correction-01"
BAO_HINT_AUDIT_OUTPUT="$PWD/$audit_run" .venv/bin/python "$audit/src/hr_report.py"

live=experiments/bao-live-hint-reuse
live_run="$live/runs/live-20261220-01"
bash "$live/src/run.sh" "$live_run" "$cluster" verify
.venv/bin/python "$live/src/verify_live_evidence.py" "$live_run"
# Regenerate the final timing-quality report from the preserved pilot and block-4 diagnostic.
.venv/bin/python "$live/src/review_timing_quality.py" "$live_run" block-4

retest=experiments/bao-hint-slowdown-retest
retest_run="$retest/runs/diagnostic-20261221-01"
bash "$retest/src/run.sh" "$retest_run" "$cluster" verify
# Regenerate the retest report and appendices from saved trials.
bash "$retest/src/run.sh" "$retest_run" "$cluster" analyze
```

The two latest diagnostics regenerate their reports and appendices from their saved ledgers, and their verification re-derives every published number from the raw traces.

```bash
exp=experiments/bao-hint-order-effects
bash "$exp/src/run.sh" analyze
bash "$exp/src/run.sh" verify

prefix=experiments/bao-timeout-prefix
bash "$prefix/src/run.sh" analyze
bash "$prefix/src/run.sh" verify
```

The earlier cutoff and Opus reports also regenerate from saved artifacts.

```bash
cluster=/tmp/bao-c1000-imdb-20261214
cal=experiments/bao-llm-feature-calibration
cal_run="$cal/runs/live-20261220-01"
bash "$cal/src/run.sh" "$cal_run" "$cluster" analyze
.venv/bin/python "$cal/src/verify_raw.py" "$cal_run"

opus=experiments/bao-llm-plan-features
bash "$opus/src/run-opus.sh" "$opus/runs/opus-20261220-01" "$cluster" analyze
```

The pairwise report can be regenerated from its accepted run.

```bash
pair=experiments/bao-pairwise-start
bash "$pair/src/run.sh" "$pair/runs/live-20261220-01" /tmp/bao-c1000-imdb-20261214 analyze
```
