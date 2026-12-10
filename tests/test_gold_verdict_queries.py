"""Behavioral regressions for the GoldVerdict query and frozen-target contract."""

import csv
import json
import tempfile
import unittest
from pathlib import Path

from rdflib import Graph, Literal, Namespace
from rdflib.namespace import OWL, RDF, RDFS, XSD

from GoldVerdict import (
    direct_id_query,
    entity_query,
    generate_gold,
    generate_verdicts,
    load_id_targets,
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


def write_inputs(directory, graph, sources=None):
    directory = Path(directory)
    rdf_path, sources_path, output = (directory / name for name in ("rdf.json", "sources.json", "gold.csv"))
    rdf_path.write_text(json.dumps(records_for(graph)), encoding="utf-8")
    sources_path.write_text(json.dumps(sources or source_records()), encoding="utf-8")
    return rdf_path, output, sources_path


class GoldVerdictQueryTests(unittest.TestCase):
    def test_exact_focal_iri_wins_over_ambiguous_model_labels(self):
        rows = generate_verdicts(records_for(base_graph()), source_records())
        model = base_graph()
        model.set((FOCUS, RDFS.label, Literal("A different model label", lang="en")))
        for node in (MODEL.first, MODEL.second):
            model.add((node, RDFS.label, Literal("Source", lang="en")))
            model.add((node, KG.wrongRelation, MODEL.decoy))
        model.add((MODEL.decoy, RDFS.label, Literal("Decoy", lang="en")))
        self.assertEqual(answers(model, rows[0]["sparql"]), {Literal("Neighbor", lang="en").n3()})
        self.assertEqual(answers(model, rows[1]["sparql"]), {Literal("has_part").n3()})

    def test_label_fallback_is_exact_case_insensitive_and_counts_resources(self):
        model = Graph()
        model.add((MODEL.focus, RDFS.label, Literal("sOuRcE", lang="en")))
        model.add((MODEL.focus, RDFS.label, Literal("SOURCE", lang="pt")))
        model.add((MODEL.focus, KG.hasPart, NEIGHBOR))
        model.add((NEIGHBOR, RDFS.label, Literal("Neighbor", lang="en")))
        model.add((MODEL.partial, RDFS.label, Literal("Source extension", lang="en")))
        model.add((MODEL.partial, KG.wrongRelation, MODEL.decoy))
        model.add((MODEL.decoy, RDFS.label, Literal("Decoy", lang="en")))
        self.assertEqual(answers(model, entity_query(FOCUS, "Source")), {Literal("Neighbor", lang="en").n3()})
        self.assertEqual(answers(model, predicate_query(FOCUS, "Source")), {Literal("has_part").n3()})

    def test_ambiguous_label_fallback_does_not_mix_homonyms(self):
        model = Graph()
        for node, label in ((MODEL.first, "Source"), (MODEL.second, "SOURCE")):
            model.add((node, RDFS.label, Literal(label, lang="en")))
            model.add((node, KG.hasPart, NEIGHBOR))
        model.add((NEIGHBOR, RDFS.label, Literal("Neighbor", lang="en")))
        self.assertEqual(answers(model, entity_query(FOCUS, "Source")), set())
        self.assertEqual(answers(model, predicate_query(FOCUS, "Source")), set())

    def test_entities_include_both_direct_directions_without_second_hop(self):
        graph = base_graph()
        graph.add((MODEL.incoming, KG.relatedTo, FOCUS))
        graph.add((MODEL.incoming, RDFS.label, Literal("Incoming", lang="en")))
        graph.add((NEIGHBOR, KG.secondHop, MODEL.remote))
        graph.add((MODEL.remote, RDFS.label, Literal("Remote", lang="en")))
        graph.add((FOCUS, KG.attribute, Literal("a literal attribute")))
        graph.add((FOCUS, RDFS.comment, MODEL.annotation))
        graph.add((MODEL.annotation, RDFS.label, Literal("Annotation", lang="en")))
        self.assertEqual(answers(graph, entity_query(FOCUS, "Source")), {
            Literal("Neighbor", lang="en").n3(), Literal("Incoming", lang="en").n3(),
        })

    def test_entities_prefer_english_preserve_n3_and_fall_back_to_neighbor_iri(self):
        graph = base_graph()
        graph.add((NEIGHBOR, RDFS.label, Literal("Vizinho", lang="pt")))
        graph.add((FOCUS, KG.hasPart, MODEL.unnamed))
        graph.add((FOCUS, KG.hasPart, MODEL.numbered))
        graph.add((MODEL.numbered, RDFS.label, Literal(7, datatype=XSD.integer)))
        self.assertEqual(answers(graph, entity_query(FOCUS, "Source")), {
            Literal("Neighbor", lang="en").n3(), MODEL.unnamed.n3(),
            Literal(7, datatype=XSD.integer).n3(),
        })

    def test_predicates_are_direct_resource_links_with_local_snake_case_names(self):
        graph = base_graph()
        graph.bind("alternate", KG)
        graph.add((FOCUS, KG.has_part, MODEL.other))
        graph.add((FOCUS, KG.hasURL, NEIGHBOR))
        graph.add((MODEL.incoming, KG.relatedTo, FOCUS))
        graph.add((FOCUS, KG.be, NEIGHBOR))
        graph.add((FOCUS, RDFS.subClassOf, MODEL.parent))
        graph.add((FOCUS, KG.literalOnly, Literal("excluded")))
        graph.add((FOCUS, RDFS.comment, MODEL.comment))
        graph.add((NEIGHBOR, KG.secondHop, MODEL.remote))
        self.assertEqual(answers(graph, predicate_query(FOCUS, "Source")), {
            Literal(name).n3() for name in ("has_part", "has_url", "related_to", "be", "sub_class_of")
        })

    def test_id_requires_a_direct_non_annotation_edge_in_either_direction(self):
        query = direct_id_query(FOCUS, NEIGHBOR)
        incoming = Graph()
        incoming.add((NEIGHBOR, KG.hasPart, FOCUS))
        self.assertEqual(answers(incoming, query), {NEIGHBOR.n3()})
        type_link = Graph()
        type_link.add((FOCUS, RDF.type, NEIGHBOR))
        self.assertEqual(answers(type_link, query), {NEIGHBOR.n3()})
        path = Graph()
        path.add((FOCUS, KG.firstHop, MODEL.middle))
        path.add((MODEL.middle, KG.secondHop, NEIGHBOR))
        self.assertEqual(answers(path, query), set())
        for predicate in (RDFS.label, RDFS.comment):
            with self.subTest(annotation=predicate):
                annotation = Graph()
                annotation.add((FOCUS, predicate, NEIGHBOR))
                self.assertEqual(answers(annotation, query), set())

    def test_id_accepts_explicit_identity_metadata_and_returns_canonical_target(self):
        query = direct_id_query(FOCUS, NEIGHBOR)
        for predicate, literal_id in ((OWL.sameAs, False), (SCHEMA.sameAs, False),
                                      (SCHEMA.identifier, True), (DCT.identifier, True),
                                      (KG.wikidata_id, True)):
            with self.subTest(identity_predicate=predicate):
                model = Graph()
                model.add((MODEL.focus, predicate, Literal("Q9") if literal_id else FOCUS))
                model.add((MODEL.neighbor, predicate, Literal("Q2") if literal_id else NEIGHBOR))
                model.add((MODEL.focus, KG.hasPart, MODEL.neighbor))
                self.assertEqual(answers(model, query), {NEIGHBOR.n3()})
        reversed_same_as = Graph()
        reversed_same_as.add((FOCUS, OWL.sameAs, MODEL.focus))
        reversed_same_as.add((NEIGHBOR, OWL.sameAs, MODEL.neighbor))
        reversed_same_as.add((MODEL.neighbor, KG.hasPart, MODEL.focus))
        self.assertEqual(answers(reversed_same_as, query), {NEIGHBOR.n3()})

    def test_rdf_type_does_not_make_instances_identity_aliases(self):
        query = direct_id_query(FOCUS, NEIGHBOR)
        for replace_subject, replace_target in ((True, True), (True, False), (False, True)):
            with self.subTest(subject_alias=replace_subject, target_alias=replace_target):
                graph = Graph()
                subject = MODEL.focus if replace_subject else FOCUS
                target = MODEL.neighbor if replace_target else NEIGHBOR
                if replace_subject:
                    graph.add((subject, RDF.type, FOCUS))
                if replace_target:
                    graph.add((target, RDF.type, NEIGHBOR))
                graph.add((subject, KG.hasPart, target))
                self.assertEqual(answers(graph, query), set())

    def test_shared_literal_same_as_values_do_not_bridge_resource_identities(self):
        graph = Graph()
        shared = Literal("shared")
        graph.add((FOCUS, OWL.sameAs, shared))
        graph.add((MODEL.focus, OWL.sameAs, shared))
        graph.add((MODEL.focus, KG.has_part, MODEL.neighbor))
        graph.add((MODEL.neighbor, OWL.sameAs, NEIGHBOR))
        self.assertEqual(answers(graph, direct_id_query(FOCUS, NEIGHBOR)), set())

    def test_initial_target_is_named_in_source_text_not_alphabetically_selected(self):
        graph = base_graph()
        graph.add((FOCUS, KG.hasPart, WD.Q3))
        graph.add((WD.Q3, RDFS.label, Literal("Alpha", lang="en")))
        rows = generate_verdicts(records_for(graph), source_records(
            source_candidate(description="Neighbor appears before Alpha.")))
        id_row = next(row for row in rows if row["sparql_type"] == "id")
        self.assertEqual(id_row["identifier"], "Example_01_03")
        self.assertEqual(json.loads(id_row["result"]), [NEIGHBOR.n3()])
        self.assertEqual(answers(graph, id_row["sparql"]), {NEIGHBOR.n3()})
        explicit = generate_verdicts(records_for(graph), source_records(
            source_candidate(description="Neighbor appears before Alpha.")),
            id_targets={"Example_01_03": (FOCUS, WD.Q3)})
        explicit_id = next(row for row in explicit if row["sparql_type"] == "id")
        self.assertEqual(json.loads(explicit_id["result"]), [WD.Q3.n3()])
        graph.add((FOCUS, KG.hasPart, WD.Q4))
        graph.add((WD.Q4, RDFS.label, Literal("Neighbor", lang="en")))
        ambiguous = generate_verdicts(records_for(graph), source_records())
        self.assertEqual([row["sparql_type"] for row in ambiguous], ["entities", "predicates"])

    def test_unmentioned_target_produces_two_types_without_borrowing_other_description(self):
        graph = base_graph()
        graph.add((WD.Q8, RDFS.label, Literal("Other source", lang="en")))
        graph.add((WD.Q8, KG.hasPart, NEIGHBOR))
        rows = generate_verdicts(records_for(graph), source_records(
            source_candidate(description="No linked names are stated."),
            source_candidate("Q8", "Other source", "Neighbor is named only for this source.")))
        first = [row for row in rows if row["identifier"].startswith("Example_01_")]
        self.assertEqual([row["sparql_type"] for row in first], ["entities", "predicates"])
        self.assertEqual({row["identifier"] for row in first}, {"Example_01_01", "Example_01_02"})
        self.assertIn("Example_02_03", {row["identifier"] for row in rows})

    def test_existing_id_pairs_survive_mention_order_triple_order_and_new_neighbors(self):
        graph = base_graph()
        graph.add((WD.Q8, RDFS.label, Literal("Other source", lang="en")))
        graph.add((WD.Q4, RDFS.label, Literal("Other neighbor", lang="en")))
        graph.add((WD.Q8, KG.hasPart, WD.Q4))
        sources = source_records(source_candidate(), source_candidate(
            "Q8", "Other source", "Other neighbor is mentioned."))
        with tempfile.TemporaryDirectory() as directory:
            rdf_path, output, sources_path = write_inputs(directory, graph, sources)
            generate_gold(rdf_path, output, sources_path)
            original_pairs = load_id_targets(output)
            self.assertEqual(original_pairs, {
                "Example_01_03": (FOCUS, NEIGHBOR), "Example_02_03": (WD.Q8, WD.Q4),
            })
            graph.add((FOCUS, KG.hasPart, WD.Q3))
            graph.add((WD.Q3, RDFS.label, Literal("Replacement", lang="en")))
            graph.add((WD.Q8, KG.hasPart, WD.Q5))
            graph.add((WD.Q5, RDFS.label, Literal("Substitute", lang="en")))
            changed_sources = source_records(
                source_candidate(description="Replacement is now mentioned before Neighbor."),
                source_candidate("Q8", "Other source", "Substitute is now mentioned before Other neighbor."))
            write_inputs(directory, graph, changed_sources)
            reversed_triples = "\n".join(reversed(graph.serialize(format="nt").splitlines()))
            rdf_path.write_text(json.dumps([{"identifier": "Example", "rdf": reversed_triples}]),
                                encoding="utf-8")
            generate_gold(rdf_path, output, sources_path)
            self.assertEqual(load_id_targets(output), original_pairs)
            for row in read_csv(output):
                if row["sparql_type"] == "id":
                    expected = original_pairs[row["identifier"]][1]
                    self.assertEqual(json.loads(row["result"]), [expected.n3()])
            self.assertEqual({path.name for path in Path(directory).iterdir()}, {
                "rdf.json", "sources.json", "gold.csv",
            })

    def test_swapped_candidates_and_removed_frozen_pairs_fail_atomically(self):
        graph = base_graph()
        graph.add((WD.Q8, RDFS.label, Literal("Other source", lang="en")))
        graph.add((WD.Q4, RDFS.label, Literal("Other neighbor", lang="en")))
        graph.add((WD.Q8, KG.hasPart, WD.Q4))
        candidates = [source_candidate(), source_candidate(
            "Q8", "Other source", "Other neighbor is mentioned.")]
        with tempfile.TemporaryDirectory() as directory:
            rdf_path, output, sources_path = write_inputs(directory, graph, source_records(*candidates))
            generate_gold(rdf_path, output, sources_path)
            original_csv = output.read_bytes()
            unmentioned = [source_candidate(description="No resource is named here."), candidates[1]]
            write_inputs(directory, graph, source_records(*unmentioned))
            with self.assertRaises(ValueError):
                generate_gold(rdf_path, output, sources_path)
            self.assertEqual(output.read_bytes(), original_csv)
            write_inputs(directory, graph, source_records(*reversed(candidates)))
            with self.assertRaises(ValueError):
                generate_gold(rdf_path, output, sources_path)
            self.assertEqual(output.read_bytes(), original_csv)
            graph.remove((FOCUS, KG.hasPart, NEIGHBOR))
            graph.add((FOCUS, KG.hasPart, WD.Q3))
            graph.add((WD.Q3, RDFS.label, Literal("Replacement", lang="en")))
            candidates[0] = source_candidate(description="Replacement is now the mentioned neighbor.")
            write_inputs(directory, graph, source_records(*candidates))
            rdf_before, sources_before = rdf_path.read_bytes(), sources_path.read_bytes()
            with self.assertRaises(ValueError):
                generate_gold(rdf_path, output, sources_path)
            self.assertEqual(output.read_bytes(), original_csv)
            self.assertEqual(rdf_path.read_bytes(), rdf_before)
            self.assertEqual(sources_path.read_bytes(), sources_before)

    def test_reset_id_targets_explicitly_selects_a_new_mentioned_neighbor(self):
        graph = base_graph()
        with tempfile.TemporaryDirectory() as directory:
            rdf_path, output, sources_path = write_inputs(directory, graph)
            generate_gold(rdf_path, output, sources_path)
            graph.add((FOCUS, KG.hasPart, WD.Q3))
            graph.add((WD.Q3, RDFS.label, Literal("Replacement", lang="en")))
            write_inputs(directory, graph, source_records(source_candidate(
                description="Replacement is now mentioned before Neighbor.")))
            generate_gold(rdf_path, output, sources_path)
            self.assertEqual(load_id_targets(output)["Example_01_03"], (FOCUS, NEIGHBOR))
            generate_gold(rdf_path, output, sources_path, reset_id_targets=True)
            self.assertEqual(load_id_targets(output)["Example_01_03"], (FOCUS, WD.Q3))


if __name__ == "__main__":
    unittest.main()
