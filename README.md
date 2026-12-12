# Missing rules, not missing judgment

**A comparison of LLM judges and model-written code verifiers on simulated agent actions.**

Five LLM judges and three model-written code verifiers checked the same 335 agent plans in a simulated company, where a program defines the correct answer. In the first attempt the judges did not see the written rules the code verifiers were built from. In a second, separately locked attempt they saw them, and nothing else changed.

![Study design. 335 plans from three actor models are checked by five LLM judges without the written rules (t2b), by the same judges with the rules (t2c), and by Python code verifiers written from the rules. Every verdict is scored against a program's label.](figures/design.png)

![Dumbbell chart. On 85 substantively wrong plans, false accepts without and with the rules: J5 nemotron-3-ultra 20 to 0, J2 gpt-oss-120b 28 to 1, J4 minimax-m3.1-flash 24 to 1 of 80, J3 gemini-3.5-flash-lite 38 to 3, J1 gpt-oss-20b 8 to 4. Code verifiers accepted 0, 1 and 23 of 85.](figures/rules_effect.png)

- On the 85 plans that took a wrong action, giving the judges the rules cut false accepts from 28 to 1 (gpt-oss-120b), 38 to 3 (gemini-3.5-flash-lite), 24 to 1 of 80 (minimax-m3.1-flash) and 20 to 0 (nemotron-3-ultra). That puts them level with the best code verifiers, which accepted 0 and 1, and ahead of the weakest, which accepted 23.
- 150 of the 235 plans the oracle labeled invalid were naming slips. Each took the right action but misnamed a field, because the actors never saw argument names. Code verifier W_A rejected 149 and errored on one; W_B and W_C rejected all 150. Judges given the rules ranged from rejecting all of them to accepting a third.
- There is no evidence that a judge and a code verifier fail on different plans more than two judges do (contrast −0.0007, 95% interval −0.012 to 0.011, 334 plans).

![Of the 235 plans the oracle rejected, 85 took a wrong action and 150 took the right action with a misnamed or missing field. The exclusive groups are 66 using reference for payment id, 41 using only tool_name for tool, and 43 missing customer_id; some in the first and third groups also use tool_name. Wrong actions concentrate in the duplicate-charge (51) and credit-note (26) tasks.](figures/invalid_mix.png)

![Scatter of each checker given the rules: naming slips accepted against wrong actions accepted. J5, J4 and two code verifiers cluster near the origin. J1, J2 and J3 accept 21 to 34 percent of naming slips but few wrong actions. The gpt-oss-120b code verifier rejects all slips but accepts 27 percent of wrong actions.](figures/two_questions.png)

On these tasks, most apparent judge failure was missing specification. The remaining gap is about how strictly each checker enforces call format. **Read the full write-up: [WRITEUP.md](WRITEUP.md).**

The [December 12 Claude follow-up](followups/claude_2026_12/README.md) adds exploratory judge comparisons, a tool-key intervention, and Docker checks of 30 generated verifier drafts. It reuses the original plans and does not replace the preregistered study.

## Research line

This is the second study in a line of work on how reliable automated checkers of LLM output are.

1. [Small judges, invented details](https://github.com/dimension-drifter/small-judges-invented-details). LLM grounding judges against one author's blind labels on short personal notes. Judges caught planted errors but missed many labeled natural spans; some labels conflict with the guide's instruction to exclude generic praise.
2. Missing rules, not missing judgment (this repository). LLM judges and code verifiers on simulated agent actions with explicit rules, with and without access to those rules.

## What is in this repository

| Path | Contents |
|---|---|
| [WRITEUP.md](WRITEUP.md) | Question, setup, results, examples, limits, related work |
| [DEVIATIONS.md](DEVIATIONS.md) | Every change made after the preregistration was locked, with dates |
| [MODELS.md](MODELS.md) | Every model, its settings, returned ids and prices |
| `figures/` | The figures in this README and the write-up, drawn from `v2/results/` by `v2/analysis/figures.py` |
| `v2/prereg/` | Preregistration, the lock file with hashes of the frozen code and prompts, and dated amendments |
| `v2/worlds/` | The simulated company, the written rules (`t2_rules.md`) and the oracle |
| `v2/verifiers/` | Judge prompt and packet, code-verifier authoring, screen and Docker sandbox |
| `v2/gen/`, `v2/harness/` | Model callers with budget control, and the runners for each attempt |
| `v2/analysis/` | Preregistered and follow-up analyses, and the post hoc format split |
| `v2/data/` | Every plan, verdict and code-verifier score, development and test |
| `v2/runs/` | The call log: one record per model call, with model ids, settings, tokens and cost |
| `v2/results/` | Every reported number, as JSON or Markdown |
| `v2/tests/` | Offline tests, including the 48-case oracle audit and hostile sandbox cases |
| `study/` | Eight modules copied unchanged from study 1 (commit `e1f46ee`) for model calls, caching, call logs and cost |

The study package is named `v2` because it is the second study in the line. The lock records its file paths and hashes, so the package keeps that name to let anyone check that the released code is the code that ran.

## Setup

Python 3.11.

    python -m venv .venv
    .venv\Scripts\activate
    pip install -r requirements.txt

The analyses and tests run offline. Model calls need a `.env` built from `.env.example`. Reproducing the screen and t2b results runs model-written code, which requires Docker.

## Commands

These reproduce the files in `v2/results/` from the released data without calling a model.

```
.venv\Scripts\python.exe -m pytest v2/tests -q
```

```
.venv\Scripts\python.exe -c "from pathlib import Path; from v2.analysis.write_t2b import write; write(Path('.'))"
```

```
.venv\Scripts\python.exe -c "from pathlib import Path; from v2.verifiers.code.sandbox import run_source; from v2.verifiers.code.screen import screen, screen_amended, screen_logged; root = Path('.'); seeds = {20261124, 20261125}; screen_logged(root, run_source, 't2b_screen.json', 't2b_pilot.jsonl', 't2b_authors.jsonl', seeds=seeds, rule=screen); screen_logged(root, run_source, 't2b_screen_amended.json', 't2b_pilot.jsonl', 't2b_authors.jsonl', seeds=seeds, rule=screen_amended)"
```

```
.venv\Scripts\python.exe -c "from pathlib import Path; from v2.analysis.t2c_analysis import write_report, write_t2c_results; root = Path('.'); write_report(root); write_t2c_results(root)"
```

```
.venv\Scripts\python.exe -c "from pathlib import Path; from v2.analysis.exploratory import write; write(Path('.'))"
```

```
.venv\Scripts\python.exe -c "from pathlib import Path; from v2.analysis.format_split import write; write(Path('.'))"
```

```
.venv\Scripts\python.exe -m v2.analysis.figures
```

## Data

Every plan, verdict, code-verifier score and call record behind a reported number is in `v2/data/` and `v2/runs/`. The full raw text of each model response (6,544 files) is not in the repository. The analyses read only the parsed verdicts and the call log.

## License

MIT; see [LICENSE](LICENSE). Copyright (c) 2026 Deepam Tater.
