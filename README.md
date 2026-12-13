# AgentHub OS v0.3

**Two bounded opportunity agents, one persistent workspace.** A small control plane for turning noisy opportunity feeds into a deduplicated, reviewable action list. The first worker extracts opportunities; the second receives only structured handoff data and checks deadlines, source presence and cost/card/identity restrictions. It never signs up, makes payments or sends messages. The generated dashboard and report use the actual run data.

## Architecture

```
Controller (Ubuntu / Python 3.10+)
  |-- billing GET: require Free, no card, no pending plan change
  |-- create/reuse Archil-managed disk via REST + official Python SDK
  |-- upload input and versioned worker source
  |-- disk.exec #1 (fresh microVM): extract -> extracted.json
  |-- disk.exec #2 (fresh microVM): review -> review.json
  |-- get both files, verify handoff digest -> report.md / dashboard.html
  `-- same input + model + as-of time + worker version: reuse cached stages
```

Each `disk.exec` starts a fresh Archil microVM with the same disk at `/mnt/archil`, so the review stage consumes the committed file from the extraction stage rather than receiving the full source again. This uses official serverless execution, not an external FUSE mount. Two execution calls for a fresh successful run, zero execution calls for a completed cache hit (other API operations and possible SDK retries still occur). It is a sequential two-stage workflow, not a parallel latency benchmark. Run one controller at a time; concurrent submission of the same uncached key is not locked. Reuse is scoped to a content hash, mode, model endpoint/name, as-of timestamp and code hash; it does not imply the underlying opportunities remain current. Model output is not trusted or independently verified.

## Zero-cost policy (verified documentation 2026-12-12)

Official [pricing](https://archil.com/pricing) and [billing docs](https://docs.archil.com/administration/billing): Free is $0, no card, five filesystems up to 10 GB each, 1,000 default-size tool calls, one default-size sandbox-hour/month, hard caps and no overage. External server mounts are paid-only. This project uses `disk.exec` instead of persistent sandboxes and never initiates a subscription, payment, upgrade, card binding or identity verification. The official [hackathon rules](https://archil.com/holiday-hackathon) accept tool calls, disks or sandboxes. Hackathon credit redemption is not needed for this route; actual eligibility/account status still needs verification. Model inference is **not** included in Archil Free.

Cloud execution fails closed unless the official billing response explicitly confirms `plan=free`, no default payment method, no open invoice ID and no pending update. If the API key lacks permission or a response is ambiguous, stop. Only AWS US East (N. Virginia) is supported in v0.3, matching the documented API host. Use an existing free account and a key for that region. If a card, identity check, payment, quota upgrade, additional charge or account registration is required, stop. The guard checks the state before the run; do not change the plan during a run. No model requests are made in default rules mode. An explicitly verified zero-cost, hard-capped model account is required for `--llm`; an environment flag is an operator attestation, not a provider billing API. Never use a key tied to paid overage. If no such model is available, stop LLM testing, and label the deterministic rules workflow honestly.

## Quick start (Ubuntu 22.04 / Python 3.10+)

```bash
python3 -m unittest -v
./run_demo.sh --mock --as-of 2026-12-12T00:00:00+00:00
./run_demo.sh --mock --as-of 2026-12-12T00:00:00+00:00  # cache hit
```

Offline mock is a clearly labeled local pipeline test with synthetic example entries. No model or Archil calls. For a real deterministic local task, run `python3 hub.py run --input sample.txt` (without `--mock`); input columns are `name | reward | ISO-8601 deadline with timezone or unknown | conditions | source URL`. Replace sample input with your own **non-sensitive** feed. The sample includes one real event claim and two fictional examples; it is not a verified recommendation list.

### Actual Archil free-tier execution

1. Sign into your existing [Archil console](https://console.archil.com/) account; check Free, no card, sufficient remaining disk/tool quota and AWS US East availability. Generate a region-specific API key from the console if permitted, with disk create/get/object/exec and billing subscription read access. Never paste secrets into email, chat, repositories, screenshots or video.
2. Install the official SDK on your controller in a virtual environment:

```bash
python3 -m venv .venv
source .venv/bin/activate
python3 -m pip install -r requirements.txt
export ARCHIL_REGION=aws-us-east-1
read -r -s -p 'Archil key: ' ARCHIL_API_KEY; echo
export ARCHIL_API_KEY
python3 hub.py check-free
```

3. Real no-model run (creates/reuses the named Archil-managed disk; optionally set `ARCHIL_DISK_ID` for a dedicated existing disk in that region). This actually calls Archil, processes the input using deterministic rules and stores results on its disk; it is not a model-powered demonstration. No external mounts.

```bash
./run_demo.sh --archil --as-of 2026-12-12T00:00:00+00:00
```

4. For the full AI demo, only after verifying a free model entitlement with **no paid fallback** and confirming it may receive the demo data, set a compatible model name and HTTPS `/v1` base URL. The controller passes the model key in the documented streamed-exec `env` option to the selected Archil runtime, not in disk files or shell commands. The key is sent to the user's chosen model endpoint over HTTPS. It is never included in public outputs. Use a dedicated limited-scope key and synthetic or non-sensitive data. The SDK and provider see the request. Do not use private email data for the public demo.

```bash
export MODEL='your-confirmed-free-model'
export OPENAI_BASE_URL='https://your-confirmed-free-provider.example/v1'
read -r -s -p 'Model key: ' OPENAI_API_KEY; echo
export OPENAI_API_KEY
export AGENTHUB_FREE_MODEL_CONFIRMED=1  # only after actual provider verification
./run_demo.sh --archil --llm --input sample.txt --as-of 2026-12-12T00:00:00+00:00
./run_demo.sh --archil --llm --input sample.txt --as-of 2026-12-12T00:00:00+00:00
unset OPENAI_API_KEY ARCHIL_API_KEY AGENTHUB_FREE_MODEL_CONFIRMED
```

`--llm` accepts free text in UTF-8 (up to 24 KB); extraction uses a bounded JSON response (1–30 entries), review sees the normalized items and rule checks, not raw input. Each stage requests at most 1,800 / 650 output tokens; provider actual usage (when returned) is captured, otherwise null. Some model providers use a different token-limit parameter or block the runtime network; fail rather than silently fall back to a paid model. Provider errors and missing keys abort the pipeline. Do not automatically retry failures. Actual costs cannot be inferred from the token counts alone.

### Outputs

`runs/<local-or-archil>/<content-hash>/` contains extraction/review data, `status.json`, `report.md`, and a **generated** `dashboard.html` (open locally; it reflects the real CLI output, not a live web server). `python3 hub.py status <run-dir>` shows the same run metadata, worker host/PID, timing and model usage. Archive status before a repeat if you want first-run timing: the latest snapshot includes cache-hit timings. Use `--as-of` with a timezone to replay; default is UTC current minute. Changing it invalidates the cache so time-sensitive checks can refresh. A local status file is not proof of a cloud execution; show the actual Archil console plus real execution logs in the video. Do not publicly show real disk IDs or keys; redact account details. Cloud files remain in `agenthub-v03/<content-hash>/`; delete only your own demo data manually after the event if desired.

## Test and deployment status

**Live AI run on Archil verified on 2026-12-13** (see `TEST_RESULTS.md`, `docs/real-run-llm/`, `docs/real-run-rules/`):

- `./run_demo.sh --archil --llm` on a real Archil-managed disk in `aws-us-east-1` (official Python SDK `archil` 0.27.0), model `openai/gpt-oss-120b` on Groq's free tier (no card, hard rate limits).
- Fresh AI run: extract 4.1 s + review 5.0 s in two separate `disk.exec` microVMs, 10.9 s end to end; provider usage 946 + 855 tokens. Identical rerun: both stages cache hits, 2.0 s, zero exec and zero model calls.
- Rules-only run (no model): 34.8 s fresh, 1.8 s cached.
- `docs/` holds the real reports, generated dashboards and stage JSON (disk ID redacted).
- 13 local unit tests pass (`python3 -m unittest -v`).

Notes:

- The live runs used a Developer plan covered by prepaid promotional credit. Free remains the default policy; Developer is accepted only with the explicit owner opt-in `AGENTHUB_ALLOW_DEVELOPER=1` and no open invoice.
- `ARCHIL_NO_STREAM=1` uses the non-streaming exec call for networks where the SDK's websocket stream is blocked. That call ignores `env`, so model variables are passed inline in the command only when you also set `ARCHIL_INLINE_ENV=1`. Prefer the default streaming path where your network allows it, and use a dedicated free-tier key.
- Groq rejects Python's default urllib User-Agent; the worker sends `User-Agent: AgentHub-OS/0.3`.

## Official references

- https://archil.com/pricing
- https://archil.com/holiday-hackathon
- https://docs.archil.com/sdks/python
- https://docs.archil.com/sdks/overview
- https://docs.archil.com/compute/serverless-execution
- https://docs.archil.com/disks/files-and-objects
- https://docs.archil.com/api-reference/billing/get-subscription
- https://docs.archil.com/api-reference/disks/create-disk

License: MIT. All examples and public release materials must remain free of private user data and credentials.
