"""Bind CSV cases to complete human judgments from their workbook occurrences."""
from copy import deepcopy
import csv
import io
from pathlib import Path
import re

from ExamReview import export_disagreements as exporter
from ExamReview import review_helpers as review


def _relationship_rows(paths):
    frames = [review.load_review(path, exporter.SHEET, exporter.KEY,
              list(exporter.CRITERIA), allow_repeated_triples=True)[0]
              for path in paths]
    required = ['Texto_Original', 'relacao_traduzida', 'observacao',
                *exporter.CORRECTION_FIELDS.values()]
    for frame in frames:
        review.validate_columns(frame, required)
    pair_key = exporter.KEY + ['excel_row']
    paired = review.align_reviews(*frames, pair_key)
    common = review.shared_items(paired, pair_key)
    return common.loc[common.item_type == 'relationship'].sort_values(
        exporter.KEY, kind='stable')


def _read_csv(content):
    reader = csv.DictReader(io.StringIO(content.decode('utf-8-sig', errors='strict'),
                                       newline=''))
    columns = reader.fieldnames
    if not columns or len(columns) != len(set(columns)):
        raise ValueError('The disagreements CSV needs a unique, nonempty header')
    rows = list(reader)
    if any(None in row or any(value is None for value in row.values()) for row in rows):
        raise ValueError('The disagreements CSV contains a malformed row')
    return columns, rows


def _validate_csv(content, relationships):
    columns, actual = _read_csv(content)
    expected = exporter.export_rows(relationships)
    if set(columns) != set(expected.columns) or len(actual) != len(expected):
        raise ValueError('The disagreements CSV is outdated: schema or row count differs '
                         'from the source workbooks; export it again before adjudication')
    source_columns = [column for column in expected
                      if not re.fullmatch(r'decision_[1-9]\d*', column)]
    for number, (saved, current) in enumerate(zip(actual, expected.to_dict('records')), 1):
        for column in source_columns:
            if saved[column] != current[column]:
                raise ValueError(f'The disagreements CSV is outdated at row {number}, '
                                 f'column {column}; export it again before adjudication')


def _emitted_rows(relationships):
    return [row for _, row in relationships.iterrows() if exporter.row_disagreements(row)]


def _review_evidence(row, side):
    ratings = exporter.ratings(row, side)
    if any(value is None for value in ratings.values()):
        raise ValueError(f'Incomplete human-review ratings for {side}, '
                         f'Excel row {int(row["excel_row"])}')
    fields = {
        'comment': 'observacao',
        'readable_triple': 'relacao_traduzida',
        'suggested_entities': exporter.CORRECTION_FIELDS['entidade_correta'],
        'suggested_predicates': exporter.CORRECTION_FIELDS['predicado_correto'],
        'suggested_direction': exporter.CORRECTION_FIELDS['direcao_relacao_correta'],
    }
    return {'ratings': ratings, 'excel_row': int(row['excel_row']),
            **{name: exporter.text(row[f'{column}_{side}'])
               for name, column in fields.items()}}


def _attach_cases(payload, rows):
    result = deepcopy(payload)
    sources = {f'csv-{number:04d}': row for number, row in enumerate(rows, 1)}
    seen = set()
    for case in result['cases']:
        case_id = case['case_id']
        if case_id not in sources or case_id in seen:
            raise ValueError(f'CSV case cannot be linked to a unique workbook occurrence: {case_id}')
        seen.add(case_id)
        row = sources[case_id]
        if case.get('identifier') != row['Identifier']:
            raise ValueError(f'CSV case identifier does not match its workbook occurrence: {case_id}')
        for side in ('a1', 'a2'):
            case['evidence'][side].update(_review_evidence(row, side))
    return result


def attach_review_context(payload, content: bytes, workbooks: dict):
    """Return a copy enriched only after the CSV matches both current workbooks.

    CSV row order identifies cases; Excel row disambiguates repeated triples.
    Manually completed ``decision_N`` cells are never compared or changed.
    """
    paths = [Path(workbooks[side]) for side in ('a1', 'a2')]
    before = [review.file_sha256(path) for path in paths]
    try:
        relationships = _relationship_rows(paths)
        _validate_csv(content, relationships)
        return _attach_cases(payload, _emitted_rows(relationships))
    finally:
        if before != [review.file_sha256(path) for path in paths]:
            raise RuntimeError('A source workbook changed while attaching review context; run again.')
