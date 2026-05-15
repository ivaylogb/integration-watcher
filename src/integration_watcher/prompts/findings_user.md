I need you to produce integration-pattern findings for a cohort of developer integrations against an API product. All the artifacts you need are below.

## The cohort

Cohort name: **{cohort_name}**

### Watch question

{watch_question}

### Cohort definition

```yaml
{cohort_yaml}
```

### Cohort summary (computed from the traces)

{cohort_summary}

## Per-integration summaries

Each developer's calls are grouped, ordered by timestamp, and summarized below. The `sequence_signature` field is a collapsed, ordered view of that integration's call shape: consecutive identical calls are collapsed to `<call> xN`, and the signature is truncated if very long.

{integration_summaries}

## Raw traces

**Each trace below is prefixed with its 1-indexed line number in the format `{{N:4d}}  {{line}}`.** When you cite trace evidence, cite the specific `traces:line` so a reader can find the call.

{traces_block}

## The product artifacts

**Each file below is shown with line numbers prefixed to every line in the format `{{N:4d}}  {{line}}`.** When you cite `file:line` evidence in your findings, use these prefixed line numbers exactly. Do not estimate or count lines yourself — read the prefix.

### README.md

```markdown
{readme_content}
```

### docs/

{docs_section}

### sdk/

{sdk_section}

### errors / error catalog

{errors_section}

{additional_files_section}

## What I need

Produce an integration-findings report following the structure described in your system prompt. Two to three structurally distinct findings, each with trace evidence (developer_id + call sequence references) AND `file:line` product evidence, each with a structured edit spec.

The four-layer categorization should reflect where the cause of the dominant pattern actually lives. Walk through your eight self-checks before emitting.
