"""Tests for trace_analyzer: per-integration summaries + cohort rollup."""

from __future__ import annotations

from integration_watcher.loaders import Trace
from integration_watcher.trace_analyzer import analyze_cohort


def _tr(dev: str, ts: str, ep: str, status: int, err: str | None = None) -> Trace:
    return Trace(
        timestamp=ts, developer_id=dev, endpoint=ep,
        request_summary="", response_status=status, error_code=err,
        latency_ms=100, raw={},
    )


def test_analyze_groups_by_developer():
    traces = [
        _tr("dev_a", "2026-05-08T09:00:00", "POST /agents/run", 200),
        _tr("dev_b", "2026-05-08T09:01:00", "POST /agents/run", 200),
        _tr("dev_a", "2026-05-08T09:02:00", "POST /agents/run", 200),
    ]
    out = analyze_cohort(traces)
    assert out.developer_count == 2
    ids = sorted(s.developer_id for s in out.integrations)
    assert ids == ["dev_a", "dev_b"]
    dev_a = next(s for s in out.integrations if s.developer_id == "dev_a")
    assert dev_a.call_count == 2


def test_analyze_orders_per_dev_traces_by_timestamp():
    traces = [
        _tr("dev_a", "2026-05-08T09:05:00", "POST /agents/run", 200),
        _tr("dev_a", "2026-05-08T09:00:00", "POST /agents/run", 400, "BAD"),
        _tr("dev_a", "2026-05-08T09:02:00", "POST /agents/run", 200),
    ]
    out = analyze_cohort(traces)
    s = out.integrations[0]
    assert s.first_call_timestamp == "2026-05-08T09:00:00"
    assert s.last_call_timestamp == "2026-05-08T09:05:00"


def test_analyze_counts_success_vs_error():
    traces = [
        _tr("dev_a", "2026-05-08T09:00:00", "POST /agents/run", 200),
        _tr("dev_a", "2026-05-08T09:01:00", "POST /agents/run", 400, "BAD"),
        _tr("dev_a", "2026-05-08T09:02:00", "POST /agents/run", 500, "OTHER"),
    ]
    out = analyze_cohort(traces)
    s = out.integrations[0]
    assert s.success_count == 1
    assert s.error_count == 2
    assert s.error_breakdown["BAD"] == 1
    assert s.error_breakdown["OTHER"] == 1


def test_analyze_detects_longest_consecutive_same_error():
    """The central watch-question signal: same error repeated N times in a row."""
    traces = [
        _tr("dev_a", "2026-05-08T09:00:00", "POST /agents/run", 200),
        _tr("dev_a", "2026-05-08T09:01:00", "POST /agents/run", 400, "STUCK"),
        _tr("dev_a", "2026-05-08T09:02:00", "POST /agents/run", 400, "STUCK"),
        _tr("dev_a", "2026-05-08T09:03:00", "POST /agents/run", 400, "STUCK"),
        _tr("dev_a", "2026-05-08T09:04:00", "POST /agents/run", 400, "STUCK"),
        _tr("dev_a", "2026-05-08T09:05:00", "POST /agents/run", 200),
        _tr("dev_a", "2026-05-08T09:06:00", "POST /agents/run", 400, "STUCK"),
    ]
    out = analyze_cohort(traces)
    s = out.integrations[0]
    assert s.longest_consecutive_same_error == ("STUCK", 4)


def test_analyze_no_errors_returns_none_for_longest_run():
    traces = [
        _tr("dev_a", "2026-05-08T09:00:00", "POST /agents/run", 200),
        _tr("dev_a", "2026-05-08T09:01:00", "POST /agents/run", 200),
    ]
    out = analyze_cohort(traces)
    assert out.integrations[0].longest_consecutive_same_error is None


def test_analyze_collapses_consecutive_identical_entries_in_signature():
    traces = [
        _tr("dev_a", "2026-05-08T09:00:00", "POST /agents/run", 200),
        _tr("dev_a", "2026-05-08T09:01:00", "POST /agents/run", 200),
        _tr("dev_a", "2026-05-08T09:02:00", "POST /agents/run", 200),
        _tr("dev_a", "2026-05-08T09:03:00", "POST /agents/run", 400, "BAD"),
    ]
    out = analyze_cohort(traces)
    sig = out.integrations[0].sequence_signature
    assert sig == ["POST /agents/run 200 x3", "POST /agents/run 400 BAD"]


def test_analyze_cohort_rollup_aggregates_errors_and_endpoints():
    traces = [
        _tr("dev_a", "2026-05-08T09:00:00", "POST /agents/run", 200),
        _tr("dev_a", "2026-05-08T09:01:00", "POST /agents/run", 400, "BAD"),
        _tr("dev_b", "2026-05-08T09:02:00", "POST /agents/create", 201),
        _tr("dev_b", "2026-05-08T09:03:00", "POST /agents/run", 400, "BAD"),
    ]
    out = analyze_cohort(traces)
    assert out.total_calls == 4
    assert out.error_code_prevalence["BAD"] == 2
    endpoint_dict = dict(out.top_endpoints)
    assert endpoint_dict["POST /agents/run"] == 3
    assert endpoint_dict["POST /agents/create"] == 1


def test_analyze_empty_traces_returns_empty_cohort():
    out = analyze_cohort([])
    assert out.developer_count == 0
    assert out.total_calls == 0
    assert out.integrations == []
