"""Normalize copied Board predicate fields without changing source evidence."""

from copy import deepcopy
import re

from rdflib import Graph

from ExamPrep.predicates import KG_NAMESPACE, snake_case_predicate


PREFIXES = f"""@prefix wd: <http://www.wikidata.org/entity/> .
@prefix kg: <{KG_NAMESPACE}> .
@prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .
@prefix xsd: <http://www.w3.org/2001/XMLSchema#> .
"""
PROTECTED = r'''("""[\s\S]*?"""|\x27\x27\x27[\s\S]*?\x27\x27\x27|"(?:\\.|[^"\\])*"|\x27(?:\\.|[^\x27\\])*\x27|<[^>]*>|\#[^\r\n]*)'''
TOKENS = re.compile(PROTECTED + r'''|[;,\[\]()]|[^\s;,\[\]()<>'"]+''')


def _rdf_text(text):
    """Edit Turtle predicate token spans; retain literal/resource spelling."""
    try:
        graph = Graph().parse(data=PREFIXES + text, format="turtle")
    except Exception:
        try:
            graph = Graph().parse(data=PREFIXES + text + " .", format="turtle")
        except Exception:
            return None
    if not len(graph):
        return None
    namespaces = dict(graph.namespaces())
    state, directive, stack, edits = 0, 0, [], []
    for match in TOKENS.finditer(text):
        token = match.group(0)
        if token.startswith("#"):
            continue
        if directive:
            if directive == -1:
                if token == ".":
                    directive = 0
            else:
                directive -= 1
            continue
        if token.casefold() in {"@prefix", "@base", "prefix", "base"}:
            directive = -1 if token.startswith("@") else (2 if token.casefold() == "prefix" else 1)
            continue
        if token == ".":
            state = 0
        elif token == ";":
            state = 1
        elif token == ",":
            state = 2
        elif token in {"[", "("}:
            stack.append((1 if state == 0 else 3, token))
            state = 1 if token == "[" else 3
        elif token in {"]", ")"}:
            if stack:
                state, _ = stack.pop()
        elif state == 0:
            state = 1
        elif state == 1:
            replacement = token
            if token.startswith("<") and token.endswith(">"):
                iri = token[1:-1]
                if iri.startswith(KG_NAMESPACE):
                    replacement = "<" + KG_NAMESPACE + snake_case_predicate(iri[len(KG_NAMESPACE):]) + ">"
            elif ":" in token:
                prefix, local = token.split(":", 1)
                if str(namespaces.get(prefix)) == KG_NAMESPACE:
                    replacement = prefix + ":" + snake_case_predicate(local)
            if replacement != token:
                edits.append((match.start(), match.end(), replacement))
            state = 2
        elif state == 2:
            state = 3
    for start, end, replacement in reversed(edits):
        text = text[:start] + replacement + text[end:]
    return text


def normalize_rdf_text(text: str) -> str:
    """Normalize only own KG predicates in valid embedded Turtle text."""
    result = _rdf_text(text)
    return text if result is None else result


def normalize_predicate_text(text: str, *, allow_bare: bool = False) -> str:
    """Normalize explicit KG names/arrows in a copied correction/readable field.

    Valid Turtle uses predicate positions. In free text, quoted literals and
    external IRIs remain intact. Bare names are accepted only for predicate
    fields; judgment values TRUE/FALSE/remove are always preserved.
    """
    rdf = _rdf_text(text)
    if rdf is not None:
        return rdf
    parts = re.split(PROTECTED, text)
    for index, part in enumerate(parts):
        if index % 2:
            if allow_bare and part.startswith("<" + KG_NAMESPACE) and part.endswith(">"):
                parts[index] = "<" + KG_NAMESPACE + snake_case_predicate(part[len(KG_NAMESPACE) + 1:-1]) + ">"
            continue
        part = re.sub(r"(?<![A-Za-z0-9_:])kg:([A-Za-z_][A-Za-z0-9_]*)(?![A-Za-z0-9_#:-])",
                      lambda match: "kg:" + snake_case_predicate(match.group(1)), part)
        parts[index] = re.sub(r"-([A-Za-z_][A-Za-z0-9_]*)->",
                              lambda match: "-" + snake_case_predicate(match.group(1)) + "->", part)
    result = "".join(parts)
    bare = re.fullmatch(r"(\s*)([A-Za-z_][A-Za-z0-9_-]*)(\s*)", result)
    if allow_bare and bare and bare.group(2).casefold() not in {"true", "false", "remove"}:
        return bare.group(1) + snake_case_predicate(bare.group(2)) + bare.group(3)
    return result


def normalize_case_predicates(case: dict) -> dict:
    """Return a schema-scoped copy, keeping source_text, labels and IDs intact."""
    result = deepcopy(case)
    if isinstance(result.get("original_triple"), str):
        result["original_triple"] = normalize_rdf_text(result["original_triple"])

    def normalize_item(item):
        for key in ("turtle", "suggested_rdf"):
            if isinstance(item.get(key), str):
                item[key] = normalize_rdf_text(item[key])
        for key in ("readable", "readable_triple", "comment", "suggested_predicates", "suggested_direction"):
            if isinstance(item.get(key), str):
                item[key] = normalize_predicate_text(item[key], allow_bare=key == "suggested_predicates")
        for decision in item.get("csv_decisions", []):
            if isinstance(decision.get("decision"), str):
                decision["decision"] = normalize_predicate_text(decision["decision"], allow_bare=decision.get("type") == "Predicate")

    for field in ("evidence", "source_context"):
        for item in result.get(field, {}).values():
            normalize_item(item)
    for side in ("a1", "a2"):
        for item in result.get(f"{side}_triples", []):
            normalize_item(item)
    return result
