"""Offline checks for KG naming and graph-preservation boundaries."""

import sys
import unittest
from pathlib import Path

from rdflib import Graph, Literal, Namespace, URIRef
from rdflib.namespace import RDF, RDFS, XSD

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ExamPrep.predicates import KG_NAMESPACE, normalize_kg_predicates, snake_case_predicate


KG = Namespace(KG_NAMESPACE)
EX = Namespace("https://example.org/other/")


class PredicateNameTests(unittest.TestCase):
    def test_legacy_names_acronyms_and_separators(self):
        cases = {
            "growIn": "grow_in", "be_in": "be_in", "hasURL": "has_url",
            "URLValue": "url_value", "be": "be", "IN": "in",
            "  grow--in  ": "grow_in", "has__part": "has_part",
            "version2Value": "version2_value",
        }
        for original, expected in cases.items():
            with self.subTest(original=original):
                self.assertEqual(snake_case_predicate(original), expected)
                self.assertEqual(snake_case_predicate(expected), expected)

    def test_rejects_nonlocal_or_nonascii_names(self):
        for name in ("", "___", "123", "être", "rdfs:subClassOf", str(RDFS.subClassOf), "rdf-schema#label"):
            with self.subTest(name=name), self.assertRaises(ValueError):
                snake_case_predicate(name)


class PredicateGraphTests(unittest.TestCase):
    def test_only_kg_predicate_positions_change_and_input_is_preserved(self):
        graph = Graph()
        graph.bind("custom", EX)
        text = Literal('hasURL: "François"\\path\nbeIn', lang="fr")
        count = Literal("03", datatype=XSD.integer, normalize=False)
        graph.add((KG.hasURL, KG.growIn, KG.beFrom))
        graph.add((KG.hasURL, RDFS.label, text))
        graph.add((KG.hasURL, RDFS.subClassOf, KG.beFrom))
        graph.add((KG.hasURL, RDF.type, EX.NamedClass))
        graph.add((KG.hasURL, EX.hasURL, count))
        graph.add((KG.hasURL, URIRef(KG_NAMESPACE.rstrip("/") + "Other/hasURL"), EX.item))
        original = set(graph)

        normalized = normalize_kg_predicates(graph)

        self.assertIsNot(normalized, graph)
        self.assertEqual(set(graph), original)
        expected = original - {(KG.hasURL, KG.growIn, KG.beFrom)}
        expected.add((KG.hasURL, KG.grow_in, KG.beFrom))
        self.assertEqual(set(normalized), expected)
        self.assertIn(("custom", URIRef(EX)), set(normalized.namespaces()))
        self.assertEqual(set(normalize_kg_predicates(normalized)), expected)

    def test_duplicate_canonical_edges_merge_without_losing_other_edges(self):
        graph = Graph()
        graph.add((EX.subject, KG.hasURL, EX.object))
        graph.add((EX.subject, KG.has_url, EX.object))
        graph.add((EX.subject, KG.hasURL, EX.other))
        normalized = normalize_kg_predicates(graph)
        self.assertEqual(set(normalized), {
            (EX.subject, KG.has_url, EX.object),
            (EX.subject, KG.has_url, EX.other),
        })
        self.assertEqual(len(graph), 3)

    def test_invalid_kg_name_fails_without_mutating_original(self):
        graph = Graph()
        graph.add((EX.subject, URIRef(KG_NAMESPACE + "rdf-schema#label"), Literal("Text")))
        original = set(graph)
        with self.assertRaises(ValueError):
            normalize_kg_predicates(graph)
        self.assertEqual(set(graph), original)


if __name__ == "__main__":
    unittest.main()
