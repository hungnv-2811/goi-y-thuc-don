"""Small data contract for M1 PhoBERT token-classification examples.

This module validates corpus records only. It does not load or run a model.
"""
from __future__ import annotations

import re
import unicodedata
from typing import Any

INTENTS = frozenset({"YEU_CAU_THUC_DON", "GHI_NHAT_KY", "DOI_MON"})
LABELS = frozenset({
    "GIOI_TINH", "TUOI", "CAN_NANG", "CHIEU_CAO", "VAN_DONG", "MUC_TIEU",
    "CHE_DO_AN", "KIENG", "MON", "SO_LUONG", "DON_VI", "BUA", "NGAN_SACH",
})
_TOKEN_RE = re.compile(r"\w+|[^\w\s]", re.UNICODE)
_REQUIRED = {"text", "intent", "entities", "tokens", "tags"}


def validate_training_record(record: Any) -> None:
    """Raise ValueError unless record matches build_nlp_samples.py's BIO JSONL contract."""
    if not isinstance(record, dict) or set(record) != _REQUIRED:
        raise ValueError("record must contain exactly text, intent, entities, tokens, tags")
    text, intent = record["text"], record["intent"]
    entities, tokens, tags = record["entities"], record["tokens"], record["tags"]
    if not isinstance(text, str) or not text.strip():
        raise ValueError("text must be a non-empty string")
    if not isinstance(intent, str) or intent not in INTENTS:
        raise ValueError(f"unknown intent: {intent!r}")
    if not isinstance(entities, list) or not isinstance(tokens, list) or not isinstance(tags, list):
        raise ValueError("entities, tokens, and tags must be lists")

    if not unicodedata.is_normalized("NFC", text):
        raise ValueError("text must be NFC-normalized before offsets are computed")

    token_matches = list(_TOKEN_RE.finditer(text))
    expected_tokens = [m.group() for m in token_matches]
    if tokens != expected_tokens or len(tags) != len(tokens):
        raise ValueError("tokens/tags must align with whitespace-independent regex tokenization")

    spans: list[tuple[int, int, str]] = []
    for entity in entities:
        if not isinstance(entity, dict) or set(entity) != {"start", "end", "label", "text"}:
            raise ValueError("each entity must contain exactly start, end, label, text")
        start, end, label, value = entity["start"], entity["end"], entity["label"], entity["text"]
        if type(start) is not int or type(end) is not int or not (0 <= start < end <= len(text)):
            raise ValueError("entity offsets must be valid non-empty character offsets")
        if not isinstance(label, str) or label not in LABELS or not isinstance(value, str) or text[start:end] != value:
            raise ValueError("entity label/text does not match source text")
        if spans and start < spans[-1][1]:
            raise ValueError("entities must be sorted and non-overlapping")
        spans.append((start, end, label))

    expected_tags = ["O"] * len(token_matches)
    for start, end, label in spans:
        covered = [i for i, match in enumerate(token_matches) if start <= match.start() and match.end() <= end]
        if not covered or token_matches[covered[0]].start() != start or token_matches[covered[-1]].end() != end:
            raise ValueError("entity offsets must align with token boundaries")
        for offset, i in enumerate(covered):
            expected_tags[i] = ("B-" if offset == 0 else "I-") + label
    if tags != expected_tags:
        raise ValueError("BIO tags do not agree with entity spans")

