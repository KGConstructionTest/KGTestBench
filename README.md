# KGTestBench

KGTestBench collects source material for knowledge-graph experiments. Given an entity name, it searches Wikidata, finds the linked Wikipedia page, and saves the page's introductory phrases together with the resolved entity metadata.

The pipeline collects source metadata, prepares RDF graphs, and generates deterministic SPARQL questions with reference answers for knowledge-graph evaluation.

## Workflow

```mermaid
flowchart LR
    A["ExamSource<br/>Collect texts"] --> B["ExamPrep<br/>Generate RDF"]
    B --> C["ExamQuestions<br/>Generate questions"]
    C --> D["Human review<br/>Evaluate and correct"]
    D --> E["ExamReview<br/>Analyze disagreements"]
    E --> F["ExamBoard<br/>Resolve disagreements and generate final RDF"]
    F --> G["GoldVerdict<br/>Generate final questions and answers"]
```

The arrows show the workflow sequence. Human reviewers use the source text and RDF graphs to record their assessments; ExamReview analyzes those workbooks. The separate export script generates a CSV of original triples and disagreement evidence for human review.

## Components

- `ExamSource.py` orchestrates input loading, Wikidata resolution, and output merging. See [docs/ExamSource.md](./docs/ExamSource.md) for the script's behavior, configuration variables, input format, output schema, and examples.
- `ExamPrep.py` extracts relations from the collected descriptions and saves grouped Turtle graphs in `data/exam_prep.json`, using snake_case for local `kg:` predicates. See [docs/ExamPrep.md](./docs/ExamPrep.md) for processing, output and usage.

- `ExamQuestions.py` generates SPARQL questions and reference answers in `data/exam_questions.json` from the prepared graphs and source metadata. Run `python ExamQuestions.py` or `python -m ExamQuestions`. See [docs/ExamQuestions.md](./docs/ExamQuestions.md) for query semantics and output.

- Human review records the two assessors' judgments, proposed corrections and final RDF in [a1-rdf.xlsx](./data/inter-rater-reliability/a1-rdf.xlsx) and [a2-rdf.xlsx](./data/inter-rater-reliability/a2-rdf.xlsx). See [docs/HumanReview.md](./docs/HumanReview.md) for the manual review fields and procedure.

- **Human review** records independent assessments and corrections in [a1-rdf.xlsx](./data/inter-rater-reliability/a1-rdf.xlsx) and [a2-rdf.xlsx](./data/inter-rater-reliability/a2-rdf.xlsx). See [docs/HumanReview.md](./docs/HumanReview.md) for the workbook fields and workflow.

- `ExamReview/` compares the two assessors' judgments and final graphs, and exports [data/disagreements.csv](./data/disagreements.csv). See [docs/ExamReview.md](./docs/ExamReview.md) for the notebooks, interpretation and usage.

- [ExamBoard/](./ExamBoard/) resolves reviewer disagreements from the current [data/disagreements.csv](./data/disagreements.csv) and generates the final RDF. See [docs/ExamBoard.md](./docs/ExamBoard.md) for the workflow, model, prompts and outputs.

- [GoldVerdict.py](./GoldVerdict.py) generates final SPARQL questions and reference answers from the ExamBoard RDF and saves [data/gold_verdict.csv](./data/gold_verdict.csv). See [docs/GoldVerdict.md](./docs/GoldVerdict.md) for inputs, query types and the CSV schema.

## Requirements

- Python 3.10 or newer
- Internet access to the Wikidata and Wikipedia APIs for source collection and to Wikidata for RDF preparation; question generation uses local inputs
- Packages listed in [requirements.txt](./requirements.txt): nltk, stopwordsiso, rdflib and python-dotenv

## Installation

From the KGTestBench directory, create a virtual environment and install the dependencies:

```powershell
cd KGTestBench
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

Copy the configuration template:

```powershell
Copy-Item .env.example .env
```

For the ExamReview notebooks and disagreement export, install the additional dependencies and run from the repository root:

```powershell
python -m pip install -r requirements-review.txt
python -m notebook ExamReview/Agreements.ipynb
python -m notebook ExamReview/Disagreements.ipynb
```

Notebook reruns preserve the saved `data/disagreements.csv`. The exporter protects existing files from overwrite by default.

## Tests

Run the local test suite from the `KGTestBench` directory:

```powershell
python -m pip install -r requirements-review.txt
python -m unittest discover -s tests -p "test_*.py" -v
```
