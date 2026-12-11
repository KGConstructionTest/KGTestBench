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

Sources: [a1-rdf.xlsx](../data/inter-rater-reliability/a1-rdf.xlsx) and [a2-rdf.xlsx](../data/inter-rater-reliability/a2-rdf.xlsx), worksheet `resultado_template_processado`. Both have 16 columns.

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

The saved [disagreements.csv](../data/disagreements.csv) is regenerated from the current a1/a2 workbooks, using their stored IDs, judgments, suggestions and snake_case predicates. Its 15 columns describe 215 reviewed items. Corrected triples can repeat and remain separate rows. The notebook compares the CSV source fields and row order directly with a fresh export from the workbooks, allowing manual `decision_N` values.

```powershell
python ExamReview/export_disagreements.py --overwrite
```

The exporter protects existing files by default; `--overwrite` regenerates the saved CSV and starts with blank `decision_N` fields. Preserve filled manual decisions before replacing a reviewed export. Notebook reruns read and validate the saved CSV without modifying it; keep its row order when entering manual decisions.

## Tests

```powershell
python -m unittest discover -s tests -p "test_*.py" -v
```
