# Iteration comparison

## Summary

- Findings in report: 3
- Applied cleanly: 2
- Skipped (applyable: false): 1
- Errored during apply: 0
- Source report: `examples/agent_platform/findings.md`

## Finding 1 — Layer 1

**Title:** The cohort's three "stalls" are distinct mechanisms; "after 5 successful runs" describes only one developer (Layer 1)

**Status:** skipped (applyable: false)

**Reason:** Layer 1 finding about the cohort definition itself, not a docs/spec edit. The required change is to the cohort filter (re-cut into three sub-cohorts by stall position) before re-running this analysis. Findings 2 and 3 below address the underlying mechanisms with applyable edits.

## Finding 2 — Layer 3

**Title:** Quickstart code ships `agt_xxxxxxxx` as a literal value, producing copy-paste `MISSING_AGENT_ID` loops before developers find `agents.create` (Layer 3)

**Status:** applied (3 edit(s))

## Files modified

| File | Edits | Lines affected | Changed |
|---|---|---|---|
| `README.md` | 1 | 12-16 | yes |
| `docs/quickstart.md` | 1 | 21-30 | yes |
| `docs/errors.md` | 1 | 17-18 | yes |

## Per-edit detail

### Edit 1: `README.md` (replace, lines 12-16)

**Before:**

```
run = client.agents.run(
    agent_id="agt_xxxxxxxx",
    input="Summarize the Q3 earnings call transcript attached.",
    attachments=["earnings_q3.pdf"],
)
```

**After:**

```
# First create an agent (see docs/agents.md), or copy an agent_id from
# https://dashboard.pluma.dev/agents. Replace the value below before running.
run = client.agents.run(
    agent_id="<YOUR_AGENT_ID>",  # e.g. agt_8x3kqp2n
    input="Summarize the Q3 earnings call transcript attached.",
    attachments=["earnings_q3.pdf"],
)
```

### Edit 2: `docs/quickstart.md` (replace, lines 21-30)

**Before:**

```
## Run your first agent

```python
run = client.agents.run(
    agent_id="agt_xxxxxxxx",
    input="What's the weather like in San Francisco?",
)

print(run.output)
```
```

**After:**

```
## Run your first agent

Before this snippet will work you need an `agent_id`. Create one in ~30 seconds via the [dashboard](https://dashboard.pluma.dev/agents) or with `client.agents.create(...)` ([guide](agents.md)).

```python
run = client.agents.run(
    agent_id="<YOUR_AGENT_ID>",  # e.g. agt_8x3kqp2n, from agents.create or dashboard
    input="What's the weather like in San Francisco?",
)

print(run.output)
```
```

### Edit 3: `docs/errors.md` (replace, lines 17-18)

**Before:**

```
### MISSING_AGENT_ID
**HTTP 400.** The `agent_id` field is required for `client.agents.run()` and was not provided. Set it to a valid agent ID issued by the dashboard or `agents.create`.
```

**After:**

```
### MISSING_AGENT_ID
**HTTP 400.** The `agent_id` field is required for `client.agents.run()` and was either omitted, left as a placeholder (e.g. `agt_xxxxxxxx`, `<YOUR_AGENT_ID>`), or refers to an agent that does not exist. Create an agent via `client.agents.create(...)` or the dashboard and use the returned `agent_id`.
```

## Finding 3 — Layer 2

**Title:** `INVALID_TOOL_PARAMS` is not in the error catalog, and the run input that triggers it isn't recognized as a tool-parameter site — developers retry the same `input` 8+ times then poll a fabricated run_id (Layer 2)

**Status:** applied (3 edit(s))

## Files modified

| File | Edits | Lines affected | Changed |
|---|---|---|---|
| `docs/errors.md` | 1 | (insert after 30) | yes |
| `docs/agents.md` | 1 | (insert after 49) | yes |
| `sdk/agents.py` | 1 | 37-41 | yes |

## Per-edit detail

### Edit 1: `docs/errors.md` (insert_after, lines (insert after 30))

**Inserted:**

```

### INVALID_TOOL_PARAMS
**HTTP 400.** The agent attempted to invoke a tool but the call's arguments could not be validated against the tool's schema. Common causes: (1) the `input` field describes a tool invocation in natural language (e.g. `"run python_exec on dataset"`) but the agent's system prompt does not give it enough structure to fill in the tool's required parameters; (2) the agent's tool schema requires fields the model cannot infer from `input`. Fix by updating the agent's system prompt to explicitly describe the tool's required parameters, or by passing structured context in `input` rather than a directive. This error is returned *before* a `run_id` is issued, so there is no run to poll for events.
```

### Edit 2: `docs/agents.md` (insert_after, lines (insert after 49))

**Inserted:**

```

### How agents invoke tools at run time

When you call `client.agents.run(agent_id=..., input=...)`, the `input` field is the **user message** to the agent, not a directive to invoke a specific tool. The agent decides whether to call a tool based on its system prompt and the input.

If you want the agent to reliably call a tool, do one of:

- Configure the system prompt at `agents.create` time to describe when and how the tool should be used, including its required parameters.
- Pass the data the tool needs *in* `input` as structured text (e.g. JSON), and have the system prompt instruct the agent to parse it and call the tool.

If the model attempts to call a tool but cannot fill in the required parameters, the run returns `INVALID_TOOL_PARAMS` (HTTP 400) before a `run_id` is issued — there is no partial run to inspect.
```

### Edit 3: `sdk/agents.py` (replace, lines 37-41)

**Before:**

```
        Args:
            agent_id: The agent to run. Created via the dashboard or agents.create().
            input: The user message or task description.
            attachments: Optional list of file paths or URLs.
            stream: If True, returns a streaming iterator instead of a final AgentRun.
```

**After:**

```
        Args:
            agent_id: The agent to run. Created via the dashboard or agents.create().
            input: The user message or task description. This is *not* a tool-dispatch
                directive — the agent decides whether to invoke its configured tools
                based on its system prompt. To make tool invocation reliable, configure
                the system prompt at agents.create() time. See docs/agents.md.
            attachments: Optional list of file paths or URLs.
            stream: If True, returns a streaming iterator instead of a final AgentRun.
```

## What this report is NOT

- This is a side-by-side view of every applyable finding's mechanical changes — not a recommendation. The iterator does not pick a winner.
- No trace re-run is included. v1 of iterate has no coupling to a follow-up cohort; each finding's predicted lift is the model's claim, not a measured outcome.
- The product directory is identical before and after iterate. Each finding is applied against the same baseline and reverted before the next is processed.
- The operator picks which finding to ship. Use the watch report's evidence (trace + product citations + cohort prevalence) and this comparison's mechanical diffs together.
