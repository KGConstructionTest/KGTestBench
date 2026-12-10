# ExamReview

Compare a1 and a2 ratings, inspect graph overlap, and export disagreements for review.

| Notebook | Purpose |
| --- | --- |
| [Agreements.ipynb](../ExamReview/Agreements.ipynb) | Joint approvals/rejections, agreement metrics, and Jaccard overall and by Identifier. |
| [Disagreements.ipynb](../ExamReview/Disagreements.ipynb) | Different judgments, proposed corrections, graph differences, and the review CSV. |

## Run

From the repository root, with `.venv` activated:

```powershell
python -m pip install -r requirements-review.txt
python -m notebook ExamReview/Agreements.ipynb
python -m notebook ExamReview/Disagreements.ipynb
```

Run each notebook from top to bottom. They run independently and do not modify the inputs.

## Inputs and metrics

Sources: [a1-rdf.xlsx](../data/inter-rater-reliability/a1-rdf.xlsx) and [a2-rdf.xlsx](../data/inter-rater-reliability/a2-rdf.xlsx), worksheet `resultado_template_processado`. Both have 16 columns. The [review_items.json](../data/review_items.json) manifest identifies each item by group and worksheet row, retaining its legacy and current triples so ID corrections do not depend on literal triple equality.

Entity, predicate, and direction ratings are in H, J, and L; their correction suggestions are in I, K, and M. N holds semantic fidelity, O comments, and P the complete `rdf_final` graph. **Suggestions are proposals, not verified answers.** Missing source ratings remain missing.

| Metric | Meaning |
| --- | --- |
| Observed agreement | Share of complete pairs where both approve or both reject. |
| Cohen kappa / Scott pi | Chance-adjusted agreement using individual / pooled category frequencies. |
| Coverage | Share of items with both ratings present. |
| Jaccard | Shared triples / distinct triples in either graph. |
| Dice | Twice the shared count / sum of graph sizes. |

Agreement and graph overlap do not establish factual correctness. The notebooks explain the formulas and show the underlying counts.

Rating calculations retain the stored assessor judgments; graph overlap is recomputed from the current `rdf_final` graphs.

## Export disagreements

The saved [disagreements.csv](../data/disagreements.csv) contains the corrected Wikidata IDs, snake_case predicates and current assessor suggestions. Its 16 columns describe 215 cases that retain their order, disagreement criteria and manual `decision_N` fields. The pair (`identifier`, `excel_row`) identifies the original worksheet item, even when ID corrections make different triples identical. `excel_row` is the worksheet row number, counting the header as row 1.

```powershell
python ExamReview/export_disagreements.py --output data/disagreements-current.csv
```

This command creates a separate export from the current workbooks. Notebook reruns read and validate the saved `disagreements.csv` against those inputs and `review_items.json`; they do not rewrite it. Existing files are protected from overwrite by default. A fresh export starts with blank `decision_N` fields, so retain manual decisions and the existing case order when replacing a CSV used by ExamBoard; its `csv-NNNN` identifiers depend on that order.

## Tests

```powershell
python -m unittest discover -s tests -p "test_*.py" -v
```
