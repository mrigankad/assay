# How the claim check works, and how well

Every sentence of an answer is compared with the passage it cites. Two readers do it, one after the other.

## First reader: fixed rules, no model call

`backend/src/orchestrator/claims.py` and `quantities.py`. It takes milliseconds and never costs a token.

Counting shared words is not enough. "Adjustments shall be capped" and "adjustments shall not be capped" share almost every word. So each sentence is compared with the *line* it matches best, and the rules look for the ways an answer goes wrong while still sounding right:

| What went wrong | Example |
|---|---|
| A figure that is not in the source | 30 days, where the source says 45 |
| The opposite | capped / not capped, rose / fell |
| The right figure for the wrong year, unit or currency | FY26's dividend given for FY25 |
| Stronger than the source | "will open", where the source says "may open" |

Figures are read as values, so 1,250 thousand and 1.25 million are the same. A figure worked out from two others (a difference, a sum, a percentage change, growth along a table row) is recognised as worked out.

The rules only speak when a line is plainly the same statement. Everything looser goes to the second reader.

## Second reader: a model with one narrow job

`second_reader.py`. It sees a sentence and its passages, a few at a time, and answers one thing: how strongly does the source support this, and what would the sentence have to say to be true. It does not see the question or the rest of the answer. When the source says something else or says it more weakly, it proposes the corrected wording. When the two readers disagree, the sentence is shown as *worth a look*.

Set `ASSAY_MODEL_VERIFIER` to a model from another maker than the writer's. `SECOND_READER=false` turns it off.

## Measurements

[RAGTruth](https://github.com/ParticleMedia/RAGTruth) (MIT licence): real model answers in which people marked the words the source does not support. Question answering and summary tasks, scored per sentence.

**First reader, whole test split**

| | Wrong sentences caught | Right sentences flagged |
|---|---|---|
| Before (word overlap and figures) | 20.0% | 6.8% |
| Now | 19.9% | 2.6% |

Same catch, well under half the false alarms.

**With the second reader, on a sample held out from tuning**

| Second reader | Wrong sentences caught | Right sentences flagged |
|---|---|---|
| Claude Haiku | 72% | 16% |
| Claude Sonnet | 65% | 14% |

So about three in ten wrong sentences still get through, and about one right sentence in seven is marked. A green line means *nothing wrong was found*. It is not proof.

To test your own models, open **Tests** in the app or run `python scripts/run_eval.py --dataset ../evals/datasets/sample.json --answer` from `backend/`. The sample set is small and was written alongside the code: use it to spot a broken setup, not as a score.

## Finding the right page

[FinanceBench](https://github.com/patronus-ai/financebench): 48 questions over 12 company filings. Was the right page among the eight passages read?

| | One filing at a time | All 12 filings together |
|---|---|---|
| Plain keyword search | 48% | 31% |
| Careful reading (Claude Haiku) | 100% | 90% |

Careful reading lets the model try searches in the documents' own words, look at a list of what came back, and pick the pages. It took 11 to 14 seconds a question. These figures measure page finding, not whether the answer was right. Neither data set is part of this repository.

## Papers that shaped this

- [ForceBench](https://arxiv.org/abs/2605.28044): answers often overstate their sources, and word overlap or a general "is this faithful?" prompt misses many of them. Hence the *stronger than the source* state and the narrow prompt.
- [PaperTrail](https://arxiv.org/abs/2602.21045): checks people have to work at get ignored. Hence quiet marks, notes only where something is wrong, and a one-click correction.
- [On citation size](https://arxiv.org/abs/2604.01432): paragraph-sized citations work better than single sentences.
- [RIT-RAG](https://arxiv.org/abs/2610.11370): search widely, then let the model choose from a map.
