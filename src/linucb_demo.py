"""Offline LinUCB teaching demo using a tiny, explicitly synthetic menu."""
from __future__ import annotations

import argparse
import math
import random
from dataclasses import dataclass


@dataclass(frozen=True)
class Dish:
    name: str
    chicken: float
    vegetable: float
    spicy: float


DISHES = (
    Dish("Gà gừng", 1.0, 0.0, 0.0),
    Dish("Gà rau cay", 1.0, 1.0, 1.0),
    Dish("Đậu phụ rau", 0.0, 1.0, 0.0),
    Dish("Cà ri rau", 0.0, 1.0, 1.0),
    Dish("Cơm gà", 1.0, 0.0, 0.0),
)


PROFILES = {
    "ga": (1.0, 0.2, 0.1),
    "rau": (0.1, 1.0, 0.2),
    "cay": (0.3, 0.5, 1.0),
}


def features(profile: tuple[float, float, float], dish: Dish) -> tuple[float, ...]:
    """Intercept plus preference/action interactions, all fixed by this demo."""
    chicken, vegetable, spicy = profile
    return (1.0, chicken * dish.chicken, vegetable * dish.vegetable, spicy * dish.spicy)


def dot(left: tuple[float, ...], right: tuple[float, ...]) -> float:
    return sum(a * b for a, b in zip(left, right))


def solve(matrix: list[list[float]], vector: list[float]) -> list[float]:
    """Small Gauss-Jordan solver; matrices here are only 4 by 4."""
    n = len(vector)
    augmented = [row[:] + [vector[i]] for i, row in enumerate(matrix)]
    for col in range(n):
        pivot = max(range(col, n), key=lambda row: abs(augmented[row][col]))
        if abs(augmented[pivot][col]) < 1e-12:
            raise ValueError("matrix is singular")
        augmented[col], augmented[pivot] = augmented[pivot], augmented[col]
        scale = augmented[col][col]
        augmented[col] = [value / scale for value in augmented[col]]
        for row in range(n):
            if row == col:
                continue
            factor = augmented[row][col]
            augmented[row] = [a - factor * b for a, b in zip(augmented[row], augmented[col])]
    return [augmented[row][-1] for row in range(n)]


def quadratic_inverse(matrix: list[list[float]], vector: tuple[float, ...]) -> float:
    solved = solve(matrix, list(vector))
    return dot(vector, tuple(solved))


class LinUCB:
    def __init__(self, n_arms: int, dimension: int, alpha: float = 0.8, ridge: float = 1.0):
        if n_arms < 1 or dimension < 1 or alpha < 0 or ridge <= 0:
            raise ValueError("invalid LinUCB configuration")
        self.n_arms = n_arms
        self.dimension = dimension
        self.alpha = alpha
        self.A = [[[ridge if row == col else 0.0 for col in range(dimension)]
                   for row in range(dimension)] for _ in range(n_arms)]
        self.b = [[0.0] * dimension for _ in range(n_arms)]
        self.counts = [0] * n_arms

    def scores(self, vectors: list[tuple[float, ...]]) -> list[float]:
        if len(vectors) != self.n_arms or any(len(x) != self.dimension for x in vectors):
            raise ValueError("one correctly sized feature vector is required per arm")
        result = []
        for arm, x in enumerate(vectors):
            theta = solve(self.A[arm], self.b[arm])
            uncertainty = math.sqrt(max(0.0, quadratic_inverse(self.A[arm], x)))
            result.append(dot(x, tuple(theta)) + self.alpha * uncertainty)
        return result

    def choose(self, vectors: list[tuple[float, ...]]) -> int:
        scores = self.scores(vectors)
        return max(range(self.n_arms), key=lambda arm: (scores[arm], -arm))

    def update(self, arm: int, x: tuple[float, ...], reward: float) -> None:
        if not 0 <= arm < self.n_arms or len(x) != self.dimension or not 0.0 <= reward <= 1.0:
            raise ValueError("invalid arm, feature vector, or reward")
        for row in range(self.dimension):
            self.b[arm][row] += reward * x[row]
            for col in range(self.dimension):
                self.A[arm][row][col] += x[row] * x[col]
        self.counts[arm] += 1


def reward_probability(profile: tuple[float, float, float], dish: Dish) -> float:
    utility = -0.9 + 2.0 * profile[0] * dish.chicken + 2.0 * profile[1] * dish.vegetable + 1.8 * profile[2] * dish.spicy
    return 1.0 / (1.0 + math.exp(-utility))


def run_simulation(profile_name: str = "rau", steps: int = 120, seed: int = 7, alpha: float = 0.8) -> dict:
    if profile_name not in PROFILES:
        raise ValueError(f"unknown profile: {profile_name}")
    if steps < 1:
        raise ValueError("steps must be at least 1")
    profile = PROFILES[profile_name]
    vectors = [features(profile, dish) for dish in DISHES]
    probabilities = [reward_probability(profile, dish) for dish in DISHES]
    policy = LinUCB(len(DISHES), len(vectors[0]), alpha=alpha)
    rng = random.Random(seed)
    reward_sum = 0
    regret = 0.0
    events = []
    for step in range(steps):
        arm = policy.choose(vectors)
        reward = int(rng.random() < probabilities[arm])
        policy.update(arm, vectors[arm], reward)
        reward_sum += reward
        regret += max(probabilities) - probabilities[arm]
        events.append((step + 1, DISHES[arm].name, reward, policy.counts[arm]))
    return {
        "profile": profile_name,
        "steps": steps,
        "seed": seed,
        "alpha": alpha,
        "reward_sum": reward_sum,
        "reward_rate": reward_sum / steps,
        "cumulative_expected_regret": regret,
        "best_arm_oracle_rate": max(probabilities),
        "arm_counts": {dish.name: policy.counts[i] for i, dish in enumerate(DISHES)},
        "last_events": events[-8:],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="LinUCB demo; rewards and preferences are simulated.")
    parser.add_argument("--profile", choices=sorted(PROFILES), default="rau")
    parser.add_argument("--steps", type=int, default=120)
    parser.add_argument("--seed", type=int, default=7)
    parser.add_argument("--alpha", type=float, default=0.8)
    args = parser.parse_args()
    result = run_simulation(args.profile, args.steps, args.seed, args.alpha)
    print("LINUCB / MÔ PHỎNG — KHÔNG PHẢI KẾT QUẢ NGƯỜI DÙNG THẬT")
    print(f"profile={result['profile']} steps={result['steps']} seed={result['seed']} alpha={result['alpha']}")
    print(f"simulated_positive_feedback={result['reward_sum']} rate={result['reward_rate']:.3f}")
    print(f"cumulative_expected_regret={result['cumulative_expected_regret']:.3f} oracle_rate={result['best_arm_oracle_rate']:.3f}")
    print("chosen_arm_counts:")
    for name, count in result["arm_counts"].items():
        print(f"  {name}: {count}")
    print("last feedback events (round, dish, simulated reward, dish updates):")
    for event in result["last_events"]:
        print(f"  {event[0]:3d}  {event[1]:<14} reward={event[2]} updates={event[3]}")


if __name__ == "__main__":
    main()
