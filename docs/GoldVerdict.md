# GoldVerdict

[GoldVerdict.py](../GoldVerdict.py) generates [gold_verdict.csv](../data/gold_verdict.csv) using original text to select entities and golden RDF to compute answers locally with RDFLib.

## Inputs and execution

- [exam_sources.json](../data/exam_sources.json): original descriptions and candidate entities.
- [exam_rdf.json](../data/adjudication/rdf/exam_rdf.json): golden RDF graphs in Turtle, produced by [ExamBoard](./ExamBoard.md).

```powershell
python GoldVerdict.py
```

Custom paths:

```powershell
python GoldVerdict.py --input data/adjudication/rdf/exam_rdf.json --sources data/exam_sources.json --output data/gold_verdict.csv
```

## Code organization

[GoldVerdict.py](../GoldVerdict.py) is the command-line launcher. The package separates five responsibilities:

- [generator.py](../GoldVerdict/generator.py): input validation, candidate questions and CSV rows.
- [queries.py](../GoldVerdict/queries.py): SPARQL templates for the three query types.
- [selection.py](../GoldVerdict/selection.py): source labels, candidate validation and graph resolution.
- [storage.py](../GoldVerdict/storage.py): path validation and atomic CSV writing.
- [cli.py](../GoldVerdict/cli.py): arguments and execution messages.

The generation flow reads inputs, computes all rows, then writes the CSV. Small helpers handle each step; validation uses early returns or errors, without nested conditional blocks. `python GoldVerdict.py` and `python -m GoldVerdict` run the same entry point.

## Query generation

GoldVerdict builds its own SPARQL templates; the earlier ExamQuestions stage is unchanged. The `candidates` list in `exam_sources.json` defines the central entities and their order. The central IRI comes from `wikidata_id`; the central label used in queries and question names comes exclusively from `wikidata_label`. Both fields are required, and a missing or blank label stops generation instead of taking a label from the RDF. When names repeat, `wikipedia_title` or the source Q-ID qualifies the question name. Each candidate produces one entity, one predicate and one identifier question: one candidate produces three questions, two produce six. No fixed number of candidates is assumed. Queries are not loaded from `exam_questions.json`. Every query is `SELECT DISTINCT ?answer`.

| ID suffix | Type | Result |
| --- | --- | --- |
| `_01` | `entities` | All available neighbor labels, falling back to unlabeled neighbor IRIs. |
| `_02` | `predicates` | Unchanged local names of all direct predicates, as RDF string literals. |
| `_03` | `id` | The source candidate's central Wikidata IRI when it occurs in the graph. |

### Subject and neighborhood

Entity queries accept resources matching the source candidate IRI **or** its exact case-insensitive `wikidata_label`. Both alternatives contribute even when the IRI is present; no uniqueness guard excludes repeated labels. The RDF supplies the resources searched and the answers, not the central IRI or label written into the query. Substring matching is not used, so `Seal` does not select `SeaLifeBase`. Different resources sharing the same label can contribute neighbors to the same answer list.

Entity queries use incoming and outgoing links at one hop through any predicate. Only resource neighbors are returned; literal-valued attributes and self-links are excluded. Every available nonempty literal label is returned exactly as stored, retaining its language/datatype, without language preference or lexical ranking. A resource with labels in two languages can therefore produce two answer terms. Unlabeled IRI neighbors use their IRI; unlabeled blank nodes are omitted because their parser-generated identifiers are unstable. An annotation edge also contributes a neighbor if its object is a resource. These queries do not expand identities.

Predicate queries collect outgoing and incoming one-hop relations for resources matching the source candidate IRI **or** its exact case-insensitive label. Both alternatives are accepted without IRI precedence or a uniqueness guard; different resources sharing the same label can contribute predicates. Substring matching and identity expansion are not used. Predicates, self-links and neighbor types are not filtered: literal-valued properties, `rdfs:label`, `rdfs:comment` and `rdf:type` are included. The only name extraction takes the text after the final `/` or `#`, preserving its spelling and capitalization: `hasPart` and `has_part` remain distinct. Results are unique and sorted. Different namespaces can yield the same local name. The query returns no predicates when neither the candidate IRI nor its exact label is found.

### Identifier queries from source candidates

Each ID query uses exactly `http://www.wikidata.org/entity/` plus the candidate's `wikidata_id` from `exam_sources.json`. It fixes that central IRI in `VALUES ?answer` and returns it only when it appears as a subject or object in the group's RDF. The question does not depend on a second central entity, a named neighbor, a description mention or a direct relation to another Q-ID. Existing CSV answers do not select the expected identifier.

```sparql
SELECT DISTINCT ?answer WHERE {
  VALUES ?answer { <http://www.wikidata.org/entity/Q3884> }
  FILTER EXISTS {
    { ?answer ?predicate ?object }
    UNION
    { ?subject ?predicate ?answer }
  }
}
ORDER BY ?answer
```

This measures central identifier coverage. An IRI used only as the object of `rdf:type` also counts; a matching label or a literal containing a Q-ID does not. No alias resolution or factual correctness check is performed. Consumers should execute the presence query on the full RDF: removing annotations and literal-valued triples can hide a central IRI that appears only in such triples.

Candidate order defines question IDs. Changing source candidates changes the questions on the next generation. There is no frozen-target registry or reset option. A central Q-ID absent from the golden RDF stops generation before replacing the CSV.

The current reference contains **10 graphs, 20 source candidates and 60 queries**, with nonempty results. Keep the same questions when comparing evaluations across RDF changes.

## CSV columns

| Column | Content |
| --- | --- |
| `identifier` | Source, text index and query index, e.g. `Amazon_01_03`. |
| `text` | All candidate descriptions for the source group, joined in stored order with one space between descriptions. |
| `rdf` | Golden Turtle string. |
| `question` | Question in English. |
| `sparql` | Executable query. |
| `sparql_type` | `entities`, `predicates` or `id`. |
| `result` | Non-empty JSON array of unique, sorted RDF terms in N3 notation. |

The seven-column CSV includes the complete group text because its RDF combines the group's candidates. Each description is preserved verbatim, including Unicode, quotes, and newlines; only the separator space is added. The same group text is repeated for all its queries. The identifier still identifies the focal candidate. Text comes from the candidate descriptions in the source JSON, not the review workbooks or a possibly stale top-level combined description.

The CSV uses UTF-8 and standard quoting for multiline fields. Empty answers or invalid inputs stop generation and preserve the existing CSV; empty-answer errors identify the query.

## Tests

```powershell
python -m unittest discover -s tests -p "test_gold_verdict*.py" -v
```
