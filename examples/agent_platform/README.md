# Worked example: Pluma agent-platform integrations

This example produces structured findings for a cohort of 5 fictional developer integrations against the Pluma agentic-API product. The product is in `fixtures/pluma_api/` (the same fixture as funnel-researcher, deliberately imperfect in a few specific ways) and the trace stream in `traces.jsonl` is synthetic — 200 calls across 6 days, designed to expose those imperfections through *integration-level* patterns rather than first-call dropoff.

The cohort's watch question (in `integration_cohort.yaml`): *"developers building multi-step agents on Pluma seem to stall after their 5th run; why."*

## How to run it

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

## Known limitation in this run

Finding 3's cohort prevalence cites **"12 of 16 total error responses (75% of errors)"**. The actual cohort error total is **24** (12 INVALID_TOOL_PARAMS + 6 INVALID_AGENT_SCOPE + 4 MISSING_AGENT_ID + 2 MODEL_TIMEOUT), so the correct figure is **12 of 24 = 50%**, not 75%. The numerator and the pattern itself are right — the denominator is wrong.

The v1.1 prompt ships a ninth self-check that requires denominator verification before emitting any percentage in cohort prevalence (see `src/integration_watcher/prompts/findings_system.md`, check 9). The fix is in the prompt but `findings.md` here is the original v1 output and has not been re-run.

This is what failed-but-named looks like: the methodology produced grounded, applyable findings; one quantitative claim overshot; the failure is bounded and the prompt fix is in tree.

## What this report does NOT prove

- Single-run results are subject to model variance. A second run might surface different but equally valid findings, different layer assignments, or different prevalence framings.
- These findings are not verified product changes. Each requires applying the structured edit and re-observing traces over a follow-up cohort to confirm the pattern shifted.
- The cohort is 5 developers across a single day; cohort-level prevalence is bounded by the sample, and the v1 watch run hit `--max-tokens 8000` so the trailing meta-commentary in "What this report is NOT" was truncated. The default is now 12,000 tokens. All three findings and their structured edits completed cleanly before the truncation point.
