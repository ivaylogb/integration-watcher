# Integration findings report: pluma_multi_step_agents_stall_at_5_runs

## Watch question

Developers building multi-step agents on Pluma seem to stall after their
5th successful run. Trace data shows successful agents.create + 3-5
successful agents.run calls, then a cluster of failures or silence. Why
are these integrations falling off cliff at the same point in the call
sequence, and what in the product surface (errors, SDK, docs, sequence)
is producing the pattern?

## Cohort summary

5 developers, 2026-05-08 (single-day window despite the 7-day cohort range — only one day of activity captured). 200 total calls, dominated by `POST /agents/run` (154/200). Top error codes: `INVALID_TOOL_PARAMS` (12, all from dev_b2k7), `INVALID_AGENT_SCOPE` (6, all from dev_c5m1), `MISSING_AGENT_ID` (4, all from dev_a8f3 before create), `MODEL_TIMEOUT` (2). Two developers (dev_d9n4, dev_e3p8) ran clean with zero errors across 68 and 45 calls respectively.

## Layer categorization

The watch question presupposes a "stall after the 5th successful run" pattern. **The traces do not support that framing.** Going developer-by-developer:

- **dev_a8f3:** 25 successful runs, one transient `MODEL_TIMEOUT` mid-stream, recovers. No stall.
- **dev_b2k7:** Stalls after **exactly 5** successful runs with `INVALID_TOOL_PARAMS` x8 → polls a never-issued run_id → 4 more `INVALID_TOOL_PARAMS`. This is the only developer matching the literal watch-question pattern, and the trigger is a content change (developer started asking the agent to invoke `python_exec` with parameters at line 37).
- **dev_c5m1:** Stalls at the *start* (6× `INVALID_AGENT_SCOPE` before any success), not after 5 runs. Different mechanism (key scoping).
- **dev_d9n4, dev_e3p8:** Did not stall. Used polling and cancel affordances productively.

So the dominant pattern the watch question names — "stall at run #5" — is mostly an **artifact of small-cohort eyeballing**: one developer matches it exactly, others have unrelated failure modes that cluster within the first few calls. The strongest Layer 1 framing is that the watch question conflates three distinct stall mechanisms. Below the Layer 1 finding, the two real, distinct mechanisms (b2k7's tool-param confusion; c5m1's scope error before first success) live in Layer 2/3 (error catalog wording and SDK surface, respectively).

Secondary candidate layers: Layer 4 (sequence) was considered for dev_b2k7's polling-a-stale-run-id behavior but the root cause is the error message not the sequence order — see Finding 2.

## Findings

### Finding 1: The cohort's three "stalls" are distinct mechanisms; "after 5 successful runs" describes only one developer (Layer 1)

**Pattern claim:** The watch question hypothesizes a single "stall after 5 successful runs" pattern. The traces show three structurally different stalls in the cohort: (a) dev_a8f3 stalls *before* creating an agent (4× `MISSING_AGENT_ID` on lines 1–4, then succeeds after `agents.create`); (b) dev_c5m1 stalls *before* the first success (6× `INVALID_AGENT_SCOPE` on lines 53–58, then long pause to ~11:00, then succeeds); (c) dev_b2k7 stalls after exactly 5 successful runs (lines 32–36) when introducing tool-invocation content at line 37. Only (c) matches the watch-question framing. Treating these as one pattern obscures the actual mechanisms.

**Cohort prevalence:** 3 of 5 developers exhibit a stall; each stall has a different mechanism and a different position in the call sequence. The trace-level signal "successful agents.create + 3–5 successful agents.run calls, then failures" is true for b2k7 only; a8f3's `MISSING_AGENT_ID` errors come *before* `agents.create`, and c5m1's `INVALID_AGENT_SCOPE` errors come immediately after create with zero prior successes.

**Trace evidence:**
- dev_a8f3 stall is pre-create: traces:1–4 (`MISSING_AGENT_ID` x4 with placeholder `agt_xxxxxxxx`), then traces:5 (`agents.create` 201), then traces:6+ (25 consecutive 200s). The developer copy-pasted the placeholder from a doc/README, not a stall after 5 runs.
- dev_c5m1 stall is at run #1: traces:52 (create 201) → traces:53–58 (6× `INVALID_AGENT_SCOPE`, all 401, in 9 minutes) → ~16-minute gap → traces:59 (first 200). Zero successes precede the stall.
- dev_b2k7 is the only developer matching the literal watch question: traces:31 (create) → traces:32–36 (5× 200) → traces:37–44 (8× `INVALID_TOOL_PARAMS`). The trigger is a content change in the `input` field at trace:37 ("run python_exec on dataset"), not run count per se.

**Product evidence:**
- `README.md:13` ships the literal placeholder `agent_id="agt_xxxxxxxx"` in the quickstart snippet, identical to the `agent_id` dev_a8f3 sent in traces:1–4. This is the proximate cause of stall (a), not "5 runs."
- `docs/quickstart.md:25` also ships `agent_id="agt_xxxxxxxx"` in the first runnable code block. Same mechanism.
- The trace stream itself lacks the developer's perspective on *why* they stop — no client-side stack traces, no time-on-docs signal — so the watch question's "or silence" branch cannot be distinguished from "developer succeeded and moved on" (dev_d9n4 and dev_e3p8 ended their sessions while green; calling that a stall would be wrong).

**Proposed change:** Split the cohort into three sub-cohorts with distinct watch questions and re-run the analysis: (1) "developers whose first N calls are `MISSING_AGENT_ID` on placeholder `agt_xxxxxxxx`" (Layer 2/3 — quickstart artifact), (2) "developers whose first run after `agents.create` returns `INVALID_AGENT_SCOPE`" (Layer 2 — SDK/key surface), (3) "developers whose runs succeed until they introduce a specific tool in `input`" (Layer 3 — error catalog). The current cohort definition collapses these. Until the cohort is re-cut, findings 2 and 3 below address the two non-artifact mechanisms.

```json
{
  "applyable": false,
  "reason": "Layer 1 finding about the cohort definition itself, not a docs/spec edit. The required change is to the cohort filter (re-cut into three sub-cohorts by stall position) before re-running this analysis. Findings 2 and 3 below address the underlying mechanisms with applyable edits."
}
```

**How to verify:** After re-cutting, sub-cohort (1) should be empty if `README.md:13` and `docs/quickstart.md:25` are edited per Finding 2 below. Sub-cohort (2) should narrow to a key-provisioning explanation that does not depend on run count. Sub-cohort (3) should reveal whether the trigger is consistently "input names a tool" — if it isn't, this finding's claim that the watch question conflates mechanisms is wrong.

---

### Finding 2: Quickstart code ships `agt_xxxxxxxx` as a literal value, producing copy-paste `MISSING_AGENT_ID` loops before developers find `agents.create` (Layer 3)

**Pattern claim:** The exact placeholder string `agt_xxxxxxxx` appears in the only runnable code block of the README and the only runnable code block of the quickstart. dev_a8f3 sent that exact string in 4 consecutive failing calls before discovering `agents.create`. The error catalog entry for `MISSING_AGENT_ID` says "was not provided," but the value *was* provided — it was just the literal placeholder — so the error name and message don't match the developer's situation, prolonging the loop.

**Cohort prevalence:** 1 of 5 developers (dev_a8f3). 4 of 200 calls in the cohort. Low absolute prevalence but high specificity: the quickstart copy-paste path mechanically produces this exact failure for any developer who runs it before reading docs/agents.md. The other four developers had non-placeholder `agent_id`s on their first call (`agt_4ln2vqe7`, `agt_p9mxd14k`, `agt_research_main`, `agt_content_main`), suggesting they went through `agents.create` or the dashboard first.

**Trace evidence:**
- traces:1–4: dev_a8f3 sends `agent_id="agt_xxxxxxxx"` 4 times over 2 minutes, all 400 `MISSING_AGENT_ID`. After 5+ minutes of silence (likely doc reading), traces:5 is `POST /agents/create -> 201`. Then traces:6 uses the real returned id `agt_8r3kqx2n` and succeeds.
- The developer never re-sent the placeholder after creating the agent, indicating they understood the fix once they found `agents.create` — the time cost was in finding it.

**Product evidence:**
- `README.md:13`: `    agent_id="agt_xxxxxxxx",` — literal placeholder in the quickstart code block. The "See the agent configuration guide for how to create an `agent_id` before running" note at `README.md:21` is *below* the code block.
- `docs/quickstart.md:25`: `    agent_id="agt_xxxxxxxx",` — same placeholder, again in the first runnable code block. The link to agent configuration is at `docs/quickstart.md:36`, after the code.
- `error catalog:18` (the `MISSING_AGENT_ID` entry): "The `agent_id` field is required for `client.agents.run()` and **was not provided**." This text doesn't fit a developer who *did* provide a value — it was just the placeholder — so the error message doesn't redirect to `agents.create`.

**Proposed change:** Two coordinated edits. (a) Replace the placeholder in both quickstart snippets with a value that's syntactically invalid and self-describing, so it cannot be sent unmodified, and add a one-line pre-condition before the snippet. (b) Update the `MISSING_AGENT_ID` catalog entry to specifically name the placeholder case.

```json
{
  "applyable": true,
  "edits": [
    {
      "file": "README.md",
      "action": "replace",
      "from_line_start": 12,
      "from_line_end": 16,
      "expected_content": "run = client.agents.run(\n    agent_id=\"agt_xxxxxxxx\",\n    input=\"Summarize the Q3 earnings call transcript attached.\",\n    attachments=[\"earnings_q3.pdf\"],\n)",
      "new_content": "# First create an agent (see docs/agents.md), or copy an agent_id from\n# https://dashboard.pluma.dev/agents. Replace the value below before running.\nrun = client.agents.run(\n    agent_id=\"<YOUR_AGENT_ID>\",  # e.g. agt_8x3kqp2n\n    input=\"Summarize the Q3 earnings call transcript attached.\",\n    attachments=[\"earnings_q3.pdf\"],\n)"
    },
    {
      "file": "docs/quickstart.md",
      "action": "replace",
      "from_line_start": 21,
      "from_line_end": 30,
      "expected_content": "## Run your first agent\n\n```python\nrun = client.agents.run(\n    agent_id=\"agt_xxxxxxxx\",\n    input=\"What's the weather like in San Francisco?\",\n)\n\nprint(run.output)\n```",
      "new_content": "## Run your first agent\n\nBefore this snippet will work you need an `agent_id`. Create one in ~30 seconds via the [dashboard](https://dashboard.pluma.dev/agents) or with `client.agents.create(...)` ([guide](agents.md)).\n\n```python\nrun = client.agents.run(\n    agent_id=\"<YOUR_AGENT_ID>\",  # e.g. agt_8x3kqp2n, from agents.create or dashboard\n    input=\"What's the weather like in San Francisco?\",\n)\n\nprint(run.output)\n```"
    },
    {
      "file": "errors.md",
      "action": "replace",
      "from_line_start": 17,
      "from_line_end": 18,
      "expected_content": "### MISSING_AGENT_ID\n**HTTP 400.** The `agent_id` field is required for `client.agents.run()` and was not provided. Set it to a valid agent ID issued by the dashboard or `agents.create`.",
      "new_content": "### MISSING_AGENT_ID\n**HTTP 400.** The `agent_id` field is required for `client.agents.run()` and was either omitted, left as a placeholder (e.g. `agt_xxxxxxxx`, `<YOUR_AGENT_ID>`), or refers to an agent that does not exist. Create an agent via `client.agents.create(...)` or the dashboard and use the returned `agent_id`."
    }
  ]
}
```

**How to verify:** In a follow-up cohort, the sub-pattern "`POST /agents/run` with `agent_id="agt_xxxxxxxx"`" should disappear. Expected replacement pattern: developers whose first `/agents/run` call uses a real agent id returned from a preceding `/agents/create`, with `MISSING_AGENT_ID` retries reduced to zero or one (one is fine — typo). The finding fails if developers still produce ≥3 consecutive `MISSING_AGENT_ID` on the literal `agt_xxxxxxxx` value, which would mean the placeholder is being copied from somewhere we didn't edit.

---

### Finding 3: `INVALID_TOOL_PARAMS` is not in the error catalog, and the run input that triggers it isn't recognized as a tool-parameter site — developers retry the same `input` 8+ times then poll a fabricated run_id (Layer 2)

**Pattern claim:** dev_b2k7 succeeds 5 times, then at trace:37 changes `input` from `"step N: research stage"` to `"run python_exec on dataset"` and gets `INVALID_TOOL_PARAMS`. The developer retries the same input 8 times with no variation, then polls `GET /agents/run/run_b2k7_07/events` 3 times (`run_b2k7_07` does not appear in any prior `agents.run` 200 response in the traces — it appears to be a fabricated or guessed id), then tries 4 more times with a renamed dataset. The error code `INVALID_TOOL_PARAMS` is **not in the error catalog at all** — the catalog has `TOOL_PARAM_MISSING` (different code), so the developer cannot look up what to fix.

**Cohort prevalence:** 1 of 5 developers, but 12 of 16 total error responses in the cohort (75% of errors). The pattern is structurally distinct from finding 2: this is a developer who is past onboarding and stuck on tool-invocation semantics. Generalizes to any integration that tries to direct an agent to call a specific tool through the `input` string.

**Trace evidence:**
- traces:32–36: 5 successful `agents.run` with `input="step N: research stage"`, `stream=true`.
- traces:37: input changes to `"run python_exec on dataset"`, returns 400 `INVALID_TOOL_PARAMS` in 103ms.
- traces:37–44: same `input` retried 7 more times, all 400 `INVALID_TOOL_PARAMS`, response times 67–103ms (fast — failing at request validation, not in the model).
- traces:45–47: developer polls `GET /agents/run/run_b2k7_07/events` 3 times, `since=null`. No prior trace in the cohort issued `run_b2k7_07`. The developer either invented the id or pulled it from somewhere outside the trace stream — consistent with the SDK not surfacing run_ids for failed runs.
- traces:48–51: developer changes `input` to `"run python_exec on dataset_v2"` (different dataset, same shape), 4 more `INVALID_TOOL_PARAMS`, then trace stream ends.

**Product evidence:**
- `errors.md:1–47`: The full error catalog. `INVALID_TOOL_PARAMS` does not appear. `TOOL_PARAM_MISSING` at `errors.md:29–30` is the closest entry but its name differs from the returned `code` field, so a text search for the returned code fails.
- `sdk/agents.py:28–48`: The `run()` signature accepts `agent_id`, `input`, `attachments`, `stream` — there is no parameter for tool inputs or tool invocation. The docstring at `sdk/agents.py:38–41` does not mention how tool invocation works or that `input` is a free-form user message (not a tool dispatch string). A developer reading this signature has no surface to specify tool parameters; the only available channel is the natural-language `input` field, which is what dev_b2k7 attempted.
- `docs/agents.md:47–49` ("Tool configuration") says "Pass tool names in the `tools` array when creating an agent" but does not describe how an agent then invokes those tools at run time or how a developer can pass structured arguments. This leaves "how do I get the agent to run python_exec with my data" unanswered.
- `sdk/agents.py:59–65`: The non-streaming path returns an `AgentRun` with a `run_id`. There is no documented way to retrieve a `run_id` for a request that errored at validation (the SDK raises `PlumaAPIError` per `sdk/agents.py:47` and `sdk/agents.py:96–103`, which exposes `code`, `message`, `request_id` — but not `run_id`). This is consistent with dev_b2k7 not having a real `run_id` to poll and trying `run_b2k7_07` blindly.

**Proposed change:** Three edits. (a) Add `INVALID_TOOL_PARAMS` to the error catalog with a description that names the cause (input string mentions a tool but tool arguments must be provided some other way, or tool can't infer args from natural language) and links to the tool-invocation doc. (b) Expand `docs/agents.md` "Tool configuration" to explain how agents invoke tools at run time and what a developer can/cannot do via the `input` field. (c) Expand the `sdk/agents.py` `run()` docstring to clarify that `input` is a user message, not a tool-dispatch directive.

```json
{
  "applyable": true,
  "edits": [
    {
      "file": "errors.md",
      "action": "insert_after",
      "at_line": 30,
      "new_content": "\n### INVALID_TOOL_PARAMS\n**HTTP 400.** The agent attempted to invoke a tool but the call's arguments could not be validated against the tool's schema. Common causes: (1) the `input` field describes a tool invocation in natural language (e.g. `\"run python_exec on dataset\"`) but the agent's system prompt does not give it enough structure to fill in the tool's required parameters; (2) the agent's tool schema requires fields the model cannot infer from `input`. Fix by updating the agent's system prompt to explicitly describe the tool's required parameters, or by passing structured context in `input` rather than a directive. This error is returned *before* a `run_id` is issued, so there is no run to poll for events."
    },
    {
      "file": "docs/agents.md",
      "action": "insert_after",
      "at_line": 49,
      "new_content": "\n### How agents invoke tools at run time\n\nWhen you call `client.agents.run(agent_id=..., input=...)`, the `input` field is the **user message** to the agent, not a directive to invoke a specific tool. The agent decides whether to call a tool based on its system prompt and the input.\n\nIf you want the agent to reliably call a tool, do one of:\n\n- Configure the system prompt at `agents.create` time to describe when and how the tool should be used, including its required parameters.\n- Pass the data the tool needs *in* `input` as structured text (e.g. JSON), and have the system prompt instruct the agent to parse it and call the tool.\n\nIf the model attempts to call a tool but cannot fill in the required parameters, the run returns `INVALID_TOOL_PARAMS` (HTTP 400) before a `run_id` is issued — there is no partial run to inspect."
    },
    {
      "file": "sdk/agents.py",
      "action": "replace",
      "from_line_start": 37,
      "from_line_end": 41,
      "expected_content": "        Args:\n            agent_id: The agent to run. Created via the dashboard or agents.create().\n            input: The user message or task description.\n            attachments: Optional list of file paths or URLs.\n            stream: If True, returns a streaming iterator instead of a final AgentRun.",
      "new_content": "        Args:\n            agent_id: The agent to run. Created via the dashboard or agents.create().\n            input: The user message or task description. This is *not* a tool-dispatch\n                directive — the agent decides whether to invoke its configured tools\n                based on its system prompt. To make tool invocation reliable, configure\n                the system prompt at agents.create() time. See docs/agents.md.\n            attachments: Optional list of file paths or URLs.\n            stream: If True, returns a streaming iterator instead of a final AgentRun."
    }
  ]
}
```

**How to verify:** In a follow-up cohort, the sub-pattern "≥3 consecutive `INVALID_TOOL_PARAMS` with identical `input`" should disappear. Expected replacement pattern: developers who hit `INVALID_TOOL_PARAMS` either (a) modify their `agents.create` system prompt and retry, or (b) restructure their `input` to be structured context rather than a tool-dispatch directive, with at most 1–2 retries between changes. Polling of fabricated run_ids (like dev_b2k7's `run_b2k7_07`) should drop to zero now that the error catalog says "no run to poll." The finding fails if developers still issue ≥3 identical-input retries after the edit, which would mean the catalog entry isn't being read at the moment of failure (suggesting the real fix is a more aggressive SDK exception message rather than a docs edit).

## What this report is NOT

- These are findings, not verified product changes. Each requires applying the structured edit and re-observing traces over a follow-up cohort to confirm the pattern shifted.
- The cohort is 5 developers across a single day; Finding 1 is essentially a Layer 1 caveat that the watch question's "stall at 5 runs" framing is mostly an N=1 artifact. Findings 2 and 3 address real mechanisms but their cohort-wide prevalence is bounded by the sample.
- I considered framing dev_c5m1's `INVALID_AG