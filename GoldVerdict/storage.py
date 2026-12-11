"""Validate input paths and atomically write the GoldVerdict CSV."""

from __future__ import annotations

import csv
import os
import tempfile
from pathlib import Path


DATA_DIR = Path(__file__).resolve().parents[1] / "data"
FIELDS = ("identifier", "text", "rdf", "question", "sparql", "sparql_type", "result")


def validate_paths(input_path: Path, output_path: Path, sources_path: Path) -> None:
    """Check source/output paths in the same order as GoldVerdict generation."""
    if input_path.resolve() == output_path.resolve():
        raise ValueError("CSV output must differ from RDF input")
    if not input_path.is_file():
        raise FileNotFoundError(input_path)
    if sources_path.resolve() == output_path.resolve():
        raise ValueError("CSV output must differ from source input")
    if not sources_path.is_file():
        raise FileNotFoundError(sources_path)


def _temporary_path(output_path: Path) -> Path:
    with tempfile.NamedTemporaryFile(
        mode="w", encoding="utf-8", newline="", dir=output_path.parent,
        prefix=f".{output_path.name}.", suffix=".tmp", delete=False,
    ) as handle:
        temporary = Path(handle.name)
    return temporary


def _write_rows(path: Path, rows: list[dict[str, str]]) -> None:
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(rows)


def write_gold(output_path: Path, rows: list[dict[str, str]]) -> int:
    """Replace the CSV only after its complete temporary file has been closed."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    temporary = _temporary_path(output_path)
    try:
        _write_rows(temporary, rows)
        os.replace(temporary, output_path)
    finally:
        temporary.unlink(missing_ok=True)
    return len(rows)
