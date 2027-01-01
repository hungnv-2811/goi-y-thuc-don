"""Minimal PhoBERT BIO batch adapter compatible with slow tokenizers."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Collection, Iterable, Mapping, Sequence
import unicodedata

IGNORE_INDEX = -100
MAX_LENGTH = 256


@dataclass(frozen=True)
class BIOBatch:
    input_ids: list[list[int]]
    attention_mask: list[list[int]]
    labels: list[list[int]]
    label2id: dict[str, int]


def bio_labels(rows: Sequence[Mapping[str, Any]]) -> dict[str, int]:
    names = {"O"}
    for row in rows:
        tags, tokens = row.get("tags"), row.get("tokens")
        if not isinstance(tokens, list) or not tokens or not isinstance(tags, list) or len(tags) != len(tokens):
            raise ValueError("each row needs non-empty tokens and one BIO tag per token")
        for tag in tags:
            if not isinstance(tag, str) or (tag != "O" and not _valid_bio(tag)):
                raise ValueError(f"invalid BIO tag: {tag!r}")
            names.add(tag)
    return {name: i for i, name in enumerate(["O", *sorted(names - {"O"})])}


def _valid_bio(tag: str) -> bool:
    if not tag.startswith(("B-", "I-")):
        return False
    label = tag[2:]
    return bool(label) and label[0].isalpha() and label.upper() == label and all(c.isalnum() or c == "_" for c in label)


def _validate_label2id(label2id: Mapping[str, int], rows: Sequence[Mapping[str, Any]]) -> dict[str, int]:
    if not isinstance(label2id, Mapping) or not label2id:
        raise ValueError("label2id must be a non-empty mapping")
    mapping = dict(label2id)
    if "O" not in mapping:
        raise ValueError("label2id must contain O")
    if any(not isinstance(tag, str) or (tag != "O" and not _valid_bio(tag)) for tag in mapping):
        raise ValueError("label2id keys must be O or valid BIO tags")
    values = list(mapping.values())
    if any(type(value) is not int or value < 0 for value in values):
        raise ValueError("label2id values must be non-negative integers")
    if len(set(values)) != len(values):
        raise ValueError("label2id values must be unique")
    if sorted(values) != list(range(len(values))):
        raise ValueError("label2id IDs must be continuous from zero")
    required: set[str] = set()
    for row in rows:
        tokens, tags = row.get("tokens"), row.get("tags")
        if not isinstance(tokens, list) or not tokens or not isinstance(tags, list) or len(tokens) != len(tags):
            raise ValueError("each row needs non-empty tokens and one BIO tag per token")
        if any(not isinstance(tag, str) or (tag != "O" and not _valid_bio(tag)) for tag in tags):
            raise ValueError("rows contain an invalid BIO tag")
        required.update(tags)
    missing = required - set(mapping)
    if missing:
        raise ValueError(f"label2id is missing tags: {sorted(missing)}")
    return mapping


def encode_batch(tokenizer: Any, rows: Sequence[Mapping[str, Any]], label2id: Mapping[str, int] | None = None) -> BIOBatch:
    """Use per-word tokenization to derive piece ownership without word_ids()."""
    if not rows:
        raise ValueError("rows must not be empty")
    mapping = bio_labels(rows) if label2id is None else _validate_label2id(label2id, rows)
    # Validate every token before making the first tokenizer call so offsets cannot mix NFC/NFD rows.
    for row in rows:
        words, tags = row.get("tokens"), row.get("tags")
        if not isinstance(words, list) or not words or not isinstance(tags, list) or len(words) != len(tags):
            raise ValueError("each row needs non-empty tokens and one BIO tag per token")
        for word in words:
            if not isinstance(word, str) or not word:
                raise ValueError("tokens must be non-empty strings")
            if unicodedata.normalize("NFC", word) != word:
                raise ValueError("tokens must be NFC-normalized before tokenization")
    prepared: list[tuple[list[int], list[int]]] = []
    for row in rows:
        words, tags = row["tokens"], row["tags"]
        if not isinstance(words, list) or not words or not isinstance(tags, list) or len(words) != len(tags):
            raise ValueError("each row needs non-empty tokens and one BIO tag per token")
        pieces: list[int] = []
        piece_tags: list[int] = []
        for word, tag in zip(words, tags):
            if not isinstance(word, str) or not word:
                raise ValueError("tokens must be non-empty strings")
            if not isinstance(tag, str) or (tag != "O" and not _valid_bio(tag)):
                raise ValueError(f"invalid BIO tag: {tag!r}")
            if tag not in mapping:
                raise ValueError(f"BIO tag missing from label map: {tag}")
            token_strings = tokenizer.tokenize(word)
            word_ids = tokenizer.convert_tokens_to_ids(token_strings)
            if not token_strings or not isinstance(word_ids, list) or not word_ids:
                raise ValueError(f"tokenizer returned no pieces for {word!r}")
            if any(type(token_id) is not int for token_id in word_ids):
                raise ValueError("tokenizer returned a non-integer token ID")
            pieces.extend(word_ids)
            piece_tags.extend([mapping[tag], *([IGNORE_INDEX] * (len(word_ids) - 1))])
        whole_text_ids = tokenizer.encode(" ".join(words), add_special_tokens=False, truncation=False)
        if pieces != whole_text_ids:
            raise ValueError("per-token PhoBERT IDs differ from full segmented-text IDs")
        ids = tokenizer.build_inputs_with_special_tokens(pieces)
        special_mask = tokenizer.get_special_tokens_mask(pieces, already_has_special_tokens=False)
        if len(ids) != len(special_mask) or sum(special_mask) != len(ids) - len(pieces):
            raise ValueError("tokenizer special-token mask is inconsistent")
        labels: list[int] = []
        cursor = 0
        for special in special_mask:
            if special:
                labels.append(IGNORE_INDEX)
            else:
                labels.append(piece_tags[cursor])
                cursor += 1
        if cursor != len(pieces):
            raise ValueError("special-token mask did not cover all word pieces")
        if len(ids) > MAX_LENGTH:
            raise ValueError(f"PhoBERT sequence exceeds {MAX_LENGTH} tokens including specials")
        prepared.append((ids, labels))

    pad_id = tokenizer.pad_token_id
    if type(pad_id) is not int:
        raise ValueError("tokenizer pad_token_id must be an integer")
    width = max(len(ids) for ids, _ in prepared)
    if width > MAX_LENGTH:
        raise ValueError(f"PhoBERT batch exceeds {MAX_LENGTH} tokens including padding")
    input_ids, attention, labels = [], [], []
    for ids, row_labels in prepared:
        pad = width - len(ids)
        input_ids.append(ids + [pad_id] * pad)
        attention.append([1] * len(ids) + [0] * pad)
        labels.append(row_labels + [IGNORE_INDEX] * pad)
    return BIOBatch(input_ids, attention, labels, mapping)


class PhoBertBIOBatchLoader:
    """Small in-memory batch iterator; accepts rows with tokens and BIO tags."""
    def __init__(self, rows: Sequence[Mapping[str, Any]], tokenizer: Any, batch_size: int = 8,
                 label2id: Mapping[str, int] | None = None,
                 allowed_labels: Collection[str] | None = None):
        if type(batch_size) is not int or batch_size < 1:
            raise ValueError("batch_size must be a positive integer")
        try:
            supplied_rows = list(rows)
        except TypeError as exc:
            raise ValueError("rows must be a finite iterable of records") from exc
        if not supplied_rows:
            raise ValueError("rows must not be empty")
        checked_rows = []
        for row in supplied_rows:
            if not isinstance(row, Mapping):
                raise ValueError("each row must be a mapping")
            words, tags = row.get("tokens"), row.get("tags")
            if not isinstance(words, (list, tuple)) or not words or not isinstance(tags, (list, tuple)) or len(words) != len(tags):
                raise ValueError("each row needs non-empty tokens and one BIO tag per token")
            for word in words:
                if not isinstance(word, str) or not word:
                    raise ValueError("tokens must be non-empty strings")
                if isinstance(word, str) and unicodedata.normalize("NFC", word) != word:
                    raise ValueError("tokens must be NFC-normalized before tokenization")
            checked_rows.append({"tokens": list(words), "tags": list(tags)})
        self.rows = checked_rows
        self.tokenizer = tokenizer
        self.batch_size = batch_size
        self.label2id = bio_labels(self.rows) if label2id is None else _validate_label2id(label2id, self.rows)
        if allowed_labels is not None:
            if not isinstance(allowed_labels, Collection) or isinstance(allowed_labels, (str, bytes)) or any(not isinstance(x, str) for x in allowed_labels):
                raise ValueError("allowed_labels must be a collection of label names")
            allowed = frozenset(allowed_labels)
            for tag in [*self.label2id, *(tag for row in self.rows for tag in row["tags"])]:
                if tag != "O" and tag.split("-", 1)[1] not in allowed:
                    raise ValueError(f"BIO label is outside allowed_labels: {tag}")
            self.allowed_labels = allowed
        else:
            self.allowed_labels = None

    def __iter__(self) -> Iterable[BIOBatch]:
        for start in range(0, len(self.rows), self.batch_size):
            yield encode_batch(self.tokenizer, self.rows[start:start + self.batch_size], self.label2id)
