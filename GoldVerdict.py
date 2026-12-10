#!/usr/bin/env python3
"""Export SPARQL reference answers computed from final exam RDF graphs."""

from __future__ import annotations

import argparse
import csv
import json
import os
import re
import sys
import tempfile
from pathlib import Path
from typing import Any

from rdflib import Graph, Literal, RDFS, URIRef
from rdflib.plugins.sparql.parser import parseQuery

from ExamQuestions import (
    candidate_context, candidate_name, expected_answers, identifier_prefix,
    index_sources, normalized_text, parse_rdf, source_candidates, target_rank, validate_records,
)
from ExamSource.file import read_json_records

DATA_DIR = Path(__file__).resolve().parent / "data"
FIELDS = ("identifier", "text", "rdf", "question", "sparql", "sparql_type", "result")
# Fixed suffixes of the GoldVerdict query templates.
QUERY_TYPES = {"01": "entities", "02": "predicates", "03": "id"}
KG = "https://example.org/wikidata-description/"
SAME_AS = ("http://www.w3.org/2002/07/owl#sameAs", "http://schema.org/sameAs",
           "https://schema.org/sameAs")
IDENTIFIERS = ("http://schema.org/identifier", "https://schema.org/identifier",
               "http://purl.org/dc/terms/identifier", KG + "wikidata_id")
ID_METADATA = (str(RDFS.label), str(RDFS.comment), *SAME_AS, *IDENTIFIERS)
PREFIXES = f"PREFIX rdfs: <{RDFS}>\n"


def subject_selector(subject: URIRef, label: str) -> str:
    """Prefer the exact resource; otherwise require one exact case-insensitive label."""
    subject = URIRef(subject)
    label_term = Literal(label).n3()
    return f"""{{
  {{ VALUES ?subject {{ {subject.n3()} }}
     FILTER EXISTS {{ {{ ?subject ?presentP ?presentO }} UNION {{ ?presentS ?presentP ?subject }} }} }}
  UNION
  {{ ?subject rdfs:label ?focusLabel .
     FILTER(isLiteral(?focusLabel) && LCASE(STR(?focusLabel)) = LCASE({label_term}))
     FILTER NOT EXISTS {{ {{ {subject.n3()} ?exactP ?exactO }} UNION {{ ?exactS ?exactP {subject.n3()} }} }}
     FILTER NOT EXISTS {{ ?other rdfs:label ?otherLabel .
       FILTER(?other != ?subject && isLiteral(?otherLabel) && LCASE(STR(?otherLabel)) = LCASE({label_term})) }} }}
}}"""


def _neighborhood(subject: URIRef, label: str) -> str:
    return subject_selector(subject, label) + """
  { { ?subject ?predicate ?neighbor . } UNION { ?neighbor ?predicate ?subject . } }
  FILTER((isIRI(?neighbor) || isBlank(?neighbor)) && ?neighbor != ?subject)
"""


def entity_query(subject: URIRef, label: str) -> str:
    """Read one-hop neighbors from the full graph, retaining RDF label terms."""
    return PREFIXES + "SELECT DISTINCT ?answer WHERE {\n" + _neighborhood(subject, label) + """
  FILTER(?predicate NOT IN (rdfs:label, rdfs:comment))
  OPTIONAL {
    ?neighbor rdfs:label ?chosenLabel .
    FILTER(isLiteral(?chosenLabel) && STR(?chosenLabel) != "")
    FILTER NOT EXISTS {
      ?neighbor rdfs:label ?betterLabel .
      FILTER(isLiteral(?betterLabel) && STR(?betterLabel) != "")
      FILTER(
        (LANGMATCHES(LANG(?betterLabel), "en") && !LANGMATCHES(LANG(?chosenLabel), "en")) ||
        ((LANGMATCHES(LANG(?betterLabel), "en") = LANGMATCHES(LANG(?chosenLabel), "en")) &&
         (STR(?betterLabel) < STR(?chosenLabel) ||
          (STR(?betterLabel) = STR(?chosenLabel) && LANG(?betterLabel) < LANG(?chosenLabel)) ||
          (STR(?betterLabel) = STR(?chosenLabel) && LANG(?betterLabel) = LANG(?chosenLabel) &&
           STR(DATATYPE(?betterLabel)) < STR(DATATYPE(?chosenLabel)))))
      )
    }
  }
  FILTER(BOUND(?chosenLabel) || isIRI(?neighbor))
  BIND(COALESCE(?chosenLabel, ?neighbor) AS ?answer)
}
ORDER BY ?answer"""


def predicate_query(subject: URIRef, label: str) -> str:
    """Return predicate local names mechanically normalized to snake_case."""
    return PREFIXES + "SELECT DISTINCT ?answer WHERE {\n" + _neighborhood(subject, label) + f"""
  FILTER(?predicate NOT IN (rdfs:label, rdfs:comment))
  BIND(REPLACE(STR(?predicate), "^.*[/#]", "") AS ?localName)
  BIND(REPLACE(?localName, "([A-Z]+)([A-Z][a-z])", "$1_$2") AS ?acronymName)
  BIND(REPLACE(?acronymName, "([a-z0-9])([A-Z])", "$1_$2") AS ?wordName)
  BIND(LCASE(REPLACE(REPLACE(?wordName, "[_ -]+", "_"), "^_+|_+$", "")) AS ?snakeName)
  BIND(?snakeName AS ?answer)
}}
ORDER BY ?answer"""


def _identity_selector(node: str, canonical: str, expected: URIRef) -> str:
    same_as = "(" + "|".join(f"<{iri}>|^<{iri}>" for iri in SAME_AS) + ")"
    identifiers = "(" + "|".join(f"<{iri}>" for iri in IDENTIFIERS) + ")"
    identifier_value = node + "Identifier"
    values = [str(expected)]
    match = re.fullmatch(r"http://www\.wikidata\.org/entity/(Q[1-9][0-9]*)", str(expected))
    if match:
        values.append(match[1])
    strings = ", ".join(Literal(value).n3() for value in values)
    return f"""{{
  {{ BIND({expected.n3()} AS {node}) }}
  UNION
  {{ {node} {same_as} {canonical} . }}
  UNION
  {{ {node} {identifiers} {identifier_value} .
     FILTER({identifier_value} = {canonical} ||
            (isLiteral({identifier_value}) && STR({identifier_value}) IN ({strings}))) }}
  FILTER(isIRI({node}) || isBlank({node}))
}}"""


def direct_id_query(subject: URIRef, target: URIRef) -> str:
    """Keep the canonical pair fixed and permit only explicit identity metadata."""
    subject, target = URIRef(subject), URIRef(target)
    excluded = ", ".join(URIRef(iri).n3() for iri in ID_METADATA)
    return "SELECT DISTINCT ?answer WHERE {\n" + f"""
  VALUES ?subject {{ {subject.n3()} }}
  VALUES ?answer {{ {target.n3()} }}
  FILTER(?subject != ?answer)
""" + _identity_selector("?sourceNode", "?subject", subject) + "\n" + _identity_selector(
        "?targetNode", "?answer", target) + f"""
  {{ {{ ?sourceNode ?factPredicate ?targetNode . }}
     UNION {{ ?targetNode ?factPredicate ?sourceNode . }} }}
  FILTER(?sourceNode != ?targetNode && ?factPredicate NOT IN ({excluded}))
}}
ORDER BY ?answer"""


def load_id_targets(path: Path) -> dict[str, tuple[URIRef, URIRef]]:
    """Read fixed ID pairs from the previous gold, checking their expected result."""
    targets = {}
    with Path(path).open(encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        if not {"identifier", "sparql", "sparql_type", "result"} <= set(reader.fieldnames or []):
            raise ValueError("Previous gold CSV lacks ID query columns")
        for row in reader:
            if row["sparql_type"] != "id":
                continue
            identifier = row["identifier"]
            try:
                parseQuery(row["sparql"])
                pair = []
                for variable in ("subject", "answer"):
                    matches = re.findall(r"\bVALUES\s+\?" + variable + r"\s*\{\s*<([^<>\s]+)>\s*\}",
                                         row["sparql"])
                    if len(matches) != 1:
                        raise ValueError("expected one canonical VALUES pair")
                    pair.append(URIRef(matches[0]))
                if pair[0] == pair[1] or json.loads(row["result"]) != [pair[1].n3()]:
                    raise ValueError("expected answer differs from the fixed target")
                if not identifier.endswith("_03") or identifier in targets:
                    raise ValueError("invalid or duplicate ID question identifier")
                targets[identifier] = pair[0], pair[1]
            except Exception as exc:
                raise ValueError(f"{identifier}: invalid frozen ID pair: {exc}") from exc
    return targets


def _labels(graph: Graph, node: URIRef) -> list[Literal]:
    return sorted((label for label in graph.objects(node, RDFS.label)
                   if isinstance(label, Literal) and str(label)),
                  key=lambda label: ((label.language or "").lower().split("-")[0] != "en",
                                     str(label), label.language or "", str(label.datatype or "")))


def _label(graph: Graph, node: URIRef) -> str:
    labels = _labels(graph, node)
    return str(labels[0]) if labels else str(node)


def _present(graph: Graph, node: URIRef) -> bool:
    return any(graph.triples((node, None, None))) or any(graph.triples((None, None, node)))


def _contexts(source: dict[str, Any], graph: Graph) -> list[dict[str, Any]]:
    contexts, used = [], set()
    for candidate in source_candidates(source):
        context = candidate_context(candidate)
        subject = URIRef(context["uri"])
        source_label = candidate.get("wikidata_label")
        label = source_label if isinstance(source_label, str) and source_label else _label(graph, subject)
        resolved = subject
        if not _present(graph, subject):
            matches = {node for node, value in graph.subject_objects(RDFS.label)
                       if isinstance(value, Literal) and str(value).lower() == label.lower()}
            if len(matches) != 1:
                raise ValueError(f"candidate {subject} requires one exact subject label match")
            resolved = matches.pop()
        if resolved in used:
            raise ValueError(f"duplicate candidate: {resolved}")
        used.add(resolved)
        contexts.append({**context, "subject": subject, "resolved": resolved,
                         "focus_label": label, "name_label": _label(graph, resolved)})
    return contexts


def _mention_position(graph: Graph, node: URIRef, description: str) -> int | None:
    text = normalized_text(description)
    positions = [rank[1] for label in _labels(graph, node)
                 if (rank := target_rank(node, str(label), text))[0] == 0]
    return min(positions) if positions else None


def _new_target(graph: Graph, subject: URIRef, description: str) -> tuple[URIRef | None, str]:
    neighbors = {obj for _, predicate, obj in graph.triples((subject, None, None))
                 if str(predicate) not in ID_METADATA}
    neighbors.update(node for node, predicate, _ in graph.triples((None, None, subject))
                     if str(predicate) not in ID_METADATA)
    mentioned = {node: position for node in neighbors if isinstance(node, URIRef) and node != subject
                 if (position := _mention_position(graph, node, description)) is not None}
    if not mentioned:
        return None, "no directly linked named target is mentioned in the source description"
    first = min(mentioned.values())
    targets = [node for node, position in mentioned.items() if position == first]
    if len(targets) != 1:
        return None, "ambiguous named targets share the first source mention"
    return targets[0], ""


def generate_verdicts(records: list[dict[str, Any]], sources: list[dict[str, Any]],
                      id_targets: dict[str, tuple[URIRef, URIRef]] | None = None) -> list[dict[str, str]]:
    """Build GoldVerdict-specific queries, executing them against each final graph.

    Original text joins all candidate descriptions in source order to match
    the combined group graph, preserving each description verbatim.
    The identifier identifies a question (source_entity_template). Results are
    JSON arrays of RDF terms in N3 notation, retaining languages and datatypes.
    """
    validate_records(records)
    indexed = index_sources(sources)
    rows, used_targets = [], set()
    id_targets = {} if id_targets is None else id_targets
    for record in sorted(records, key=lambda item: identifier_prefix(item["identifier"])):
        source = indexed.get(identifier_prefix(record["identifier"]).casefold())
        if source is None:
            raise ValueError(f"missing source record: {record['identifier']}")
        graph = parse_rdf(record["rdf"])
        contexts = _contexts(source, graph)
        counts = {label: sum(context["name_label"].casefold() == label for context in contexts)
                  for label in {context["name_label"].casefold() for context in contexts}}
        questions = []
        for number, context in enumerate(contexts, 1):
            prefix = f"{identifier_prefix(record['identifier'])}_{number:02d}"
            subject, label = context["subject"], context["focus_label"]
            name = candidate_name(context, context["name_label"], counts[context["name_label"].casefold()])
            definitions = [
                ("01", f"Which entities are directly linked to {name}?", entity_query(subject, label)),
                ("02", f"Which predicates directly link entities to {name}?", predicate_query(subject, label)),
            ]
            answers_by_suffix = {}
            question_id = prefix + "_03"
            omitted_reason = ""
            if question_id in id_targets:
                pair = id_targets[question_id]
                if not isinstance(pair, (tuple, list)) or len(pair) != 2:
                    raise ValueError(f"{question_id}: invalid frozen ID pair")
                id_subject, target = map(URIRef, pair)
                if id_subject not in (subject, context["resolved"]):
                    raise ValueError(f"{question_id}: frozen ID subject differs from source candidate")
                if _mention_position(graph, target, context["description"]) is None:
                    raise ValueError(f"{question_id}: frozen ID target is not mentioned in the source description; use --reset-id-targets")
                used_targets.add(question_id)
            else:
                id_subject = subject
                target, omitted_reason = _new_target(graph, context["resolved"], context["description"])
                if target is not None:
                    answers_by_suffix["03"] = expected_answers(graph, direct_id_query(id_subject, target))
                    if not answers_by_suffix["03"]:
                        target = None
                        omitted_reason = "canonical subject has no direct link through explicit identity metadata"
            if target is not None:
                definitions.append(("03", f"Is the entity {name} directly linked to {_label(graph, target)}?",
                                    direct_id_query(id_subject, target)))
            else:
                print(f"{question_id}: ID question omitted; {omitted_reason}.",
                      file=sys.stderr)
            questions.extend({"Identifier": prefix + "_" + suffix, "pergunta": text, "sparql": query,
                              "expected_answers": (answers_by_suffix[suffix] if suffix in answers_by_suffix
                                                   else expected_answers(graph, query))}
                             for suffix, text, query in definitions)
        original_text = " ".join(candidate["description"] for candidate in source["candidates"])
        for question in questions:
            if not question["expected_answers"]:
                raise ValueError(
                    f"{question['Identifier']}: query returned no answers in final RDF"
                )
            rows.append({
                "identifier": question["Identifier"],
                "text": original_text,
                "rdf": record["rdf"],
                "question": question["pergunta"],
                "sparql": question["sparql"],
                "sparql_type": QUERY_TYPES[question["Identifier"].rsplit("_", 1)[1]],
                "result": json.dumps(question["expected_answers"], ensure_ascii=False),
            })
    if used_targets != id_targets.keys():
        raise ValueError(f"Frozen ID questions missing from source records: {sorted(id_targets.keys() - used_targets)}")
    return rows


def generate_gold(input_path: Path, output_path: Path,
                  sources_path: Path = DATA_DIR / "exam_sources.json", *,
                  reset_id_targets: bool = False) -> int:
    """Validate the entire batch before atomically replacing the CSV."""
    if input_path.resolve() == output_path.resolve():
        raise ValueError("CSV output must differ from RDF input")
    if not input_path.is_file():
        raise FileNotFoundError(input_path)
    if sources_path.resolve() == output_path.resolve():
        raise ValueError("CSV output must differ from source input")
    if not sources_path.is_file():
        raise FileNotFoundError(sources_path)
    id_targets = load_id_targets(output_path) if output_path.is_file() and not reset_id_targets else None
    rows = generate_verdicts(read_json_records(input_path), read_json_records(sources_path), id_targets)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", newline="", dir=output_path.parent,
            prefix=f".{output_path.name}.", suffix=".tmp", delete=False,
        ) as handle:
            temporary = Path(handle.name)
            writer = csv.DictWriter(handle, fieldnames=FIELDS)
            writer.writeheader()
            writer.writerows(rows)
        os.replace(temporary, output_path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
    return len(rows)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path,
                        default=DATA_DIR / "adjudication/rdf/exam_rdf.json",
                        help="JSON records containing identifier and final Turtle rdf")
    parser.add_argument("--output", type=Path, default=DATA_DIR / "gold_verdict.csv")
    parser.add_argument("--sources", type=Path, default=DATA_DIR / "exam_sources.json",
                        help="Original source entities and descriptions used to select query subjects and targets")
    parser.add_argument("--reset-id-targets", action="store_true",
                        help="Explicitly select new mentioned ID targets instead of reusing the existing gold pairs")
    args = parser.parse_args(argv)
    try:
        count = generate_gold(args.input, args.output, args.sources, reset_id_targets=args.reset_id_targets)
    except (OSError, ValueError) as exc:
        print(f"Error generating GoldVerdict: {exc}", file=sys.stderr)
        return 1
    print(f"Generated {count} verdict(s) in {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
