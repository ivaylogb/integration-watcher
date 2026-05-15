# integration-watcher

A pattern-finding tool for developer integrations against a third-party API. Reads a stream of API-call traces from a cohort of developer integrations, the cohort's watch question (what the operator wants explained), and the product's artifacts (docs, SDK source, error catalog), and produces structured findings about where integrations get stuck, what developers aren't using, and what they're using wrong — with `file:line` evidence into the product and `developer_id` + call-sequence references into the traces.

Built for growth/PLG PMs running developer-facing API products and agent platforms — specifically for the moment after the first activation funnel works and the question shifts from "why aren't developers getting started?" to "why aren't the developers who got started going further?"

## What it does

Three subcommands:

- **`watch`** takes a trace stream (JSONL), a cohort definition (YAML), and the product's artifacts (docs, SDK source, error catalog) and produces a markdown findings report. 2-3 structurally distinct findings, each categorized against a four-layer model, each grounded in BOTH trace evidence (`developer_id` + call sequence) AND product evidence (`file:line` citations), each carrying an applyable structured edit spec.
- **`apply`** takes a findings report + a finding ID and applies that finding's structured edits to the live product artifacts. Validates every `expected_content` verbatim before writing; refuses to operate on a stale spec. Produces a markdown delta report.
- **`iterate`** applies every applyable finding from a report against the *same* product baseline, snapshotting and reverting between each, and produces a side-by-side comparison report. No winner is declared — the operator picks.

The `apply` and `iterate` paths are mechanical and make no API calls; only `watch` consumes model tokens.

## Difference from analytics, telemetry, and session replay

- **It is not analytics.** Analytics tells you 60% of calls returned 200. This tells you the *pattern* in the calls that returned 400, what mechanism in the docs or SDK or error catalog produces that pattern, and what specific edit would change it.
- **It is not telemetry.** Telemetry shows you the firehose. This characterizes *integrations* — the per-developer call shape — and surfaces the small set of patterns that explain growth-relevant outcomes.
- **It is not session replay.** Session replay narrates one user's path. This finds the structural pattern across a cohort of developers' paths and traces it back to product artifacts.

## The four layers

Findings are categorized against where the cause of the observed pattern lives:

1. **Trace definition** — the trace stream is measuring the wrong thing, or the watch question depends on signals the traces don't include
2. **API/SDK surface** — error codes, parameter requirements, SDK signatures, schemas
3. **Docs/Context** — what reaches the developer at integration-decision time, where critical context sits
4. **Integration sequence** — what order developers' integrations do things in, what they skip, what they retry without changing

Each finding picks exactly one layer and cites evidence specific to that layer. Two findings that would be fixed by the same edit get collapsed.

## Install

```bash
pip install -e .
export ANTHROPIC_API_KEY=sk-ant-...
```

## Usage

Watch:

```bash
python -m integration_watcher watch \
    --traces examples/agent_platform/traces.jsonl \
    --cohort examples/agent_platform/integration_cohort.yaml \
    --product fixtures/pluma_api \
    --output-file outputs/pluma_findings.md
```

Apply one finding:

```bash
python -m integration_watcher apply \
    --hypothesis-report outputs/pluma_findings.md \
    --hypothesis-id F2 \
    --product fixtures/pluma_api \
    --output-file outputs/pluma_apply_f2_delta.md
```

Iterate every applyable finding (with snapshot/revert between each) for a side-by-side comparison:

```bash
python -m integration_watcher iterate \
    --hypothesis-report outputs/pluma_findings.md \
    --product fixtures/pluma_api \
    --output-file outputs/pluma_iteration.md
```

The product's artifacts are loaded with each line prefixed by its 1-indexed line number, so the findings report can cite `file:line` evidence a reader can verify against the live source. The raw traces are line-numbered too — citations look like `traces:42` for "the 42nd line of the JSONL trace file." `apply` and `iterate` validate each edit's `expected_content` against the live file before any write.

## Report shape

Each report has:

- Watch question (restated verbatim)
- Cohort summary (developer count, total calls, top error codes, top endpoints)
- Layer categorization (primary + secondary candidates, with reasoning)
- 2-3 findings, each with:
  * Pattern claim (one or two sentences about the mechanism)
  * Layer assignment
  * Cohort prevalence
  * Trace evidence (`developer_id` + call sequence references)
  * Product evidence (`file:line` citations)
  * Proposed change (prose + structured JSON edit spec)
  * How to verify (which trace pattern should disappear, what should replace it, what would falsify the finding)

## Worked example

[`examples/agent_platform/`](examples/agent_platform/) is the worked example. It runs against a fictional agentic-API product (`fixtures/pluma_api/`) with 5 fictional developer integrations and 200 API-call traces. The cohort's watch question is "developers building multi-step agents on Pluma seem to stall after their 5th run; why."

The Pluma fixture is the same one used by [funnel-researcher](https://github.com/ivaylogb/funnel-researcher) — deliberately imperfect in specific ways (the `agent_id` placeholder lands developers in `MISSING_AGENT_ID`, streaming is buried in the SDK docstring, scoped keys are introduced only in the error catalog, the troubleshooting section dead-ends on stalled runs). The traces are designed to expose those imperfections through integration-level patterns rather than first-call dropoff.

`examples/agent_platform/findings.md` is the actual watch run output: 3 findings spanning Layers 1, 2, 3 — including a Layer 1 self-correction that pushes back on the cohort's watch question. `examples/agent_platform/iteration.md` is the iterate run output for the same report: F1 skipped (applyable: false), F2 and F3 applied cleanly against the fixture with the per-edit diffs side by side. See [the example's README](examples/agent_platform/README.md) for the full breakdown. One known v1 limitation is called out under [Known limitations](#known-limitations).

## Forbidden finding patterns

The system prompt rejects findings that look like:

- "The docs need to be improved"
- "Add more examples"
- "The developer experience is poor"
- "Developers are confused" (psychologize-the-user framing)
- "Run an A/B test"
- "Improve error messages" (without naming which one, where, and what call sequence the current message produces)

These pattern-match to generic growth advice and don't isolate the specific defect. If a finding starts to look like one of these, the agent is told to dig deeper into the trace + product evidence.

## Self-checks before emission

Before returning a report, the model walks nine self-checks: evidence-supports-claim, structural distinctness across findings, layer assignment, applyability of proposed changes, no forbidden patterns, no claiming information is missing when it exists in the docs/SDK, line-number verification (does the cited number match the prefix on the quoted content?), structured-edit verification (does each `expected_content` string match the file verbatim?), and denominator verification (do percentages in cohort prevalence reconcile against the full cohort error/call totals?).

## Tests

```bash
python -m pytest tests/
```

Tests cover trace + cohort loaders, the trace analyzer (per-integration grouping + sequence-signature collapse + consecutive-same-error detection), the product reader, the prompt assembler (line numbering, brace survival, field substitution), the findings agent (via a stub client; no API calls in tests), the applier (action handling, expected-content verification, snapshot/restore, overlap detection), the iterator (per-finding snapshot isolation, error containment), and the CLI surface for all three subcommands.

## Methodology

This is the third project applying a shared diagnostic methodology to a different problem class:

- **[agent-researcher](https://github.com/ivaylogb/agent-researcher)** — failure-diagnosis for agents against evals. Input is a failing eval scenario + the target agent's source. Output is structured hypotheses + a measured comparison after applying one.
- **[funnel-researcher](https://github.com/ivaylogb/funnel-researcher)** — failure-diagnosis for developer-API activation funnels. Input is a funnel definition + dropoff data + product artifacts. Output is structured hypotheses about why developers drop off at a target step, with applyable structured edits.
- **integration-watcher** (this repo) — pattern findings for developer integrations *after* activation. Input is API-call traces + a cohort definition + product artifacts. Output is structured findings about integration-level patterns and what in the product produces them.

The structural pattern survives the transfer: addressable artifact (target agent / product artifacts), measurable failure (eval result / dropoff signal / integration pattern), evidence-grounded hypotheses against a four-layer model, applyable structured edits. The four layers map differently between domains (eval/tools/context/workflow vs. funnel/API/docs/sequence vs. trace/API/docs/sequence), but the discipline is the same.

## Known limitations

v1 ships with one named methodology failure carried over from the worked-example watch run. Naming it explicitly so it doesn't ambush a reader:

- **Denominator overclaim in cohort-prevalence percentages.** In the Pluma worked example, Finding 3 cites `"12 of 16 total error responses (75% of errors)"`. The actual cohort error total is 24, so the correct figure is 12 of 24 = 50%. The pattern and the numerator are both right; only the denominator is wrong. The numerator was the per-developer error count; the denominator quietly became a subset rather than the cohort total.

The v1.1 prompt fix is in tree (`src/integration_watcher/prompts/findings_system.md`, self-check #9): for any percentage cited in cohort prevalence, the model is required to verify the denominator against the actual error/call totals and to fix or drop the percentage if it doesn't reconcile. The fix has not been re-run against the fixture in v1 — `examples/agent_platform/findings.md` is the original output with the overclaim intact, so a reader can see the failure and the fix in the same commit.

This is the discipline: when the methodology fails in a specific quantitative way, name it, ship the prompt fix in the same commit as the report, and let the next run carry the proof.

## What this is NOT

- Not analytics — see above.
- Not telemetry — see above.
- Not session replay — see above.
- Not a replacement for instrumenting your product properly. The findings come from API-call traces; behaviors that never touch the API (developers reading docs without integrating, developers giving up before their first call) are out of scope. Pair this with funnel-researcher when the question is "why aren't they getting started."
- Not a verified-fix report. Each finding is a candidate explanation for a pattern in the traces. Verifying a finding means applying its edit and re-observing the cohort, or running the next cohort over the same window.

## License

MIT.
