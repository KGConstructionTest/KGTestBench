"""Behavioral regressions for the GoldVerdict query and central-identifier contract."""

import csv
import json
import tempfile
import unittest
from pathlib import Path

from rdflib import BNode, Graph, Literal, Namespace
from rdflib.namespace import RDF, RDFS, XSD

from GoldVerdict import (
    identifier_query,
    entity_query,
    generate_gold,
    generate_verdicts,
    predicate_query,
)


WD = Namespace("http://www.wikidata.org/entity/")
KG = Namespace("https://example.org/wikidata-description/")
MODEL = Namespace("https://example.org/model/")
SCHEMA = Namespace("http://schema.org/")
DCT = Namespace("http://purl.org/dc/terms/")
FOCUS = WD.Q9
NEIGHBOR = WD.Q2


def base_graph():
    graph = Graph()
    graph.bind("kg", KG)
    graph.add((FOCUS, RDFS.label, Literal("Source", lang="en")))
    graph.add((NEIGHBOR, RDFS.label, Literal("Neighbor", lang="en")))
    graph.add((FOCUS, KG.hasPart, NEIGHBOR))
    return graph


def source_candidate(qid="Q9", label="Source", description="Neighbor is mentioned here."):
    return {"wikidata_id": qid, "wikidata_label": label, "description": description}


def source_records(*candidates):
    return [{"identifier": "Example", "candidates": list(candidates) or [source_candidate()]}]


def records_for(graph):
    return [{"identifier": "Example", "rdf": graph.serialize(format="turtle")}]


def answers(graph, query):
    return {row[0].n3() for row in graph.query(query)}


def read_csv(path):
    with path.open(encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def identifier_results(rows):
    return {row["identifier"]: json.loads(row["result"])
            for row in rows if row["sparql_type"] == "id"}


def write_inputs(directory, graph, sources=None):
    directory = Path(directory)
    rdf_path, sources_path, output = (directory / name for name in ("rdf.json", "sources.json", "gold.csv"))
    rdf_path.write_text(json.dumps(records_for(graph)), encoding="utf-8")
    sources_path.write_text(json.dumps(sources or source_records()), encoding="utf-8")
    return rdf_path, output, sources_path


class GoldVerdictQueryTests(unittest.TestCase):
    def test_source_json_labels_define_question_names_and_focus_independently_of_rdf_labels(self):
        graph = base_graph()
        graph.set((FOCUS, RDFS.label, Literal("GraphChanged", lang="en")))
        sources = source_records()
        original = generate_verdicts(records_for(graph), sources)
        expected_questions = [
            "Which entities are directly linked to Source?",
            "Which predicates occur in direct relations involving Source?",
            "Is the Wikidata identifier Q9 of Source present in the graph?",
        ]
        self.assertEqual([row["question"] for row in original], expected_questions)
        self.assertEqual(json.loads(original[0]["result"]), [Literal("Neighbor", lang="en").n3()])
        graph.set((FOCUS, RDFS.label, Literal("Another RDF name", lang="en")))
        graph.set((NEIGHBOR, RDFS.label, Literal("Changed neighbor", lang="en")))
        changed = generate_verdicts(records_for(graph), sources)
        self.assertEqual([row["question"] for row in changed], expected_questions)
        self.assertEqual([row["sparql"] for row in changed], [row["sparql"] for row in original])
        self.assertEqual(identifier_results(changed), {"Example_01_03": [FOCUS.n3()]})
        self.assertEqual(json.loads(changed[0]["result"]), [Literal("Changed neighbor", lang="en").n3()])
        model = Graph()
        model.add((MODEL.focus, RDFS.label, Literal("Source", lang="en")))
        model.add((MODEL.focus, KG.hasPart, MODEL.neighbor))
        model.add((MODEL.neighbor, RDFS.label, Literal("Model neighbor", lang="en")))
        self.assertEqual(answers(model, original[0]["sparql"]), {Literal("Model neighbor", lang="en").n3()})
        self.assertEqual(answers(model, original[1]["sparql"]),
                         {Literal("hasPart").n3(), Literal("label").n3()})
        model.set((MODEL.focus, RDFS.label, Literal("GraphChanged", lang="en")))
        self.assertEqual(answers(model, original[0]["sparql"]), set())
        self.assertEqual(answers(model, original[1]["sparql"]), set())

    def test_invalid_or_missing_source_labels_fail_atomically_without_rdf_label_fallback(self):
        graph = base_graph()
        invalid = [("missing", None), ("empty", ""), ("whitespace", " \t\n"),
                   ("null", None), ("number", 7), ("list", ["Source"])]
        with tempfile.TemporaryDirectory() as directory:
            rdf_path, output, sources_path = write_inputs(directory, graph)
            generate_gold(rdf_path, output, sources_path)
            original_csv = output.read_bytes()
            for name, label in invalid:
                with self.subTest(label_case=name):
                    candidate = source_candidate(label=label)
                    if name == "missing":
                        candidate.pop("wikidata_label")
                    write_inputs(directory, graph, source_records(candidate))
                    rdf_before, sources_before = rdf_path.read_bytes(), sources_path.read_bytes()
                    with self.assertRaises(ValueError):
                        generate_gold(rdf_path, output, sources_path)
                    self.assertEqual(output.read_bytes(), original_csv)
                    self.assertEqual(rdf_path.read_bytes(), rdf_before)
                    self.assertEqual(sources_path.read_bytes(), sources_before)

    def test_entities_and_predicates_combine_exact_iri_with_label_homonyms(self):
        rows = generate_verdicts(records_for(base_graph()), source_records())
        model = base_graph()
        model.set((FOCUS, RDFS.label, Literal("A different model label", lang="en")))
        for node in (MODEL.first, MODEL.second):
            model.add((node, RDFS.label, Literal("Source", lang="en")))
            model.add((node, KG.wrongRelation, MODEL.decoy))
        model.add((MODEL.decoy, RDFS.label, Literal("Decoy", lang="en")))
        model.remove((MODEL.second, KG.wrongRelation, MODEL.decoy))
        model.add((MODEL.incomingDecoy, KG.wrongRelation, MODEL.second))
        model.add((MODEL.incomingDecoy, RDFS.label, Literal("Incoming homonym", lang="en")))
        self.assertEqual(answers(model, rows[0]["sparql"]), {
            Literal("Neighbor", lang="en").n3(), Literal("Decoy", lang="en").n3(),
            Literal("Incoming homonym", lang="en").n3(),
        })
        self.assertEqual(answers(model, rows[1]["sparql"]), {
            Literal("hasPart").n3(), Literal("label").n3(), Literal("wrongRelation").n3(),
        })

    def test_label_matching_is_exact_case_insensitive_and_excludes_partial_labels(self):
        model = Graph()
        model.add((MODEL.focus, RDFS.label, Literal("sOuRcE", lang="en")))
        model.add((MODEL.focus, RDFS.label, Literal("SOURCE", lang="pt")))
        model.add((MODEL.focus, KG.hasPart, NEIGHBOR))
        model.add((NEIGHBOR, RDFS.label, Literal("Neighbor", lang="en")))
        model.add((MODEL.partial, RDFS.label, Literal("Source extension", lang="en")))
        model.add((MODEL.partial, KG.wrongRelation, MODEL.decoy))
        model.add((MODEL.decoy, RDFS.label, Literal("Decoy", lang="en")))
        self.assertEqual(answers(model, entity_query(FOCUS, "Source")), {Literal("Neighbor", lang="en").n3()})
        self.assertEqual(answers(model, predicate_query(FOCUS, "Source")), {
            Literal("hasPart").n3(), Literal("label").n3(),
        })

    def test_entity_and_predicate_queries_include_both_exact_label_homonyms(self):
        model = Graph()
        for node, label, predicate in ((MODEL.first, "Source", KG.firstRelation),
                                       (MODEL.second, "SOURCE", KG.secondRelation)):
            model.add((node, RDFS.label, Literal(label, lang="en")))
            model.add((node, KG.hasPart, NEIGHBOR))
            model.add((node, predicate, NEIGHBOR))
        model.add((NEIGHBOR, RDFS.label, Literal("Neighbor", lang="en")))
        model.add((MODEL.first, KG.firstRelation, MODEL.firstNeighbor))
        model.add((MODEL.secondNeighbor, KG.secondRelation, MODEL.second))
        model.add((MODEL.firstNeighbor, RDFS.label, Literal("First neighbor", lang="en")))
        model.add((MODEL.secondNeighbor, RDFS.label, Literal("Second neighbor", lang="en")))
        self.assertEqual(answers(model, entity_query(FOCUS, "Source")), {
            Literal("Neighbor", lang="en").n3(), Literal("First neighbor", lang="en").n3(),
            Literal("Second neighbor", lang="en").n3(),
        })
        self.assertEqual(answers(model, predicate_query(FOCUS, "Source")), {
            Literal(name).n3() for name in ("hasPart", "label", "firstRelation", "secondRelation")
        })

    def test_entities_include_both_direct_directions_without_second_hop(self):
        graph = base_graph()
        graph.add((MODEL.incoming, KG.relatedTo, FOCUS))
        graph.add((MODEL.incoming, RDFS.label, Literal("Incoming", lang="en")))
        graph.add((NEIGHBOR, KG.secondHop, MODEL.remote))
        graph.add((MODEL.remote, RDFS.label, Literal("Remote", lang="en")))
        graph.add((FOCUS, KG.attribute, Literal("a literal attribute")))
        graph.add((FOCUS, RDFS.comment, MODEL.annotation))
        graph.add((MODEL.annotation, RDFS.label, Literal("Annotation", lang="en")))
        graph.add((FOCUS, RDFS.label, MODEL.resourceLabel))
        graph.add((MODEL.resourceLabel, RDFS.label, Literal("Resource label", lang="en")))
        graph.add((FOCUS, KG.selfLink, FOCUS))
        self.assertEqual(answers(graph, entity_query(FOCUS, "Source")), {
            Literal("Neighbor", lang="en").n3(), Literal("Incoming", lang="en").n3(),
            Literal("Annotation", lang="en").n3(), Literal("Resource label", lang="en").n3(),
        })

    def test_entities_return_all_labels_preserve_n3_and_fall_back_to_neighbor_iri(self):
        graph = base_graph()
        graph.add((NEIGHBOR, RDFS.label, Literal("Another neighbor", lang="en")))
        graph.add((NEIGHBOR, RDFS.label, Literal("Vizinho", lang="pt")))
        graph.add((FOCUS, KG.hasPart, MODEL.unnamed))
        graph.add((FOCUS, KG.hasPart, MODEL.numbered))
        graph.add((MODEL.numbered, RDFS.label, Literal(7, datatype=XSD.integer)))
        graph.add((FOCUS, KG.hasPart, BNode("named")))
        graph.add((BNode("named"), RDFS.label, Literal("Blank neighbor", lang="en")))
        graph.add((FOCUS, KG.hasPart, BNode("unnamed")))
        self.assertEqual(answers(graph, entity_query(FOCUS, "Source")), {
            Literal("Neighbor", lang="en").n3(), Literal("Another neighbor", lang="en").n3(),
            Literal("Vizinho", lang="pt").n3(), Literal(7, datatype=XSD.integer).n3(),
            MODEL.unnamed.n3(), Literal("Blank neighbor", lang="en").n3(),
        })

    def test_predicates_keep_exact_local_names_and_every_direct_neighbor_kind(self):
        graph = base_graph()
        graph.bind("alternate", KG)
        graph.add((FOCUS, KG.hasPart, MODEL.additional))
        graph.add((FOCUS, KG.has_part, MODEL.other))
        graph.add((FOCUS, KG.hasURL, NEIGHBOR))
        graph.add((MODEL.incoming, KG.relatedTo, FOCUS))
        graph.add((FOCUS, KG.be, NEIGHBOR))
        graph.add((FOCUS, RDFS.subClassOf, MODEL.parent))
        graph.add((FOCUS, KG.literalOnly, Literal("included")))
        graph.add((FOCUS, KG.blankNeighbor, BNode("measurement")))
        graph.add((FOCUS, RDFS.comment, Literal("A comment")))
        graph.add((FOCUS, RDFS.label, Literal("Fonte", lang="pt")))
        graph.add((FOCUS, RDF.type, MODEL.category))
        graph.add((FOCUS, KG.selfLink, FOCUS))
        graph.add((NEIGHBOR, KG.secondHop, MODEL.remote))
        expected = {Literal(name).n3() for name in (
            "hasPart", "has_part", "hasURL", "relatedTo", "be", "subClassOf",
            "literalOnly", "blankNeighbor", "comment", "label", "type", "selfLink",
        )}
        actual = [row[0].n3() for row in graph.query(predicate_query(FOCUS, "Source"))]
        self.assertEqual(set(actual), expected)
        self.assertEqual(len(actual), len(expected))

    def test_predicate_query_accepts_exact_label_when_the_central_iri_is_absent(self):
        rows = generate_verdicts(records_for(base_graph()), source_records())
        model = Graph()
        model.add((MODEL.focus, RDFS.label, Literal("Source", lang="en")))
        model.add((MODEL.focus, KG.hasPart, NEIGHBOR))
        model.add((NEIGHBOR, RDFS.label, Literal("Neighbor", lang="en")))
        self.assertEqual(answers(model, rows[0]["sparql"]), {Literal("Neighbor", lang="en").n3()})
        self.assertEqual(answers(model, rows[1]["sparql"]), {
            Literal("hasPart").n3(), Literal("label").n3(),
        })
        self.assertEqual(answers(model, predicate_query(FOCUS, "Wrong label")), set())

    def test_identifier_presence_includes_subject_object_type_and_label_positions(self):
        query = identifier_query(FOCUS)
        triples = [
            (FOCUS, KG.hasPart, NEIGHBOR),
            (MODEL.node, KG.hasPart, FOCUS),
            (FOCUS, RDF.type, MODEL.category),
            (MODEL.node, RDF.type, FOCUS),
            (FOCUS, RDFS.label, Literal("Source", lang="en")),
            (MODEL.node, RDFS.label, FOCUS),
        ]
        for triple in triples:
            with self.subTest(triple=triple):
                graph = Graph()
                graph.add(triple)
                self.assertEqual(answers(graph, query), {FOCUS.n3()})
        graph = Graph()
        for triple in triples:
            graph.add(triple)
        actual = [row[0].n3() for row in graph.query(query)]
        self.assertEqual(actual, [FOCUS.n3()])

    def test_identifier_is_not_fabricated_from_labels_literals_or_a_neighbor_id(self):
        graph = Graph()
        graph.add((MODEL.focus, RDFS.label, Literal("Source", lang="en")))
        graph.add((MODEL.focus, KG.wikidata_id, Literal("Q9")))
        graph.add((MODEL.focus, SCHEMA.identifier, Literal(str(FOCUS))))
        graph.add((MODEL.focus, DCT.identifier, Literal(str(FOCUS), datatype=XSD.anyURI)))
        graph.add((MODEL.focus, KG.hasPart, NEIGHBOR))
        graph.add((NEIGHBOR, RDFS.label, Literal("Neighbor", lang="en")))
        self.assertEqual(answers(graph, identifier_query(FOCUS)), set())
        self.assertEqual(answers(graph, identifier_query(NEIGHBOR)), {NEIGHBOR.n3()})

    def test_identifier_matching_is_exact_and_does_not_search_predicate_position(self):
        graph = Graph()
        graph.add((WD.Q90, RDFS.label, Literal("Another identifier")))
        graph.add((MODEL.node, FOCUS, Literal("Q9 occurs only as the predicate")))
        self.assertEqual(answers(graph, identifier_query(FOCUS)), set())
        self.assertEqual(answers(graph, identifier_query(WD.Q90)), {WD.Q90.n3()})

    def test_generated_identifier_is_central_not_a_named_or_ambiguous_neighbor(self):
        graph = base_graph()
        graph.add((FOCUS, KG.hasPart, WD.Q3))
        graph.add((WD.Q3, RDFS.label, Literal("Alpha", lang="en")))
        graph.add((FOCUS, KG.hasPart, WD.Q4))
        graph.add((WD.Q4, RDFS.label, Literal("Neighbor", lang="en")))
        for description in ("Neighbor before Alpha.", "Alpha before Neighbor.",
                            "No connected names are stated."):
            with self.subTest(description=description):
                rows = generate_verdicts(records_for(graph), source_records(
                    source_candidate(description=description)))
                self.assertEqual(len(rows), 3)
                row = next(row for row in rows if row["sparql_type"] == "id")
                self.assertEqual(row["identifier"], "Example_01_03")
                self.assertEqual(row["question"],
                                 "Is the Wikidata identifier Q9 of Source present in the graph?")
                self.assertEqual(json.loads(row["result"]), [FOCUS.n3()])
                self.assertEqual(answers(graph, row["sparql"]), {FOCUS.n3()})

    def test_one_two_or_three_candidates_always_have_three_queries_in_source_order(self):
        graph = base_graph()
        graph.add((WD.Q8, RDFS.label, Literal("Other source", lang="en")))
        graph.add((WD.Q8, KG.hasPart, NEIGHBOR))
        graph.add((WD.Q7, RDFS.label, Literal("Third source", lang="en")))
        graph.add((WD.Q7, KG.hasPart, NEIGHBOR))
        candidates = [source_candidate("Q8", "Other source", "Unrelated words."),
                      source_candidate(description="No connected names are stated."),
                      source_candidate("Q7", "Third source", "Arbitrary wording.")]
        for count in (1, 2, 3):
            with self.subTest(candidate_count=count):
                sources = source_records(*candidates[:count])
                before = json.dumps(sources)
                rows = generate_verdicts(records_for(graph), sources)
                self.assertEqual(len(rows), 3 * count)
                self.assertEqual([row["identifier"] for row in rows], [
                    f"Example_{number:02d}_{suffix:02d}"
                    for number in range(1, count + 1) for suffix in (1, 2, 3)
                ])
                self.assertEqual([row["sparql_type"] for row in rows],
                                 ["entities", "predicates", "id"] * count)
                self.assertEqual(identifier_results(rows), {
                    f"Example_{number:02d}_03": [WD[candidate["wikidata_id"]].n3()]
                    for number, candidate in enumerate(candidates[:count], 1)
                })
                self.assertEqual(json.dumps(sources), before)

    def test_description_neighbor_and_triple_order_changes_keep_central_identifiers(self):
        graph = base_graph()
        graph.add((WD.Q8, RDFS.label, Literal("Other source", lang="en")))
        graph.add((WD.Q4, RDFS.label, Literal("Other neighbor", lang="en")))
        graph.add((WD.Q8, KG.hasPart, WD.Q4))
        sources = source_records(source_candidate(), source_candidate(
            "Q8", "Other source", "Other neighbor is mentioned."))
        expected = {"Example_01_03": [FOCUS.n3()], "Example_02_03": [WD.Q8.n3()]}
        with tempfile.TemporaryDirectory() as directory:
            rdf_path, output, sources_path = write_inputs(directory, graph, sources)
            generate_gold(rdf_path, output, sources_path)
            self.assertEqual(identifier_results(read_csv(output)), expected)
            graph.remove((FOCUS, KG.hasPart, NEIGHBOR))
            graph.remove((WD.Q8, KG.hasPart, WD.Q4))
            graph.add((FOCUS, KG.hasPart, WD.Q3))
            graph.add((WD.Q3, RDFS.label, Literal("Replacement", lang="en")))
            graph.add((WD.Q8, KG.hasPart, WD.Q5))
            graph.add((WD.Q5, RDFS.label, Literal("Substitute", lang="en")))
            changed = source_records(source_candidate(description="Completely different words."),
                                     source_candidate("Q8", "Other source", "Unrelated wording."))
            write_inputs(directory, graph, changed)
            reversed_triples = "\n".join(reversed(graph.serialize(format="nt").splitlines()))
            rdf_path.write_text(json.dumps([{"identifier": "Example", "rdf": reversed_triples}]),
                                encoding="utf-8")
            generate_gold(rdf_path, output, sources_path)
            self.assertEqual(identifier_results(read_csv(output)), expected)
            self.assertEqual({path.name for path in Path(directory).iterdir()}, {
                "rdf.json", "sources.json", "gold.csv",
            })

    def test_current_source_ids_and_candidate_order_replace_previous_csv_identifiers(self):
        graph = base_graph()
        graph.add((WD.Q8, RDFS.label, Literal("Other source", lang="en")))
        graph.add((WD.Q8, KG.hasPart, NEIGHBOR))
        first = source_candidate()
        second = source_candidate("Q8", "Other source", "Arbitrary description.")
        with tempfile.TemporaryDirectory() as directory:
            rdf_path, output, sources_path = write_inputs(directory, graph, source_records(first))
            generate_gold(rdf_path, output, sources_path)
            self.assertEqual(identifier_results(read_csv(output)), {"Example_01_03": [FOCUS.n3()]})
            write_inputs(directory, graph, source_records(second))
            generate_gold(rdf_path, output, sources_path)
            self.assertEqual(identifier_results(read_csv(output)), {"Example_01_03": [WD.Q8.n3()]})
            for candidates in ((first, second), (second, first)):
                write_inputs(directory, graph, source_records(*candidates))
                generate_gold(rdf_path, output, sources_path)
                self.assertEqual(identifier_results(read_csv(output)), {
                    f"Example_{number:02d}_03": [WD[candidate["wikidata_id"]].n3()]
                    for number, candidate in enumerate(candidates, 1)
                })

    def test_old_csv_contents_do_not_govern_new_identifier_answers(self):
        with tempfile.TemporaryDirectory() as directory:
            rdf_path, output, sources_path = write_inputs(directory, base_graph())
            output.write_text("Old CSV contents are not an identifier source.\n", encoding="utf-8")
            self.assertEqual(generate_gold(rdf_path, output, sources_path), 3)
            self.assertEqual(identifier_results(read_csv(output)), {"Example_01_03": [FOCUS.n3()]})

    def test_missing_canonical_identifier_fails_atomically_despite_a_matching_label(self):
        graph = base_graph()
        with tempfile.TemporaryDirectory() as directory:
            rdf_path, output, sources_path = write_inputs(directory, graph)
            generate_gold(rdf_path, output, sources_path)
            original_csv = output.read_bytes()
            missing = Graph()
            for subject, predicate, obj in graph:
                missing.add((MODEL.focus if subject == FOCUS else subject, predicate,
                             MODEL.focus if obj == FOCUS else obj))
            self.assertEqual(answers(missing, entity_query(FOCUS, "Source")),
                             {Literal("Neighbor", lang="en").n3()})
            self.assertEqual(answers(missing, predicate_query(FOCUS, "Source")),
                             {Literal("hasPart").n3(), Literal("label").n3()})
            self.assertEqual(answers(missing, identifier_query(FOCUS)), set())
            write_inputs(directory, missing)
            rdf_before, sources_before = rdf_path.read_bytes(), sources_path.read_bytes()
            with self.assertRaises(ValueError):
                generate_gold(rdf_path, output, sources_path)
            self.assertEqual(output.read_bytes(), original_csv)
            self.assertEqual(rdf_path.read_bytes(), rdf_before)
            self.assertEqual(sources_path.read_bytes(), sources_before)
            self.assertEqual({path.name for path in Path(directory).iterdir()}, {
                "rdf.json", "sources.json", "gold.csv",
            })


if __name__ == "__main__":
    unittest.main()
