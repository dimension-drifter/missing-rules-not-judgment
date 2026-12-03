# 2026-11-24 t2c Groq keys

The operator resumed t2c from the saved verdicts. On a Groq daily limit, the same model and settings try the next configured Groq key. The run pauses only when every configured Groq key has failed that call. The t2 and t2b lock sections stay as they are. The t2c lock is rehashed for the runner change.
