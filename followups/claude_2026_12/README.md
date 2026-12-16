# Saved 12 December responses

These files are the evidence for the 12 December Claude run reported in [WRITEUP.md](../../WRITEUP.md). They are not a second study. The plans and oracle labels are the original test set.

`data/` holds the input packets, raw model responses, draft source, oracle cases, and per-case Docker outcomes. `protocol.json` records model settings, parser rules, prices, and source revisions. `expected.json` retains the full prior analysis, including the separately labeled parsing tiers.

The original strict parser is primary. Removing one outer code fence, and extracting one JSON object, are separate sensitivities. Single-object extraction was selected after the pilot. A model with no strict matched pair does not have an error rate of zero.

The tool-key sentence was added after the December judge results were inspected. It is exploratory. The generated drafts were not development-screened, and most of them do not share an output limit across the two authoring arms.

From the repository root, after installing the requirements:

```
.venv\Scripts\python.exe followups\claude_2026_12\reproduce.py
```

That command checks data hashes and recomputes the reported verdict and Docker counts. It makes no model calls and does not execute the drafts.

```
.venv\Scripts\python.exe followups\claude_2026_12\figures.py
```

That command redraws `substantive_rules.png` from the same saved evidence.
