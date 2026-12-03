# 2026-11-23 t2c analysis

t2c is not locked in this note. The note records the analysis correction made before any t2c model call.

`v2/analysis/prereg_analysis.py` stays as locked. Its bootstrap drops repeated cluster draws. `v2/analysis/t2c_analysis.py` samples underlying world seeds with replacement and keeps repeated draws. Eligibility stays on development rows. H3 uses one matched item set for both sides. All-verifier counts and screened counts are separate. Cascades use saved verdicts, recorded token counts, and the price file.

The t2 and t2b sections of `v2/prereg/LOCK.json` stay in place. `v2/prereg/PREREG.md` was already released by the earlier t2b amendments. The new t2c section of the preregistration describes this follow-up. The tasks are simulated, and the oracle has not received a completed human audit.
