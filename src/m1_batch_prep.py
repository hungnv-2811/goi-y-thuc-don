"""M1's real preparation entrypoint for token classification batches."""
from __future__ import annotations
from typing import Any, Mapping, Sequence
from phobert_bio_batch import BIOBatch
from m1_loader import create_m1_loader


def prepare_m1_batches(rows: Sequence[Mapping[str, Any]], tokenizer: Any,
                       label2id: Mapping[str, int] | None = None,
                       batch_size: int = 8) -> list[BIOBatch]:
    """Prepare batches through the M1 loader path, which always binds M1 labels."""
    loader = create_m1_loader(rows, tokenizer, batch_size=batch_size, label2id=label2id)
    return list(loader)
