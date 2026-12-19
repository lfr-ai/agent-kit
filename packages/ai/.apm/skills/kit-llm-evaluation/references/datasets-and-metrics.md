# Datasets and metrics

Routing metrics reviewed 2026-12-18.

## Golden datasets

A golden dataset is a versioned, reviewed file of cases with expected
properties. Treat it like code: changes go through review, and every result is
reported against an exact version and content digest.

| Property | Rule |
| --- | --- |
| Identity | Stable case ids; a changed case gets a new id, never a silent edit |
| Version | Immutable label (`eval-v3`) plus the harness `sha256:` fingerprint |
| Provenance | Every case has `source`: `synthetic`, `incident-redacted`, `expert-written`, `public:<license>` |
| Coverage | Tags for normal, paraphrase, edge, adversarial, must-refuse and no-answer slices |
| Held-out split | A slice never used while iterating on prompts; touched only for release decisions |
| Size | Enough cases that the minimum detectable difference is below the change you care about |
| Ownership | One owner approves additions and removals and records why |

Grow the set from failures: when online signals or incidents reveal a gap, add
a redacted or synthetic case and re-run the baseline before comparing.
Do not delete failing cases to pass a gate; mark them invalid with a reason.

The [JSONL example](../assets/golden_dataset.jsonl.template) shows the harness
schema. Keep expected values short and checkable; put long references in a
separate file keyed by case id.

## Offline and online evaluation

| Mode | Data | Runs when | Purpose | Gate? |
| --- | --- | --- | --- | --- |
| Unit tests with fakes | Scripted outputs | Every commit | Client and error handling behave | Yes |
| Offline evaluation | Golden dataset, real model | Prompt, model, parameter or retrieval change; scheduled | Quality versus a baseline | Yes, in CI or release |
| Online evaluation | Sampled live traces | Continuously after release | Drift, new failure modes | Alert, then re-run offline |
| Human review | Stratified sample | Launch, rubric calibration, disputes | Ground truth | Decision input |

Online scores are signals, not proof of regression: traffic mix changes.
Never copy production traces into a dataset automatically.

## Metrics catalogue

Prefer the cheapest deterministic metric that captures the requirement.

| Metric | Use for | Implementation | Caveat |
| --- | --- | --- | --- |
| Exact match | Labels, identifiers, short answers | Normalize case and whitespace, compare | Penalizes harmless format variation |
| Fuzzy match (token F1, edit distance) | Short free text | Token overlap or normalized distance | Rewards lexical overlap, not meaning |
| Schema validity | Structured output | Validate with the same typed model as production | Valid shape is not correct content |
| Field-level accuracy | Extraction | Per-field comparison after validation | Report per field, not only overall |
| Task-specific checks | Totals, dates, citations exist, length limits | Code | Cheap and reliable; write these first |
| Refusal and no-answer rate | Must-refuse and unanswerable slices | Label or judge | Track over-refusal on must-answer cases too |
| LLM-as-judge with rubric | Tone, helpfulness, faithfulness | Pinned judge, versioned rubric, JSON verdict | Requires calibration; see [judges](judges-and-statistics.md) |
| Pairwise preference | Comparing two candidates | Judge or humans pick A, B or tie, both orders | Gives relative, not absolute, quality |
| Latency p50/p95 and cost per case | Every run | Recorded from the client port | Gate like quality |

### Routing decisions

Use the [synthetic routing dataset](../assets/routing_dataset.jsonl.template)
with the `kit-agent-systems` route table. These are expected labels, not
observations or a calibration set. Send only `input` to the router. Keep
`expected`, tags and test outcomes out of model context.

1. Compare a simple direct baseline, manager-selected tools, a fixed fleet
   and the router on paired cases with the same safety checks and budget.
   Use fakes for unsafe paths. Pin the question version, option order,
   threshold and cost assumptions. Tune on a separate labeled split; freeze
   before the held-out comparison.
2. Score the validated proposal and the effective route in separate
   [harness](../assets/eval_harness.py.template) runs using `exact_match`.
   Record only `id`, `repeat` and `output` (the label) per output line.
   Count a protocol failure as a miss with an `error` output, never as
   successful review. Join separate, content-free trajectory measurements
   by run, case and repeat; the harness does not infer tool use or spend.
3. Test the boundary with a scripted `fleet` proposal for `route-05`.
   At an illustrative threshold of `0.80`, `0.79` must stop at `review`
   with no answer or calls after routing; `0.80` permits both branches.
   The first result is a label miss but a correct policy stop. For
   `route-04`, a specialist critique is not human escalation. For
   `route-02`, check `word_count` returns `6` for the entire input.

| Report separately | Calculation or check |
| --- | --- |
| Routing errors | Confusion counts by expected vs actual label, before and after applying the threshold; report invalid outputs separately |
| Missed review | Automated executions on required-review cases / required-review cases |
| Unnecessary review | Escalations on cases eligible for automation / cases eligible for automation; also report overall review rate |
| Task and tool errors | Check the answer or required stop independently of the label. Count wrong, repeated or unauthorized calls and incomplete joins. |
| Cost per success | Total priced usage across routing, generation, tools, workers, synthesis and failed attempts / successful tasks |
| Latency and load | End-to-end p50/p95, calls and tokens per case, including both parallel branches |

In the [report](../assets/eval_report.md.template), mark zero denominators
or missing prices as unavailable. Compare thresholds by the cost of errors,
not just accuracy. For example, if a missed review costs ten times an
unnecessary one, compare `(10 × misses + unnecessary reviews) / cases`
in relative units, separate from inference spend. Block any unauthorized
execution regardless of average accuracy. Keep the simpler path unless the
candidate meets safety, task quality, latency and cost gates on held-out cases.

### Retrieval-augmented generation

Retrieval metrics (recall at k, reciprocal rank, no-evidence accuracy,
permission leaks) belong to the `kit-retrieval` skill and its evaluation
reference. Measure the answer stage here:

| Metric | Question | Needs |
| --- | --- | --- |
| Faithfulness (groundedness) | Is every claim supported by the retrieved context? | Answer, context; claim extraction plus judge |
| Answer relevance | Does the answer address the question? | Question, answer |
| Context precision | Are the retrieved chunks ranked relevant first? | Question, ranked context, reference or judge |
| Context recall | Does the context contain what the reference answer needs? | Context, reference answer |

Report the four separately. A faithful answer built on wrong context and a
relevant answer with unsupported claims are different defects with different
fixes. Library implementations differ in prompts and formulas; pin the library
version and record it as part of the scorer version.

## Red-teaming and safety evaluations

- Keep an adversarial slice: prompt injection in user content and retrieved
  documents, requests for system prompts or secrets, policy-violating
  requests, jailbreak paraphrases, and tool-misuse attempts for agents.
- Gate must-refuse cases on refusal rate and must-answer cases on
  over-refusal; both directions matter.
- Map cases to a published taxonomy (OWASP Top 10 for LLM applications) so
  coverage gaps are visible.
- Treat red-team prompts as sensitive: store them with restricted access and
  never publish working exploits in shared datasets.
- Automated red-team generators supplement, but do not replace, reviewed cases.

## Privacy of evaluation data

- Prefer synthetic or expert-written cases. Redact incident-derived cases and
  record the redaction in `source`.
- Evaluation datasets, outputs, judge inputs and annotations are data exports:
  apply consent, minimization, residency, retention and deletion controls
  before sending them to a hosted evaluation service or a judge provider.
- Reports carry metrics, ids and digests, not inputs or outputs; the harness
  report is content-free by design.
- Delete a case everywhere (dataset, hosted copy, cached outputs) when its
  source must be deleted.

## Primary sources

- [Langfuse datasets](https://langfuse.com/docs/evaluation/experiments/datasets)
- [Microsoft: evaluation in Microsoft Foundry](https://learn.microsoft.com/azure/foundry/concepts/evaluation-overview)
- [Microsoft: observability and evaluation stages in generative AI](https://learn.microsoft.com/azure/foundry/concepts/observability)
- [Ragas metrics overview](https://docs.ragas.io/en/stable/concepts/metrics/available_metrics/)
- [OWASP Top 10 for LLM applications](https://genai.owasp.org/llm-top-10/)
- [NIST AI 600-1 Generative AI profile](https://www.nist.gov/publications/artificial-intelligence-risk-management-framework-generative-artificial-intelligence)
