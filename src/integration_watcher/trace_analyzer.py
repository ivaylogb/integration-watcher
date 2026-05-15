"""Group trace lines by developer and extract integration-level patterns.

The model needs to see per-integration call sequences, not just a flat
trace dump — the pattern *is* the sequence. This module:

1. Groups traces by `developer_id` and orders each group by timestamp.
2. Computes a small set of per-integration features useful to a findings
   agent: total call count, error mix, top error codes, longest run of
   consecutive failures of the same error code (the central pattern in
   the cohort's watch question), and the call-sequence "signature" — the
   ordered list of endpoint + status pairs, deduplicated when consecutive
   calls have the same shape.
3. Computes cohort-wide aggregates: developer count, total calls, error
   code prevalence across the cohort, top endpoints.

Output: a CohortAnalysis dataclass the prompt assembler renders into the
user message. The raw traces are still passed to the model (line-numbered
for citation), but the per-integration summary block lets the model
operate on the *pattern* rather than re-deriving it from 200 raw lines.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from typing import Iterable

from .loaders import Trace


@dataclass
class IntegrationSummary:
    """One developer's integration, summarized."""

    developer_id: str
    call_count: int
    success_count: int
    error_count: int
    error_breakdown: dict[str, int]
    top_endpoints: list[tuple[str, int]]
    longest_consecutive_same_error: tuple[str, int] | None
    sequence_signature: list[str]
    first_call_timestamp: str
    last_call_timestamp: str


@dataclass
class CohortAnalysis:
    """Cohort-wide and per-integration analysis."""

    developer_count: int
    total_calls: int
    error_code_prevalence: dict[str, int]
    top_endpoints: list[tuple[str, int]]
    integrations: list[IntegrationSummary] = field(default_factory=list)


def analyze_cohort(traces: list[Trace]) -> CohortAnalysis:
    """Group traces by developer, summarize each integration, and produce a
    cohort-wide rollup. Traces with no developer_id are dropped (and
    reported as such would be a separate concern; trace loading already
    enforces the field).
    """
    by_dev = _group_by_developer(traces)
    integrations = [
        _summarize_integration(dev_id, dev_traces)
        for dev_id, dev_traces in sorted(by_dev.items())
    ]

    cohort_errors: Counter[str] = Counter()
    cohort_endpoints: Counter[str] = Counter()
    for tr in traces:
        if tr.error_code:
            cohort_errors[tr.error_code] += 1
        cohort_endpoints[tr.endpoint] += 1

    return CohortAnalysis(
        developer_count=len(integrations),
        total_calls=len(traces),
        error_code_prevalence=dict(cohort_errors.most_common()),
        top_endpoints=cohort_endpoints.most_common(8),
        integrations=integrations,
    )


def _group_by_developer(traces: Iterable[Trace]) -> dict[str, list[Trace]]:
    out: dict[str, list[Trace]] = {}
    for tr in traces:
        out.setdefault(tr.developer_id, []).append(tr)
    for dev_id in out:
        out[dev_id].sort(key=lambda t: t.timestamp)
    return out


def _summarize_integration(
    developer_id: str,
    dev_traces: list[Trace],
) -> IntegrationSummary:
    success = sum(1 for t in dev_traces if 200 <= t.response_status < 300)
    errors = len(dev_traces) - success

    error_codes: Counter[str] = Counter()
    endpoints: Counter[str] = Counter()
    for t in dev_traces:
        if t.error_code:
            error_codes[t.error_code] += 1
        endpoints[t.endpoint] += 1

    longest = _longest_consecutive_same_error(dev_traces)
    signature = _build_sequence_signature(dev_traces)

    return IntegrationSummary(
        developer_id=developer_id,
        call_count=len(dev_traces),
        success_count=success,
        error_count=errors,
        error_breakdown=dict(error_codes.most_common()),
        top_endpoints=endpoints.most_common(5),
        longest_consecutive_same_error=longest,
        sequence_signature=signature,
        first_call_timestamp=dev_traces[0].timestamp,
        last_call_timestamp=dev_traces[-1].timestamp,
    )


def _longest_consecutive_same_error(
    dev_traces: list[Trace],
) -> tuple[str, int] | None:
    """Find the longest run of consecutive traces with the same non-null
    error_code. Returns (error_code, run_length) or None if no errors.
    This is the central signal for the "developer retries the same broken
    call N times before quitting" pattern.
    """
    best_code: str | None = None
    best_run = 0
    current_code: str | None = None
    current_run = 0
    for t in dev_traces:
        if t.error_code and t.error_code == current_code:
            current_run += 1
        else:
            current_code = t.error_code
            current_run = 1 if t.error_code else 0
        if current_run > best_run:
            best_run = current_run
            best_code = current_code
    if best_code is None or best_run == 0:
        return None
    return (best_code, best_run)


def _build_sequence_signature(
    dev_traces: list[Trace],
    *,
    max_entries: int = 40,
) -> list[str]:
    """Build a compact ordered signature of the integration's call shape.

    Each entry is "<endpoint> <status>[<error_code>]". Consecutive
    identical entries collapse to "<entry> x<N>" so a long retry burst
    stays readable. Truncates to `max_entries` to keep prompts bounded;
    if truncation happens, an ellipsis marker is appended.
    """
    raw: list[str] = []
    for t in dev_traces:
        token = f"{t.endpoint} {t.response_status}"
        if t.error_code:
            token = f"{token} {t.error_code}"
        raw.append(token)

    collapsed: list[str] = []
    for token in raw:
        if collapsed and collapsed[-1].split(" x")[0] == token:
            head = collapsed[-1].split(" x")[0]
            existing = collapsed[-1]
            if " x" in existing:
                n = int(existing.split(" x")[-1]) + 1
            else:
                n = 2
            collapsed[-1] = f"{head} x{n}"
        else:
            collapsed.append(token)

    if len(collapsed) > max_entries:
        return collapsed[:max_entries] + [f"... ({len(collapsed) - max_entries} more entries truncated)"]
    return collapsed
