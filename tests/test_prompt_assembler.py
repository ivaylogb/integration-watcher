"""Tests for the prompt assembler.

Verifies the line-numbering discipline (every prompted source has a
1-indexed gutter), the brace-survival discipline (literal `{N:4d}`
braces in the template don't get clobbered by str.format), and the
field-substitution surface (every placeholder the template names is
populated).
"""

from __future__ import annotations

from integration_watcher.loaders import CohortDefinition, Trace
from integration_watcher.product_reader import ProductArtifacts
from integration_watcher.prompt_assembler import (
    _number_lines,
    build_user_message,
    load_system_prompt,
    load_user_template,
)
from integration_watcher.trace_analyzer import analyze_cohort


def _cohort() -> CohortDefinition:
    raw = {
        "cohort_name": "x",
        "date_range": {"start": "2026-05-08", "end": "2026-05-14"},
        "developer_count": 1,
        "api_product": "pluma",
        "watch_question": "Why are devs stuck?",
    }
    return CohortDefinition(
        cohort_name="x",
        date_range_start="2026-05-08",
        date_range_end="2026-05-14",
        developer_count=1,
        api_product="pluma",
        watch_question="Why are devs stuck?",
        raw=raw,
    )


def _traces() -> list[Trace]:
    return [
        Trace(
            timestamp="2026-05-08T09:00:00",
            developer_id="dev_a",
            endpoint="POST /agents/run",
            request_summary='agent_id="x"',
            response_status=400,
            error_code="BAD",
            latency_ms=80,
            raw={},
        ),
    ]


def _artifacts() -> ProductArtifacts:
    return ProductArtifacts(
        name="prod",
        readme="Hello\nWorld",
        docs={"docs/quickstart.md": "step 1\nstep 2"},
        sdk_files={"sdk/client.py": "def run():\n    pass"},
        error_catalog="### E1\nbad code",
        openapi=None,
        extra_files={},
    )


def test_number_lines_uses_four_digit_gutter():
    out = _number_lines("a\nb\nc")
    lines = out.split("\n")
    assert lines[0] == "   1  a"
    assert lines[1] == "   2  b"
    assert lines[2] == "   3  c"


def test_number_lines_preserves_blank_lines():
    out = _number_lines("a\n\nc")
    assert out.split("\n") == ["   1  a", "   2  ", "   3  c"]


def test_load_system_prompt_returns_non_empty_text():
    text = load_system_prompt()
    assert "four-layer" in text or "four layer" in text.lower()
    assert "Finding" in text


def test_load_user_template_has_format_placeholders():
    text = load_user_template()
    # Every placeholder we substitute must be present in the template.
    for placeholder in (
        "{cohort_name}",
        "{watch_question}",
        "{cohort_yaml}",
        "{cohort_summary}",
        "{integration_summaries}",
        "{traces_block}",
        "{readme_content}",
        "{docs_section}",
        "{sdk_section}",
        "{errors_section}",
    ):
        assert placeholder in text, f"missing placeholder: {placeholder}"


def test_build_user_message_substitutes_all_fields():
    cohort = _cohort()
    traces = _traces()
    analysis = analyze_cohort(traces)
    artifacts = _artifacts()

    out = build_user_message(
        cohort=cohort, traces=traces, analysis=analysis, artifacts=artifacts,
    )
    assert "x" in out  # cohort name
    assert "Why are devs stuck?" in out  # watch question
    assert "dev_a" in out  # per-integration summary
    assert "BAD" in out  # error code surfaces in summary AND traces
    assert "step 1" in out  # docs content
    assert "def run" in out  # sdk content
    assert "bad code" in out  # error catalog
    # No leftover format placeholders.
    assert "{cohort_name}" not in out
    assert "{traces_block}" not in out


def test_build_user_message_renders_line_numbered_traces():
    cohort = _cohort()
    traces = _traces()
    analysis = analyze_cohort(traces)
    artifacts = _artifacts()

    out = build_user_message(
        cohort=cohort, traces=traces, analysis=analysis, artifacts=artifacts,
    )
    # The single trace should appear with a 1-indexed gutter "   1  ".
    assert "   1  " in out


def test_build_user_message_brace_survival_around_format_examples():
    """The template contains literal `{{N:4d}}` so the rendered output
    shows `{N:4d}` — i.e., literal braces survive str.format."""
    cohort = _cohort()
    traces = _traces()
    analysis = analyze_cohort(traces)
    artifacts = _artifacts()

    out = build_user_message(
        cohort=cohort, traces=traces, analysis=analysis, artifacts=artifacts,
    )
    assert "{N:4d}" in out  # the example placeholder text survives


def test_build_user_message_handles_no_artifacts_gracefully():
    cohort = _cohort()
    traces = _traces()
    analysis = analyze_cohort(traces)
    artifacts = ProductArtifacts(
        name="empty", readme=None, docs={}, sdk_files={},
        error_catalog=None, openapi=None, extra_files={},
    )
    out = build_user_message(
        cohort=cohort, traces=traces, analysis=analysis, artifacts=artifacts,
    )
    assert "[no README.md found]" in out
    assert "[no docs/ files found]" in out
    assert "[no sdk/ files found]" in out
    assert "[no error catalog found]" in out


def test_build_user_message_empty_traces_renders_marker():
    cohort = _cohort()
    artifacts = _artifacts()
    analysis = analyze_cohort([])
    out = build_user_message(
        cohort=cohort, traces=[], analysis=analysis, artifacts=artifacts,
    )
    assert "[no traces in window]" in out
