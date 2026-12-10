# KGTestBench

KGTestBench collects source material for knowledge-graph experiments. Given an entity name, it searches Wikidata, finds the linked Wikipedia page, and saves the page's introductory phrases together with the resolved entity metadata.

The pipeline collects source metadata, prepares RDF graphs, and generates deterministic SPARQL questions with reference answers for knowledge-graph evaluation.

## Workflow

```mermaid
flowchart LR
    source["ExamSource<br/>Collect Wikidata entities and Wikipedia text"]
    prep["ExamPrep<br/>Extract relations and prepare RDF graphs"]
    questions["ExamQuestions<br/>Generate SPARQL questions and reference answers"]
    human["Human Review<br/>Raters a1 and a2 assess triples and propose RDF corrections"]
    review["ExamReview<br/>Analyze agreement, compare final RDFs, and inspect adjudication cases"]

    source -->|exam_sources.json| prep
    prep -->|exam_prep.json| questions
    questions -->|Generated evaluation material| human
    human -->|a1-rdf.xlsx and a2-rdf.xlsx| review
```

The arrows show the workflow sequence. Human reviewers use the source text and RDF graphs to record their assessments; ExamReview analyzes those workbooks. The separate export script generates a CSV of original triples and disagreement evidence for human review.

## Components

- `ExamSource.py` orchestrates input loading, Wikidata resolution, and output merging. See [docs/ExamSource.md](./docs/ExamSource.md) for the script's behavior, configuration variables, input format, output schema, and examples.
- 
## Requirements

- Python 3.10 or newer
- Internet access to the Wikidata and Wikipedia APIs for source collection; question generation uses local inputs
- Packages listed in [requirements.txt](./requirements.txt)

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

## Tests

Run the local test suite from the `KGTestBench` directory:

```powershell
python -m pip install -r requirements-review.txt
python -m unittest discover -s tests -p "test_*.py" -v
```