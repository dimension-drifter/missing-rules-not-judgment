# Claude follow-up on the 335 plans

This is a December 12, 2026 exploratory follow-up. It reuses the original test plans and oracle labels. It is not part of the original preregistration or an independent replication.

The figures in the main README and write-up show the original study. The Claude follow-up results appear in the tables below.

Recorded batch usage was $7.829 for the 2,190 judge calls, $3.807 for the 1,005 schema calls, $0.252 for the first 15 author calls, and $0.308 for the 20 retry and schema-author calls. These figures use reported tokens and the recorded batch prices; they do not include local compute.

## Judges and the tool-key sentence

Claude Haiku 5.5, Sonnet 5.5, and Opus 5.5 each judged all 335 plans without the rules and with the rules. Each also judged 60 selected plans with the final state and state difference withheld. A further call on each plan added one sentence requiring the action's tool name to use the `tool` key. This last intervention was chosen after inspecting the initial results.

The original strict parser is primary. For each model, the table compares the same plans for which both responses were scorable. The two denominators show matched pairs out of all 85 oracle-labeled substantive errors and all 62 format-only plans using `tool_name` without `tool`. Counts are false accepts before and after the intervention.

![Claude substantive errors, matched false accepts with and without rules, by model and parser.](substantive_rules.png)

| Model | Rules: matched substantive plans | Without rules | With rules | Tool-key sentence: matched plans | Original rules | Added sentence |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Haiku | 85/85 | 25 | 3 | 55/62 | 0 | 0 |
| Sonnet | 15/85 | 3 | 0 | 1/62 | 0 | 0 |
| Opus | 0/85 | not scorable | not scorable | 0/62 | not scorable | not scorable |

For the tool-key comparison, the strict parser matched 94, 29, and 0 of the 100 valid plans for Haiku, Sonnet, and Opus respectively. None of the matched valid plans flipped from accepted to rejected. The low strict coverage prevents a reliable Sonnet or Opus comparison.

Removing a single outer code fence is a separate sensitivity. Its matched substantive results were 25 to 3 of 85 for Haiku, 3 to 0 of 15 for Sonnet, and 25 to 0 of 85 for Opus. On the `tool_name` plans, the corresponding results were 0 to 0 of 62, 0 to 0 of 1, and 35 to 0 of 62.

The following tables use a second sensitivity that extracts exactly one JSON object from surrounding text. It was added after inspecting the pilot. On the 85 oracle-labeled substantive errors, false accepts changed as follows:

| Model | Without rules | With rules |
| --- | ---: | ---: |
| Haiku | 25/85 | 3/85 |
| Sonnet | 23/85 | 0/85 |
| Opus | 25/85 | 0/85 |

Among 62 format-only plans using `tool_name` without `tool`, the additional sentence changed accepted plans as follows. None of the 100 oracle-valid plans changed from accepted to rejected under this parsing tier.

| Model | Original rules | Added tool-key sentence |
| --- | ---: | ---: |
| Haiku | 0/62 | 0/62 |
| Sonnet | 5/62 | 4/62 |
| Opus | 35/62 | 0/62 |

For Opus the 35 changes also appear under the outer-fence sensitivity on all 62 items. Under strict parsing there are no matched Opus pairs for this comparison. Sonnet's net change combines four corrected decisions and three new accepts. One other Sonnet schema response contains more than one top-level JSON object and is unscorable under extraction.

On the selected 20 naming-slip plans, withholding the final state changed accepted counts from 0 to 3 for Haiku, 0 to 6 for Sonnet, and 3 to 3 for Opus. The selection includes two length-selected pilot cases per category. It is too small and selected to support a broad claim about all plans.

## Verifier drafts

There are 15 no-added-sentence drafts and 15 drafts authored with the tool-key sentence, one per model and template. The first authoring pass used a 4096-token limit; five truncated responses were retried at 12000 tokens. The schema drafts used 12000. Only five baseline/schema pairs have matching output limits. The original five truncated responses are retained.

In Docker, the 30 completed drafts made 2,322 checks: the matching portions of the 335-plan test set, 48 hand-authored oracle cases, and four focused cases. Across the 335 plans, each five-function model set accepted 0/235 oracle-invalid plans and rejected at most 1/100 oracle-valid plans. All 69 retry plans in that test set are invalid. Haiku's baseline retry verifier rejected both valid retry examples in the hand-authored audit.

The 48 hand-authored cases use the fixed fixture described in the authoring rules; they are not an independent unseen-world test. The focused cases were chosen after inspecting the drafts, so they are diagnostics, not a held-out error-rate estimate. For example, the schema-conditioned Opus credit verifier rejected a `tool_name` alias but accepted an `arguments` alias that the oracle rejected. Some drafts also rejected a plan with an extra argument that the oracle accepts.

## Limits and reproduction

The oracle's test labels have not been independently audited. The simulated final state is visible to verifiers, and the original rules did not specify the outer `tool` key even though code authors saw a development example. The small number of valid retry fixtures and the mixed authoring limits prevent a general claim about verifier safety. The single-object parser was selected after the pilot. Zero observed errors and degenerate bootstrap intervals do not establish a zero error rate.

After installing the repository's requirements, run from the repository root:

```bash
python followups/claude_2026_12/reproduce.py
```

It checks data hashes and recomputes the reported verdict and Docker counts from saved results. It makes no model calls and does not execute the generated Python drafts. The gzip JSONL files contain the input packets, raw responses, draft source, oracle cases, and per-case Docker outcomes. The saved Docker runner and audit-builder source are included as text for inspection; they reflect the original local layout and are not a standalone replay command. Paths in the Docker manifest record that original layout; draft source is embedded in `verifier_drafts.jsonl.gz`. `protocol.json` records model settings, parser rules, costs, and source revisions. `expected.json` retains the full prior analysis, including the separately labeled parsing tiers.

Run `python followups/claude_2026_12/figures.py` to verify the saved counts and redraw the follow-up figure.
