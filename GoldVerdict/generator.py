"""Build reference questions and answers from each final RDF graph."""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path
from typing import Any

from rdflib import Graph

from ExamQuestions import (
    candidate_name, expected_answers, identifier_prefix, index_sources,
    parse_rdf, validate_records,
)
from ExamSource.file import read_json_records

from .queries import entity_query, identifier_query, predicate_query
from .selection import candidate_contexts
from .storage import DATA_DIR, validate_paths, write_gold

QUERY_TYPES = {"01": "entities", "02": "predicates", "03": "id"}


def _question(identifier: str, text: str, query: str, answers: list[str]) -> dict[str, str]:
    """Require an answer before assembling a question's CSV fields."""
    if not answers:
        raise ValueError(f"{identifier}: query returned no answers in final RDF")
    return {
        "identifier": identifier,
        "question": text,
        "sparql": query,
        "sparql_type": QUERY_TYPES[identifier.rsplit("_", 1)[1]],
        "result": json.dumps(answers, ensure_ascii=False),
    }


def _execute_question(graph: Graph, identifier: str, text: str, query: str) -> dict[str, str]:
    return _question(identifier, text, query, expected_answers(graph, query))


def _relation_questions(graph: Graph, context: dict, prefix: str, name: str) -> list[dict[str, str]]:
    """Create the entity and predicate questions for one focal candidate."""
    subject, label = context["subject"], context["focus_label"]
    definitions = [
        ("01", f"Which entities are directly linked to {name}?", entity_query(subject, label)),
        ("02", f"Which predicates occur in direct relations involving {name}?", predicate_query(subject, label)),
    ]
    return [_execute_question(graph, prefix + "_" + suffix, text, query)
            for suffix, text, query in definitions]


def _identifier_question(graph: Graph, context: dict, prefix: str, name: str) -> dict[str, str]:
    """Check the central Q-ID supplied by the source candidate itself."""
    subject = context["subject"]
    qid = str(subject).rsplit("/", 1)[1]
    text = f"Is the Wikidata identifier {qid} of {name} present in the graph?"
    return _execute_question(graph, prefix + "_03", text, identifier_query(subject))


def _candidate_questions(graph: Graph, context: dict, prefix: str, name: str) -> list[dict[str, str]]:
    return [
        *_relation_questions(graph, context, prefix, name),
        _identifier_question(graph, context, prefix, name),
    ]


def _csv_row(question: dict[str, str], text: str, rdf: str) -> dict[str, str]:
    return {"identifier": question["identifier"], "text": text, "rdf": rdf, **question}


def _record_verdicts(record: dict, source: dict) -> list[dict[str, str]]:
    """Process candidates in source order, keeping each question's focus separate."""
    graph = parse_rdf(record["rdf"])
    contexts = candidate_contexts(source, graph)
    counts = Counter(context["name_label"].casefold() for context in contexts)
    text = " ".join(candidate["description"] for candidate in source["candidates"])
    rows = []
    for number, context in enumerate(contexts, 1):
        prefix = f"{identifier_prefix(record['identifier'])}_{number:02d}"
        name = candidate_name(context, context["name_label"], counts[context["name_label"].casefold()])
        questions = _candidate_questions(graph, context, prefix, name)
        rows.extend(_csv_row(question, text, record["rdf"]) for question in questions)
    return rows


def _source_for(record: dict, indexed: dict) -> dict:
    source = indexed.get(identifier_prefix(record["identifier"]).casefold())
    if source is None:
        raise ValueError(f"missing source record: {record['identifier']}")
    return source


def generate_verdicts(records: list[dict[str, Any]], sources: list[dict[str, Any]]) -> list[dict[str, str]]:
    """Build three questions for every central candidate listed in the sources.

    Descriptions remain verbatim in source order. Answers are JSON arrays of
    sorted RDF terms in N3 notation, retaining languages and datatypes.
    """
    validate_records(records)
    indexed = index_sources(sources)
    rows = []
    for record in sorted(records, key=lambda item: identifier_prefix(item["identifier"])):
        rows.extend(_record_verdicts(record, _source_for(record, indexed)))
    return rows


def generate_gold(input_path: Path, output_path: Path,
                  sources_path: Path = DATA_DIR / "exam_sources.json") -> int:
    """Read inputs, compute the complete batch, then replace the CSV atomically."""
    validate_paths(input_path, output_path, sources_path)
    records = read_json_records(input_path)
    sources = read_json_records(sources_path)
    rows = generate_verdicts(records, sources)
    return write_gold(output_path, rows)
