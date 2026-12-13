# Test evidence

## Live AI run on Archil (2026-12-13)

Model: openai/gpt-oss-120b via Groq free tier (https://api.groq.com/openai/v1). Region aws-us-east-1, SDK archil 0.27.0.

```text
$ ./run_demo.sh --archil --llm --as-of 2026-12-13T23:10:00+08:00
Run 5baa55f04817 | archil | llm
Developer plan allowed by owner opt-in (prepaid promo credit); no open invoice
Archil disk ID: dsk-REDACTED
{'stage': 'extract', 'status': 'committed', 'seconds': 4.148}
{'stage': 'review', 'status': 'committed', 'seconds': 4.967}
Finished in 10.855s.

$ ./run_demo.sh --archil --llm --as-of 2026-12-13T23:10:00+08:00   # identical rerun
{'stage': 'extract', 'status': 'cache hit', 'seconds': 0.181}
{'stage': 'review', 'status': 'cache hit', 'seconds': 0.278}
Finished in 2.047s.
```

Provider-reported usage: extract 285 prompt + 661 completion tokens; review 463 prompt + 392 completion tokens. Outputs in docs/real-run-llm/.

## Live rules-only run on Archil (2026-12-13)

```text
$ ./run_demo.sh --archil --as-of 2026-12-13T00:25:00+08:00
Run 70dbe8b3387f | archil | rules
Archil disk ID: dsk-REDACTED
{'stage': 'extract', 'status': 'committed', 'seconds': 29.197}
{'stage': 'review', 'status': 'committed', 'seconds': 4.19}
Finished in 34.847s.
```

Identical rerun: both stages cache hits, 1.8 s. Outputs in docs/real-run-rules/.

Both live runs used AGENTHUB_ALLOW_DEVELOPER=1 (Developer plan on prepaid promo credit, no open invoice) and ARCHIL_NO_STREAM=1 (websocket streaming blocked in the test network; the AI run also used ARCHIL_INLINE_ENV=1).

## Local unit tests

```text
$ python3 -m unittest -v
Ran 13 tests
OK
```

Covers mock and deterministic input, stage handoff, cache, dashboard/status, fake disk adapter, billing guard, missing credentials, timeout, model opt-in gate, stubbed model HTTP shape, malformed model data, remote failure, cache key on source change.
