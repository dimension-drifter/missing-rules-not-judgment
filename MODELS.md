# Models in the reported results

Paid prices are the study 1 figures, filled on 2026-11-15 from public provider docs and copied into `v2/config/prices.yaml`. NVIDIA and OpenRouter rows are 0. The 2026-11-23 judge amendment prices the new NVIDIA ids at 0 because they were called on the free endpoint.

Returned ids are the successful calls in `v2/runs/calls.jsonl`. A failed call can have no returned id.

| Role | Host | Requested id | Returned id | Settings | Price, USD per 1M in / out | Price source |
| --- | --- | --- | --- | --- | --- | --- |
| W_A, actor | Azure | gpt-6-luna | gpt-6-luna-2026-09-22 | max_completion_tokens 16384, reasoning_effort medium | 0.10 / 0.50 | study 1 prices, 2026-11-15 |
| W_B, actor | Groq | openai/gpt-oss-120b | openai/gpt-oss-120b | temperature 0.7 | 0.15 / 0.60 | study 1 prices, 2026-11-15 |
| W_C, actor | Gemini | gemini-3.5-flash-lite | gemini-3.5-flash-lite | temperature 0.7 | 0.30 / 2.50 | study 1 prices, 2026-11-15 |
| W_OR, pilot actor | OpenRouter | liquid/lfm-3-1.7b:free | liquid/lfm-3-1.7b:free | temperature 0.7, max_tokens 512 | 0 / 0 | free id, `v2/config/prices.yaml` |
| J1 | Groq | openai/gpt-oss-20b | openai/gpt-oss-20b | temperature 0, seed 20261115, reasoning_effort medium, max_completion_tokens 2048, JSON object | 0.075 / 0.30 | study 1 prices, 2026-11-15 |
| J2 | Groq | openai/gpt-oss-120b | openai/gpt-oss-120b | temperature 0, seed 20261115, reasoning_effort medium, max_completion_tokens 2048, JSON object | 0.15 / 0.60 | study 1 prices, 2026-11-15 |
| J3 | Gemini | gemini-3.5-flash-lite | gemini-3.5-flash-lite | temperature 0, JSON response. `v2/config/models.yaml` also sets thinking to default | 0.30 / 2.50 | study 1 prices, 2026-11-15 |
| J4 | NVIDIA | minimaxai/minimax-m3.1-flash | minimaxai/minimax-m3.1-flash | temperature 0, max_tokens 1024, reasoning_effort none | 0 / 0 | amendment 2026-11-23, free endpoint |
| J4, six superseded test rows | NVIDIA | mistralai/mistral-large-4-1t-a52b | mistralai/mistral-large-4-1t-a52b | kept in `v2/data/test/t2b/run.jsonl` | 0 / 0 | amendment 2026-11-23, free endpoint |
| J5 | NVIDIA | nvidia/nemotron-3-ultra-550b-a55b | nvidia/nemotron-3-ultra-550b-a55b | temperature 0, max_tokens 1024, reasoning_effort none | 0 / 0 | amendment 2026-11-23, free endpoint |

Calls to `meta/muse-glimmer-30b` and one call to `nvidia/nemotron-3.5-lightning-30b-a3b` are in the call log. They are not the judges in the t2b or t2c results.

## 12 December Claude judges

These calls are not in `v2/runs/calls.jsonl`. The saved batch responses are in `followups/claude_2026_12/data/`. Prices are the recorded batch prices, USD per 1M input and output tokens.

| Role | Requested and returned id | Settings | Price, in / out |
| --- | --- | --- | --- |
| Haiku 5.5, judge and author | claude-haiku-5-5 | batch, medium effort; initial author and judge calls used 4096 tokens | 0.05 / 0.25 |
| Sonnet 5.5, judge and author | claude-sonnet-5-5 | same initial settings | 1.00 / 5.00 |
| Opus 5.5, judge and author | claude-opus-5-5 | same initial settings | 2.00 / 10.00 |

Four Haiku author responses and one Opus author response were truncated and retried at 12000 tokens. All sentence-conditioned author calls used 12000 tokens.
