"""Compare train-loss lists from two explicitly supplied result JSON files."""
from __future__ import annotations
import argparse
import json
import math
from pathlib import Path
from typing import Any


def valid_losses(value: Any) -> bool:
    return (isinstance(value, list) and bool(value)
            and all(type(x) in (int, float) and math.isfinite(x) for x in value))


def same_losses(expected: Any, actual: Any) -> bool:
    return valid_losses(expected) and valid_losses(actual) and expected == actual


def negative_cases(actual: list[float]) -> dict[str, bool]:
    first = list(actual); first[0] += 1.0
    last = list(actual); last[-1] += 1e-9
    dropped = list(actual[:-1])
    reversed_values = list(reversed(actual))
    return {
        "first_loss_changed": not same_losses(actual, first),
        "last_loss_changed": not same_losses(actual, last),
        "one_loss_removed": not same_losses(actual, dropped),
        "order_reversed": not same_losses(actual, reversed_values),
    }


def compare(expected_json: Path, actual_json: Path) -> dict[str, object]:
    expected = json.loads(expected_json.read_text(encoding="utf-8-sig"))["losses"]
    actual = json.loads(actual_json.read_text(encoding="utf-8-sig"))["losses"]
    negative = negative_cases(actual) if valid_losses(actual) else {}
    result = {"status": "passed", "losses_equal": same_losses(expected, actual),
              "negative_cases_rejected": negative, "loss_count": len(actual) if isinstance(actual, list) else 0}
    if not result["losses_equal"] or len(negative) != 4 or not all(negative.values()):
        raise ValueError("loss comparison failed")
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("expected_json", type=Path)
    parser.add_argument("actual_json", type=Path)
    parser.add_argument("output_json", type=Path)
    args = parser.parse_args()
    if args.output_json.exists():
        parser.error("output_json must be a new path")
    result = compare(args.expected_json, args.actual_json)
    args.output_json.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
