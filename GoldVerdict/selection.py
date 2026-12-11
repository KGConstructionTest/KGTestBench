"""Resolve source candidates using their explicit Wikidata labels."""

from __future__ import annotations

from typing import Any

from rdflib import Graph, Literal, RDFS, URIRef

from ExamQuestions import candidate_context, source_candidates


def candidate_label(candidate: dict[str, Any]) -> str:
    """Require the source label, retaining its original spelling and spacing."""
    label = candidate.get("wikidata_label")
    if not isinstance(label, str) or not label.strip():
        raise ValueError("source candidate requires a non-empty wikidata_label")
    return label


def resolve_subject(graph: Graph, subject: URIRef, label: str) -> URIRef:
    """Keep a present resource, otherwise require one exact label match."""
    if any(graph.triples((subject, None, None))) or any(graph.triples((None, None, subject))):
        return subject
    matches = {node for node, value in graph.subject_objects(RDFS.label)
               if isinstance(value, Literal) and str(value).lower() == label.lower()}
    if len(matches) != 1:
        raise ValueError(f"candidate {subject} requires one exact subject label match")
    return matches.pop()


def single_context(candidate: dict[str, Any], graph: Graph) -> dict[str, Any]:
    """Attach graph resolution while using the source label for focus and name."""
    context = candidate_context(candidate)
    subject = URIRef(context["uri"])
    label = candidate_label(candidate)
    resolved = resolve_subject(graph, subject, label)
    return {**context, "subject": subject, "resolved": resolved,
            "focus_label": label, "name_label": label}


def _validate_unique_subject(resolved: URIRef, used: set[URIRef]) -> None:
    if resolved in used:
        raise ValueError(f"duplicate candidate: {resolved}")


def candidate_contexts(source: dict[str, Any], graph: Graph) -> list[dict[str, Any]]:
    """Resolve candidates in source order and reject repeated graph resources."""
    contexts, used = [], set()
    for candidate in source_candidates(source):
        context = single_context(candidate, graph)
        resolved = context["resolved"]
        _validate_unique_subject(resolved, used)
        used.add(resolved)
        contexts.append(context)
    return contexts


