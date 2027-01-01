"""Score a previously validation-selected MF configuration on the test partition."""

import argparse
import json
import math
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import offline_eval as O
from select_mf_hyperparameters import GRID

PARAMETER_KEYS = ("factors", "epochs", "learning_rate", "regularization")


def validate_parameters(parameters):
    if not isinstance(parameters, dict) or set(parameters) != set(PARAMETER_KEYS):
        raise ValueError("selection JSON has an invalid selected configuration")
    factors, epochs = parameters["factors"], parameters["epochs"]
    rate, regularization = parameters["learning_rate"], parameters["regularization"]
    if isinstance(factors, bool) or not isinstance(factors, int) or factors < 1:
        raise ValueError("selected factors must be a positive integer")
    if isinstance(epochs, bool) or not isinstance(epochs, int) or epochs < 0:
        raise ValueError("selected epochs must be a non-negative integer")
    try:
        finite_rate = math.isfinite(float(rate)) if not isinstance(rate, bool) else False
    except (OverflowError, TypeError, ValueError):
        finite_rate = False
    if (isinstance(rate, bool) or not isinstance(rate, (int, float)) or
            not finite_rate or rate <= 0):
        raise ValueError("selected learning_rate must be finite and positive")
    try:
        finite_regularization = (math.isfinite(float(regularization))
                                 if not isinstance(regularization, bool) else False)
    except (OverflowError, TypeError, ValueError):
        finite_regularization = False
    if (isinstance(regularization, bool) or not isinstance(regularization, (int, float)) or
            not finite_regularization or regularization < 0):
        raise ValueError("selected regularization must be finite and non-negative")


def evaluate_locked_mf(train_events, validation_events, test_events, item_ids,
                       parameters, *, positive_rating=4.0, k=10):
    """Evaluate a fixed config; this function has no grid or selection step."""
    if k <= 0:
        raise ValueError("k must be a positive integer")
    train = O._latest_unique(list(train_events))
    validation = O._latest_unique(list(validation_events))
    test = O._latest_unique(list(test_events))
    model = O._MatrixFactorization(train, seed=0, **parameters)
    catalog = {str(item) for item in item_ids}
    catalog.update(event.item_id for event in train)
    train_seen, validation_seen, heldout = {}, {}, {}
    for event in train:
        train_seen.setdefault(event.user_id, set()).add(event.item_id)
    for event in validation:
        validation_seen.setdefault(event.user_id, set()).add(event.item_id)
    for event in test:
        if event.rating >= positive_rating:
            heldout.setdefault(event.user_id, set()).add(event.item_id)

    primary_recalls, primary_ndcgs, all_recalls, all_ndcgs = [], [], [], []
    seen_train_count = seen_validation_count = missing_catalog_count = unavailable_count = 0
    relevant_count = candidate_pairs = 0
    for user, labels in sorted(heldout.items()):
        seen = train_seen.get(user, set())
        seen_validation_user = validation_seen.get(user, set())
        candidates = catalog - seen - seen_validation_user
        relevant = labels & candidates
        seen_train_count += len(labels & seen)
        seen_validation_count += len(labels & seen_validation_user)
        missing_catalog_count += len(labels - catalog)
        unavailable_count += len(labels - relevant)
        relevant_count += len(relevant)
        candidate_pairs += len(candidates)
        scores = {item: model.predict(user, item) for item in sorted(candidates)}
        if any(not O.math.isfinite(score) for score in scores.values()):
            raise ValueError(f"locked MF config produced non-finite test score for user {user}")
        low, high = ((min((e.rating for e in train), default=0.0),
                      max((e.rating for e in train), default=0.0)))
        span = max(high - low, 1.0)
        bounds = (low - 2 * span, high + 2 * span)
        if any(score < bounds[0] or score > bounds[1] for score in scores.values()):
            raise ValueError(f"locked MF config exceeded train-derived score envelope for user {user}")
        ranked = sorted(candidates, key=lambda item: (-round(scores[item], 12), item))
        if relevant:
            recall, ndcg = O._metrics(ranked, relevant, k)
            primary_recalls.append(recall)
            primary_ndcgs.append(ndcg)
        recall_all, ndcg_all = O._all_positive_metrics(ranked, relevant, len(labels), k)
        all_recalls.append(recall_all)
        all_ndcgs.append(ndcg_all)
    primary_denominator = len(primary_recalls) or 1
    all_denominator = len(all_recalls) or 1
    return {
        "configuration": dict(parameters),
        "fit_scope": "train_only",
        "test_used_for_selection": False,
        "candidate_history": "train_and_validation",
        "evaluated_users": len(primary_recalls),
        "test_positive_users": len(heldout),
        "test_positive_items_seen_in_train": seen_train_count,
        "test_positive_items_seen_in_validation": seen_validation_count,
        "test_positive_items_missing_from_catalog": missing_catalog_count,
        "test_positive_items_unavailable_from_candidates": unavailable_count,
        "relevant_user_items": relevant_count,
        "candidate_user_pairs": candidate_pairs,
        "all_heldout_positive_user_items": sum(map(len, heldout.values())),
        "k": k,
        "metrics": {f"Recall@{k}": sum(primary_recalls) / primary_denominator,
                    f"NDCG@{k}": sum(primary_ndcgs) / primary_denominator},
        "metrics_all_test_positives": {
            f"Recall@{k}": sum(all_recalls) / all_denominator,
            f"NDCG@{k}": sum(all_ndcgs) / all_denominator,
        },
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--interactions", required=True, type=Path)
    parser.add_argument("--recipes", required=True, type=Path)
    parser.add_argument("--selection", required=True, type=Path,
                        help="JSON emitted by select_mf_hyperparameters.py")
    parser.add_argument("--cutoff", required=True)
    parser.add_argument("--test-cutoff", required=True,
                        help="inclusive validation cutoff; later partition is scored as test")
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
    if not O.math.isfinite(args.positive_rating):
        parser.error("--positive-rating must be finite")
    try:
        selection = json.loads(args.selection.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, ValueError, RecursionError) as exc:
        parser.error(f"cannot read selection JSON: {exc}")
    if not isinstance(selection, dict):
        parser.error("selection JSON root must be an object")
    raw_protocol = selection.get("protocol")
    if not isinstance(raw_protocol, dict):
        parser.error("selection JSON protocol must be an object")
    if selection.get("fit_scope") != "train_only" or selection.get("test_used_for_selection") is not False:
        parser.error("selection JSON does not declare train-only, validation-only protocol")
    if raw_protocol.get("validation_only_selection") is not True:
        parser.error("selection JSON is missing validation-only protocol marker")
    protocol = raw_protocol
    if protocol.get("version") != O.M2_PROTOCOL_VERSION:
        parser.error("selection JSON protocol version does not match locked evaluator")
    if (protocol.get("train_cutoff_inclusive") != args.cutoff or
            protocol.get("validation_cutoff_inclusive") != args.test_cutoff):
        parser.error("selection JSON cutoffs do not match locked evaluation cutoffs")
    if selection.get("selection_metric") != f"NDCG@{args.k}":
        parser.error("selection JSON metric does not match --k")
    parameters = selection.get("selected")
    try:
        validate_parameters(parameters)
    except ValueError as exc:
        parser.error(str(exc))
    selection_data = selection.get("selection_data")
    if not isinstance(selection_data, dict):
        parser.error("selection JSON is missing selection_data fingerprints")
    if selection_data.get("positive_rating") != args.positive_rating:
        parser.error("--positive-rating does not match selection JSON")
    if selection_data.get("k") != args.k:
        parser.error("--k does not match selection JSON")
    try:
        undated_gate = O.validate_undated_interaction_rate(
            args.interactions, args.test_cutoff,
            max_undated_row_rate=args.max_undated_row_rate)
        events, _ = O.load_foodcom_interactions(args.interactions)
        cutoff_events, interaction_stats = O.load_foodcom_interactions(args.interactions, cutoff=args.cutoff)
        train_features, recipe_stats = O.load_foodcom_features(args.recipes, cutoff=args.cutoff)
        features, _ = O.load_foodcom_features(args.recipes, cutoff=args.test_cutoff)
    except (OSError, ValueError) as exc:
        parser.error(f"cannot load input data: {exc}")
    try:
        train_quality_rates = O.validate_data_quality_window(
            args.interactions, args.recipes, cutoff=args.cutoff,
            max_invalid_row_rate=args.max_invalid_row_rate,
            max_missing_reference_rate=args.max_missing_reference_rate,
            max_duplicate_row_rate=args.max_duplicate_row_rate)
        train, validation, test = O.temporal_three_way_split(
            events, args.cutoff, args.test_cutoff)
        validation_quality_rates = O.validate_data_quality_window(
            args.interactions, args.recipes, after=args.cutoff, cutoff=args.test_cutoff,
            max_invalid_row_rate=args.max_invalid_row_rate,
            max_missing_reference_rate=args.max_missing_reference_rate,
            max_duplicate_row_rate=args.max_duplicate_row_rate)
        test_quality_rates = O.validate_data_quality_window(
            args.interactions, args.recipes, after=args.test_cutoff,
            catalog_cutoff=args.test_cutoff,
            max_invalid_row_rate=args.max_invalid_row_rate,
            max_missing_reference_rate=args.max_missing_reference_rate,
            max_duplicate_row_rate=args.max_duplicate_row_rate)
        train = [event for event in train if event.item_id in train_features]
        if selection_data.get("train_sha256") != O.interaction_fingerprint(train):
            parser.error("train partition does not match selection JSON")
        if selection_data.get("validation_sha256") != O.interaction_fingerprint(validation):
            parser.error("validation partition does not match selection JSON")
        candidate_catalog = set(train_features)
        if selection_data.get("candidate_catalog_sha256") != O.catalog_fingerprint(candidate_catalog):
            parser.error("candidate catalog does not match selection JSON")
        recomputed = O.select_mf_hyperparameters(
            train, validation, train_features, GRID,
            positive_rating=args.positive_rating, k=args.k)
        if parameters != recomputed["selected"]:
            parser.error("selected parameters do not match the validation winner")
        if selection.get("trials") != recomputed["trials"]:
            parser.error("selection trials do not match validation recomputation")
        result = evaluate_locked_mf(train, validation, test, features, parameters,
                                    positive_rating=args.positive_rating, k=args.k)
    except ValueError as exc:
        parser.error(str(exc))
    result["temporal_partitions"] = {
        "train_cutoff_inclusive": args.cutoff,
        "validation_cutoff_inclusive": args.test_cutoff,
        "fit_scope": "train_only",
        "selection_source": str(args.selection.resolve()),
        "test_metrics_used_for_selection": False,
    }
    result["quality_rates"] = train_quality_rates
    result["quality_rates_by_partition"] = {
        "train": train_quality_rates,
        "validation": validation_quality_rates,
        "test": test_quality_rates,
    }
    result["quality_thresholds"] = {
        "max_invalid_row_rate": args.max_invalid_row_rate,
        "max_missing_reference_rate": args.max_missing_reference_rate,
        "max_duplicate_row_rate": args.max_duplicate_row_rate,
        "max_undated_row_rate": args.max_undated_row_rate,
        "status": "provisional fixture defaults; not approved for real-data publication",
    }
    result["undated_interaction_gate"] = undated_gate
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
