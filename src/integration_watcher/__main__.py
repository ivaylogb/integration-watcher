"""CLI entry point for integration-watcher.

Phase 1 ships the `watch` subcommand — sister to funnel-researcher's
`diagnose`. Takes a JSONL trace stream + a cohort YAML + a product
artifact directory, and produces a markdown findings report.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .findings_agent import DEFAULT_MAX_TOKENS, DEFAULT_MODEL, generate_findings
from .loaders import load_cohort, load_traces
from .product_reader import read_product
from .trace_analyzer import analyze_cohort


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="integration-watcher",
        description="Structured pattern findings over developer integration traces.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    watch = subparsers.add_parser(
        "watch",
        help="Produce a findings report for a cohort's integration traces.",
    )
    watch.add_argument(
        "--traces",
        required=True,
        type=Path,
        help="Path to the JSONL trace file.",
    )
    watch.add_argument(
        "--cohort",
        required=True,
        type=Path,
        help="Path to the cohort definition YAML.",
    )
    watch.add_argument(
        "--product",
        required=True,
        type=Path,
        help="Path to the product artifact directory (containing docs/, sdk/, errors).",
    )
    watch.add_argument(
        "--output-file",
        required=True,
        type=Path,
        help="Where to write the findings report (markdown).",
    )
    watch.add_argument(
        "--model",
        default=DEFAULT_MODEL,
        help=f"Model to use (default: {DEFAULT_MODEL}).",
    )
    watch.add_argument(
        "--max-tokens",
        default=DEFAULT_MAX_TOKENS,
        type=int,
        help=f"Max output tokens (default: {DEFAULT_MAX_TOKENS}).",
    )
    watch.add_argument(
        "--extra-file",
        action="append",
        type=Path,
        default=[],
        help="Optional extra artifact file to include. Can be passed multiple times.",
    )

    args = parser.parse_args(argv)

    if args.command == "watch":
        return _run_watch(args)

    parser.error(f"Unknown command: {args.command}")
    return 2


def _run_watch(args) -> int:
    traces_path: Path = args.traces
    cohort_path: Path = args.cohort
    product_dir: Path = args.product
    output_path: Path = args.output_file

    if not traces_path.is_file():
        print(f"trace file not found: {traces_path}", file=sys.stderr)
        return 2
    if not cohort_path.is_file():
        print(f"cohort definition not found: {cohort_path}", file=sys.stderr)
        return 2
    if not product_dir.is_dir():
        print(f"product directory not found: {product_dir}", file=sys.stderr)
        return 2

    try:
        cohort = load_cohort(cohort_path)
        traces = load_traces(traces_path)
    except (ValueError, KeyError) as e:
        print(f"watch failed: {e}", file=sys.stderr)
        return 3

    analysis = analyze_cohort(traces)
    artifacts = read_product(product_dir, extra_files=args.extra_file)

    try:
        report = generate_findings(
            cohort=cohort,
            traces=traces,
            analysis=analysis,
            artifacts=artifacts,
            model=args.model,
            max_tokens=args.max_tokens,
        )
    except RuntimeError as e:
        print(f"watch failed: {e}", file=sys.stderr)
        return 3

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(report.markdown)
    print(report.markdown)
    print(
        f"\n[wrote report to {output_path}]\n"
        f"[input_tokens={report.input_tokens}, output_tokens={report.output_tokens}]"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
