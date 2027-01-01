"""Character-span to subword BIO alignment helpers; no tokenizer/model dependency."""
from __future__ import annotations

from dataclasses import dataclass
import re
import unicodedata
from typing import Sequence

IGNORE_INDEX = -100
_LABEL_RE = re.compile(r"[A-Z][A-Z0-9_]*\Z")
_IGNORABLE = frozenset({"\u200b", "\ufeff"})
# RDRsegmenter rewrites these modern Vietnamese tone placements to the
# corresponding legacy spelling. The pairs have equal length, so offsets stay
# aligned while comparison is made without rewriting the original source.
_TONE_SPELLING_PAIRS = (
    ("òa", "oà"), ("óa", "oá"), ("ỏa", "oả"), ("õa", "oã"), ("ọa", "oạ"),
    ("òe", "oè"), ("óe", "oé"), ("ỏe", "oẻ"), ("õe", "oẽ"), ("ọe", "oẹ"),
    ("ùy", "uỳ"), ("úy", "uý"), ("ủy", "uỷ"), ("ũy", "uỹ"), ("ụy", "uỵ"),
    ("Ủy", "Uỷ"),
)


def _tone_spelling_key(value: str) -> str:
    """Canonicalize only the reviewed equal-length tone-placement variants."""
    for modern, legacy in _TONE_SPELLING_PAIRS:
        value = value.replace(legacy, modern)
    return value


@dataclass(frozen=True)
class WordSpan:
    """Half-open offsets into source NFC text for one segmented token.

    A VnCoreNLP token such as ``phở_bò`` can cover source text ``phở bò``.
    Internal whitespace is allowed and is represented as underscores for the
    downstream segmented input without changing character offsets.
    """

    start: int
    end: int


@dataclass(frozen=True)
class SubwordOffset:
    """Tokenizer offset in the original NFC text; (0, 0) marks a special/pad item."""

    start: int
    end: int
    special: bool = False


@dataclass(frozen=True)
class SegmentedInput:
    """Tokenizer input plus exact character-to-source mapping.

    ``char_map[i]`` is the half-open source NFC interval represented by input
    character ``i``; ``None`` marks a separator inserted only for the
    tokenizer. Underscores inside a VnCore-style token map to the complete
    source whitespace run they replace.
    """

    text: str
    words: tuple[WordSpan, ...]
    char_map: tuple[tuple[int, int] | None, ...]

    def source_offset(self, start: int, end: int) -> SubwordOffset | None:
        """Translate a tokenizer character range to source, dropping inserted separators."""
        if type(start) is not int or type(end) is not int or not 0 <= start < end <= len(self.text):
            _fail("tokenizer offset must be a valid non-empty character range")
        represented = [item for item in self.char_map[start:end] if item is not None]
        if not represented:
            return None
        return SubwordOffset(represented[0][0], represented[-1][1])


def map_segmented_tokens(text: str, tokens: Sequence[str]) -> SegmentedInput:
    """Map VnCore-style token strings back to source NFC character offsets.

    Token syllables separated by ``_`` must match the source exactly, with
    source whitespace between joined syllables. Whitespace between tokens is
    omitted from the words and represented by a normalized single space in
    tokenizer input. Each such inserted space maps to the actual source gap,
    or to ``None`` if punctuation/tokens were adjacent in the source.
    """
    _validate_text(text)
    if not isinstance(tokens, (list, tuple)) or not tokens:
        _fail("segmented tokens must be a non-empty list or tuple")
    if any(not isinstance(token, str) or not token or token != token.strip() for token in tokens):
        _fail("each segmented token must be a non-empty string without edge whitespace")

    output: list[str] = []
    mapping: list[tuple[int, int] | None] = []
    words: list[WordSpan] = []
    cursor = 0
    for token_index, token in enumerate(tokens):
        # External whitespace is represented by one normalized input space.
        gap_start = cursor
        while cursor < len(text) and text[cursor].isspace():
            cursor += 1
        if token_index:
            output.append(" ")
            mapping.append((gap_start, cursor) if cursor > gap_start else None)
        elif cursor > gap_start:
            _fail("segmented tokens do not cover leading source whitespace")

        syllables = token.split("_")
        if any(not syllable for syllable in syllables):
            _fail("segmented token contains an empty underscore-separated syllable")
        word_start = cursor
        for syllable_index, syllable in enumerate(syllables):
            source_end = cursor + len(syllable)
            source_syllable = text[cursor:source_end]
            if (len(source_syllable) != len(syllable)
                    or _tone_spelling_key(source_syllable) != _tone_spelling_key(syllable)):
                _fail(f"segmented token {token!r} does not match source at character {cursor}")
            syllable_end = source_end
            output.extend(syllable)
            mapping.extend((i, i + 1) for i in range(cursor, syllable_end))
            cursor = syllable_end
            if syllable_index + 1 < len(syllables):
                gap_start = cursor
                while cursor < len(text) and text[cursor].isspace():
                    cursor += 1
                if cursor == gap_start:
                    _fail("underscore join must correspond to source whitespace")
                output.append("_")
                mapping.append((gap_start, cursor))
        words.append(WordSpan(word_start, cursor))

    trailing_start = cursor
    while cursor < len(text) and text[cursor].isspace():
        cursor += 1
    if cursor != len(text):
        _fail("segmented tokens do not cover every non-whitespace source character")
    if trailing_start < cursor:
        _fail("segmented tokens do not cover trailing source whitespace")
    _validate_words(text, words)
    return SegmentedInput("".join(output), tuple(words), tuple(mapping))


def _fail(message: str) -> None:
    raise ValueError(message)


def validate_token_ids(ids: Sequence[int], vocab_size: int) -> list[int]:
    """Reject malformed or out-of-vocabulary IDs without remapping or clipping them."""
    if type(vocab_size) is not int or vocab_size <= 0:
        _fail("vocab_size must be a positive integer")
    if not isinstance(ids, (list, tuple)):
        _fail("token IDs must be a list or tuple")
    if any(type(token_id) is not int or not 0 <= token_id < vocab_size for token_id in ids):
        _fail("token ID is outside the configured vocabulary")
    return list(ids)


def _is_ignored_character(char: str) -> bool:
    return char.isspace() or char in _IGNORABLE


def _validate_text(text: str) -> None:
    if not isinstance(text, str) or not text:
        _fail("text must be a non-empty string")
    if not unicodedata.is_normalized("NFC", text):
        _fail("text must be NFC-normalized before offsets are computed")


def _validate_words(text: str, words: Sequence[WordSpan]) -> list[WordSpan]:
    if not isinstance(words, (list, tuple)):
        _fail("word spans must be a list or tuple")
    previous_end = 0
    checked: list[WordSpan] = []
    for word in words:
        if not isinstance(word, WordSpan):
            _fail("each word span must be a WordSpan")
        if (type(word.start) is not int or type(word.end) is not int
                or not 0 <= word.start < word.end <= len(text)):
            _fail("word span offsets must be valid non-empty character offsets")
        if word.start < previous_end:
            _fail("word spans must be sorted and non-overlapping")
        value = text[word.start:word.end]
        if value[0].isspace() or value[-1].isspace() or any(c in _IGNORABLE for c in value):
            _fail("word spans must not start/end with whitespace or include BOM/U+200B")
        checked.append(word)
        previous_end = word.end
    covered = [False] * len(text)
    for word in checked:
        for index in range(word.start, word.end):
            covered[index] = True
    if any(not owned and not _is_ignored_character(char)
           for char, owned in zip(text, covered)):
        _fail("word spans must cover every non-whitespace source character")
    return checked


def segmented_text(text: str, words: Sequence[WordSpan]) -> str:
    """Render VnCore-style underscore joins while preserving source offsets.

    Each internal whitespace code point is replaced by exactly one underscore,
    so the rendered string has the same Python-character length as ``text`` and
    subword offsets can be mapped back by identity. Decoding always uses source.
    """
    _validate_text(text)
    checked = _validate_words(text, words)
    chars = list(text)
    for word in checked:
        for index in range(word.start, word.end):
            if chars[index].isspace():
                chars[index] = "_"
    return "".join(chars)


def _validate_offsets(text: str, words: Sequence[WordSpan], offsets: Sequence[SubwordOffset]):
    if not isinstance(offsets, (list, tuple)):
        _fail("subword offsets must be a list or tuple")
    word_pieces: list[list[int]] = [[] for _ in words]
    ignored_piece: list[bool] = [False] * len(offsets)
    previous_end = 0
    for index, offset in enumerate(offsets):
        if not isinstance(offset, SubwordOffset):
            _fail("each subword offset must be a SubwordOffset")
        if type(offset.special) is not bool:
            _fail("special must be a bool")
        if offset.special:
            if (type(offset.start) is not int or type(offset.end) is not int
                    or offset.start != 0 or offset.end != 0):
                _fail("special/padding offsets must be (0, 0)")
            ignored_piece[index] = True
            continue
        if (type(offset.start) is not int or type(offset.end) is not int
                or not 0 <= offset.start < offset.end <= len(text)):
            _fail("non-special subword offsets must be valid non-empty character offsets")
        if offset.start < previous_end:
            _fail("non-special subword offsets must be ordered and non-overlapping")
        previous_end = offset.end
        owners = [i for i, word in enumerate(words)
                  if word.start <= offset.start and offset.end <= word.end]
        if len(owners) == 1:
            word_pieces[owners[0]].append(index)
        elif all(_is_ignored_character(c) for c in text[offset.start:offset.end]):
            ignored_piece[index] = True
        else:
            _fail("subword offset does not map wholly to one word or ignored whitespace/control text")

    first_piece: list[int] = []
    for word_index, word in enumerate(words):
        pieces = word_pieces[word_index]
        if not pieces:
            _fail("word has no subword pieces; refusing incomplete alignment")
        cursor = word.start
        for piece_index in pieces:
            piece = offsets[piece_index]
            if piece.start != cursor:
                _fail("subword pieces do not exactly and contiguously cover a word")
            cursor = piece.end
        if cursor != word.end:
            _fail("subword pieces do not exactly and contiguously cover a word")
        first_piece.append(pieces[0])
    return word_pieces, first_piece, ignored_piece


def _entity_word_ranges(text: str, words: Sequence[WordSpan], entities: Sequence[dict]):
    if not isinstance(entities, (list, tuple)):
        _fail("entities must be a list or tuple")
    ranges: list[tuple[int, int, str]] = []
    previous_end = 0
    for entity in entities:
        if not isinstance(entity, dict) or set(entity) != {"start", "end", "label", "text"}:
            _fail("each entity must contain exactly start, end, label, text")
        start, end, label, value = (entity["start"], entity["end"], entity["label"], entity["text"])
        if (type(start) is not int or type(end) is not int
                or not 0 <= start < end <= len(text)):
            _fail("entity offsets must be valid non-empty character offsets")
        if not isinstance(label, str) or not _LABEL_RE.fullmatch(label):
            _fail("entity label must be an uppercase label name")
        if not isinstance(value, str) or text[start:end] != value:
            _fail("entity text must equal its NFC source slice")
        if start < previous_end:
            _fail("entities must be sorted and non-overlapping")
        covered = [i for i, word in enumerate(words)
                   if start <= word.start and word.end <= end]
        if (not covered or words[covered[0]].start != start or words[covered[-1]].end != end
                or any(words[i].start < start or words[i].end > end for i in covered)):
            _fail("entity offsets must align exactly with segmented word boundaries")
        ranges.append((covered[0], covered[-1], label))
        previous_end = end
    return ranges


def align_bio_to_subwords(
    text: str,
    words: Sequence[WordSpan],
    entities: Sequence[dict],
    offsets: Sequence[SubwordOffset],
    *,
    max_length: int | None = None,
) -> list[str | int]:
    """Assign one BIO value per word's first piece; ignore continuation/special/pad pieces.

    Offsets are Python character offsets into ``text``. ``max_length`` counts every
    supplied item, including special and padding items; overlength input is rejected,
    never truncated.
    """
    _validate_text(text)
    checked_words = _validate_words(text, words)
    if max_length is not None and (type(max_length) is not int or max_length < 0):
        _fail("max_length must be a non-negative integer")
    if not isinstance(offsets, (list, tuple)):
        _fail("subword offsets must be a list or tuple")
    if max_length is not None and len(offsets) > max_length:
        _fail("subword sequence exceeds max_length including special/padding items")
    word_pieces, first_piece, ignored_piece = _validate_offsets(text, checked_words, offsets)
    ranges = _entity_word_ranges(text, checked_words, entities)
    word_tags = ["O"] * len(checked_words)
    for first, last, label in ranges:
        for word_index in range(first, last + 1):
            word_tags[word_index] = ("B-" if word_index == first else "I-") + label
    tags: list[str | int] = [IGNORE_INDEX] * len(offsets)
    for word_index, pieces in enumerate(word_pieces):
        tags[first_piece[word_index]] = word_tags[word_index]
    return tags


def decode_subword_bio(
    text: str,
    words: Sequence[WordSpan],
    offsets: Sequence[SubwordOffset],
    tags: Sequence[str | int],
) -> tuple[str, list[dict]]:
    """Decode first-piece word BIO values to entity spans and return the exact NFC text."""
    _validate_text(text)
    checked_words = _validate_words(text, words)
    word_pieces, first_piece, ignored_piece = _validate_offsets(text, checked_words, offsets)
    if not isinstance(tags, (list, tuple)) or len(tags) != len(offsets):
        _fail("subword tags must match the number of offsets")
    word_tags: list[str] = []
    for index, ignored in enumerate(ignored_piece):
        if ignored:
            if type(tags[index]) is not int or tags[index] != IGNORE_INDEX:
                _fail("continuation, special, padding, and ignored text tags must be -100")
    for pieces in word_pieces:
        first = pieces[0]
        tag = tags[first]
        if not isinstance(tag, str) or (tag != "O" and not re.fullmatch(r"[BI]-[A-Z][A-Z0-9_]*", tag)):
            _fail("first subword piece must have O or a valid BIO tag")
        for continuation in pieces[1:]:
            if type(tags[continuation]) is not int or tags[continuation] != IGNORE_INDEX:
                _fail("continuation subword tags must be -100")
        word_tags.append(tag)

    entities: list[dict] = []
    active_label: str | None = None
    active_start = 0
    active_end = 0
    for index, tag in enumerate(word_tags):
        if tag == "O":
            if active_label is not None:
                entities.append({"start": active_start, "end": active_end,
                                 "label": active_label, "text": text[active_start:active_end]})
                active_label = None
            continue
        prefix, label = tag.split("-", 1)
        if prefix == "B":
            if active_label is not None:
                entities.append({"start": active_start, "end": active_end,
                                 "label": active_label, "text": text[active_start:active_end]})
            active_label = label
            active_start = checked_words[index].start
            active_end = checked_words[index].end
        elif active_label == label:
            active_end = checked_words[index].end
        else:
            _fail("I-tag must continue an entity with the same label")
    if active_label is not None:
        entities.append({"start": active_start, "end": active_end,
                         "label": active_label, "text": text[active_start:active_end]})
    return text, entities
