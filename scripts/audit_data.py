"""Audit the checked-in nutrition, recipe and NLP data without modifying it."""
import csv
import json
import math
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "scripts")]

from build_nlp_samples import INTENTS, LABELS, bio  # noqa: E402
from check_ingredients import flags_for  # noqa: E402
from diets import food_groups  # noqa: E402
from dish_nutrition import FIELDS, QUARANTINED_NUTRIENTS, invalid_foods, load_ingredients  # noqa: E402

# upper bound per 100 g edible portion: 900 kcal is pure fat, a mass cannot exceed 100 g
NUTRIENTS = {"energy_kcal": 900, "protein_g": 100, "fat_g": 100, "carb_g": 100, "fiber_g": 100, "water_g": 100}
MEALS = {"sang", "trua", "toi", "phu"}


def read_csv(name, required, issues):
    """Rows of a CSV; a missing column or ragged row is an issue and the row is dropped."""
    with (ROOT / name).open(encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        absent = set(required) - set(reader.fieldnames or ())
        if absent:
            issues.append(f"missing column in {name}: {', '.join(sorted(absent))}")
            return []
        rows = []
        for row in reader:
            if None in row or None in row.values():
                issues.append(f"wrong field count in {name} line {reader.line_num}")
            else:
                rows.append(row)
    return rows


def number(text):
    """Finite float, or None if the text is not one."""
    try:
        value = float(text)
    except ValueError:
        return None
    return value if math.isfinite(value) else None


def check_foods(issues, review):
    columns = ("code", "name_vi", "category", *NUTRIENTS)
    foods = (read_csv("data/ingredients_vdd.csv", columns, issues)
             + read_csv("data/ingredients_supplement.csv", columns, issues))
    codes, missing, flagged = set(), {k: [] for k in NUTRIENTS}, {}
    for row in foods:
        code = row["code"].strip()
        if not code or code in codes:
            issues.append(f"empty or duplicate ingredient code: {code!r}")
        codes.add(code)
        valid = True
        for key, upper in NUTRIENTS.items():
            text = row[key].strip()
            if not text:
                missing[key].append(code)
                continue
            value = number(text)
            if value is None:
                issues.append(f"non-finite or non-numeric {key}: {code}={text!r}")
                valid = False
            elif value < 0 and QUARANTINED_NUTRIENTS.get((code, key)) == value:
                review.append(f"negative {key}: {code}={value}; kept in source, load_ingredients returns None")
            elif not 0 <= value <= upper:
                issues.append(f"out of range {key}: {code}={value}")
                valid = False
        if valid:
            flags = flags_for(row)
            if flags:
                flagged[code] = "|".join(flags)
            mass = sum(float(row[k] or 0) for k in ("protein_g", "fat_g", "carb_g", "water_g"))
            if mass > 105:
                review.append(f"protein+fat+carb+water = {mass:.1f} g per 100 g: {code}")
    invalid = invalid_foods()
    if invalid:
        listed = ", ".join(f"{c}={v:.2f}" for c, v in invalid.items())
        review.append(f"{len(invalid)} VDD foods exceed 100 g (unverifiable precision), excluded from menus: {listed}")
    return foods, codes, missing, flagged


def check_nlp(issues):
    samples, texts = [], set()
    lines = (ROOT / "data/nlp/samples.jsonl").read_text(encoding="utf-8").splitlines()
    for i, line in enumerate(lines, 1):
        if not line.strip():
            continue
        try:
            sample = json.loads(line)
            text, intent, spans = sample["text"], sample["intent"], sample["entities"]
            if intent not in INTENTS:
                issues.append(f"unknown NLP intent at line {i}: {intent}")
            if text in texts:
                issues.append(f"duplicate NLP text at line {i}")
            texts.add(text)
            end = 0
            for span in sorted(spans, key=lambda s: s["start"]):
                if span["label"] not in LABELS:
                    issues.append(f"unknown NLP label at line {i}: {span['label']}")
                if not (end <= span["start"] < span["end"] <= len(text)):
                    issues.append(f"NLP span out of range or overlapping at line {i}")
                elif text[span["start"]:span["end"]] != span["text"]:
                    issues.append(f"NLP span mismatch at line {i}")
                end = span["end"]
            if (sample["tokens"], sample["tags"]) != bio(text, spans):
                issues.append(f"NLP tokens/tags do not match text and entities at line {i}")
            samples.append((intent, [s["label"] for s in spans]))
        except (ValueError, KeyError, TypeError) as e:
            issues.append(f"malformed NLP sample at line {i}: {type(e).__name__} {e}")
    return samples


def check_proxies(issues):
    """Giá trị thay thế: có nguồn, không trùng, chỉ điền ô trống."""
    columns = ("code", "field", "value", "fdc_id", "usda_description", "derivation_code", "derivation")
    seen = set()
    for row in read_csv("data/usda_proxies.csv", columns, issues):
        key = (row["code"], row["field"])
        if key in seen or not row["fdc_id"] or row["derivation_code"] == "Z":
            issues.append(f"duplicate, unsourced or assumed-zero proxy: {key}")
        seen.add(key)
    try:
        load_ingredients((ROOT / "data/ingredients_vdd.csv",), proxies=ROOT / "data/usda_proxies.csv")
    except (ValueError, KeyError) as e:
        issues.append(f"invalid proxy table: {e}")


ANIMAL_SR_CATEGORIES = {"1", "5", "7", "10", "13", "15", "17"}  # sữa/trứng, gia cầm, xúc xích, lợn, bò, cá, cừu
ANIMAL_GROUPS = {"thit", "thuy_san", "trung", "sua", "mo_dong_vat"}


def check_usda_dishes(issues, vdd_codes, vdd_dishes):
    """Món từ USDA: đủ nguồn gốc, số hợp lệ, phân loại thực vật/động vật khớp nhóm USDA."""
    foods = read_csv("data/usda_ingredients.csv",
                     ("code", "name_vi", "category", *FIELDS, "sr_food_category_id", "usda_description"), issues)
    codes = set()
    for row in foods:
        code = row["code"]
        if code in codes or code in vdd_codes or not row["usda_description"]:
            issues.append(f"duplicate or unsourced USDA ingredient: {code}")
        codes.add(code)
        for key in FIELDS:
            value = number(row[key])
            if value is None or not 0 <= value <= NUTRIENTS[key]:
                issues.append(f"invalid USDA {key}: {code}={row[key]!r}")
        animal = bool(food_groups(row["name_vi"], row["category"]) & ANIMAL_GROUPS)
        if animal != (row["sr_food_category_id"] in ANIMAL_SR_CATEGORIES):
            issues.append(f"animal/plant class disagrees with USDA category: {code}")
    dishes = read_csv("data/usda_dishes.csv",
                      ("ma_mon", "ten_mon", "nhom", "bua", "chay", "thuy_san", "fndds_fdc_id"), issues)
    ids = set()
    for row in dishes:
        dish = row["ma_mon"]
        if dish in ids or dish in vdd_dishes or not row["fndds_fdc_id"]:
            issues.append(f"duplicate or unsourced USDA dish: {dish}")
        ids.add(dish)
        if not set(row["bua"].split(";")) <= MEALS:
            issues.append(f"USDA dish {dish}: unknown meal {row['bua']!r}")
    with_lines = set()
    for row in read_csv("data/usda_recipes.csv", ("ma_mon", "ma_vdd", "gam_mac_dinh", "gam_min", "gam_max"), issues):
        where = f"{row['ma_mon']}:{row['ma_vdd']}"
        with_lines.add(row["ma_mon"])
        if row["ma_mon"] not in ids or row["ma_vdd"] not in codes:
            issues.append(f"USDA recipe unknown reference {where}")
        grams, lo, hi = (number(row[k]) for k in ("gam_mac_dinh", "gam_min", "gam_max"))
        if None in (grams, lo, hi) or not 0 < lo <= grams <= hi:
            issues.append(f"invalid USDA gram bounds {where}")
    issues += [f"USDA dish without formula: {d}" for d in sorted(ids - with_lines)]


def check_recipe_sources(issues, recipes, dish_ids, food_codes):
    """Mỗi công thức phải khai nguồn; phiếu cân chỉ được trỏ tới món và nguyên liệu có thật."""
    sources = read_csv("data/recipe_sources.csv", ("ma_mon", "nguon", "giay_phep", "uoc_tinh"), issues)
    declared = {r["ma_mon"] for r in sources if r["nguon"].strip() and r["giay_phep"].strip()}
    issues += [f"recipe without source and licence: {d}" for d in sorted({r["ma_mon"] for r in recipes} - declared)]
    for row in read_csv("data/cong_thuc_can_do.csv", ("ma_mon", "ma_vdd", "gam_mac_dinh"), issues):
        if row["ma_mon"] not in dish_ids or row["ma_vdd"] not in food_codes:
            issues.append(f"weighing sheet unknown reference {row['ma_mon']}:{row['ma_vdd']}")


def audit():
    issues, review = [], []
    foods, food_codes, missing, flagged = check_foods(issues, review)

    catalog = read_csv("data/dishes_catalog.csv",
                       ("ma_mon", "ten_mon", "nhom", "bua", "chay", "thuy_san", "ma_vdd", "nguon_dinh_duong"), issues)
    recipes = read_csv("data/recipes_sample.csv", ("ma_mon", "ma_vdd", "gam_mac_dinh", "gam_min", "gam_max", "uoc_tinh"), issues)
    recipe_ids = {r["ma_mon"] for r in recipes}

    dish_ids, used, no_formula = set(), set(), []
    for row in catalog:
        dish = row["ma_mon"]
        if not dish or dish in dish_ids:
            issues.append(f"empty or duplicate dish id: {dish!r}")
        dish_ids.add(dish)
        refs = [c for c in row["ma_vdd"].split(";") if c]
        used.update(refs)
        issues += [f"catalog {dish} references unknown ingredient {c}" for c in refs if c not in food_codes]
        if not row["ten_mon"].strip() or not row["nhom"].strip():
            issues.append(f"catalog {dish}: empty name or group")
        if not set(row["bua"].split(";")) <= MEALS:
            issues.append(f"catalog {dish}: unknown meal {row['bua']!r}")
        if row["chay"] not in ("0", "1") or row["thuy_san"] not in ("0", "1"):
            issues.append(f"catalog {dish}: chay/thuy_san must be 0 or 1")
        source = row["nguon_dinh_duong"]
        if source not in ("cong_thuc", "vdd_mon_an") or (source == "vdd_mon_an" and not refs):
            issues.append(f"catalog {dish}: invalid nutrition source {source!r}")
        if source == "cong_thuc" and dish not in recipe_ids:
            no_formula.append(dish)
    if no_formula:
        review.append(f"{len(no_formula)} catalog dishes marked cong_thuc have no formula yet: {', '.join(no_formula)}")

    lines = set()
    for row in recipes:
        key = (row["ma_mon"], row["ma_vdd"])
        where = ":".join(key)
        if key in lines:
            issues.append(f"duplicate recipe line {where}")
        lines.add(key)
        used.add(key[1])
        if key[0] not in dish_ids:
            issues.append(f"recipe references unknown dish {key[0]}")
        if key[1] not in food_codes:
            issues.append(f"recipe references unknown ingredient {key[1]}")
        grams, lo, hi = (number(row[k]) for k in ("gam_mac_dinh", "gam_min", "gam_max"))
        if None in (grams, lo, hi) or not (0 <= lo <= grams <= hi and grams > 0):
            issues.append(f"invalid gram bounds {where}")

    flag_rows = read_csv("data/ingredients_flags.csv", ("code", "co"), issues)
    vdd_flagged = {c: f for c, f in flagged.items() if not c.startswith("USDA-")}
    if {r["code"]: r["co"] for r in flag_rows} != vdd_flagged:
        issues.append("ingredients_flags.csv is stale: rerun scripts/check_ingredients.py")
    issues += [f"flagged ingredient used in a dish: {c} ({flagged[c]})" for c in sorted(used & set(flagged))]

    check_recipe_sources(issues, recipes, dish_ids, food_codes)
    check_proxies(issues)
    check_usda_dishes(issues, food_codes, dish_ids)
    samples = check_nlp(issues)
    return {"ingredients": len(foods), "ingredient_codes_unique": len(food_codes),
            "catalog_dishes": len(catalog), "recipe_lines": len(recipes),
            "dishes_with_recipes": len(recipe_ids), "nlp_samples": len(samples),
            "intent_counts": dict(Counter(i for i, _ in samples)),
            "label_counts": dict(Counter(l for _, ls in samples for l in ls)),
            "missing_counts": {k: len(v) for k, v in missing.items()},
            "missing_in_used_ingredients": {k: sorted(used & set(v)) for k, v in missing.items() if used & set(v)},
            "flagged_ingredients": flagged, "issues": issues, "review": review}


if __name__ == "__main__":
    result = audit()
    print(json.dumps(result, ensure_ascii=False, indent=2))
    raise SystemExit(bool(result["issues"]))
