"""Tests for the integration-watcher iterator."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from integration_watcher.iterator import IterationResult, iterate_report


def _report(*findings: tuple[str, dict]) -> str:
    parts = ["# Findings\n\n## Findings\n"]
    for i, (title, blob) in enumerate(findings, start=1):
        parts.append(f"### Finding {i}: {title}\n")
        parts.append("**Pattern claim:** placeholder.\n\n```json\n" + json.dumps(blob) + "\n```\n\n---\n")
    return "\n".join(parts)


def _make_product(tmp_path: Path) -> Path:
    product = tmp_path / "product"
    (product / "docs").mkdir(parents=True)
    (product / "README.md").write_text("# Product\n\nline2\nline3\nline4\n")
    (product / "docs" / "quickstart.md").write_text(
        "alpha\nbeta\ngamma\ndelta\nepsilon\n"
    )
    return product


def _sha_tree(root: Path) -> dict[str, str]:
    out: dict[str, str] = {}
    for p in sorted(root.rglob("*")):
        if p.is_file():
            out[str(p.relative_to(root))] = hashlib.sha256(p.read_bytes()).hexdigest()
    return out


def test_iterate_returns_one_result_per_finding_in_order(tmp_path: Path):
    product = _make_product(tmp_path)
    f1 = ("synthetic A (Layer 3)", {
        "applyable": True,
        "edits": [{
            "file": "README.md", "action": "insert_after",
            "at_line": 1, "new_content": "X",
        }],
    })
    f2 = ("synthetic B (Layer 4)", {"applyable": False, "reason": "needs human"})
    f3 = ("synthetic C (Layer 2)", {
        "applyable": True,
        "edits": [{
            "file": "docs/quickstart.md", "action": "replace",
            "from_line_start": 2, "from_line_end": 2,
            "expected_content": "beta", "new_content": "BETA",
        }],
    })

    results = iterate_report(_report(f1, f2, f3), product)

    assert [r.finding_id for r in results] == [1, 2, 3]
    assert results[0].applyable and results[0].applied_edits and not results[0].error
    assert not results[1].applyable and results[1].skip_reason == "needs human"
    assert results[2].applyable and results[2].applied_edits and not results[2].error


def test_iterate_extracts_title_and_layer(tmp_path: Path):
    product = _make_product(tmp_path)
    blob = {"applyable": False, "reason": "x"}
    report = _report(("My short claim (Layer 3)", blob))

    results = iterate_report(report, product)

    assert results[0].title == "My short claim (Layer 3)"
    assert results[0].layer == "Layer 3"


def test_iterate_handles_title_without_layer(tmp_path: Path):
    product = _make_product(tmp_path)
    blob = {"applyable": False, "reason": "x"}
    report = _report(("Just a title", blob))

    results = iterate_report(report, product)

    assert results[0].title == "Just a title"
    assert results[0].layer is None


def test_iterate_skip_applyable_false_records_reason(tmp_path: Path):
    product = _make_product(tmp_path)
    report = _report(("f1 (Layer 3)", {
        "applyable": False, "reason": "requires a cross-cutting redesign",
    }))

    results = iterate_report(report, product)

    assert len(results) == 1
    assert results[0].applyable is False
    assert results[0].skip_reason == "requires a cross-cutting redesign"
    assert results[0].applied_edits == []
    assert results[0].error is None


def test_iterate_all_applyable_false_returns_all_skipped(tmp_path: Path):
    product = _make_product(tmp_path)
    f1 = ("f1 (Layer 3)", {"applyable": False, "reason": "r1"})
    f2 = ("f2 (Layer 4)", {"applyable": False, "reason": "r2"})

    results = iterate_report(_report(f1, f2), product)

    assert len(results) == 2
    assert all(not r.applyable for r in results)
    assert [r.skip_reason for r in results] == ["r1", "r2"]
    assert all(r.applied_edits == [] for r in results)


def test_iterate_apply_error_recorded_other_findings_still_process(tmp_path: Path):
    product = _make_product(tmp_path)
    f1 = ("bad expected (Layer 3)", {
        "applyable": True,
        "edits": [{
            "file": "docs/quickstart.md", "action": "replace",
            "from_line_start": 2, "from_line_end": 2,
            "expected_content": "NOT_ACTUAL", "new_content": "X",
        }],
    })
    f2 = ("good (Layer 4)", {
        "applyable": True,
        "edits": [{
            "file": "README.md", "action": "insert_after",
            "at_line": 1, "new_content": "ok",
        }],
    })

    results = iterate_report(_report(f1, f2), product)

    assert len(results) == 2
    assert results[0].applyable is True
    assert results[0].error is not None
    assert "expected_content" in results[0].error
    assert results[0].applied_edits == []
    assert results[1].applyable is True
    assert results[1].error is None
    assert len(results[1].applied_edits) == 1


def test_iterate_does_not_mutate_product_dir_at_rest(tmp_path: Path):
    product = _make_product(tmp_path)
    pre = _sha_tree(product)

    f1 = ("real edit (Layer 3)", {
        "applyable": True,
        "edits": [{
            "file": "docs/quickstart.md", "action": "replace",
            "from_line_start": 2, "from_line_end": 2,
            "expected_content": "beta", "new_content": "BETA_REPLACED",
        }],
    })
    f2 = ("real edit 2 (Layer 4)", {
        "applyable": True,
        "edits": [{
            "file": "README.md", "action": "insert_after",
            "at_line": 1, "new_content": "INSERTED",
        }],
    })

    iterate_report(_report(f1, f2), product)

    post = _sha_tree(product)
    assert post == pre, "product dir must be byte-identical before and after iterate"


def test_iterate_isolates_overlapping_file_edits_across_findings(tmp_path: Path):
    """Two findings both target the same file with mutually exclusive edits.

    Snapshot isolation guarantees each starts from a clean baseline.
    """
    product = _make_product(tmp_path)
    f1 = ("rewrites quickstart line 2 (Layer 3)", {
        "applyable": True,
        "edits": [{
            "file": "docs/quickstart.md", "action": "replace",
            "from_line_start": 2, "from_line_end": 2,
            "expected_content": "beta", "new_content": "BETA_F1",
        }],
    })
    f2 = ("rewrites quickstart line 2 differently (Layer 3)", {
        "applyable": True,
        "edits": [{
            "file": "docs/quickstart.md", "action": "replace",
            "from_line_start": 2, "from_line_end": 2,
            "expected_content": "beta", "new_content": "BETA_F2",
        }],
    })

    results = iterate_report(_report(f1, f2), product)

    assert results[0].error is None and results[0].applied_edits[0].after_content == "BETA_F1"
    assert results[1].error is None and results[1].applied_edits[0].after_content == "BETA_F2"


def test_iterate_empty_report_returns_empty_list(tmp_path: Path):
    product = _make_product(tmp_path)
    results = iterate_report("# A report with no finding headers\n", product)
    assert results == []


def test_iterate_dry_run_pass_through_does_not_write(tmp_path: Path):
    product = _make_product(tmp_path)
    pre = _sha_tree(product)
    f1 = ("real edit (Layer 3)", {
        "applyable": True,
        "edits": [{
            "file": "README.md", "action": "insert_after",
            "at_line": 1, "new_content": "INSERTED",
        }],
    })

    results = iterate_report(_report(f1), product, dry_run=True)

    assert results[0].error is None
    assert len(results[0].applied_edits) == 1
    assert _sha_tree(product) == pre


def test_iterate_reads_from_path(tmp_path: Path):
    product = _make_product(tmp_path)
    report_path = tmp_path / "findings.md"
    f1 = ("real edit (Layer 3)", {
        "applyable": True,
        "edits": [{
            "file": "README.md", "action": "insert_after",
            "at_line": 1, "new_content": "X",
        }],
    })
    report_path.write_text(_report(f1))

    results = iterate_report(report_path, product)
    assert len(results) == 1 and results[0].applied_edits
