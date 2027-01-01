"""Select a small MF grid on synthetic/local validation data only."""

import argparse
import json
import math
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from offline_eval import (M2_PROTOCOL_VERSION, catalog_fingerprint, interaction_fingerprint,
                          load_foodcom_features, load_foodcom_interactions,
                          select_mf_hyperparameters, temporal_three_way_split,
                          validate_data_quality_window,
                          validate_undated_interaction_rate)


GRID = [
    {"factors": factors, "epochs": epochs, "learning_rate": rate, "regularization": 0.02}
    for factors in (1, 2, 4) for epochs in (5, 20, 60) for rate in (0.01, 0.05)
]


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--interactions", required=True, type=Path)
    parser.add_argument("--recipes", required=True, type=Path)
    parser.add_argument("--cutoff", required=True, help="inclusive train cutoff")
    parser.add_argument("--test-cutoff", required=True,
                        help="inclusive validation cutoff; later events are partitioned but never scored/read")
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--positive-rating", type=float, default=4.0)
    parser.add_argument("--k", type=int, default=10)
    parser.add_argument("--max-invalid-row-rate", type=float, default=0.05)
    parser.add_argument("--max-missing-reference-rate", type=float, default=0.05)
    parser.add_argument("--max-duplicate-row-rate", type=float, default=0.05)
    parser.add_argument("--max-undated-row-rate", type=float, default=0.05,
                        help="provisional maximum rate of interactions with unassignable dates")
    args = parser.parse_args(argv)
    if args.output.exists() and args.output.is_dir():
        parser.error("--output must name a file, not a directory")
    if args.k <= 0:
        parser.error("--k must be a positive integer")
    if not math.isfinite(args.positive_rating):
        parser.error("--positive-rating must be finite")
    try:
        undated_gate = validate_undated_interaction_rate(
            args.interactions, args.test_cutoff,
            max_undated_row_rate=args.max_undated_row_rate)
        events, _interaction_stats = load_foodcom_interactions(args.interactions)
        features, recipe_stats = load_foodcom_features(args.recipes, cutoff=args.cutoff)
    except (OSError, ValueError) as exc:
        parser.error(f"cannot load input data: {exc}")
    try:
        train, validation, _unused_test = temporal_three_way_split(
            events, args.cutoff, args.test_cutoff)
        train_rates = validate_data_quality_window(
            args.interactions, args.recipes, cutoff=args.cutoff,
            max_invalid_row_rate=args.max_invalid_row_rate,
            max_missing_reference_rate=args.max_missing_reference_rate,
            max_duplicate_row_rate=args.max_duplicate_row_rate)
        validation_rates = validate_data_quality_window(
            args.interactions, args.recipes, after=args.cutoff, cutoff=args.test_cutoff,
            max_invalid_row_rate=args.max_invalid_row_rate,
            max_missing_reference_rate=args.max_missing_reference_rate,
            max_duplicate_row_rate=args.max_duplicate_row_rate)
        raw_train_count = len(train)
        train = [event for event in train if event.item_id in features]
        result = select_mf_hyperparameters(
            train, validation, features, GRID,
            positive_rating=args.positive_rating, k=args.k,
        )
    except ValueError as exc:
        parser.error(str(exc))
    result["protocol"] = {
        "version": M2_PROTOCOL_VERSION,
        "train_cutoff_inclusive": args.cutoff,
        "validation_cutoff_inclusive": args.test_cutoff,
        "validation_only_selection": True,
        "test_partition_scored": False,
        "catalog_from_recipe_metadata_and_train": True,
    }
    result["selection_data"] = {
        "positive_rating": args.positive_rating,
        "k": args.k,
        "train_sha256": interaction_fingerprint(train),
        "validation_sha256": interaction_fingerprint(validation),
        "candidate_catalog_sha256": catalog_fingerprint(set(features)),
        "train_rows_dropped_not_available_at_train_cutoff": raw_train_count - len(train),
        "quality_rates": train_rates,
        "undated_interaction_gate": undated_gate,
        "quality_rates_by_partition": {"train": train_rates, "validation": validation_rates},
        "quality_thresholds": {"max_invalid_row_rate": args.max_invalid_row_rate,
                               "max_missing_reference_rate": args.max_missing_reference_rate,
                               "max_duplicate_row_rate": args.max_duplicate_row_rate,
                               "max_undated_row_rate": args.max_undated_row_rate,
                               "status": "provisional fixture defaults; not approved for real-data publication"},
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
