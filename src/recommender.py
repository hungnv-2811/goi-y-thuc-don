"""Lightweight hybrid item ranker for the first M2 integration step.

The caller supplies only candidates that already passed diet, allergy, and
planner constraints. This module ranks candidates; it never creates or edits
menus or ingredient amounts.
"""

from collections import Counter, defaultdict
import csv
from dataclasses import dataclass
import math
from pathlib import Path
from typing import Iterable, Mapping


@dataclass(frozen=True)
class Recommendation:
    item_id: str
    score: float
    content_score: float
    collaborative_score: float
    popularity_score: float
    method: str


def features_from_rows(catalog_rows, formula_rows):
    """Build item features from the repository's catalog/formula CSV rows."""
    result = {}
    for row in catalog_rows:
        item_id = str(row.get("ma_mon", "")).strip()
        if not item_id:
            continue
        tags = set()
        group = str(row.get("nhom", "")).strip()
        if group:
            tags.add("dish_group:" + group)
        for meal in str(row.get("bua", "")).split(";"):
            if meal.strip():
                tags.add("meal:" + meal.strip())
        for field in ("chay", "thuy_san"):
            if str(row.get(field, "0")).strip() == "1":
                tags.add(field)
        result[item_id] = tags
    for row in formula_rows:
        item_id = str(row.get("ma_mon", "")).strip()
        ingredient_id = str(row.get("ma_vdd", "")).strip()
        if item_id in result and ingredient_id:
            result[item_id].add("ingredient:" + ingredient_id)
    return {item_id: frozenset(tags) for item_id, tags in result.items()}


def load_dish_features(data_dir=None):
    """Read content features from dishes_catalog.csv and cong_thuc_can_do.csv."""
    data_dir = Path(data_dir) if data_dir is not None else Path(__file__).resolve().parents[1] / "data"
    paths = (data_dir / "dishes_catalog.csv", data_dir / "cong_thuc_can_do.csv")
    rows = []
    for path in paths:
        with path.open(encoding="utf-8-sig", newline="") as stream:
            rows.append(list(csv.DictReader(stream)))
    return features_from_rows(*rows)


class HybridRecommender:
    """Combine binary content similarity and item-item collaborative signal.

    `features` maps item IDs to stable tags (for example ingredient codes,
    ingredient groups, or dish categories). `interactions` contains unique
    (user_id, item_id, rating) rows with ratings from 1 to 5. Duplicate
    user/item pairs are rejected so the caller must resolve repeated events.

    Collaborative weight grows linearly with the number of positive ratings
    until `min_history`; it is capped at 0.7 so the content signal remains
    available. For a user with interaction history, popularity is only a tie
    breaker after the same hybrid score is used for every candidate. A new
    user is ranked by popularity.
    """

    def __init__(self, features: Mapping[str, Iterable[str]], interactions=(),
                 *, positive_rating: float = 4.0, min_history: int = 10):
        if not 1 <= positive_rating <= 5:
            raise ValueError("positive_rating must be in [1, 5]")
        if not isinstance(min_history, int) or min_history < 1:
            raise ValueError("min_history must be a positive integer")
        self.features = {}
        for item_id, values in features.items():
            if isinstance(values, str):
                values = (values,)
            self.features[str(item_id)] = frozenset(str(value) for value in values if value)
        self.positive_rating = float(positive_rating)
        self.min_history = min_history
        self.ratings = defaultdict(dict)
        self.item_users = defaultdict(set)
        self.popularity = Counter()
        seen_pairs = set()
        for user_id, item_id, rating in interactions:
            user_id, item_id = str(user_id), str(item_id)
            rating = float(rating)
            if not math.isfinite(rating) or not 1 <= rating <= 5:
                raise ValueError("ratings must be finite values in [1, 5]")
            pair = (user_id, item_id)
            if pair in seen_pairs:
                raise ValueError("duplicate user/item interaction")
            seen_pairs.add(pair)
            self.ratings[user_id][item_id] = rating
            if rating >= self.positive_rating:
                self.item_users[item_id].add(user_id)
                self.popularity[item_id] += 1

    @staticmethod
    def _cosine(left, right):
        if not left or not right:
            return 0.0
        return len(left & right) / math.sqrt(len(left) * len(right))

    def recommend(self, user_id: str, candidates: Iterable[str], *, limit: int = 10):
        """Return ranked candidates without changing the supplied candidate set."""
        if not isinstance(limit, int) or limit < 1:
            raise ValueError("limit must be a positive integer")
        user_id = str(user_id)
        history = self.ratings.get(user_id, {})
        positive_items = [item for item, rating in history.items()
                          if rating >= self.positive_rating]
        positive_count = len(positive_items)
        alpha = min(positive_count / self.min_history, 1.0) * 0.7
        profile = frozenset().union(*(self.features.get(item, frozenset())
                                      for item in positive_items))
        max_popularity = max(self.popularity.values(), default=0)
        candidate_ids = list(dict.fromkeys(str(item) for item in candidates))
        candidate_ids = [item for item in candidate_ids if item not in history]
        results = []
        for item_id in candidate_ids:
            item_features = self.features.get(item_id, frozenset())
            content = self._cosine(profile, item_features)
            item_users = self.item_users.get(item_id, set())
            if positive_items:
                similarities = [self._cosine(item_users, self.item_users.get(seen, set()))
                                for seen in positive_items]
                collaborative = math.fsum(similarities) / len(similarities)
            else:
                collaborative = 0.0
            popularity = (self.popularity[item_id] / max_popularity) if max_popularity else 0.0
            if history:
                score = (1.0 - alpha) * content + alpha * collaborative
                method = "hybrid"
            else:
                score = popularity
                method = "popularity"
            results.append(Recommendation(item_id, score, content, collaborative,
                                           popularity, method))
        results.sort(key=lambda row: (-round(row.score, 12),
                                      -row.popularity_score, row.item_id))
        return results[:limit]
