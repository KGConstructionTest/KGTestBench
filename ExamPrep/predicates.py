"""Pure normalization of this project's own KG predicate names."""

import re

from rdflib import Graph, URIRef


KG_NAMESPACE = "https://example.org/wikidata-description/"


def snake_case_predicate(local_name: str) -> str:
    """Convert an ASCII local name to lowercase snake_case, including acronyms.

    This function accepts local names only, never full IRIs or prefixed names.
    Invalid names fail explicitly rather than silently changing their meaning.
    """
    name = local_name.strip()
    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_ -]*", name):
        raise ValueError(f"invalid KG predicate local name: {local_name!r}")
    name = re.sub(r"([A-Z]+)([A-Z][a-z])", r"\1_\2", name)
    name = re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", name)
    name = re.sub(r"[_ -]+", "_", name).strip("_").lower()
    if not re.fullmatch(r"[a-z][a-z0-9]*(?:_[a-z0-9]+)*", name):
        raise ValueError(f"invalid KG predicate local name: {local_name!r}")
    return name


def normalize_kg_predicates(graph: Graph) -> Graph:
    """Copy a graph, normalizing only predicate IRIs in the exact KG namespace.

    Subjects, objects, literals and predicates from other vocabularies are
    preserved. Identical triples resulting from normalization merge as RDF sets.
    The input graph is never changed.
    """
    normalized = Graph()
    for prefix, namespace in graph.namespaces():
        normalized.bind(prefix, namespace)
    for subject, predicate, object_value in graph:
        if isinstance(predicate, URIRef) and str(predicate).startswith(KG_NAMESPACE):
            local_name = str(predicate)[len(KG_NAMESPACE):]
            predicate = URIRef(KG_NAMESPACE + snake_case_predicate(local_name))
        normalized.add((subject, predicate, object_value))
    return normalized
