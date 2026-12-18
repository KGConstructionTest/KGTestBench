"""Guard CSV adjudication with complete, row-specific human review evidence."""
import copy
import csv
import io
import hashlib
from pathlib import Path
import sys
import unittest
from tempfile import TemporaryDirectory
from unittest.mock import patch

from openpyxl import Workbook

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ExamBoard import adjudicate as board, generate_rdf as rdf, review_context
from ExamReview import export_disagreements as exporter


ORIGINAL = "wd:Q1 kg:be wd:Q2 ."


def csv_case():
    stream = io.StringIO(newline="")
    writer = csv.writer(stream)
    writer.writerow(["identifier", "original_text", "original_triple", "disagreement_type_1",
                     "a1_decision_1", "a2_decision_1", "decision_1"])
    writer.writerow(["Example", "Source describes a comparison, not identity.", ORIGINAL,
                     "Entity", "TRUE", "FALSE", ""])
    return board.csv_payload(stream.getvalue().encode("utf-8"))["cases"][0]


def rated_case():
    item = csv_case()
    for evidence in item["evidence"].values():
        evidence["ratings"] = dict.fromkeys(board.CRITERIA, True)
    return item


class CompleteReviewApprovalTests(unittest.TestCase):
    def test_partial_entity_approval_does_not_approve_rejected_original(self):
        item = rated_case()
        ratings = item["evidence"]["a1"]["ratings"]
        ratings.update(predicado_correto=False, fidelidade_semantica=False)
        result = board.selected_values(item, "a1")
        self.assertEqual(result["approved_triples"], [])
        self.assertEqual(result["rdf_outcome"], "original_rejected")
        self.assertEqual(result["approved_ratings"], ratings)
        self.assertTrue(result["approved_ratings"]["entidade_correta"])

    def test_all_four_criteria_must_be_true_and_nulls_do_not_approve(self):
        item = rated_case()
        approved = board.selected_values(item, "a1")
        self.assertEqual(len(approved["approved_triples"]), 1)
        self.assertEqual(rdf.parse_triples(approved["approved_triples"]), rdf.parse_triples([ORIGINAL]))
        self.assertEqual(approved["approved_ratings"], dict.fromkeys(board.CRITERIA, True))
        for criterion in board.CRITERIA:
            for value in (False, None):
                with self.subTest(criterion=criterion, value=value):
                    changed = copy.deepcopy(item)
                    changed["evidence"]["a1"]["ratings"][criterion] = value
                    result = board.selected_values(changed, "a1")
                    self.assertEqual(result["approved_triples"], [])
                    self.assertEqual(result["rdf_outcome"], "original_rejected")
                    self.assertIs(result["approved_ratings"][criterion], value)

    def test_missing_review_context_or_criterion_fails_closed(self):
        with self.assertRaises(ValueError):
            board.selected_values(csv_case(), "a1")
        for criterion in board.CRITERIA:
            with self.subTest(criterion=criterion):
                item = rated_case()
                del item["evidence"]["a1"]["ratings"][criterion]
                with self.assertRaises(ValueError):
                    board.selected_values(item, "a1")

    def test_packet_keeps_full_ratings_and_suggestions_without_changing_evidence(self):
        item = rated_case()
        evidence = item["evidence"]["a1"]
        evidence.update(comment="Keep the comparison context.", readable_triple="A -beIn-> B",
                        suggested_entities="Entity B", suggested_predicates="kg:beIn",
                        suggested_direction="B to A")
        evidence["ratings"].update(predicado_correto=False, fidelidade_semantica=False)
        before = copy.deepcopy(item)
        packet = board.build_packet(item, board.prompt_type(item))
        alternative = packet["alternatives"]["a1"]
        self.assertEqual(alternative["ratings"], evidence["ratings"])
        self.assertEqual(alternative["decisions"], evidence["csv_decisions"])
        self.assertEqual(alternative["comment"], evidence["comment"])
        self.assertEqual(alternative["suggested_entities"], "Entity B")
        self.assertEqual(alternative["suggested_predicates"], "kg:be_in")
        self.assertEqual(alternative["suggested_direction"], "B to A")
        self.assertEqual(board.selected_values(item, "a1")["approved_triples"], [])
        self.assertEqual(item, before)

    def test_partially_rejected_original_cannot_survive_in_final_rdf(self):
        item = rated_case()
        item["evidence"]["a1"]["ratings"].update(predicado_correto=False, fidelidade_semantica=False)
        answer = {"selected": "a1", "rationale": "Selected reviewer rejects the original relation.",
                  "evidence_quotes": [], "limitations": "", "approve_correction": False,
                  "reason_by_type": {}}
        decision = board.decision(item, item["subset_ids"][0], answer)
        graphs = rdf.combine({"Example": rdf.parse_triples([ORIGINAL])},
                             {item["case_id"]: item}, [decision])
        self.assertEqual(graphs["Example"], set())


REVIEW_HEADERS = ["Identifier", "Texto_Original", "relacao_traduzida", "tripla_original",
                  *board.CRITERIA, *exporter.CORRECTION_FIELDS.values(), "observacao"]


def workbook_sources(directory, *, missing_fidelity=False):
    """Make two equal triple occurrences whose complete judgments differ."""
    paths = {}
    for side in ("a1", "a2"):
        book = Workbook()
        sheet = book.active
        sheet.title = exporter.SHEET
        sheet.append(REVIEW_HEADERS)
        for occurrence in (1, 2):
            ratings = dict.fromkeys(board.CRITERIA, True)
            ratings["entidade_correta"] = side == "a1"
            if occurrence == 1:
                ratings.update(predicado_correto=False, fidelidade_semantica=False)
            if missing_fidelity and side == "a1" and occurrence == 1:
                ratings["fidelidade_semantica"] = None
            entities = "not identified" if missing_fidelity and side == "a1" and occurrence == 1 else "Use wd:Q3"
            row = {"Identifier": "Example" if occurrence == 1 else None,
                   "Texto_Original": "Source compares A and B." if occurrence == 1 else None,
                   "relacao_traduzida": f"Occurrence {occurrence}: A -be-> B", "tripla_original": ORIGINAL,
                   **ratings, exporter.CORRECTION_FIELDS["entidade_correta"]: entities,
                   exporter.CORRECTION_FIELDS["predicado_correto"]: "kg:have",
                   exporter.CORRECTION_FIELDS["direcao_relacao_correta"]: "Keep A to B",
                   "observacao": f"{side} occurrence {occurrence}"}
            sheet.append([row.get(column) for column in REVIEW_HEADERS])
        paths[side] = directory / f"{side}.xlsx"
        book.save(paths[side])
        book.close()
    frame = exporter.build_export(paths["a1"], paths["a2"])
    return paths, frame


class WorkbookReviewContextTests(unittest.TestCase):
    def test_duplicate_triples_bind_distinct_excel_rows_and_preserve_sources(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            paths, frame = workbook_sources(root)
            self.assertEqual(len(frame), 2)
            self.assertEqual(frame.iloc[0].to_dict(), frame.iloc[1].to_dict())
            frame["decision_1"] = ["accept_a2", "accept_a1"]
            content = frame.to_csv(index=False, lineterminator="\n").encode("utf-8-sig")
            source = root / "disagreements.csv"
            source.write_bytes(content)
            before_files = {path: path.read_bytes() for path in [*paths.values(), source]}
            payload = board.csv_payload(content)
            before_payload = copy.deepcopy(payload)
            attached = review_context.attach_review_context(payload, content, paths)
            self.assertEqual(payload, before_payload)
            self.assertEqual([item["case_id"] for item in attached["cases"]], ["csv-0001", "csv-0002"])
            for side in ("a1", "a2"):
                self.assertEqual([item["evidence"][side]["excel_row"] for item in attached["cases"]], [2, 3])
                self.assertEqual([item["evidence"][side]["comment"] for item in attached["cases"]],
                                 [f"{side} occurrence 1", f"{side} occurrence 2"])
            first, second = attached["cases"]
            self.assertFalse(first["evidence"]["a1"]["ratings"]["predicado_correto"])
            self.assertTrue(second["evidence"]["a1"]["ratings"]["predicado_correto"])
            self.assertEqual(first["evidence"]["a1"]["suggested_entities"], "Use wd:Q3")
            self.assertEqual(first["evidence"]["a1"]["suggested_predicates"], "kg:have")
            self.assertEqual(first["evidence"]["a1"]["suggested_direction"], "Keep A to B")
            self.assertNotIn("suggested_rdf", first["evidence"]["a1"])
            self.assertEqual(board.selected_values(first, "a1")["approved_triples"], [])
            self.assertEqual(rdf.parse_triples(board.selected_values(second, "a1")["approved_triples"]),
                             rdf.parse_triples([ORIGINAL]))
            with patch.object(board, "INPUT_FILE", source):
                loaded, digest = board.read_input(workbooks=paths)
            self.assertEqual(loaded["cases"], attached["cases"])
            self.assertEqual(loaded["schema_version"], attached["schema_version"])
            self.assertEqual(loaded["sources"]["csv"], str(source))
            self.assertEqual(digest, hashlib.sha256(content).hexdigest())
            for path, before in before_files.items():
                self.assertEqual(path.read_bytes(), before)

    def test_changed_csv_source_or_missing_occurrence_is_rejected(self):
        with TemporaryDirectory() as directory:
            paths, frame = workbook_sources(Path(directory))
            changed = frame.copy(deep=True)
            changed.loc[0, "original_text"] = "A different source."
            wrong_triple = frame.copy(deep=True)
            wrong_triple.loc[0, "original_triple"] = "wd:Q1 kg:be wd:Q3 ."
            for label, altered in (("text", changed), ("triple", wrong_triple), ("missing row", frame.iloc[:1])):
                with self.subTest(change=label):
                    content = altered.to_csv(index=False, lineterminator="\n").encode("utf-8")
                    with self.assertRaisesRegex(ValueError, "outdated"):
                        review_context.attach_review_context(board.csv_payload(content), content, paths)

    def test_emitted_csv_with_missing_human_rating_is_not_silently_approved(self):
        with TemporaryDirectory() as directory:
            paths, frame = workbook_sources(Path(directory), missing_fidelity=True)
            self.assertEqual(len(frame), 2)
            content = frame.to_csv(index=False, lineterminator="\n").encode("utf-8")
            with self.assertRaisesRegex(ValueError, "Incomplete human-review ratings"):
                review_context.attach_review_context(board.csv_payload(content), content, paths)


if __name__ == "__main__":
    unittest.main()
