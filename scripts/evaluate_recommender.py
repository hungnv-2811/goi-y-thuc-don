"""Run a global-time-cutoff offline ranker evaluation on local CSV files."""

import argparse
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from offline_eval import (
    evaluate_temporal_split, load_foodcom_features, load_foodcom_interactions,
    temporal_split, temporal_three_way_split, select_mf_content_weight,
    validate_data_quality_window, validate_undated_interaction_rate,
)


def sha256(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--interactions", required=True, type=Path)
    parser.add_argument("--recipes", required=True, type=Path)
    parser.add_argument("--cutoff", required=True, help="inclusive ISO date/datetime for train")
    parser.add_argument("--test-cutoff", help="optional later inclusive ISO date/datetime; enables train/validation/test protocol")
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--source-label", default="local user-provided dataset")
    parser.add_argument("--positive-rating", type=float, default=4.0)
    parser.add_argument("--min-history", type=int, default=10)
    parser.add_argument("--k", type=int, default=10)
    parser.add_argument("--max-invalid-row-rate", type=float, default=0.05,
                        help="provisional maximum malformed-row rate (denominator: data rows)")
    parser.add_argument("--max-missing-reference-rate", type=float, default=0.05,
                        help="provisional maximum orphan interaction rate (denominator: loaded nonzero interactions)")
    parser.add_argument("--max-duplicate-row-rate", type=float, default=0.05,
                        help="provisional maximum duplicate-row rate (denominator: source rows)")
    parser.add_argument("--max-undated-row-rate", type=float, default=0.05,
                        help="provisional maximum rate of interactions with unassignable dates")
    args = parser.parse_args(argv)
    if args.output.exists() and args.output.is_dir():
        parser.error("--output must name a file, not a directory")
    if args.k <= 0:
        parser.error("--k must be a positive integer")

    prediction_cutoff = args.test_cutoff if args.test_cutoff else args.cutoff
    try:
        undated_gate = validate_undated_interaction_rate(
            args.interactions, prediction_cutoff,
            max_undated_row_rate=args.max_undated_row_rate)
        events, interaction_stats = load_foodcom_interactions(args.interactions)
        train_features, train_recipe_stats = load_foodcom_features(args.recipes, cutoff=args.cutoff)
        prediction_features, prediction_recipe_stats = load_foodcom_features(args.recipes, cutoff=prediction_cutoff)
    except (OSError, ValueError) as exc:
        parser.error(f"cannot load input data: {exc}")
    try:
        if args.test_cutoff:
            train, validation, test = temporal_three_way_split(events, args.cutoff, args.test_cutoff)
        else:
            train, test = temporal_split(events, args.cutoff)
            validation = []
            if not train:
                raise ValueError("cutoff produced an empty train partition")
            if not test:
                raise ValueError("cutoff produced an empty test partition")
        train_quality_rates = validate_data_quality_window(
            args.interactions, args.recipes, cutoff=args.cutoff,
            max_invalid_row_rate=args.max_invalid_row_rate,
            max_missing_reference_rate=args.max_missing_reference_rate,
            max_duplicate_row_rate=args.max_duplicate_row_rate)
        quality_rates_by_partition = {"train": train_quality_rates}
        if args.test_cutoff:
            quality_rates_by_partition["validation"] = validate_data_quality_window(
                args.interactions, args.recipes, after=args.cutoff, cutoff=args.test_cutoff,
                max_invalid_row_rate=args.max_invalid_row_rate,
                max_missing_reference_rate=args.max_missing_reference_rate,
                max_duplicate_row_rate=args.max_duplicate_row_rate)
            quality_rates_by_partition["test"] = validate_data_quality_window(
                args.interactions, args.recipes, after=args.test_cutoff,
                catalog_cutoff=args.test_cutoff,
                max_invalid_row_rate=args.max_invalid_row_rate,
                max_missing_reference_rate=args.max_missing_reference_rate,
                max_duplicate_row_rate=args.max_duplicate_row_rate)
        else:
            quality_rates_by_partition["test"] = validate_data_quality_window(
                args.interactions, args.recipes, after=args.cutoff,
                catalog_cutoff=args.cutoff,
                max_invalid_row_rate=args.max_invalid_row_rate,
                max_missing_reference_rate=args.max_missing_reference_rate,
                max_duplicate_row_rate=args.max_duplicate_row_rate)
    except ValueError as exc:
        parser.error(str(exc))
    train_available = [event for event in train if event.item_id in train_features]
    train_future_or_missing = len(train) - len(train_available)
    train = train_available
    if not train:
        parser.error("train has no interactions with recipe metadata available at the train cutoff")
    item_ids = set(train_features)
    try:
        alpha_selection = (select_mf_content_weight(
            train, validation, train_features, item_ids, positive_rating=args.positive_rating,
            min_history=args.min_history, k=args.k) if args.test_cutoff else
            {"selected_alpha": 0.0, "selection_metric": "none; two-way protocol",
             "test_used_for_selection": False, "fit_scope": "train_only"})
    except ValueError as exc:
        parser.error(str(exc))
    result = evaluate_temporal_split(
        train, test, prediction_features, set(prediction_features), positive_rating=args.positive_rating,
        min_history=args.min_history, k=args.k,
        candidate_history_events=validation if args.test_cutoff else (),
        mf_content_alpha=alpha_selection["selected_alpha"],
    )
    result["mf_content_selection"] = alpha_selection
    if args.test_cutoff:
        validation_result = evaluate_temporal_split(
            train, validation, train_features, item_ids, positive_rating=args.positive_rating,
            min_history=args.min_history, k=args.k,
            mf_content_alpha=alpha_selection["selected_alpha"],
        )
        result["validation_evaluation"] = validation_result
        result["temporal_partitions"] = {
            "train_cutoff_inclusive": args.cutoff,
            "validation_cutoff_inclusive": args.test_cutoff,
            "train_events": len(train),
            "validation_events": len(validation),
            "test_events": len(test),
            "validation_fit_scope": "train_only",
            "test_fit_scope": "train_only; no refit on validation",
            "test_not_used_for_selection": True,
        }
    result["data"] = {
        "source_label": args.source_label,
        "interactions_path": str(args.interactions.resolve()),
        "interactions_sha256": sha256(args.interactions),
        "interactions_bytes": args.interactions.stat().st_size,
        "recipes_path": str(args.recipes.resolve()),
        "recipes_sha256": sha256(args.recipes),
        "recipes_bytes": args.recipes.stat().st_size,
        "interaction_loader": interaction_stats,
        "recipe_loader_at_train_cutoff": train_recipe_stats,
        "recipe_loader_at_prediction_cutoff": prediction_recipe_stats,
        "train_rows_dropped_not_available_at_train_cutoff": train_future_or_missing,
        "quality_rates": train_quality_rates,
        "quality_rates_by_partition": quality_rates_by_partition,
        "undated_interaction_gate": undated_gate,
        "quality_thresholds": {"max_invalid_row_rate": args.max_invalid_row_rate,
                               "max_missing_reference_rate": args.max_missing_reference_rate,
                               "max_duplicate_row_rate": args.max_duplicate_row_rate,
                               "max_undated_row_rate": args.max_undated_row_rate,
                               "status": "provisional fixture defaults; not approved for real-data publication"},
        "cutoff_inclusive": args.cutoff,
    }
    result["configuration"] = {
        "positive_rating": args.positive_rating,
        "min_history": args.min_history,
        "no_global_5_core": True,
        "protocol": "global_time_cutoff_raw_interactions",
        "primary_macro_denominator": "users with at least one positive held-out item in candidate set",
        "all_heldout_positive_metrics_include_unavailable_labels": True,
        "component_ablation_ties": "item_id_only",
        "test_candidate_history": "train_and_validation" if args.test_cutoff else "train_only",
        "primary_metric_scope": "new_positive_items_in_catalog_after_user_history",
        "all_heldout_metric_scope": "all_positive_heldout_labels_unavailable_labels_are_misses",
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
