"""Leakage-aware temporal evaluation helpers for the M2 ranker.

All popularity and recommendation signals are fitted from train events only.
The module does not download datasets or perform a global 5-core filter.
"""

import ast
import csv
import hashlib
import json
from dataclasses import dataclass
from datetime import date, datetime, timezone
import math
from pathlib import Path
import random
import sys
from typing import Iterable, Mapping

from recommender import HybridRecommender


csv.field_size_limit(min(sys.maxsize, 2**31 - 1))

M2_PROTOCOL_VERSION = "m2-global-cutoff-train-only-v1"


def interaction_fingerprint(events):
    rows = [[event.user_id, event.item_id, float(event.rating), event.timestamp.isoformat()]
            for event in events]
    payload = json.dumps(rows, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def catalog_fingerprint(item_ids):
    payload = json.dumps(sorted({str(item) for item in item_ids}),
                         ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


@dataclass(frozen=True)
class Interaction:
    user_id: str
    item_id: str
    rating: float
    timestamp: datetime


def _parse_timestamp(value: str) -> datetime:
    parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    if parsed.tzinfo is not None:
        parsed = parsed.astimezone(timezone.utc).replace(tzinfo=None)
    return parsed


def _cutoff_inclusive(cutoff):
    """Normalize an ISO date/datetime to the same inclusive UTC-naive cutoff as temporal_split."""
    if isinstance(cutoff, date) and not isinstance(cutoff, datetime):
        cutoff = datetime.combine(cutoff, datetime.max.time())
    elif isinstance(cutoff, str):
        value = cutoff.strip()
        try:
            day = date.fromisoformat(value)
        except ValueError:
            cutoff = _parse_timestamp(value)
        else:
            cutoff = datetime.combine(day, datetime.max.time())
    if not isinstance(cutoff, datetime):
        raise ValueError("cutoff must be an ISO date or datetime")
    if cutoff.tzinfo is not None:
        cutoff = cutoff.astimezone(timezone.utc).replace(tzinfo=None)
    return cutoff


def validate_undated_interaction_rate(path, cutoff, *, max_undated_row_rate=0.05):
    """Gate unassignable interaction dates before temporal data is used.

    The denominator is undated rows plus rows with valid dates at or before
    ``cutoff``. Valid later rows are outside this gate scope. Each bad-date
    source row is counted once for this check and is not assigned to a period.
    """
    if (isinstance(max_undated_row_rate, bool) or
            not isinstance(max_undated_row_rate, (int, float)) or
            not math.isfinite(max_undated_row_rate) or
            not 0 <= max_undated_row_rate <= 1):
        raise ValueError("max_undated_row_rate must be finite and in [0, 1]")
    cutoff_value = _cutoff_inclusive(cutoff)
    rows = undated_rows = dated_rows = dated_rows_in_scope = 0
    with Path(path).open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        required = {"user_id", "recipe_id", "rating", "date"}
        if not reader.fieldnames or not required.issubset(reader.fieldnames):
            raise ValueError("interactions CSV must contain user_id, recipe_id, rating, date")
        for row in reader:
            rows += 1
            try:
                timestamp = _parse_timestamp(row.get("date") or "")
            except (TypeError, ValueError, OverflowError):
                undated_rows += 1
                continue
            dated_rows += 1
            if timestamp <= cutoff_value:
                dated_rows_in_scope += 1
    if rows == 0:
        raise ValueError("interactions CSV is empty")
    if dated_rows == 0:
        raise ValueError("interactions CSV has no valid interaction dates")
    denominator = undated_rows + dated_rows_in_scope
    rate = undated_rows / denominator if denominator else 0.0
    result = {
        "undated_rows": undated_rows,
        "valid_date_rows_in_scope": dated_rows_in_scope,
        "valid_date_rows_after_cutoff": dated_rows - dated_rows_in_scope,
        "denominator_rows": denominator,
        "rate": rate,
        "max_rate": float(max_undated_row_rate),
        "cutoff_inclusive": cutoff_value.isoformat(),
        "rule": "undated rows + valid-date rows at or before cutoff; valid later rows excluded",
    }
    if rate > max_undated_row_rate:
        raise ValueError(
            f"undated interaction date rate {rate:.6g} exceeds configured maximum "
            f"{max_undated_row_rate:.6g} ({undated_rows}/{denominator} rows)"
        )
    return result


def load_foodcom_interactions(path, *, cutoff=None, after=None):
    """Load raw events; preserve duplicates for per-partition latest-event resolution.

    Contract: user_id/recipe_id are non-empty strings, date is ISO date/datetime,
    rating is finite in [0, 5], and rating zero is valid-but-excluded. Malformed
    rows are skipped and counted against all data rows (header excluded).
    """
    events = []
    stats = {"rows": 0, "visible_rows": 0, "future_rows": 0, "loaded": 0,
             "zero_rating": 0, "invalid": 0, "invalid_date": 0,
             "duplicate_user_item_rows": 0}
    cutoff_value = _cutoff_inclusive(cutoff) if cutoff is not None else None
    after_value = _cutoff_inclusive(after) if after is not None else None
    seen = set()
    with Path(path).open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        required = {"user_id", "recipe_id", "rating", "date"}
        if not reader.fieldnames or not required.issubset(reader.fieldnames):
            raise ValueError("interactions CSV must contain user_id, recipe_id, rating, date")
        for row in reader:
            if after_value is None:
                stats["rows"] += 1
            try:
                timestamp = _parse_timestamp(row.get("date") or "")
            except (TypeError, ValueError, OverflowError):
                if after_value is not None:
                    stats["rows"] += 1
                stats["invalid"] += 1
                stats["invalid_date"] += 1
                stats["visible_rows"] += 1  # unknown date is counted as invalid at every cutoff
                continue
            if cutoff_value is not None and timestamp > cutoff_value:
                stats["future_rows"] += 1
                continue
            if after_value is not None and timestamp <= after_value:
                continue
            if after_value is not None:
                stats["rows"] += 1
            stats["visible_rows"] += 1
            if None in row or any(value is None for value in row.values()):
                stats["invalid"] += 1
                continue
            user = str(row.get("user_id") or "").strip()
            item = str(row.get("recipe_id") or "").strip()
            try:
                rating = float(row.get("rating", ""))
            except (TypeError, ValueError, OverflowError):
                stats["invalid"] += 1
                continue
            if not user or not item or not math.isfinite(rating) or not 0 <= rating <= 5:
                stats["invalid"] += 1
                continue
            if rating == 0:
                stats["zero_rating"] += 1
                continue
            key = (user, item)
            if key in seen:
                stats["duplicate_user_item_rows"] += 1
            seen.add(key)
            events.append(Interaction(user, item, rating, timestamp))
            stats["loaded"] += 1
    return events, stats


def load_foodcom_features(path, *, cutoff=None, after=None):
    """Load recipe id/ingredients/tags/submitted as available at an inclusive cutoff.

    Rows submitted after cutoff are excluded before duplicate-ID resolution, so
    adding future metadata cannot change the as-of catalog or content features.
    """
    features = {}
    stats = {"rows": 0, "recipes": 0, "invalid_lists": 0,
             "empty_ids": 0, "duplicate_ids": 0, "invalid_submitted": 0,
             "future_submitted": 0, "invalid_rows": 0}
    cutoff_value = _cutoff_inclusive(cutoff) if cutoff is not None else None
    after_value = _cutoff_inclusive(after) if after is not None else None
    with Path(path).open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        required = {"id", "ingredients", "tags", "submitted"}
        if not reader.fieldnames or not required.issubset(reader.fieldnames):
            raise ValueError("recipes CSV must contain id, ingredients, tags, submitted")
        for row in reader:
            if after_value is None:
                stats["rows"] += 1
            try:
                submitted = _parse_timestamp(row.get("submitted") or "")
            except (TypeError, ValueError, OverflowError):
                if after_value is not None:
                    stats["rows"] += 1
                stats["invalid_submitted"] += 1
                stats["invalid_rows"] += 1
                continue
            if cutoff_value is not None and submitted > cutoff_value:
                if after_value is None:
                    stats["future_submitted"] += 1
                continue
            if after_value is not None and submitted <= after_value:
                continue
            if after_value is not None:
                stats["rows"] += 1
            if None in row or any(value is None for value in row.values()):
                stats["invalid_rows"] += 1
                continue
            item = str(row.get("id") or "").strip()
            if not item:
                stats["empty_ids"] += 1
                stats["invalid_rows"] += 1
                continue
            tags = set()
            row_invalid = False
            for column, prefix in (("ingredients", "ingredient:"), ("tags", "tag:")):
                raw = row.get(column) or ""
                try:
                    values = ast.literal_eval(raw) if raw else []
                except (TypeError, ValueError, SyntaxError):
                    stats["invalid_lists"] += 1
                    row_invalid = True
                    values = []
                if not isinstance(values, (list, tuple)):
                    stats["invalid_lists"] += 1
                    row_invalid = True
                    values = []
                tags.update(prefix + " ".join(str(value).casefold().split())
                            for value in values if str(value).strip())
            if row_invalid:
                stats["invalid_rows"] += 1
                continue
            if item in features:
                stats["duplicate_ids"] += 1
                continue
            features[item] = frozenset(tags)
            stats["recipes"] += 1
    return features, stats


def _quality_rates(interaction_stats, recipe_stats, all_recipe_ids, events):
    orphan = sum(event.item_id not in all_recipe_ids for event in events)
    undated = interaction_stats.get("invalid_date", 0)
    valid_date_rows = max(interaction_stats["rows"] - undated, 0)
    return {
        "interaction_invalid": max(interaction_stats["invalid"] - undated, 0) / max(valid_date_rows, 1),
        "recipe_invalid": recipe_stats["invalid_rows"] / max(recipe_stats["rows"], 1),
        "missing_recipe_reference": orphan / max(interaction_stats["loaded"], 1),
        "interaction_duplicate": interaction_stats["duplicate_user_item_rows"] / max(valid_date_rows, 1),
        "recipe_duplicate": recipe_stats["duplicate_ids"] / max(recipe_stats["rows"], 1),
        "denominators": {
            "interaction_invalid": "valid-date interaction rows; undated rows use the separate date gate",
            "recipe_invalid": "all recipe data rows, excluding header",
            "missing_recipe_reference": "loaded nonzero interactions",
            "interaction_duplicate": "valid-date interaction rows; undated rows use the separate date gate",
            "recipe_duplicate": "recipe rows visible at the relevant cutoff",
        },
    }


def _check_quality_rates(rates, *, max_invalid_rate, max_missing_reference_rate, max_duplicate_rate):
    for name in ("interaction_invalid", "recipe_invalid"):
        if rates[name] > max_invalid_rate:
            raise ValueError(f"{name} rate {rates[name]:.6g} exceeds configured maximum {max_invalid_rate:.6g}")
    if rates["missing_recipe_reference"] > max_missing_reference_rate:
        raise ValueError("missing_recipe_reference rate exceeds configured maximum")
    if max(rates["interaction_duplicate"], rates["recipe_duplicate"]) > max_duplicate_rate:
        raise ValueError("duplicate row rate exceeds configured maximum")


def validate_data_quality(interaction_stats, recipe_stats, interactions, recipe_ids, *,
                          max_invalid_row_rate=0.05, max_missing_reference_rate=0.05,
                          max_duplicate_row_rate=0.05):
    """Validate quality using rows visible at the caller's temporal cutoff."""
    thresholds = {
        "max_invalid_row_rate": max_invalid_row_rate,
        "max_missing_reference_rate": max_missing_reference_rate,
        "max_duplicate_row_rate": max_duplicate_row_rate,
    }
    for name, value in thresholds.items():
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or not 0 <= value <= 1:
            raise ValueError(f"{name} must be finite and in [0, 1]")
    undated = interaction_stats.get("invalid_date", 0)
    visible_interaction_rows = max(
        interaction_stats.get("visible_rows", interaction_stats["rows"]) - undated, 0)
    irows = max(visible_interaction_rows, 1)
    rrows = max(recipe_stats["rows"] - recipe_stats.get("future_submitted", 0), 1)
    events = list(interactions)
    orphan = sum(event.item_id not in recipe_ids for event in events)
    rates = {
        "interaction_invalid": max(interaction_stats["invalid"] - undated, 0) / irows,
        "recipe_invalid": recipe_stats["invalid_rows"] / rrows,
        "missing_recipe_reference": orphan / max(len(events), 1),
        "interaction_duplicate": interaction_stats["duplicate_user_item_rows"] / irows,
        "recipe_duplicate": recipe_stats["duplicate_ids"] / rrows,
        "denominators": {
            "interaction_invalid": "valid-date interaction rows in this window; undated rows are checked by the separate undated-date gate",
            "recipe_invalid": "recipe rows with submitted at or before cutoff plus rows with invalid/missing submitted",
            "missing_recipe_reference": "loaded nonzero interactions dated at or before cutoff",
            "interaction_duplicate": "valid-date interaction rows in this window; undated rows are checked by the separate undated-date gate",
            "recipe_duplicate": "recipe rows with submitted at or before cutoff plus rows with invalid/missing submitted",
        },
        "sample_counts": {"interaction_rows_visible": visible_interaction_rows,
                          "recipe_rows_visible": recipe_stats["rows"] - recipe_stats.get("future_submitted", 0),
                          "loaded_interactions_visible": len(events)},
        "invalid_recipe_submitted_dates": recipe_stats.get("invalid_submitted", 0),
        "invalid_recipe_submitted_dates_rule": (
            "reported separately; each unparseable/missing submitted row is already counted once "
            "in recipe_invalid numerator and recipe_rows_visible denominator"),
    }
    rates["empty_samples"] = [name for name, count in rates["sample_counts"].items() if count == 0]
    _check_quality_rates(rates, max_invalid_rate=max_invalid_row_rate,
                         max_missing_reference_rate=max_missing_reference_rate,
                         max_duplicate_rate=max_duplicate_row_rate)
    return rates


def validate_data_quality_window(interactions_path, recipes_path, *, after=None, cutoff=None,
                                 catalog_cutoff=None,
                                 max_invalid_row_rate=0.05,
                                 max_missing_reference_rate=0.05,
                                 max_duplicate_row_rate=0.05):
    """Validate one half-open temporal data window against its as-of catalog.

    Interaction quality is scoped to its half-open window. Recipe quality and
    orphan references are scoped to the cumulative catalog available at
    ``catalog_cutoff`` (defaulting to ``cutoff``). Rows with unparseable dates
    cannot be assigned and count once as invalid in each checked catalog; they
    never enter the usable catalog. Valid future recipe rows are skipped before
    row shape or ID checks.
    """
    events, interaction_stats = load_foodcom_interactions(
        interactions_path, after=after, cutoff=cutoff)
    if catalog_cutoff is None:
        catalog_cutoff = cutoff
    catalog, recipe_stats = load_foodcom_features(recipes_path, cutoff=catalog_cutoff)
    return validate_data_quality(
        interaction_stats, recipe_stats, events, set(catalog),
        max_invalid_row_rate=max_invalid_row_rate,
        max_missing_reference_rate=max_missing_reference_rate,
        max_duplicate_row_rate=max_duplicate_row_rate)


def temporal_split(events: Iterable[Interaction], cutoff):
    """Split globally; a date cutoff includes that whole calendar day."""
    if isinstance(cutoff, date) and not isinstance(cutoff, datetime):
        cutoff = datetime.combine(cutoff, datetime.max.time())
    if isinstance(cutoff, str):
        value = cutoff.strip()
        try:
            cutoff_date = date.fromisoformat(value)
        except ValueError:
            cutoff = _parse_timestamp(value)
        else:
            cutoff = datetime.combine(cutoff_date, datetime.max.time())
    if not isinstance(cutoff, datetime):
        raise ValueError("cutoff must be an ISO date or datetime")
    if cutoff.tzinfo is not None:
        cutoff = cutoff.astimezone(timezone.utc).replace(tzinfo=None)
    train = [event for event in events if event.timestamp <= cutoff]
    test = [event for event in events if event.timestamp > cutoff]
    if any(event.timestamp > cutoff for event in train) or any(event.timestamp <= cutoff for event in test):
        raise AssertionError("temporal partition invariant failed")
    return train, test


def temporal_three_way_split(events: Iterable[Interaction], train_cutoff, test_cutoff):
    """Return non-empty train, validation, test partitions at ordered cutoffs."""
    development, test = temporal_split(events, test_cutoff)
    train, validation = temporal_split(development, train_cutoff)
    if not train:
        raise ValueError("temporal split produced an empty train partition")
    if not validation:
        raise ValueError("temporal split produced an empty validation partition; check ordered cutoffs and data dates")
    if not test:
        raise ValueError("temporal split produced an empty test partition; check test cutoff and data dates")
    return train, validation, test


def _latest_unique(events):
    latest = {}
    for index, event in enumerate(events):
        key = (event.user_id, event.item_id)
        current = latest.get(key)
        if current is None or (event.timestamp, index) >= (current[0].timestamp, current[1]):
            latest[key] = (event, index)
    return [pair[0] for pair in latest.values()]


def _metrics(recommended, relevant, k):
    top = recommended[:k]
    hits = sum(item in relevant for item in top)
    recall = hits / len(relevant) if relevant else 0.0
    dcg = sum(1 / math.log2(rank + 2) for rank, item in enumerate(top) if item in relevant)
    ideal_hits = min(len(relevant), k)
    idcg = sum(1 / math.log2(rank + 2) for rank in range(ideal_hits))
    return recall, dcg / idcg if idcg else 0.0


def _all_positive_metrics(recommended, eligible_relevant, total_relevant, k):
    top = recommended[:k]
    hits = sum(item in eligible_relevant for item in top)
    dcg = sum(1 / math.log2(rank + 2) for rank, item in enumerate(top)
              if item in eligible_relevant)
    ideal_hits = min(total_relevant, k)
    idcg = sum(1 / math.log2(rank + 2) for rank in range(ideal_hits))
    return (hits / total_relevant if total_relevant else 0.0,
            dcg / idcg if idcg else 0.0)


def select_mf_hyperparameters(train_events, validation_events, item_ids, grid, *,
                              positive_rating=4.0, k=10):
    """Select MF settings on validation only; this API has no test input."""
    if k <= 0:
        raise ValueError("k must be a positive integer")
    train = _latest_unique(list(train_events))
    validation = _latest_unique(list(validation_events))
    train_ratings = [float(event.rating) for event in train]
    rating_bounds = None
    if train_ratings:
        low, high = min(train_ratings), max(train_ratings)
        # Allow extrapolation by two observed rating spans on either side;
        # a one-point floor keeps constant-rating train sets meaningful.
        span = max(high - low, 1.0)
        rating_bounds = (low - 2.0 * span, high + 2.0 * span)
    catalog = {str(item) for item in item_ids}
    catalog.update(event.item_id for event in train)
    seen = {}
    for event in train:
        seen.setdefault(event.user_id, set()).add(event.item_id)
    heldout = {}
    for event in validation:
        if event.rating >= positive_rating:
            heldout.setdefault(event.user_id, set()).add(event.item_id)
    rows = []
    invalid_configurations = []
    for params in grid:
        mf = _MatrixFactorization(train, seed=0, **params)
        recalls, ndcgs = [], []
        invalid_prediction = None
        for user, labels in sorted(heldout.items()):
            candidates = catalog - seen.get(user, set())
            relevant = labels & candidates
            if not relevant:
                continue
            scores = {item: mf.predict(user, item) for item in sorted(candidates)}
            if any(not math.isfinite(score) for score in scores.values()):
                invalid_prediction = f"non-finite prediction for user {user}"
                break
            if rating_bounds is not None and any(
                    score < rating_bounds[0] or score > rating_bounds[1]
                    for score in scores.values()):
                invalid_prediction = (f"prediction outside train-derived envelope "
                                      f"[{rating_bounds[0]:g}, {rating_bounds[1]:g}] for user {user}")
                break
            ranked = sorted(candidates, key=lambda item: (-round(scores[item], 12), item))
            recall, ndcg = _metrics(ranked, relevant, k)
            recalls.append(recall)
            ndcgs.append(ndcg)
        if invalid_prediction:
            invalid_configurations.append({**params, "invalid_reason": invalid_prediction})
            continue
        evaluated = len(recalls)
        if not evaluated:
            raise ValueError("validation has no evaluable users with positive items in the candidate catalog")
        row = {**params, "evaluated_users": evaluated,
               f"Recall@{k}": sum(recalls) / evaluated,
               f"NDCG@{k}": sum(ndcgs) / evaluated}
        rows.append(row)
    if not rows:
        if invalid_configurations:
            raise ValueError("no valid MF configurations: all configurations produced invalid predictions")
        raise ValueError("hyperparameter grid must not be empty")
    # Maximize NDCG, then Recall; ties prefer the smaller/shorter MF model.
    rows.sort(key=lambda row: (-row[f"NDCG@{k}"], -row[f"Recall@{k}"],
                               row["factors"], row["epochs"],
                               row["learning_rate"], row["regularization"]))
    return {"selected": {key: rows[0][key] for key in
                          ("factors", "epochs", "learning_rate", "regularization")},
            "validation_metrics": rows[0], "trials": rows,
            "invalid_configurations": invalid_configurations,
            "selection_metric": f"NDCG@{k}", "tie_break": "Recall descending, then factors/epochs/learning_rate/regularization ascending",
            "fit_scope": "train_only", "test_used_for_selection": False}


class _MatrixFactorization:
    """Small deterministic explicit-rating MF baseline fitted only on train."""

    def __init__(self, events, *, seed=0, factors=8, epochs=60, learning_rate=0.01, regularization=0.02):
        self.mean = sum(event.rating for event in events) / len(events) if events else 0.0
        self.user_bias = {}
        self.item_bias = {}
        users = sorted({event.user_id for event in events})
        items = sorted({event.item_id for event in events})
        rng = random.Random(seed)
        p = {user: [rng.uniform(-0.05, 0.05) for _ in range(factors)] for user in users}
        q = {item: [rng.uniform(-0.05, 0.05) for _ in range(factors)] for item in items}
        self.user_bias = {user: 0.0 for user in users}
        self.item_bias = {item: 0.0 for item in items}
        ordered_events = sorted(events, key=lambda row: (row.user_id, row.item_id))
        for _ in range(epochs):
            for event in ordered_events:
                user, item = event.user_id, event.item_id
                pu, qi = p[user], q[item]
                prediction = self.mean + self.user_bias[user] + self.item_bias[item] + sum(x * y for x, y in zip(pu, qi))
                error = event.rating - prediction
                old_pu, old_qi = pu[:], qi[:]
                self.user_bias[user] += learning_rate * (error - regularization * self.user_bias[user])
                self.item_bias[item] += learning_rate * (error - regularization * self.item_bias[item])
                for index in range(factors):
                    pu[index] += learning_rate * (error * old_qi[index] - regularization * old_pu[index])
                    qi[index] += learning_rate * (error * old_pu[index] - regularization * old_qi[index])
        self.user_factors, self.item_factors = p, q

    def predict(self, user, item):
        pu = self.user_factors.get(user)
        qi = self.item_factors.get(item)
        dot = sum(x * y for x, y in zip(pu, qi)) if pu is not None and qi is not None else 0.0
        return self.mean + self.user_bias.get(user, 0.0) + self.item_bias.get(item, 0.0) + dot


def select_mf_content_weight(train_events, validation_events, item_features, item_ids, *,
                             alpha_grid=(0.0, 0.25, 0.5, 0.75, 1.0),
                             positive_rating=4.0, min_history=10, k=10):
    """Select blend weight on validation only; each trial fits train only."""
    trials = []
    alphas = list(alpha_grid)
    if not alphas:
        raise ValueError("alpha grid must not be empty")
    if any(isinstance(a, bool) or not isinstance(a, (int, float)) or not math.isfinite(a) or not 0 <= a <= 1
           for a in alphas):
        raise ValueError("alpha values must be finite numbers in [0, 1]")
    for alpha in alphas:
        result = evaluate_temporal_split(
            train_events, validation_events, item_features, item_ids,
            positive_rating=positive_rating, min_history=min_history, k=k,
            mf_content_alpha=alpha)
        metric = result["metrics"]["mf_content"]
        if result["evaluated_users"] == 0:
            raise ValueError("validation has no evaluable users with positive items in the candidate catalog")
        trials.append({"alpha": alpha, "evaluated_users": result["evaluated_users"],
                       f"Recall@{k}": metric[f"Recall@{k}"], f"NDCG@{k}": metric[f"NDCG@{k}"]})
    trials.sort(key=lambda row: (-row[f"NDCG@{k}"], -row[f"Recall@{k}"], row["alpha"]))
    return {"selected_alpha": trials[0]["alpha"], "trials": trials,
            "selection_metric": f"NDCG@{k}", "tie_break": "Recall descending, then alpha ascending",
            "fit_scope": "train_only", "test_used_for_selection": False}

def evaluate_temporal_split(train_events, test_events, item_features: Mapping,
                            item_ids: Iterable[str], *, positive_rating=4.0,
                            min_history=10, k=10, candidate_history_events=(), mf_content_alpha=0.0):
    """Evaluate hybrid and score components on identical held-out candidates."""
    if k <= 0:
        raise ValueError("k must be a positive integer")
    train_events, test_events = list(train_events), list(test_events)
    train = _latest_unique(train_events)
    test = _latest_unique(test_events)
    model = HybridRecommender(
        item_features,
        [(event.user_id, event.item_id, event.rating) for event in train],
        positive_rating=positive_rating, min_history=min_history,
    )
    mf = _MatrixFactorization(train, seed=0)
    catalog = {str(item) for item in item_ids}
    catalog.update(event.item_id for event in train)
    train_seen = {}
    train_positive_by_user = {}
    for event in train:
        train_seen.setdefault(event.user_id, set()).add(event.item_id)
        if event.rating >= positive_rating:
            train_positive_by_user[event.user_id] = train_positive_by_user.get(event.user_id, 0) + 1
    validation_seen = {}
    for event in candidate_history_events:
        validation_seen.setdefault(event.user_id, set()).add(event.item_id)
    heldout = {}
    for event in test:
        if event.rating >= positive_rating:
            heldout.setdefault(event.user_id, set()).add(event.item_id)
    globally_seen_items = {event.item_id for event in train}
    item_group_names = ("seen_in_train_any_user", "new_to_train_catalog")
    group_stats = {
        name: {
            "positive_user_items": 0,
            "positive_users": set(),
            "outside_catalog_positive_user_items": 0,
            "unavailable_in_catalog_positive_user_items": 0,
            "candidate_positive_user_items": 0,
            "candidate_positive_users": set(),
            "sums": {method: [0.0, 0.0] for method in
                     ("hybrid", "popularity", "content", "collaborative", "mf", "mf_content")},
        }
        for name in item_group_names
    }
    if not 0.0 <= mf_content_alpha <= 1.0:
        raise ValueError("mf_content_alpha must be in [0, 1]")
    methods = ("hybrid", "popularity", "content", "collaborative", "mf", "mf_content")
    sums = {method: [0.0, 0.0] for method in methods}
    all_sums = {method: [0.0, 0.0] for method in methods}
    cohort_sums = {}
    zero_scores = {method: {"zero": 0, "total": 0} for method in methods}
    eval_users = cold_start_users = no_candidate_users = seen_positive_items = 0
    seen_validation_positive_items = 0
    cold_start_evaluated = no_positive_history_users = no_positive_history_evaluated = 0
    missing_catalog_positive_items = unavailable_positive_items = 0
    candidate_count = relevant_count = all_candidate_count = 0
    for user, relevant_all in heldout.items():
        seen = train_seen.get(user, set())
        if not seen:
            cold_start_users += 1
        user_positive_history = train_positive_by_user.get(user, 0)
        if seen and not user_positive_history:
            no_positive_history_users += 1
        seen_validation = validation_seen.get(user, set())
        candidates = catalog - seen - seen_validation
        missing_catalog_positive_items += len(relevant_all - catalog)
        seen_positive_items += len(relevant_all & seen)
        seen_validation_positive_items += len(relevant_all & seen_validation)
        relevant = relevant_all & candidates
        group_relevant = {
            "seen_in_train_any_user": relevant & globally_seen_items,
            "new_to_train_catalog": relevant - globally_seen_items,
        }
        group_all = {
            "seen_in_train_any_user": relevant_all & globally_seen_items,
            "new_to_train_catalog": relevant_all - globally_seen_items,
        }
        for name in item_group_names:
            stats = group_stats[name]
            labels = group_all[name]
            available = group_relevant[name]
            stats["positive_user_items"] += len(labels)
            if labels:
                stats["positive_users"].add(user)
            stats["outside_catalog_positive_user_items"] += len(labels - catalog)
            stats["unavailable_in_catalog_positive_user_items"] += len((labels & catalog) - candidates)
            stats["candidate_positive_user_items"] += len(available)
            if available:
                stats["candidate_positive_users"].add(user)
        unavailable_positive_items += len(relevant_all - relevant)
        all_candidate_count += len(candidates)
        if not relevant:
            no_candidate_users += 1
        else:
            eval_users += 1
            candidate_count += len(candidates)
            relevant_count += len(relevant)
            if not seen:
                cold_start_evaluated += 1
            if seen and not user_positive_history:
                no_positive_history_evaluated += 1
        rows = model.recommend(user, candidates, limit=max(len(candidates), 1))
        content_scores = {row.item_id: row.content_score for row in rows}
        mixed_scores = {}
        for item in candidates:
            if user in getattr(mf, "user_factors", {}) and item in getattr(mf, "item_factors", {}):
                normalized_mf = max(0.0, min(1.0, (mf.predict(user, item) - 1.0) / 4.0))
                mixed_scores[item] = mf_content_alpha * normalized_mf + (1.0 - mf_content_alpha) * content_scores[item]
            else:
                mixed_scores[item] = content_scores[item]
        ranked = {
            "hybrid": [row.item_id for row in rows],
            "popularity": [row.item_id for row in sorted(
                rows, key=lambda row: (-row.popularity_score, row.item_id))],
            "content": [row.item_id for row in sorted(
                rows, key=lambda row: (-round(row.content_score, 12), row.item_id))],
            "collaborative": [row.item_id for row in sorted(
                rows, key=lambda row: (-round(row.collaborative_score, 12), row.item_id))],
            "mf": sorted(candidates, key=lambda item: (-round(mf.predict(user, item), 12), item)),
            "mf_content": sorted(candidates, key=lambda item: (-round(mixed_scores[item], 12), item)),
        }
        score_arrays = {
            "hybrid": [row.score for row in rows],
            "popularity": [row.popularity_score for row in rows],
            "content": [row.content_score for row in rows],
            "collaborative": [row.collaborative_score for row in rows],
            "mf": [mf.predict(user, item) for item in candidates],
            "mf_content": [mixed_scores[row.item_id] for row in rows],
        }
        for method, scores in score_arrays.items():
            zero_scores[method]["zero"] += sum(round(score, 12) == 0 for score in scores)
            zero_scores[method]["total"] += len(scores)
        for method in methods:
            if relevant:
                recall, ndcg = _metrics(ranked[method], relevant, k)
                sums[method][0] += recall
                sums[method][1] += ndcg
            for name in item_group_names:
                group_labels = group_relevant[name]
                if group_labels:
                    _, group_ndcg = _metrics(ranked[method], group_labels, k)
                    group_recall = len(set(ranked[method][:k]) & group_labels) / len(group_labels)
                    group_stats[name]["sums"][method][0] += group_recall
                    group_stats[name]["sums"][method][1] += group_ndcg
            all_recall, all_ndcg = _all_positive_metrics(
                ranked[method], relevant, len(relevant_all), k
            )
            all_sums[method][0] += all_recall
            all_sums[method][1] += all_ndcg
        if relevant:
            cohort = ("cold_start" if not seen else
                      "history_no_positive" if not user_positive_history else "warm_positive_history")
            bucket = cohort_sums.setdefault(cohort, {"users": 0,
                "scores": {method: [0.0, 0.0] for method in methods}})
            bucket["users"] += 1
            for method in methods:
                recall, ndcg = _metrics(ranked[method], relevant, k)
                bucket["scores"][method][0] += recall
                bucket["scores"][method][1] += ndcg
    denominator = eval_users or 1
    all_denominator = len(heldout) or 1
    cohort_metrics = {}
    for cohort, bucket in cohort_sums.items():
        cohort_metrics[cohort] = {
            "users": bucket["users"],
            "metrics": {method: {f"Recall@{k}": bucket["scores"][method][0] / bucket["users"],
                                 f"NDCG@{k}": bucket["scores"][method][1] / bucket["users"]}
                        for method in methods},
        }
    item_group_metrics = {}
    for name in item_group_names:
        stats = group_stats[name]
        group_users = len(stats["candidate_positive_users"])
        positive_users = len(stats["positive_users"])
        if stats["positive_user_items"] == 0:
            status = "empty_no_positive_labels"
        elif group_users == 0:
            status = "no_evaluable_users"
        else:
            status = "ok"
        item_group_metrics[name] = {
            "status": status,
            "positive_user_items": stats["positive_user_items"],
            "positive_users": positive_users,
            "outside_catalog_positive_user_items": stats["outside_catalog_positive_user_items"],
            "unavailable_in_catalog_positive_user_items": stats["unavailable_in_catalog_positive_user_items"],
            "candidate_positive_user_items": stats["candidate_positive_user_items"],
            "users_with_candidate_positive": group_users,
            "users_without_candidate_positive": positive_users - group_users,
            "macro_denominator": group_users,
            "denominator_rule": "users with at least one positive label in this group remaining in the shared candidate set",
            "ranking_rule": "all candidates ranked together; top-k is not recomputed by group",
            "metrics": ({method: {f"Recall@{k}": stats["sums"][method][0] / group_users,
                                   f"NDCG@{k}": stats["sums"][method][1] / group_users}
                         for method in methods} if group_users else None),
        }
    return {
        "train_events": len(train),
        "train_duplicates_removed": len(train_events) - len(train),
        "test_events": len(test),
        "test_duplicates_removed": len(test_events) - len(test),
        "test_positive_users": len(heldout),
        "test_positive_items_seen_in_train": seen_positive_items,
        "test_positive_items_seen_in_validation": seen_validation_positive_items,
        "test_positive_items_missing_from_catalog": missing_catalog_positive_items,
        "test_positive_items_unavailable_from_candidates": unavailable_positive_items,
        "evaluated_users": eval_users,
        "cold_start_users": cold_start_users,
        "cold_start_users_evaluated": cold_start_evaluated,
        "cold_start_users_without_candidate_relevant": cold_start_users - cold_start_evaluated,
        "users_with_history_no_positive": no_positive_history_users,
        "users_with_history_no_positive_evaluated": no_positive_history_evaluated,
        "users_without_candidate_relevant": no_candidate_users,
        "candidate_user_pairs": candidate_count,
        "all_heldout_user_candidate_pairs": all_candidate_count,
        "relevant_user_items": relevant_count,
        "all_heldout_positive_user_items": sum(len(items) for items in heldout.values()),
        "k": k,
        "metrics": {method: {f"Recall@{k}": sums[method][0] / denominator,
                              f"NDCG@{k}": sums[method][1] / denominator}
                    for method in methods},
        "metrics_all_test_positives": {
            method: {f"Recall@{k}": all_sums[method][0] / all_denominator,
                     f"NDCG@{k}": all_sums[method][1] / all_denominator}
            for method in methods
        },
        "score_diagnostics": {
            method: {"zero_score_candidates": row["zero"],
                     "candidate_scores": row["total"],
                     "zero_score_fraction": row["zero"] / row["total"] if row["total"] else 0.0}
            for method, row in zero_scores.items()
        },
        "metrics_by_user_cohort": cohort_metrics,
        "metrics_by_global_train_item_group": item_group_metrics,
        "fit_scope": "train_only",
        "split_scope": "global_time_cutoff",
    }
