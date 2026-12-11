"""Command-line entry point for generating GoldVerdict reference answers."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .generator import generate_gold
from .storage import DATA_DIR


def _arguments(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Export SPARQL reference answers computed from final exam RDF graphs.")
    parser.add_argument("--input", type=Path, default=DATA_DIR / "adjudication/rdf/exam_rdf.json",
                        help="JSON records containing identifier and final Turtle rdf")
    parser.add_argument("--output", type=Path, default=DATA_DIR / "gold_verdict.csv")
    parser.add_argument("--sources", type=Path, default=DATA_DIR / "exam_sources.json",
                        help="Original source entities and descriptions supplying query subjects and Wikidata IDs")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = _arguments(argv)
    try:
        count = generate_gold(args.input, args.output, args.sources)
    except (OSError, ValueError) as exc:
        print(f"Error generating GoldVerdict: {exc}", file=sys.stderr)
        return 1
    print(f"Generated {count} verdict(s) in {args.output}")
    return 0
