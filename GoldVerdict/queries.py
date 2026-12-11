"""Build GoldVerdict SPARQL queries without reading or changing graphs."""

from __future__ import annotations

from rdflib import Literal, RDFS, URIRef


PREFIXES = f"PREFIX rdfs: <{RDFS}>\n"


def entity_query(subject: URIRef, label: str) -> str:
    """Return direct neighbors' labels in every language, or their unlabeled IRIs."""
    subject = URIRef(subject).n3()
    label_term = Literal(label).n3()
    return PREFIXES + f"""SELECT DISTINCT ?answer WHERE {{
  {{ ?subject ?predicate ?neighbor . }}
  UNION
  {{ ?neighbor ?predicate ?subject . }}
  FILTER(?subject = {subject} || EXISTS {{
    ?subject rdfs:label ?focusLabel .
    FILTER(isLiteral(?focusLabel) && LCASE(STR(?focusLabel)) = LCASE({label_term}))
  }})
  FILTER((isIRI(?neighbor) || isBlank(?neighbor)) && ?neighbor != ?subject)
  OPTIONAL {{
    ?neighbor rdfs:label ?neighborLabel .
    FILTER(isLiteral(?neighborLabel) && STR(?neighborLabel) != "")
  }}
  FILTER(BOUND(?neighborLabel) || isIRI(?neighbor))
  BIND(COALESCE(?neighborLabel, ?neighbor) AS ?answer)
}}
ORDER BY ?answer"""


def predicate_query(subject: URIRef, label: str) -> str:
    """Find the focus by IRI or exact label and return its unchanged predicate names."""
    subject = URIRef(subject).n3()
    label_term = Literal(label).n3()
    return PREFIXES + f"""SELECT DISTINCT ?answer WHERE {{
  {{ ?subject ?predicate ?object . }}
  UNION
  {{ ?other ?predicate ?subject . }}
  FILTER(?subject = {subject} || EXISTS {{
    ?subject rdfs:label ?focusLabel .
    FILTER(LCASE(STR(?focusLabel)) = LCASE({label_term}))
  }})
  BIND(REPLACE(STR(?predicate), "^.*[/#]", "") AS ?answer)
}}
ORDER BY ?answer"""


def identifier_query(subject: URIRef) -> str:
    """Return the central candidate IRI when it occurs as subject or object."""
    subject = URIRef(subject).n3()
    return f"""SELECT DISTINCT ?answer WHERE {{
  VALUES ?answer {{ {subject} }}
  FILTER EXISTS {{
    {{ ?answer ?predicate ?object . }}
    UNION
    {{ ?subject ?predicate ?answer . }}
  }}
}}
ORDER BY ?answer"""
