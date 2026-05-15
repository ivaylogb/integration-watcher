"""Tests for findings_agent using a stub Anthropic client.

Verifies message construction, token surfacing, and error paths without
any real API calls.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import pytest

from integration_watcher.findings_agent import _extract_text, generate_findings
from integration_watcher.loaders import CohortDefinition, Trace
from integration_watcher.product_reader import ProductArtifacts
from integration_watcher.trace_analyzer import analyze_cohort


# ---------- Stub client ----------


@dataclass
class _StubTextBlock:
    text: str
    type: str = "text"


@dataclass
class _StubToolUseBlock:
    type: str = "tool_use"
    name: str = "ignored"


@dataclass
class _StubUsage:
    input_tokens: int
    output_tokens: int


@dataclass
class _StubMessage:
    content: list
    usage: _StubUsage


class _StubMessages:
    def __init__(self, response: _StubMessage):
        self._response = response
        self.last_kwargs: dict[str, Any] | None = None

    def create(self, **kwargs) -> _StubMessage:
        self.last_kwargs = kwargs
        return self._response


class _StubClient:
    def __init__(self, response: _StubMessage):
        self.messages = _StubMessages(response)


# ---------- Fixtures ----------


def _cohort() -> CohortDefinition:
    raw = {
        "cohort_name": "c",
        "date_range": {"start": "a", "end": "b"},
        "developer_count": 1,
        "watch_question": "Why?",
    }
    return CohortDefinition(
        cohort_name="c", date_range_start="a", date_range_end="b",
        developer_count=1, api_product="", watch_question="Why?",
        raw=raw,
    )


def _traces() -> list[Trace]:
    return [
        Trace(
            timestamp="t", developer_id="dev_a", endpoint="POST /agents/run",
            request_summary="x", response_status=200, error_code=None,
            latency_ms=100, raw={},
        ),
    ]


def _artifacts() -> ProductArtifacts:
    return ProductArtifacts(
        name="prod", readme="hi",
        docs={"docs/q.md": "Step 1."},
        sdk_files={}, error_catalog=None, openapi=None, extra_files={},
    )


# ---------- Tests ----------


def test_extract_text_single_block():
    msg = _StubMessage(
        content=[_StubTextBlock(text="hello")],
        usage=_StubUsage(input_tokens=1, output_tokens=1),
    )
    assert _extract_text(msg) == "hello"


def test_extract_text_filters_non_text_blocks():
    msg = _StubMessage(
        content=[
            _StubTextBlock(text="a"),
            _StubToolUseBlock(),
            _StubTextBlock(text="b"),
        ],
        usage=_StubUsage(input_tokens=1, output_tokens=1),
    )
    out = _extract_text(msg)
    assert "a" in out and "b" in out
    assert "ignored" not in out


def test_generate_findings_constructs_message_correctly():
    stub = _StubMessage(
        content=[_StubTextBlock(text="# Integration findings report\nbody")],
        usage=_StubUsage(input_tokens=5000, output_tokens=1500),
    )
    client = _StubClient(stub)
    traces = _traces()
    analysis = analyze_cohort(traces)

    report = generate_findings(
        cohort=_cohort(), traces=traces, analysis=analysis,
        artifacts=_artifacts(), client=client,
    )

    kw = client.messages.last_kwargs
    assert kw is not None
    assert "system" in kw and len(kw["system"]) > 1000
    user = kw["messages"][0]["content"]
    assert "dev_a" in user
    assert "Step 1." in user
    assert "Why?" in user
    assert report.markdown.startswith("# Integration findings report")


def test_generate_findings_surfaces_tokens_and_model():
    stub = _StubMessage(
        content=[_StubTextBlock(text="body")],
        usage=_StubUsage(input_tokens=12345, output_tokens=678),
    )
    client = _StubClient(stub)
    traces = _traces()
    analysis = analyze_cohort(traces)

    report = generate_findings(
        cohort=_cohort(), traces=traces, analysis=analysis,
        artifacts=_artifacts(), model="claude-opus-4-7", client=client,
    )

    assert report.input_tokens == 12345
    assert report.output_tokens == 678
    assert report.model == "claude-opus-4-7"


def test_generate_findings_requires_api_key_or_client():
    import os

    saved = os.environ.pop("ANTHROPIC_API_KEY", None)
    try:
        with pytest.raises(RuntimeError, match="Anthropic API key"):
            generate_findings(
                cohort=_cohort(), traces=_traces(),
                analysis=analyze_cohort(_traces()),
                artifacts=_artifacts(),
            )
    finally:
        if saved is not None:
            os.environ["ANTHROPIC_API_KEY"] = saved
