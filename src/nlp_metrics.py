"""Strict entity-level metrics for the M1 corpus contract."""
from __future__ import annotations

import unicodedata
from collections import Counter
from typing import Any, Iterable

M1_LABELS = frozenset({
    "GIOI_TINH", "TUOI", "CAN_NANG", "CHIEU_CAO", "VAN_DONG", "MUC_TIEU",
    "CHE_DO_AN", "KIENG", "MON", "SO_LUONG", "DON_VI", "BUA", "NGAN_SACH",
})


def _validate_record(record: Any, name: str, *, allow_duplicate_entities: bool) -> tuple[str, list[tuple[int, int, str]]]:
    if not isinstance(record, dict) or set(record) != {"text", "entities"}:
        raise ValueError(f"{name} record must contain exactly text and entities")
    text, entities = record["text"], record["entities"]
    if not isinstance(text, str) or not text.strip():
        raise ValueError(f"{name} text must be a non-empty string")
    if not unicodedata.is_normalized("NFC", text):
        raise ValueError(f"{name} text must be NFC-normalized")
    if not isinstance(entities, list):
        raise ValueError(f"{name} entities must be a list")

    spans: list[tuple[int, int, str]] = []
    seen: set[tuple[int, int, str]] = set()
    previous_start = -1
    previous_end = -1
    for entity in entities:
        if not isinstance(entity, dict) or set(entity) != {"start", "end", "label", "text"}:
            raise ValueError(f"{name} entity must contain exactly start, end, label, text")
        start, end, label, value = entity["start"], entity["end"], entity["label"], entity["text"]
        if type(start) is not int or type(end) is not int or not 0 <= start < end <= len(text):
            raise ValueError(f"{name} entity offsets must be valid non-empty character offsets")
        if not isinstance(label, str) or label not in M1_LABELS:
            raise ValueError(f"{name} entity label is outside the M1 inventory")
        if not isinstance(value, str) or text[start:end] != value:
            raise ValueError(f"{name} entity text must equal its NFC source slice")
        key = (start, end, label)
        if key in seen and not allow_duplicate_entities:
            raise ValueError("gold entities must not contain duplicates")
        if not allow_duplicate_entities and start < previous_start:
            raise ValueError("gold entities must be sorted")
        if not allow_duplicate_entities and start < previous_end:
            raise ValueError("gold entities must not overlap")
        seen.add(key)
        spans.append(key)
        previous_start = start
        previous_end = end
    return text, spans


def _metrics(tp: int, fp: int, fn: int, support: int, predicted: int) -> dict[str, int | float | None]:
    precision = tp / (tp + fp) if tp + fp else None
    recall = tp / (tp + fn) if tp + fn else None
    f1 = 2 * tp / (2 * tp + fp + fn) if 2 * tp + fp + fn else None
    return {"tp": tp, "fp": fp, "fn": fn, "support": support,
            "predicted": predicted, "precision": precision, "recall": recall, "f1": f1}


def _mean_defined(values: Iterable[float | None]) -> float | None:
    defined = [value for value in values if value is not None]
    return sum(defined) / len(defined) if defined else None


def score_entities(gold_records: list[dict], predicted_records: list[dict]) -> dict[str, Any]:
    """Score exact (sentence index, label, start, end) entity matches.

    Record order is the sentence identity. Different text at the same index
    cannot match. Duplicate predictions count as extra false positives.
    Empty micro/union metrics are ``None``; per-label zero-support F1 is 0
    for macro averages, including the fixed M1 inventory macro.
    """
    if not isinstance(gold_records, list) or not isinstance(predicted_records, list):
        raise ValueError("gold and predicted records must be lists")
    if len(gold_records) != len(predicted_records):
        raise ValueError("gold and predicted record counts must match")

    gold = Counter()
    predicted = Counter()
    for sentence_index, (gold_record, predicted_record) in enumerate(zip(gold_records, predicted_records)):
        gold_text, gold_spans = _validate_record(gold_record, "gold", allow_duplicate_entities=False)
        predicted_text, predicted_spans = _validate_record(predicted_record, "predicted", allow_duplicate_entities=True)
        if gold_text != predicted_text:
            raise ValueError(f"gold and predicted text differ at sentence index {sentence_index}")
        for start, end, label in gold_spans:
            gold[(sentence_index, gold_text, start, end, label)] += 1
        for start, end, label in predicted_spans:
            predicted[(sentence_index, predicted_text, start, end, label)] += 1

    matched = gold & predicted
    tp = sum(matched.values())
    fp = sum(predicted.values()) - tp
    fn = sum(gold.values()) - tp
    micro = _metrics(tp, fp, fn, sum(gold.values()), sum(predicted.values()))

    observed = sorted({key[-1] for key in gold} | {key[-1] for key in predicted})
    fixed = sorted(M1_LABELS)

    def per_label(labels: list[str]) -> dict[str, dict[str, int | float | None]]:
        result = {}
        for label in labels:
            label_gold = Counter({key: count for key, count in gold.items() if key[-1] == label})
            label_predicted = Counter({key: count for key, count in predicted.items() if key[-1] == label})
            label_tp = sum((label_gold & label_predicted).values())
            result[label] = _metrics(label_tp, sum(label_predicted.values()) - label_tp,
                                     sum(label_gold.values()) - label_tp,
                                     sum(label_gold.values()), sum(label_predicted.values()))
        return result

    observed_scores = per_label(observed)
    fixed_scores = per_label(fixed)
    return {
        "micro": micro,
        "macro_observed": {"labels": observed, "zero_division": 0,
                           "precision": (sum((x["precision"] or 0) for x in observed_scores.values()) / len(observed)
                                        if observed else None),
                           "recall": (sum((x["recall"] or 0) for x in observed_scores.values()) / len(observed)
                                      if observed else None),
                           "f1": _mean_defined(x["f1"] for x in observed_scores.values()), "per_label": observed_scores},
        "macro_fixed": {"labels": fixed, "zero_division": 0,
                        "precision": sum((x["precision"] or 0) for x in fixed_scores.values()) / len(fixed),
                        "recall": sum((x["recall"] or 0) for x in fixed_scores.values()) / len(fixed),
                        "f1": sum((x["f1"] or 0) for x in fixed_scores.values()) / len(fixed),
                        "per_label": fixed_scores},
    }
