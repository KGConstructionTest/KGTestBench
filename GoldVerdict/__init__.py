"""SPARQL queries and reference answers computed from final exam RDF graphs."""

from .cli import main
from .generator import QUERY_TYPES, generate_gold, generate_verdicts
from .queries import (
    PREFIXES, entity_query, identifier_query, predicate_query,
)
from .storage import DATA_DIR, FIELDS

__all__ = [
    "DATA_DIR", "FIELDS", "PREFIXES", "QUERY_TYPES", "entity_query", "generate_gold",
    "generate_verdicts", "identifier_query", "main", "predicate_query",
]
