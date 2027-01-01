"""Small, local-only adapter for the pinned PhoBERT vocabulary and BPE files."""
from __future__ import annotations

from pathlib import Path
from typing import Any
import unicodedata

try:
    from .nlp_subword import validate_token_ids
except ImportError:  # allow importing when src/ itself is on sys.path
    from nlp_subword import validate_token_ids

VOCAB_SIZE = 64_001
MAX_SEQUENCE_LENGTH = 256
CONTROL_IDS = frozenset({0, 1, 2, 64000})


def load_phobert_tokenizer(vocab_file: str | Path, bpe_file: str | Path) -> Any:
    """Load official tokenizer artifacts locally; user-typed special strings stay text."""
    from transformers.models.phobert.tokenization_phobert import PhobertTokenizer

    return PhobertTokenizer(
        vocab_file=str(vocab_file), merges_file=str(bpe_file),
        split_special_tokens=True, model_max_length=MAX_SEQUENCE_LENGTH,
    )


def encode_phobert_text(tokenizer: Any, text: str, *, max_length: int = MAX_SEQUENCE_LENGTH) -> list[int]:
    """Encode text with system BOS/EOS only, reject invalid IDs and overlength input."""
    if not isinstance(text, str) or not text:
        raise ValueError("text must be a non-empty string")
    if unicodedata.normalize("NFC", text) != text:
        raise ValueError("text must be NFC before tokenization")
    if "\r" in text or "\n" in text:
        raise ValueError("text must not contain LF or CRLF line breaks; normalize before supplying offsets")
    if type(max_length) is not int or not 1 <= max_length <= MAX_SEQUENCE_LENGTH:
        raise ValueError(f"max_length must be an integer in [1, {MAX_SEQUENCE_LENGTH}]")
    ids = tokenizer.encode(text, add_special_tokens=True, truncation=False)
    checked = validate_token_ids(ids, VOCAB_SIZE)
    if len(checked) > max_length:
        raise ValueError("PhoBERT sequence exceeds max_length including special tokens")
    if len(checked) < 2 or checked[0] != 0 or checked[-1] != 2:
        raise ValueError("tokenizer did not add the expected system BOS/EOS tokens")
    if any(token_id in CONTROL_IDS for token_id in checked[1:-1]):
        raise ValueError("user text produced a control token ID inside the sequence")
    return checked
