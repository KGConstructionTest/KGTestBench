"""Validate corrected review items against a preserved or current CSV.

Assessment identity is (identifier, Excel row), not the corrected triple text:
different original items can legitimately become the same corrected triple.
Legacy CSVs retain historical evidence; current CSVs must match the workbook
export. Both formats retain editable decision_N fields.
"""

from __future__ import annotations

import hashlib
import json
from numbers import Integral
from pathlib import Path
import re

import pandas as pd


_MANUAL_DECISION = re.compile(r"decision_[1-9][0-9]*\Z")
_TYPE_COLUMN = re.compile(r"disagreement_type_([1-9][0-9]*)\Z")
_TYPES = {"Entity", "Predicate", "Direction", "Semantic fidelity"}
_SOURCE_BASE = {"identifier", "original_text", "original_triple"}


def _text(value) -> str:
    return "" if pd.isna(value) else str(value)


def _row_number(value) -> int:
    if isinstance(value, bool) or not isinstance(value, Integral) or value < 2:
        raise ValueError(f"Invalid Excel row: {value!r}")
    return int(value)


def _csv_row_number(value) -> int:
    """Accept canonical digit strings from CSV without relaxing workbook keys."""
    if isinstance(value, str) and re.fullmatch(r"[1-9][0-9]*", value):
        value = int(value)
    return _row_number(value)


def _source_columns(frame: pd.DataFrame) -> list[str]:
    if not frame.columns.is_unique or any(not isinstance(c, str) for c in frame):
        raise ValueError("CSV columns must be unique strings")
    columns = [c for c in frame if not _MANUAL_DECISION.fullmatch(c)]
    if not _SOURCE_BASE <= set(columns):
        raise ValueError("Missing preserved CSV source columns")
    return columns


def csv_source_fingerprint(frame: pd.DataFrame) -> str:
    """Hash source values independently of row order, excluding only decision_N.

    Column names/order and every source value remain significant. Missing CSV
    values are represented as empty strings, matching the export/read contract.
    """
    columns = _source_columns(frame)
    rows = sorted([[_text(value) for value in values]
                   for values in frame[columns].itertuples(index=False, name=None)])
    payload = json.dumps({"columns": columns, "rows": rows}, ensure_ascii=False,
                         separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _indexes(reference: dict) -> tuple[dict, dict]:
    if not isinstance(reference, dict) or reference.get("schema_version") != 1:
        raise ValueError("Unsupported review reference schema")
    items = reference.get("items")
    if not isinstance(items, list) or not items or reference.get("item_count") != len(items):
        raise ValueError("Invalid review reference item count")
    stable, legacy = {}, {}
    required = {"identifier", "excel_row", "original_triple", "current_triple", "item_type"}
    for item in items:
        if not isinstance(item, dict) or not required <= item.keys():
            raise ValueError("Incomplete review reference item")
        if any(not isinstance(item[k], str) or not item[k].strip()
               for k in ("identifier", "original_triple", "current_triple")):
            raise ValueError("Empty review reference identity or triple")
        if item["item_type"] not in {"label", "relationship"}:
            raise ValueError("Invalid reference item type")
        key = item["identifier"], _row_number(item["excel_row"])
        old_key = item["identifier"], item["original_triple"]
        if key in stable or old_key in legacy:
            raise ValueError("Duplicate stable or historical reference key")
        stable[key], legacy[old_key] = item, item
    source = reference.get("csv_source", {})
    columns = source.get("columns")
    if (not isinstance(columns, list) or not all(isinstance(c, str) for c in columns)
            or len(set(columns)) != len(columns) or not _SOURCE_BASE <= set(columns)
            or any(_MANUAL_DECISION.fullmatch(c) for c in columns)
            or not isinstance(source.get("rows"), int)
            or not 0 <= source["rows"] <= len(items)
            or not re.fullmatch(r"[0-9a-f]{64}", str(source.get("sha256", "")))):
        raise ValueError("Invalid preserved CSV source fingerprint")
    return stable, legacy


def load_reference(path: Path | str) -> dict:
    """Read and validate the portable item/corrected-triple reference."""
    reference = json.loads(Path(path).read_text(encoding="utf-8"))
    _indexes(reference)
    return reference


def _current_items(frame: pd.DataFrame, stable: dict) -> dict:
    identifier = "Identifier" if "Identifier" in frame else "identifier"
    if identifier not in frame or "excel_row" not in frame:
        raise ValueError("Current items require identifier and excel_row")
    triples = [c for c in ("tripla_original", "tripla_original_a1", "tripla_original_a2")
               if c in frame]
    if not triples:
        raise ValueError("Current items require their corrected triple")
    found = {}
    for _, row in frame.iterrows():
        key = _text(row[identifier]), _row_number(row["excel_row"])
        if key in found or key not in stable:
            raise ValueError(f"Duplicate or unknown current item: {key}")
        item = stable[key]
        if any(_text(row[c]) != item["current_triple"] for c in triples):
            raise ValueError(f"Corrected triple differs from reference: {key}")
        if "item_type" in frame and row["item_type"] != item["item_type"]:
            raise ValueError(f"Item type differs from reference: {key}")
        if "_merge" in frame and row["_merge"] != "both":
            raise ValueError(f"Unmatched current item: {key}")
        found[key] = item
    return found


def validate_review_items(paired: pd.DataFrame, reference: dict) -> None:
    """Require full paired coverage, exact corrected triples and item strata."""
    if "item_type" not in paired:
        raise ValueError("Paired review items require item_type")
    stable, _ = _indexes(reference)
    found = _current_items(paired, stable)
    if found.keys() != stable.keys():
        raise ValueError("Missing current review items or changed reference coverage")


def legacy_keys_for_items(frame: pd.DataFrame, reference: dict) -> set[tuple[str, str]]:
    """Map any current item subset to its distinct original CSV/triple keys."""
    stable, _ = _indexes(reference)
    found = _current_items(frame, stable)
    return {(item["identifier"], item["original_triple"]) for item in found.values()}


def _signatures(frame: pd.DataFrame) -> list[tuple[str, ...]]:
    columns = sorted(((int(match[1]), c) for c in frame
                      if (match := _TYPE_COLUMN.fullmatch(c))), key=lambda item: item[0])
    if not columns or [n for n, _ in columns] != list(range(1, len(columns) + 1)):
        raise ValueError("Missing or noncontiguous disagreement type columns")
    result = []
    for values in frame[[c for _, c in columns]].itertuples(index=False, name=None):
        values = tuple(_text(value) for value in values)
        signature = tuple(value for value in values if value)
        if (any(value not in _TYPES for value in signature)
                or len(signature) != len(set(signature))
                or values[:len(signature)] != signature):
            raise ValueError("Invalid ordered disagreement type blocks")
        result.append(signature)
    return result


def validate_preserved_csv(case_table: pd.DataFrame, current_export: pd.DataFrame,
                           reference: dict) -> pd.DataFrame:
    """Validate source evidence and unchanged case types by stable item ID.

    Legacy source values retain their fingerprint. A CSV with excel_row also
    matches every current export source field, allowing only manual decision_N
    edits. Returned rows follow current_export order.
    """
    stable, legacy = _indexes(reference)
    source = reference["csv_source"]
    if (_source_columns(case_table) != source["columns"]
            or len(case_table) != source["rows"]
            or csv_source_fingerprint(case_table) != source["sha256"]):
        raise ValueError("Preserved CSV source fields changed (decision_N edits are allowed)")
    if not {"identifier", "original_triple"} <= set(current_export):
        raise ValueError("Current export requires identifier and original_triple")
    serialized_rows = "excel_row" in current_export
    source_rows = (current_export["excel_row"].tolist() if serialized_rows
                   else current_export.attrs.get("source_rows"))
    if not isinstance(source_rows, (list, tuple)) or len(source_rows) != len(current_export):
        raise ValueError("Current export requires aligned source_rows provenance")
    current_csv = "excel_row" in case_table
    if current_csv and _source_columns(current_export) != source["columns"]:
        raise ValueError("Current CSV source columns differ from export")
    saved, saved_positions, saved_payloads = {}, {}, {}
    for position, ((_, row), signature) in enumerate(zip(case_table.iterrows(), _signatures(case_table)), 2):
        if current_csv:
            key = _text(row["identifier"]), _csv_row_number(row["excel_row"])
            if key not in stable:
                raise ValueError(f"Unknown current CSV item: {key}")
            item = stable[key]
            if _text(row["original_triple"]) != item["current_triple"]:
                raise ValueError(f"Current CSV evidence differs from reference: {key}")
            saved_payloads[key] = tuple(_text(row[column]) for column in source["columns"])
        else:
            old_key = _text(row["identifier"]), _text(row["original_triple"])
            if old_key not in legacy:
                raise ValueError(f"Unknown historical CSV item: {old_key}")
            item = legacy[old_key]
            key = item["identifier"], item["excel_row"]
        if key in saved or not signature or item["item_type"] != "relationship":
            raise ValueError(f"Duplicate or invalid CSV case: {key}")
        saved[key], saved_positions[key] = signature, position
    current, current_payloads, mapping = {}, {}, []
    for (_, row), excel_row, signature in zip(current_export.iterrows(), source_rows,
                                             _signatures(current_export)):
        key = _text(row["identifier"]), (_csv_row_number(excel_row) if serialized_rows
                                        else _row_number(excel_row))
        if key in current or key not in stable:
            raise ValueError(f"Duplicate or unknown current export item: {key}")
        item = stable[key]
        if (_text(row["original_triple"]) != item["current_triple"]
                or item["item_type"] != "relationship" or not signature):
            raise ValueError(f"Current export evidence differs from reference: {key}")
        current[key] = signature
        if current_csv:
            current_payloads[key] = tuple(_text(row[column]) for column in source["columns"])
        mapping.append({"identifier": key[0], "excel_row": key[1],
                        "original_triple": item["original_triple"],
                        "current_triple": item["current_triple"], "item_type": item["item_type"],
                        "historical_csv_row": saved_positions.get(key)})
    if current.keys() != saved.keys():
        raise ValueError("Extra or missing current disagreement cases")
    # This covers every reference item, including items with no CSV case.
    if any(current.get(key, ()) != saved.get(key, ()) for key in stable):
        raise ValueError("Ordered disagreement types changed for a review item")
    if current_csv and current_payloads != saved_payloads:
        raise ValueError("Current CSV source payloads differ from export (decision_N edits are allowed)")
    return pd.DataFrame(mapping, index=current_export.index,
                        columns=["identifier", "excel_row", "original_triple", "current_triple",
                                 "item_type", "historical_csv_row"])
