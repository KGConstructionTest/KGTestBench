"""History checks preserve human decisions without conflating corrected duplicates."""

import copy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import pandas as pd

from ExamReview import history


def fixture():
    saved = pd.DataFrame([
        {"identifier": "Example", "original_text": "Source", "original_triple": "old a",
         "disagreement_type_1": "Entity", "a1_decision_1": "Q1", "a2_decision_1": "name",
         "decision_1": ""},
        {"identifier": "Example", "original_text": "Source", "original_triple": "old b",
         "disagreement_type_1": "Predicate", "a1_decision_1": "beIn", "a2_decision_1": "TRUE",
         "decision_1": ""},
    ])
    items = [
        {"identifier": "Example", "excel_row": 2, "original_triple": "old a",
         "current_triple": "same corrected triple", "item_type": "relationship"},
        {"identifier": "Example", "excel_row": 3, "original_triple": "old b",
         "current_triple": "same corrected triple", "item_type": "relationship"},
        {"identifier": "Example", "excel_row": 4, "original_triple": "old label",
         "current_triple": "current label", "item_type": "label"},
    ]
    reference = {"schema_version": 1, "item_count": 3, "items": items,
                 "csv_source": {"columns": [c for c in saved if c != "decision_1"],
                                "rows": 2, "sha256": history.csv_source_fingerprint(saved)}}
    current = saved.iloc[::-1].copy().reset_index(drop=True)
    current["original_triple"] = "same corrected triple"
    current["a1_decision_1"] = ["be_in", "corrected Q2"]
    current.attrs["source_rows"] = [3, 2]
    paired = pd.DataFrame([{"Identifier": x["identifier"], "excel_row": x["excel_row"],
                            "tripla_original": x["current_triple"], "item_type": x["item_type"],
                            "_merge": "both"} for x in items])
    return saved, current, reference, paired


def current_fixture():
    _, current, reference, paired = fixture()
    current.insert(1, "excel_row", current.attrs.pop("source_rows"))
    saved = current.copy()
    saved["excel_row"] = saved["excel_row"].astype(str)
    reference["csv_source"] = {
        "columns": [column for column in saved if column != "decision_1"],
        "rows": len(saved), "sha256": history.csv_source_fingerprint(saved),
    }
    return saved, current, reference, paired


class ReviewHistoryTests(unittest.TestCase):
    def test_manual_decisions_and_order_changes_are_allowed(self):
        saved, current, reference, _ = fixture()
        saved["decision_1"] = ["accept_a2", "human prose"]
        saved = saved.iloc[::-1].reset_index(drop=True)
        mapping = history.validate_preserved_csv(saved, current, reference)
        self.assertEqual(mapping.excel_row.tolist(), [3, 2])
        self.assertEqual(mapping.original_triple.tolist(), ["old b", "old a"])

    def test_source_evidence_changes_are_rejected(self):
        saved, current, reference, _ = fixture()
        for field in ["original_text", "original_triple", "a1_decision_1", "disagreement_type_1"]:
            with self.subTest(field=field):
                changed = saved.copy()
                changed.loc[0, field] = "different source evidence"
                with self.assertRaisesRegex(ValueError, "source fields changed"):
                    history.validate_preserved_csv(changed, current, reference)

    def test_current_csv_uses_serialized_keys_and_allows_manual_decisions(self):
        saved, current, reference, _ = current_fixture()
        saved["decision_1"] = ["accept_a2", "human prose"]
        saved = saved.iloc[::-1].reset_index(drop=True)
        # The persisted column is authoritative even if inherited attrs are stale.
        current.attrs["source_rows"] = [2, 3]
        mapping = history.validate_preserved_csv(saved, current, reference)
        self.assertEqual(mapping.excel_row.tolist(), [3, 2])
        self.assertEqual(mapping.original_triple.tolist(), ["old b", "old a"])
        current["excel_row"] = current["excel_row"].astype(str)
        current.attrs.clear()
        pd.testing.assert_frame_equal(
            history.validate_preserved_csv(saved, current, reference), mapping)

    def test_current_csv_checks_payloads_even_when_snapshot_fingerprint_matches(self):
        saved, current, reference, _ = current_fixture()
        for field in ["original_text", "a1_decision_1", "a2_decision_1"]:
            with self.subTest(field=field):
                stale = saved.copy()
                stale.loc[0, field] = "stale source value"
                snapshot = copy.deepcopy(reference)
                snapshot["csv_source"]["sha256"] = history.csv_source_fingerprint(stale)
                with self.assertRaisesRegex(ValueError, "source payloads differ"):
                    history.validate_preserved_csv(stale, current, snapshot)
                changed_export = current.copy()
                changed_export.loc[0, field] = "new workbook value"
                with self.assertRaisesRegex(ValueError, "source payloads differ"):
                    history.validate_preserved_csv(saved, changed_export, reference)

    def test_current_csv_row_strings_do_not_relax_reference_or_workbook_keys(self):
        saved, current, reference, paired = current_fixture()
        for value in ["3.0", "03", "", True, 3.5]:
            with self.subTest(value=value):
                changed = saved.copy()
                changed["excel_row"] = changed["excel_row"].astype(object)
                changed.loc[0, "excel_row"] = value
                snapshot = copy.deepcopy(reference)
                snapshot["csv_source"]["sha256"] = history.csv_source_fingerprint(changed)
                with self.assertRaisesRegex(ValueError, "Invalid Excel row"):
                    history.validate_preserved_csv(changed, current, snapshot)
        duplicate = saved.copy()
        duplicate.loc[1, "excel_row"] = "3"
        snapshot = copy.deepcopy(reference)
        snapshot["csv_source"]["sha256"] = history.csv_source_fingerprint(duplicate)
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            history.validate_preserved_csv(duplicate, current, snapshot)
        changed = current.copy()
        changed.loc[0, "original_triple"] = "old b"
        with self.assertRaisesRegex(ValueError, "evidence differs from reference"):
            history.validate_preserved_csv(saved, changed, reference)
        changed_reference = copy.deepcopy(reference)
        changed_reference["items"][0]["excel_row"] = "2"
        with self.assertRaisesRegex(ValueError, "Invalid Excel row"):
            history.validate_review_items(paired, changed_reference)
        paired["excel_row"] = paired["excel_row"].astype(str)
        with self.assertRaisesRegex(ValueError, "Invalid Excel row"):
            history.validate_review_items(paired, reference)

    def test_case_type_changes_missing_cases_and_bad_provenance_are_rejected(self):
        saved, current, reference, _ = fixture()
        changed = current.copy()
        changed.loc[0, "disagreement_type_1"] = "Direction"
        with self.assertRaisesRegex(ValueError, "types changed"):
            history.validate_preserved_csv(saved, changed, reference)
        missing = current.iloc[:1].copy()
        missing.attrs["source_rows"] = [3]
        with self.assertRaisesRegex(ValueError, "missing current"):
            history.validate_preserved_csv(saved, missing, reference)
        changed = current.copy()
        changed.attrs["source_rows"] = [3, 3]
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            history.validate_preserved_csv(saved, changed, reference)

    def test_duplicate_corrected_triples_keep_distinct_item_identities(self):
        _, _, reference, paired = fixture()
        history.validate_review_items(paired, reference)
        self.assertEqual(history.legacy_keys_for_items(paired.iloc[:2], reference),
                         {("Example", "old a"), ("Example", "old b")})
        for field, value in [("tripla_original", "wrong corrected triple"),
                             ("item_type", "label"), ("_merge", "left_only")]:
            with self.subTest(field=field):
                changed = paired.copy()
                changed.loc[0, field] = value
                with self.assertRaises(ValueError):
                    history.validate_review_items(changed, reference)
        with self.assertRaisesRegex(ValueError, "Missing"):
            history.validate_review_items(paired.iloc[:2], reference)

    def test_reference_loader_rejects_ambiguous_historical_keys(self):
        _, _, reference, _ = fixture()
        with TemporaryDirectory() as directory:
            path = Path(directory) / "review_items.json"
            path.write_text(json.dumps(reference), encoding="utf-8")
            self.assertEqual(history.load_reference(path), reference)
            bad = copy.deepcopy(reference)
            bad["items"][1]["original_triple"] = "old a"
            path.write_text(json.dumps(bad), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "Duplicate"):
                history.load_reference(path)


if __name__ == "__main__":
    unittest.main()
