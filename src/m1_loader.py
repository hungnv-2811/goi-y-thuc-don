from __future__ import annotations
from typing import Any, Mapping, Sequence
from nlp_contract import LABELS as M1_LABELS
from phobert_bio_batch import PhoBertBIOBatchLoader


def create_m1_loader(rows: Sequence[Mapping[str, Any]], tokenizer: Any, batch_size: int = 8,
                     label2id: Mapping[str, int] | None = None) -> PhoBertBIOBatchLoader:
    """M1 product path: always bind the project label vocabulary."""
    return PhoBertBIOBatchLoader(rows, tokenizer, batch_size=batch_size,
                                 label2id=label2id, allowed_labels=M1_LABELS)
