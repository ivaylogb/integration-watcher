# Worked example: Pluma agent-platform integrations

This example produces structured findings for a cohort of 5 fictional developer integrations against the Pluma agentic-API product. The product is in `fixtures/pluma_api/` (the same fixture as funnel-researcher, deliberately imperfect in a few specific ways) and the trace stream in `traces.jsonl` is synthetic — 200 calls across 6 days, designed to expose those imperfections through *integration-level* patterns rather than first-call dropoff.

The cohort's watch question (in `integration_cohort.yaml`): *"developers building multi-step agents on Pluma seem to stall after their 5th run; why."*

## Running watch

```bash
python -m integration_watcher watch \
    --traces examples/agent_platform/traces.jsonl \
    --cohort examples/agent_platform/integration_cohort.yaml \
    --product fixtures/pluma_api \
    --output-file outputs/pluma_findings.md \
    --model claude-opus-4-7
```

Cost: roughly $0.50–$1.00 per run against Opus 4.7, depending on how much of the 12,000 output-token budget the model uses.

## The produced report

`findings.md` in this directory is the actual run output (committed for the worked example). The model produced 3 findings spanning three distinct layers:

- **Finding 1 (Layer 1):** Pushes back on the watch question. The "stall after 5 runs" framing matches only one developer (dev_b2k7); the other two "stalls" in the cohort are different mechanisms (dev_a8f3 stalls *before* `agents.create`; dev_c5m1 stalls *before* the first success on a scope-key error). Marked `applyable: false` because the proposed fix is a cohort re-cut, not an artifact edit.
- **Finding 2 (Layer 3):** The README and quickstart code blocks ship `agent_id="agt_xxxxxxxx"` as a literal value, producing copy-paste `MISSING_AGENT_ID` loops for developers who run the snippet before reading the agent-configuration doc. Applyable, 3 mechanical edits.
- **Finding 3 (Layer 2):** `INVALID_TOOL_PARAMS` is the error code returned when an agent can't fill in a tool's required parameters, but the code is absent from the error catalog entirely. Developers retry the same broken `input` 8+ times and poll fabricated run_ids because the SDK signature and docstring don't disambiguate "user message" from "tool dispatch directive." Applyable, 3 mechanical edits.

Citation spot-check across 10+ `file:line` citations: every checked citation matches the fixture verbatim. Trace evidence for every cited `developer_id` is reproducible via:

```bash
grep '"developer_id": "<dev_id>"' examples/agent_platform/traces.jsonl
```

The two negative-control integrations (`dev_d9n4`, who never calls `agents.create`; `dev_e3p8`, who always passes `stream=true`) were correctly identified as not exhibiting the problem patterns. No false positives.

## Running apply

```bash
python -m integration_watcher apply \
    --hypothesis-report examples/agent_platform/findings.md \
    --hypothesis-id F2 \
    --product fixtures/pluma_api \
    --output-file outputs/pluma_apply_f2_delta.md
```

Cost: $0 — apply is mechanical, no API calls. The applier validates every `expected_content` block in the finding's structured edit spec against the live product source verbatim before any write. If any edit's expected text doesn't match (because the product has drifted, or the model misquoted), the applier refuses to operate and the product files are left untouched.

`F2` was used here because it's the placeholder-copy-paste finding with `applyable: true`. `F1` would exit 4 (`applyable: false` — a Layer 1 cohort re-cut, not a docs edit). `F3` would also apply cleanly with its three edits across `docs/errors.md`, `docs/agents.md`, and `sdk/agents.py`.

## Running iterate

```bash
python -m integration_watcher iterate \
    --hypothesis-report examples/agent_platform/findings.md \
    --product fixtures/pluma_api \
    --output-file outputs/pluma_iteration.md
```

Cost: $0 — iterate is also mechanical. It applies each finding's structured edits against the fixture, captures the diff, and reverts before processing the next finding. The fixture ends in the same state it started; nothing on disk persists across findings.

## The produced iteration

`iteration.md` in this directory is the actual iterate run output. 3 findings processed: 2 applied cleanly, 1 skipped, 0 errored.

- **F1** skipped — `applyable: false` (the proposed fix is a cohort re-cut, not an artifact edit).
- **F2** applied — 3 edits across `README.md` (lines 12-16), `docs/quickstart.md` (lines 21-30), and `docs/errors.md` (lines 17-18). Replaces the `agt_xxxxxxxx` placeholder with `<YOUR_AGENT_ID>` and adds prerequisite framing.
- **F3** applied — 3 edits across `docs/errors.md` (insert after line 30), `docs/agents.md` (insert after line 49), and `sdk/agents.py` (lines 37-41). Adds a missing `INVALID_TOOL_PARAMS` catalog entry, a "How agents invoke tools at run time" section, and clarifies that `input` is not a tool-dispatch directive in the SDK docstring.

F2 and F3 both touch `docs/errors.md` — the iterator snapshots and reverts between findings, so each is applied against the same clean baseline. There is no cumulative state.

## Known limitation in this run

Finding 3's cohort prevalence cites **"12 of 16 total error responses (75% of errors)"**. The actual cohort error total is **24** (12 INVALID_TOOL_PARAMS + 6 INVALID_AGENT_SCOPE + 4 MISSING_AGENT_ID + 2 MODEL_TIMEOUT), so the correct figure is **12 of 24 = 50%**, not 75%. The numerator and the pattern itself are right — the denominator is wrong.

The v1.1 prompt ships a ninth self-check that requires denominator verification before emitting any percentage in cohort prevalence (see `src/integration_watcher/prompts/findings_system.md`, check 9). The fix is in the prompt but `findings.md` here is the original v1 output and has not been re-run.

This is what failed-but-named looks like: the methodology produced grounded, applyable findings; one quantitative claim overshot; the failure is bounded and the prompt fix is in tree.

## What this report does NOT prove

- Single-run results are subject to model variance. A second run might surface different but equally valid findings, different layer assignments, or different prevalence framings.
- These findings are not verified product changes. Each requires applying the structured edit and re-observing traces over a follow-up cohort to confirm the pattern shifted.
- The cohort is 5 developers across a single day; cohort-level prevalence is bounded by the sample, and the v1 watch run hit `--max-tokens 8000` so the trailing meta-commentary in "What this report is NOT" was truncated. The default is now 12,000 tokens. All three findings and their structured edits completed cleanly before the truncation point.
