"""Tests for trace + cohort loaders."""

from __future__ import annotations

from pathlib import Path

import pytest

from integration_watcher.loaders import (
    CohortDefinition,
    Trace,
    load_cohort,
    load_traces,
)


# ---------- load_traces ----------


def _write_jsonl(path: Path, lines: list[str]) -> None:
    path.write_text("\n".join(lines) + "\n")


def test_load_traces_parses_each_line(tmp_path: Path):
    path = tmp_path / "t.jsonl"
    _write_jsonl(path, [
        '{"timestamp":"2026-05-08T09:15:00Z","developer_id":"dev_a","endpoint":"POST /agents/run","request_summary":"x","response_status":200,"error_code":null,"latency_ms":120}',
        '{"timestamp":"2026-05-08T09:15:30Z","developer_id":"dev_a","endpoint":"POST /agents/run","request_summary":"y","response_status":400,"error_code":"BAD","latency_ms":80}',
    ])
    out = load_traces(path)
    assert len(out) == 2
    assert out[0].developer_id == "dev_a"
    assert out[1].error_code == "BAD"
    assert out[0].response_status == 200


def test_load_traces_skips_blank_lines(tmp_path: Path):
    path = tmp_path / "t.jsonl"
    path.write_text(
        '{"timestamp":"t","developer_id":"d","endpoint":"e","response_status":200}\n'
        "\n"
        "\n"
        '{"timestamp":"t2","developer_id":"d","endpoint":"e","response_status":200}\n'
    )
    out = load_traces(path)
    assert len(out) == 2


def test_load_traces_raises_on_malformed_json_with_line_number(tmp_path: Path):
    path = tmp_path / "t.jsonl"
    path.write_text(
        '{"timestamp":"t","developer_id":"d","endpoint":"e","response_status":200}\n'
        "this is not json\n"
    )
    with pytest.raises(ValueError, match=r"Malformed JSON on line 2"):
        load_traces(path)


def test_load_traces_raises_on_missing_required_fields(tmp_path: Path):
    path = tmp_path / "t.jsonl"
    path.write_text('{"timestamp":"t","developer_id":"d","endpoint":"e"}\n')
    with pytest.raises(ValueError, match="missing required field"):
        load_traces(path)


def test_load_traces_empty_file_returns_empty_list(tmp_path: Path):
    path = tmp_path / "t.jsonl"
    path.write_text("")
    assert load_traces(path) == []


def test_load_traces_preserves_raw_object(tmp_path: Path):
    path = tmp_path / "t.jsonl"
    path.write_text(
        '{"timestamp":"t","developer_id":"d","endpoint":"e","response_status":200,"extra_field":"keep"}\n'
    )
    out = load_traces(path)
    assert out[0].raw["extra_field"] == "keep"


# ---------- load_cohort ----------


def test_load_cohort_parses_required_fields(tmp_path: Path):
    path = tmp_path / "c.yaml"
    path.write_text(
        "cohort_name: test_cohort\n"
        "date_range:\n  start: 2026-05-08\n  end: 2026-05-14\n"
        "developer_count: 5\n"
        "api_product: pluma\n"
        "watch_question: |\n  Why do developers stall after run 5?\n"
        "scope:\n  endpoint_prefix: /agents\n  exclude_endpoints: [/healthz]\n"
    )
    c = load_cohort(path)
    assert c.cohort_name == "test_cohort"
    assert c.date_range_start == "2026-05-08"
    assert c.date_range_end == "2026-05-14"
    assert c.developer_count == 5
    assert c.api_product == "pluma"
    assert "stall after run 5" in c.watch_question
    assert c.endpoint_prefix == "/agents"
    assert c.exclude_endpoints == ["/healthz"]


def test_load_cohort_raises_on_missing_required_field(tmp_path: Path):
    path = tmp_path / "c.yaml"
    path.write_text(
        "cohort_name: x\n"
        "date_range:\n  start: a\n  end: b\n"
        "developer_count: 1\n"
    )
    with pytest.raises(ValueError, match="missing required field"):
        load_cohort(path)


def test_load_cohort_raises_on_bad_date_range(tmp_path: Path):
    path = tmp_path / "c.yaml"
    path.write_text(
        "cohort_name: x\n"
        "date_range: not_a_mapping\n"
        "developer_count: 1\n"
        "watch_question: q\n"
    )
    with pytest.raises(ValueError, match="date_range"):
        load_cohort(path)
