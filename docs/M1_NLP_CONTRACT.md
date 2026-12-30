# M1 PhoBERT: corpus contract (foundation only)

## Scope

The proposal specifies M1 as Vietnamese free-text understanding using PhoBERT token classification with BIO labels. Its intended semantic output is an intent plus extracted profile/meal slots: goal, diet, exclusions, and dish/quantity/unit for a food log. This first implementation establishes the training-example data contract and checks a tiny Vietnamese fixture. It does not load pretrained weights, fine-tune a model, expose a prediction API, or claim accuracy.

## JSONL input contract

Each UTF-8 JSONL record has exactly these keys:

- `text`: non-empty original Vietnamese string.
- `intent`: `YEU_CAU_THUC_DON`, `GHI_NHAT_KY`, or `DOI_MON`.
- `entities`: ordered, non-overlapping character spans with `start`, `end` (half-open offsets into `text`), `label`, and exact `text` slice.
- `tokens`: tokens from the current sample builder's regex (`\\w+|[^\\w\\s]`), including punctuation as separate tokens.
- `tags`: one BIO tag per token (`O`, `B-LABEL`, `I-LABEL`), aligned with entity spans.

The contract uses the label inventory already declared by `scripts/build_nlp_samples.py`. Character spans must begin and end on token boundaries. Training integrations must preserve the mapping between source character spans and PhoBERT tokenizer subwords; the current regex tokens are a corpus representation, not a claim that they are the final model tokenization.

## Run

From repository root with the project Python 3.11 environment:

```powershell
.venv\Scripts\python.exe -X utf8 -B -m unittest discover -s tests -p test_nlp_contract.py -v
.venv\Scripts\python.exe -X utf8 -B -m unittest discover -s tests -v
.venv\Scripts\python.exe -X utf8 -B scripts\audit_data.py
```

`tests/fixtures/nlp_vi_bio.jsonl` is a two-record synthetic Vietnamese fixture. It checks valid meal logging and menu request examples, plus tests reject token/tag and span inconsistencies. It is not a train/validation/test dataset and must not be used for model-quality claims.

## Deferred work

PhoBERT model selection, tokenizer/subword alignment, annotation expansion and adjudication, train/validation/test split, baseline metrics, and app integration remain future work. No weights or external data were downloaded for this task. The intent/slot schema is an implementation of the proposal's stated M1 output, and should be reviewed before connecting to the web app.

## NFD handling

The corpus builder normalizes marked text to NFC before calculating entity offsets. The contract validator rejects non-NFC request text with a ValueError; offsets and BIO tags are not silently remapped. Follow-up tests compare all 40 builder records with the committed data/nlp/samples.jsonl snapshot.

## Strict entity metrics

`src/nlp_metrics.py` scores `(sentence index, label, start, end)` exact matches over NFC character offsets. A boundary or label mismatch is one false positive plus one false negative. Record order identifies sentences: a prediction at the same offsets in a different sentence cannot match. Duplicate gold annotations are invalid; duplicate predictions are retained and each extra copy is a false positive. Input records contain exactly `text` and `entities`; spans must be valid source slices and labels must use the M1 inventory.

The result reports micro precision/recall/F1 and per-label support/counts, macro metrics over labels present in gold or predictions, and macro metrics over the full fixed 13-label contract inventory. For macro, a label with no gold or predicted instances has precision, recall, and F1 set to zero (`zero_division=0`). Micro precision/recall/F1 are `None` when their denominator is empty; macro over the observed label set is `None` when that set is empty. Fixed-inventory macro on empty data is zero. Empty and absent-label scores are undefined evidence about model quality and must be reported with support.

The hand-check test covers strict span errors, duplicates, sentence mismatch, an absent gold label with a spurious prediction, and the example totals TP=4, FP=3, FN=2: micro F1 8/13, observed-label macro F1 4/7, and fixed-inventory macro F1 4/13. These are metric arithmetic fixtures, not corpus/model-quality results.

```powershell
python -X utf8 -B -m unittest discover -s tests -p test_nlp_metrics.py -v
```
