"""Loaders for integration traces and cohort definitions.

Traces are JSONL — one JSON object per line, each one a single API call
made by a developer's integration against the product. Cohort definitions
are YAML and describe the scope of the analysis: who's being observed,
over what window, and the watch question that motivates the run.

Both are parsed into typed dataclasses so the rest of the pipeline
operates on a stable contract rather than raw dicts.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


@dataclass
class Trace:
    """One trace line: a single API call from a developer's integration."""

    timestamp: str
    developer_id: str
    endpoint: str
    request_summary: str
    response_status: int
    error_code: str | None = None
    latency_ms: int | None = None
    raw: dict = field(default_factory=dict)


@dataclass
class CohortDefinition:
    """Parsed cohort YAML."""

    cohort_name: str
    date_range_start: str
    date_range_end: str
    developer_count: int
    api_product: str
    watch_question: str
    endpoint_prefix: str | None = None
    exclude_endpoints: list[str] = field(default_factory=list)
    exclude_developer_ids: list[str] = field(default_factory=list)
    product_artifact_dir: str | None = None
    notes: str = ""
    raw: dict = field(default_factory=dict)


def load_traces(path: Path) -> list[Trace]:
    """Parse a JSONL trace file. Each line must be a JSON object; blank
    lines are skipped. Malformed lines raise a ValueError that names the
    1-indexed line number so the operator can fix the source.
    """
    out: list[Trace] = []
    with path.open() as f:
        for i, raw_line in enumerate(f, start=1):
            stripped = raw_line.strip()
            if not stripped:
                continue
            try:
                obj = json.loads(stripped)
            except json.JSONDecodeError as e:
                raise ValueError(
                    f"Malformed JSON on line {i} of {path}: {e.msg}"
                ) from e
            out.append(_trace_from_dict(obj, line_no=i, path=path))
    return out


def _trace_from_dict(obj: Any, *, line_no: int, path: Path) -> Trace:
    if not isinstance(obj, dict):
        raise ValueError(
            f"Trace line {line_no} of {path} is not a JSON object "
            f"(got {type(obj).__name__})."
        )
    required = ("timestamp", "developer_id", "endpoint", "response_status")
    missing = [k for k in required if k not in obj]
    if missing:
        raise ValueError(
            f"Trace line {line_no} of {path} is missing required field(s): "
            f"{missing}."
        )
    return Trace(
        timestamp=str(obj["timestamp"]),
        developer_id=str(obj["developer_id"]),
        endpoint=str(obj["endpoint"]),
        request_summary=str(obj.get("request_summary", "")),
        response_status=int(obj["response_status"]),
        error_code=obj.get("error_code"),
        latency_ms=obj.get("latency_ms"),
        raw=obj,
    )


def load_cohort(path: Path) -> CohortDefinition:
    """Load a cohort YAML definition into a typed object."""
    import yaml  # local import — yaml is a runtime dep but only used here.

    raw = yaml.safe_load(path.read_text())
    if not isinstance(raw, dict):
        raise ValueError(
            f"Cohort YAML at {path} must be a mapping at the top level."
        )

    required = ("cohort_name", "date_range", "developer_count", "watch_question")
    missing = [k for k in required if k not in raw]
    if missing:
        raise ValueError(
            f"Cohort YAML at {path} is missing required field(s): {missing}."
        )

    date_range = raw["date_range"]
    if not isinstance(date_range, dict) or "start" not in date_range or "end" not in date_range:
        raise ValueError(
            f"Cohort YAML at {path}: 'date_range' must be a mapping with "
            f"'start' and 'end' keys."
        )

    scope = raw.get("scope") or {}

    return CohortDefinition(
        cohort_name=str(raw["cohort_name"]),
        date_range_start=str(date_range["start"]),
        date_range_end=str(date_range["end"]),
        developer_count=int(raw["developer_count"]),
        api_product=str(raw.get("api_product", "")),
        watch_question=str(raw["watch_question"]).strip(),
        endpoint_prefix=scope.get("endpoint_prefix"),
        exclude_endpoints=list(scope.get("exclude_endpoints") or []),
        exclude_developer_ids=list(scope.get("exclude_developer_ids") or []),
        product_artifact_dir=raw.get("product_artifact_dir"),
        notes=str(raw.get("notes", "")).strip(),
        raw=raw,
    )
