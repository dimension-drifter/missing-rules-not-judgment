# T2 preregistration

This section locks the confirmatory analysis for the T2 test split. The dev pilot has already been seen. It set the scale and confirmed that the difficulty knobs stay. It does not set the thresholds below. Those are the defaults from the study brief.

## Questions

H2, H3, and H4 on T2 are confirmatory. H2 asks for each verifier's false-accept rate on oracle-invalid items and false-reject rate on oracle-valid items. The expectation is that judges false-accept more than they false-reject, and that code verifiers false-reject more than they false-accept. H3 asks whether the mean excess joint false-accept rate of eligible judge-code pairs is lower than the same mean for eligible judge-judge pairs. The expectation is that it is lower. H4 asks, at a fixed share of valid items kept, how many invalid items each verifier and cascade lets through, and the dollars. The expectation is that a judge alone does not beat no gate at equal cost, and that mixed-kind cascades do.

## Thresholds and eligibility

A missing verdict is not an acceptance and is left out of that verifier's rate. A verifier is eligible for H3 when it accepts at least 50% of the oracle-valid dev items it scored. That share is computed on dev items only. Ineligible verifiers are reported with their false-reject rates and do not enter the H3 means. H3 is supported only when the cluster-bootstrap 95% interval for the contrast is entirely below zero. The same contrast for false rejects on valid items is reported beside it and is not the support rule. If fewer than 2 eligible code verifiers are in the test, H3 is not run.

H4 compares verifiers only when each accepts at least 90% of oracle-valid items. A verifier below that level is reported and not ranked. A verifier that rejects every item is never called best.

The confirmatory family is adjusted with Holm's method on the bootstrap p-values. Other contrasts are exploratory.

## Minimum paired data

`STUDY_COMPLETE` needs at least 2 code verifiers and at least 3 judges that pass the eligibility rule, each with a verdict on the same test items, and at least 100 oracle-invalid items and 100 oracle-valid items. This minimum is not lowered to fit the scale cut.

## Scale, models, and knobs

The first locked attempt used 15 worlds, 3 copies of each template. That attempt is invalid and is kept. `build_world` created a generator and did not use it, so every seed of a template was the same world and the test repeated the dev text. The dated amendment `v2/prereg/AMENDMENTS/2026-11-23-t2-seed-and-j4.md` records that. The second attempt is `t2b`. Its dev seeds are 20261124 and 20261125. Its test set is whatever count of unique worlds the locked `t2b` seed produces until the log holds at least 100 oracle-valid and 100 oracle-invalid plans. The 100-item minimum is not lowered.

Actors stay W_A (Azure, gpt-6-luna), W_B (Groq, openai/gpt-oss-120b), W_C (Gemini, gemini-3.5-flash-lite), and W_OR (OpenRouter, liquid/lfm-3-1.7b:free, pilot only). Judges stay J1 (Groq, openai/gpt-oss-20b), J2 (Groq, openai/gpt-oss-120b), and J3 (Gemini, gemini-3.5-flash-lite). J4 is NVIDIA `minimaxai/minimax-m3.1-flash` with `max_tokens` 1024, replacing `mistralai/mistral-large-4-1t-a52b` before any further t2b test judgment. J5 is NVIDIA `nvidia/nemotron-3-ultra-550b-a55b` with `max_tokens` 1024. The six Mistral J4 rows already logged on the test split are kept and marked superseded. Settings are the ones in `v2/config/models.yaml`. The first attempt's code verifiers stay in `v2/data/dev/t2_authors.jsonl`. The `t2b` verifiers are a new authoring pass in `v2/data/dev/t2b_authors.jsonl`.

The seed now changes names, amounts, ids, dates, which customer requests, distractor count, and policy wording. The hand audit fixture stays the fixed world the audit cases name. The outdated policy stays. J4 does not read the response cache.

## Screen

A code verifier passes the dev screen when it has no `verifier_error` on that template's dev items, accepts oracle-valid plans from at least three actors, and rejects every hand-built invalid case for that template. On the first dev set, only the credit template had valid plans from three actors. On the t2b dev seeds, credit, lookalike, and policy have valid plans from at most two actors, and duplicate and retry have none. W_OR logged no labeled plan. The original t2b screen, after one repair, passes none of the fifteen verifiers. Verifier errors on that screen are zero, and one planted miss remains on W_B duplicate. The three-actor result is unchanged and is not the amended set. After the t2b lock, and before any code verifier sees a t2b test item, a verifier passes the amended set when it has no `verifier_error`, accepts every oracle-valid dev plan available for its template, at least one such plan exists, and it rejects every planted invalid case. Eligibility, retention, and the item minimum stay.

## Analysis

The resampling unit is the world. The bootstrap uses 2000 resamples, seed 20261123, and 95% percentile intervals. The dependence statistic is the excess joint false-accept rate, `P(both accept) - P(A accepts) * P(B accepts)`, on oracle-invalid items. It is zero when either verifier has no false accepts. Cost comes only from `v2/runs/calls.jsonl`.

The dev pilot is not the confirmatory test. H3 on the pilot judge table is not run, because that table has no code-verifier verdicts.

## t2c

t2c is a follow-up on the t2b items. It is not an independent replication. The tasks are simulated. The oracle has not received a completed human audit. The optional audit sheet stays unfilled. No new worlds, actors, or code verifiers are added.

Judges stay J1, J2, J3, J4, and J5, with the settings in `v2/config/models.yaml` and the prompt `v2/verifiers/judges/t2_judge.txt`. The only packet change is that `rules` is the full text of `v2/worlds/t2_rules.md`. That file must match the `t2b` lock digest or the packet refuses to run. J4 on t2b is paired only with `minimaxai/minimax-m3.1-flash` rows.

The corrected analysis lives in `v2/analysis/t2c_analysis.py`. It does not edit `v2/analysis/prereg_analysis.py`. A bootstrap draw samples underlying world seeds with replacement and keeps repeated draws. Eligibility is computed on development rows only. H3 uses the same matched items on both sides. All-verifier counts and screened counts are reported separately. A screened item has the named judges and every code verifier that passed the applicable screen for its template, and at least two such verifiers. The 100-valid minimum is applied to that screened count. Holm adjusts the all-verifier H3 test and the screened H3 test. The false-reject contrast is reported beside them and is not in that family. Cascades are judge-and-code orders computed from saved verdicts. Dollars use recorded token counts and `v2/config/prices.yaml`. A missing token count on a positive price adds no dollar figure.

The corrected t2b baseline is `v2/results/t2b_corrected.json`. t2c calls have not been used to write that file. Paired t2c tests, when the verdicts exist, use a McNemar exact test and a world-seed interval on the paired difference, with Holm across judges inside false accepts and inside false rejects.
