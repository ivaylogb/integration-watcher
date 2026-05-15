"""Assemble the user-facing prompt from cohort + traces + product artifacts.

Discipline carried over from agent-researcher and funnel-researcher:
every source file shown to the model is prefixed with its 1-indexed
line number so the model can cite operator-verifiable `file:line`
evidence rather than fabricating coordinates.

Format: each line prefixed as "{N:4d}  {line}" — four-digit gutter,
two-space separator. Files up to 9999 lines fit.

This module also renders the cohort analysis (per-integration summaries
+ cohort aggregates) into a section the model can ground findings in,
and emits the raw traces beneath it so the model can quote specific
calls verbatim.
"""

from __future__ import annotations

from importlib import resources
from pathlib import Path

import yaml

from .loaders import CohortDefinition, Trace
from .product_reader import ProductArtifacts
from .trace_analyzer import CohortAnalysis, IntegrationSummary


SYSTEM_PROMPT_FILE = "findings_system.md"
USER_TEMPLATE_FILE = "findings_user.md"


def load_system_prompt() -> str:
    """Load the methodology system prompt from the package's prompts/ directory."""
    return _load_prompt(SYSTEM_PROMPT_FILE)


def load_user_template() -> str:
    """Load the user-message template."""
    return _load_prompt(USER_TEMPLATE_FILE)


def _load_prompt(filename: str) -> str:
    pkg = resources.files("integration_watcher.prompts")
    return (pkg / filename).read_text()


def build_user_message(
    *,
    cohort: CohortDefinition,
    traces: list[Trace],
    analysis: CohortAnalysis,
    artifacts: ProductArtifacts,
) -> str:
    """Build the final user message by substituting fields into the template."""
    template = load_user_template()

    cohort_yaml = yaml.safe_dump(cohort.raw, sort_keys=False, default_flow_style=False)
    cohort_summary = _render_cohort_summary(analysis)
    integration_summaries = _render_integration_summaries(analysis.integrations)
    traces_block = _render_traces_block(traces)

    readme_content = _number_lines(artifacts.readme) if artifacts.readme else "[no README.md found]"
    docs_section = _format_files(artifacts.docs, lang="markdown") if artifacts.docs else "[no docs/ files found]"
    sdk_section = _format_files(artifacts.sdk_files, lang_by_ext=True) if artifacts.sdk_files else "[no sdk/ files found]"
    errors_section = (
        _format_single("error catalog", artifacts.error_catalog, lang="markdown")
        if artifacts.error_catalog
        else "[no error catalog found]"
    )

    additional_blocks: list[str] = []
    if artifacts.openapi:
        additional_blocks.append(_format_single("openapi", artifacts.openapi, lang="yaml"))
    if artifacts.extra_files:
        for path, content in sorted(artifacts.extra_files.items()):
            additional_blocks.append(_code_block(path, content, lang=""))

    additional_files_section = (
        "### Additional artifacts\n\n" + "\n\n".join(additional_blocks)
        if additional_blocks
        else ""
    )

    return template.format(
        cohort_name=cohort.cohort_name,
        watch_question=cohort.watch_question,
        cohort_yaml=cohort_yaml,
        cohort_summary=cohort_summary,
        integration_summaries=integration_summaries,
        traces_block=traces_block,
        readme_content=readme_content,
        docs_section=docs_section,
        sdk_section=sdk_section,
        errors_section=errors_section,
        additional_files_section=additional_files_section,
    )


# ---------- Cohort + integration rendering ----------


def _render_cohort_summary(analysis: CohortAnalysis) -> str:
    lines = [
        f"- developer_count: {analysis.developer_count}",
        f"- total_calls: {analysis.total_calls}",
    ]
    if analysis.error_code_prevalence:
        lines.append("- error_code_prevalence (across cohort):")
        for code, n in analysis.error_code_prevalence.items():
            lines.append(f"    - {code}: {n}")
    if analysis.top_endpoints:
        lines.append("- top_endpoints:")
        for endpoint, n in analysis.top_endpoints:
            lines.append(f"    - {endpoint}: {n}")
    return "\n".join(lines)


def _render_integration_summaries(integrations: list[IntegrationSummary]) -> str:
    if not integrations:
        return "[no developer integrations in the cohort window]"

    blocks: list[str] = []
    for s in integrations:
        block_lines = [
            f"### {s.developer_id}",
            f"- call_count: {s.call_count} (success: {s.success_count}, error: {s.error_count})",
            f"- window: {s.first_call_timestamp} → {s.last_call_timestamp}",
        ]
        if s.error_breakdown:
            block_lines.append("- error_breakdown:")
            for code, n in s.error_breakdown.items():
                block_lines.append(f"    - {code}: {n}")
        if s.top_endpoints:
            block_lines.append("- top_endpoints:")
            for endpoint, n in s.top_endpoints:
                block_lines.append(f"    - {endpoint}: {n}")
        if s.longest_consecutive_same_error:
            code, run = s.longest_consecutive_same_error
            block_lines.append(
                f"- longest_consecutive_same_error: {code} x{run}"
            )
        block_lines.append("- sequence_signature (collapsed):")
        for token in s.sequence_signature:
            block_lines.append(f"    - {token}")
        blocks.append("\n".join(block_lines))
    return "\n\n".join(blocks)


def _render_traces_block(traces: list[Trace]) -> str:
    """Render the raw traces as a numbered fenced block.

    Numbering follows the same `{N:4d}  {line}` convention as the product
    artifacts so the model can cite `traces:line` in the same way it
    cites `file:line`.
    """
    if not traces:
        return "[no traces in window]"
    rows: list[str] = []
    for t in traces:
        rows.append(
            f'{t.timestamp} {t.developer_id} {t.endpoint} '
            f'-> {t.response_status}'
            + (f' {t.error_code}' if t.error_code else "")
            + (f' ({t.latency_ms}ms)' if t.latency_ms is not None else "")
            + (f'  | {t.request_summary}' if t.request_summary else "")
        )
    numbered = "\n".join(f"{i + 1:4d}  {row}" for i, row in enumerate(rows))
    return f"```\n{numbered}\n```"


# ---------- Product artifact rendering (shared with funnel-researcher) ----------


def _format_files(files: dict[str, str], lang: str = "", lang_by_ext: bool = False) -> str:
    blocks = []
    for path in sorted(files.keys()):
        chosen_lang = lang
        if lang_by_ext:
            ext = Path(path).suffix.lstrip(".")
            chosen_lang = {"py": "python", "ts": "typescript", "js": "javascript"}.get(ext, ext)
        blocks.append(_code_block(path, files[path], lang=chosen_lang))
    return "\n\n".join(blocks)


def _format_single(label: str, content: str, lang: str = "") -> str:
    return _code_block(label, content, lang=lang)


def _code_block(label: str, content: str, lang: str = "") -> str:
    numbered = _number_lines(content)
    return f"#### {label}\n\n```{lang}\n{numbered}\n```"


def _number_lines(content: str) -> str:
    """Prefix every line with its 1-indexed number in a 4-char gutter."""
    lines = content.splitlines()
    return "\n".join(f"{i + 1:4d}  {line}" for i, line in enumerate(lines))
