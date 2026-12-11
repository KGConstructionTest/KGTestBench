# Human review

Human reviewers independently assess the source text and RDF triples after ExamQuestions. They record judgments, correction suggestions and the complete reviewed RDF in one workbook per reviewer.

## Inputs and workbooks

The preceding stages provide [source descriptions](../data/exam_sources.json), [prepared RDF](../data/exam_prep.json), and [questions and reference answers](../data/exam_questions.json).

The completed reviews are stored in:

- [a1-rdf.xlsx](../data/inter-rater-reliability/a1-rdf.xlsx)
- [a2-rdf.xlsx](../data/inter-rater-reliability/a2-rdf.xlsx)

Open the worksheet `resultado_template_processado` in a spreadsheet editor. The workbooks retain their original review content and layout.

## Review fields

Each item is identified by `Identifier` and `tripla_original`. The sheet includes the source text, original RDF and supporting text for the reviewed relation.

Column G records label correctness. Entity, predicate and direction judgments are in H, J and L, with correction suggestions in I, K and M. Column N records semantic fidelity, O contains comments, and P contains the complete `rdf_final` graph for each group. Suggestions remain reviewer proposals.

The completed workbooks feed ExamReview, which analyzes agreement and disagreement. ExamBoard uses their final RDF graphs when resolving those disagreements.
