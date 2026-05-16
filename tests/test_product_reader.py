"""Tests for the product_reader (copied verbatim from funnel-researcher).

We mirror funnel-researcher's test surface here so any future divergence
in product_reader is caught at the integration-watcher boundary.
"""

from __future__ import annotations

from pathlib import Path

from integration_watcher.product_reader import ProductArtifacts, read_product


def _build(tmp_path: Path) -> Path:
    p = tmp_path / "prod"
    (p / "docs").mkdir(parents=True)
    (p / "sdk").mkdir()
    (p / "README.md").write_text("# product\nhi\n")
    (p / "docs" / "quickstart.md").write_text("# quickstart\nstep 1\n")
    (p / "docs" / "errors.md").write_text("# errors\nE1\n")
    (p / "sdk" / "client.py").write_text("def run(): pass\n")
    return p


def test_read_product_returns_dataclass(tmp_path: Path):
    out = read_product(_build(tmp_path))
    assert isinstance(out, ProductArtifacts)
    assert out.name == "prod"


def test_read_product_reads_readme(tmp_path: Path):
    out = read_product(_build(tmp_path))
    assert out.readme and "product" in out.readme


def test_read_product_collects_docs(tmp_path: Path):
    out = read_product(_build(tmp_path))
    assert "docs/quickstart.md" in out.docs
    # docs/errors.md is collapsed into error_catalog, not duplicated in docs.
    assert "docs/errors.md" not in out.docs


def test_read_product_finds_error_catalog(tmp_path: Path):
    out = read_product(_build(tmp_path))
    assert out.error_catalog and "E1" in out.error_catalog


def test_read_product_collects_sdk_files(tmp_path: Path):
    out = read_product(_build(tmp_path))
    assert "sdk/client.py" in out.sdk_files


def test_read_product_handles_missing_optionals(tmp_path: Path):
    p = tmp_path / "skinny"
    p.mkdir()
    out = read_product(p)
    assert out.readme is None
    assert out.docs == {}
    assert out.sdk_files == {}
    assert out.error_catalog is None
    assert out.openapi is None


def test_read_product_extra_files_loaded(tmp_path: Path):
    p = _build(tmp_path)
    extra = tmp_path / "elsewhere" / "notes.md"
    extra.parent.mkdir()
    extra.write_text("custom notes")
    out = read_product(p, extra_files=[extra])
    assert any("notes.md" in k for k in out.extra_files)
    assert "custom notes" in next(iter(out.extra_files.values()))


def test_read_product_ingests_top_level_files(tmp_path: Path) -> None:
    """A documentation file at the root of the product directory (not under
    docs/) must reach the assembled surface. Regression: a top-level
    errors.md was silently dropped because the loader only scanned docs/,
    sdk/, and a fixed error-catalog name list — so integration-watcher and
    funnel-researcher never saw a root-level errors.md."""
    product = tmp_path / "api"
    (product / "docs").mkdir(parents=True)
    (product / "docs" / "quickstart.md").write_text("# Quickstart\nstep 1\n")
    (product / "errors.md").write_text("# Errors\nERR_MISSING_AGENT_ID\n")

    artifacts = read_product(product)

    assert "errors.md" in artifacts.docs
    assert artifacts.docs["errors.md"] == "# Errors\nERR_MISSING_AGENT_ID\n"
    # Subdirectory docs are unaffected by the top-level scan.
    assert "docs/quickstart.md" in artifacts.docs
