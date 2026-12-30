# M1 entity metrics: assumptions and verification log

## Assumptions before implementation

- Metric input is two equally sized, ordered lists of `{text, entities}` records; record index is the sentence identity.
- Text and offsets are NFC Unicode code-point offsets, half-open, and every entity text must equal the corresponding source slice.
- A true positive requires exact sentence index, label, start, and end. A boundary or label mismatch yields one FP and one FN.
- Duplicate gold spans are invalid annotations. Duplicate predictions are retained; one may match and every extra copy is an FP.
- Macro over labels observed in gold or predictions uses that union. Fixed macro uses the complete M1 13-label inventory. A missing per-label denominator uses zero_division=0 for macro; globally empty micro and empty observed macro return `null`/`None`. Empty fixed macro is 0.
- These metrics describe annotation/prediction agreement only. No fixture count or score is evidence of model quality.

## Acceptance criteria

1. Hand arithmetic returns micro F1 `8/13`, union-label macro F1 `4/7`, and fixed-inventory macro F1 `4/13`.
2. Tests cover strict boundary mismatch, repeated predictions, sentence mismatch, absent labels, NFC/source-slice validation, and empty cases.
3. Targeted M1 tests pass; full suite and data audit are run and limitations are recorded.
4. A patch can be applied to a clean checkout of the current Git HEAD and the new metric tests pass without model/tokenizer dependencies.

## Verification log

- Focused `test_nlp_metrics.py`: 6 tests passed.
- All `test_nlp_*.py`: 55 tests passed.
- Full `unittest discover -s tests -v`: 221 tests ran; two test modules failed to import because `ortools` is not installed (`test_planner.py`, `test_scoped_planner_options.py`); one existing optional test skipped. No packages were installed.
- `scripts/audit_data.py`: exit 0; `issues` is empty. Audit reports existing review items about source data; no quality claim is made from NLP sample counts.
- No VnCoreNLP download, model download, training, or inference was performed.
- Clean-checkout verification: a detached clean worktree at commit `026b90c` passed all 6 `test_nlp_metrics.py` tests without optional packages.
