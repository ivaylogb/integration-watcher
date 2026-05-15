"""CLI entry point for integration-watcher.

Three subcommands mirror the agent-researcher / funnel-researcher pattern:

- `watch` (Phase 1) — takes a JSONL trace stream + a cohort YAML + a
  product artifact directory, produces a markdown findings report.
- `apply` (Phase B) — takes a findings report + a finding ID, validates
  the finding's structured edits against the product source verbatim and
  applies them. Produces a markdown delta report.
- `iterate` (Phase B) — applies every applyable finding from a report
  against the same product baseline, snapshotting and reverting between
  each. Produces a side-by-side comparison.
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

from .applier import ApplyError, apply_edits, parse_finding_edits
from .comparison import render_comparison
from .delta import render_delta
from .findings_agent import DEFAULT_MAX_TOKENS, DEFAULT_MODEL, generate_findings
from .iterator import iterate_report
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

    apply_cmd = subparsers.add_parser(
        "apply",
        help="Apply the structured edits from one finding in a watch report.",
    )
    apply_cmd.add_argument(
        "--hypothesis-report",
        required=True,
        type=Path,
        help="Path to the markdown findings report produced by `watch`.",
    )
    apply_cmd.add_argument(
        "--hypothesis-id",
        required=True,
        type=str,
        help='Which finding to apply, e.g. "F1" or "1".',
    )
    apply_cmd.add_argument(
        "--product",
        required=True,
        type=Path,
        help="Path to the product artifact directory the edits target.",
    )
    apply_cmd.add_argument(
        "--output-file",
        required=True,
        type=Path,
        help="Where to write the markdown delta report.",
    )
    apply_cmd.add_argument(
        "--dry-run",
        action="store_true",
        help="Validate and render the delta report without writing changes to product files.",
    )

    iterate_cmd = subparsers.add_parser(
        "iterate",
        help="Apply every applyable finding against the same baseline and produce a side-by-side comparison.",
    )
    iterate_cmd.add_argument(
        "--hypothesis-report",
        required=True,
        type=Path,
        help="Path to the markdown findings report produced by `watch`.",
    )
    iterate_cmd.add_argument(
        "--product",
        required=True,
        type=Path,
        help="Path to the product artifact directory the edits target.",
    )
    iterate_cmd.add_argument(
        "--output-file",
        required=True,
        type=Path,
        help="Where to write the markdown comparison report.",
    )
    iterate_cmd.add_argument(
        "--dry-run",
        action="store_true",
        help="Validate and render the comparison without writing changes to product files at any point.",
    )

    args = parser.parse_args(argv)

    if args.command == "watch":
        return _run_watch(args)
    if args.command == "apply":
        return _run_apply(args)
    if args.command == "iterate":
        return _run_iterate(args)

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


def _run_apply(args) -> int:
    report_path: Path = args.hypothesis_report
    finding_id: str = args.hypothesis_id
    product_dir: Path = args.product
    output_path: Path = args.output_file
    dry_run: bool = args.dry_run

    if not report_path.is_file():
        print(f"findings report not found: {report_path}", file=sys.stderr)
        return 2
    if not product_dir.is_dir():
        print(f"product directory not found: {product_dir}", file=sys.stderr)
        return 2

    try:
        spec = parse_finding_edits(report_path, finding_id)
    except (ValueError, FileNotFoundError) as e:
        print(f"apply failed: {e}", file=sys.stderr)
        return 3

    if not spec.applyable:
        print(
            f"finding {finding_id} is not applyable: {spec.reason}",
            file=sys.stderr,
        )
        return 4

    try:
        applied = apply_edits(spec, product_dir, dry_run=dry_run)
    except ApplyError as e:
        print(f"apply failed: {e}", file=sys.stderr)
        return 3
    except (FileNotFoundError, ValueError) as e:
        print(f"apply failed: {e}", file=sys.stderr)
        return 3

    summary = _finding_summary(report_path, finding_id)
    delta_md = render_delta(applied, summary, product_dir=product_dir, dry_run=dry_run)

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(delta_md)

    n_files = len({a.file_path for a in applied})
    suffix = " (dry run, product files unchanged)" if dry_run else ""
    print(
        f"[apply: finding {finding_id}, {len(applied)} edit(s) across "
        f"{n_files} file(s){suffix}; delta report → {output_path}]"
    )
    return 0


def _run_iterate(args) -> int:
    report_path: Path = args.hypothesis_report
    product_dir: Path = args.product
    output_path: Path = args.output_file
    dry_run: bool = args.dry_run

    if not report_path.is_file():
        print(f"findings report not found: {report_path}", file=sys.stderr)
        return 2
    if not product_dir.is_dir():
        print(f"product directory not found: {product_dir}", file=sys.stderr)
        return 2

    try:
        results = iterate_report(report_path, product_dir, dry_run=dry_run)
    except (ValueError, FileNotFoundError) as e:
        print(f"iterate failed: {e}", file=sys.stderr)
        return 3

    n_applied = sum(
        1 for r in results
        if r.applyable and r.applied_edits and not r.error
    )
    n_skipped = sum(1 for r in results if not r.applyable and not r.error)
    n_errored = sum(1 for r in results if r.error)

    comparison = render_comparison(
        results, report_path=report_path, product_dir=product_dir, dry_run=dry_run,
    )
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(comparison)

    if not results or (n_applied == 0 and n_skipped == 0):
        if not results:
            msg = "no findings found in report"
        else:
            msg = f"all {n_errored} finding(s) errored during apply"
        print(
            f"iterate: {msg} — comparison written to {output_path}",
            file=sys.stderr,
        )
        return 5

    suffix = " (dry run)" if dry_run else ""
    print(
        f"[iterate: {len(results)} finding(s), {n_applied} applied / "
        f"{n_skipped} skipped / {n_errored} errored{suffix}; "
        f"comparison → {output_path}]"
    )
    return 0


_FINDING_TITLE_RE = re.compile(
    r"^###\s+Finding\s+(\d+)\s*:?\s*(.*)$", re.MULTILINE | re.IGNORECASE
)


def _finding_summary(report_path: Path, finding_id: str) -> str:
    """Build the one-paragraph summary the delta report prints at the top."""
    try:
        wanted = int(finding_id.lstrip("Ff")) if isinstance(finding_id, str) else int(finding_id)
    except ValueError:
        wanted = None

    text = report_path.read_text()
    for match in _FINDING_TITLE_RE.finditer(text):
        if wanted is None or int(match.group(1)) == wanted:
            return f"Finding {match.group(1)}: {match.group(2).strip()}"
    return f"Finding {finding_id} from {report_path}"


if __name__ == "__main__":
    sys.exit(main())
