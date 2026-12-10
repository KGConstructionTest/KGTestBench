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

## Query generation

GoldVerdict builds its own SPARQL templates; the earlier ExamQuestions stage is unchanged. Queries are computed from the final RDF and source candidate descriptions, not loaded from `exam_questions.json`. Every query is `SELECT DISTINCT ?answer`.

| ID suffix | Type | Result |
| --- | --- | --- |
| `_01` | `entities` | Preferred neighbor labels, falling back to neighbor IRIs. |
| `_02` | `predicates` | Local predicate names in snake_case, as RDF string literals. |
| `_03` | `id` | The fixed target IRI when a direct relation is present. |

### Subject and neighborhood

The source candidate IRI takes precedence when it occurs as a subject or object in the RDF. Otherwise, an exact case-insensitive label match is accepted only when it identifies one resource. Partial regular-expression matching is not used, so `Seal` does not select `SeaLifeBase` and homonyms are not merged.

Entity and predicate queries use incoming and outgoing resource links at one hop in the original graph, excluding self-links and `rdfs:label`/`rdfs:comment` edges. Entity queries prefer an English label, then a deterministic other label, retaining its RDF language/datatype. Unlabeled IRI neighbors use their IRI; unlabeled blank nodes are omitted because their parser-generated identifiers are unstable. These queries do not expand identities.

Predicate queries return the local name after the final `/` or `#`, mechanically converting camelCase, acronyms and separators to snake_case. This changes the returned representation, not the stored RDF. Different namespaces can therefore yield the same name. No semantic equivalences are invented: `be` and `is_a`, or `has_part` and `part_of`, remain different answers.

### Identifier queries and stable targets

ID queries fix both canonical IRIs in `VALUES ?subject` and `VALUES ?answer`. They require one direct, non-annotation relation in either direction. They do not traverse multi-hop relation paths. A direct `rdf:type` relation between the canonical endpoints can count as a fact; `rdf:type` never establishes identity.

An endpoint may be represented by its canonical IRI or one explicit identity statement: `owl:sameAs`, HTTP/HTTPS `schema:sameAs`, HTTP/HTTPS `schema:identifier`, `dcterms:identifier`, or the local `kg:wikidata_id`. Identifier values must match the canonical IRI, or its exact Q-ID when the canonical IRI is a Wikidata entity. Arbitrary shared literals and chains of identity statements are not followed. Consumers must retain this explicit metadata to use it; removing literal-valued triples before execution makes literal identifiers unavailable.

On regeneration, existing `_03` pairs are read from the output CSV itself and preserved. Their subjects must still match the source candidates, their targets must still be mentioned in the individual descriptions, and the fixed relation must still be recoverable from the gold. Invalid frozen questions stop generation before replacing the CSV. No auxiliary registry is created.

For a new ID question, only directly linked named neighbors explicitly mentioned in that candidate's description are eligible. Selection uses the first mention, ignoring case and accents. A tie between different IRIs or the absence of an eligible target omits the new ID question with a diagnostic; alphabetical ordering is not a fallback. These checks establish structural and textual consistency, not the factual correctness of Wikidata assignments in the input RDF.

Candidate order defines question IDs. Reordering candidates or intentionally changing targets starts a different benchmark; use the explicit reset option:

```powershell
python GoldVerdict.py --reset-id-targets
```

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
python -m unittest discover -s tests -p test_gold_verdict.py -v
```
