"""Tính dinh dưỡng một khẩu phần món ăn từ công thức và bảng của Viện Dinh dưỡng.

Mọi định lượng trong công thức là khối lượng sống, phần ăn được (đúng đơn vị của bảng
Viện Dinh dưỡng: giá trị trên 100 g phần ăn được). Ô trống và giá trị bị cách ly là None (thiếu),
không phải 0.
"""
import csv
import json
import math
from collections import defaultdict
from decimal import Decimal
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FIELDS = ("energy_kcal", "protein_g", "fat_g", "carb_g")
# (mã, cột) -> đúng giá trị sai đã rà soát; giá trị âm khác vẫn bị từ chối
QUARANTINED_NUTRIENTS = {("7090002", "carb_g"): -0.03}

MASS_KEYS = ("water", "ash", "protein", "total-lipid-fat", "carbohydrate-by-difference")
RAW_VDD = ROOT / "data" / "raw" / "vdd_foods.json"


def over_100(values):
    """Tổng g/100 g có vượt 100 không, cộng đúng theo chữ số thập phân, không dung sai làm tròn.

    Nguồn không công bố độ chính xác (không số 0 cuối, không metadata) nên không có căn cứ để
    coi phần vượt là do làm tròn. Tổng <= 100 cũng không có nghĩa là số liệu đã được xác minh.
    """
    return sum(Decimal(str(v)) for v in values) > 100


@lru_cache  # đọc tệp gốc mất ~60 ms, mỗi lượt lập thực đơn hỏi nhiều lần
def invalid_foods(path=RAW_VDD):
    """mã -> tổng nước + tro + đạm + béo + tinh bột của thực phẩm VDD chưa chắc chắn (vượt 100 g)."""
    with open(path, encoding="utf-8") as f:
        foods = json.load(f, parse_float=Decimal)  # giữ nguyên chữ số trong tệp
    invalid = {}
    for food in foods:
        values = [n["value"] for n in food["nutrition"] if n["key"] in MASS_KEYS]
        if not all(math.isfinite(v) for v in values) or over_100(values):
            invalid[food["code"]] = round(math.fsum(values), 2)
    return invalid


def load_ingredients(paths=(ROOT / "data" / "ingredients_vdd.csv", ROOT / "data" / "ingredients_supplement.csv"), proxies=None):
    """Bảng Viện Dinh dưỡng là nguồn chính; bảng bổ sung (USDA) chỉ thêm mã mới.

    proxies: tệp giá trị thay thế (data/usda_proxies.csv), chỉ điền ô đang trống; mỗi nguyên liệu
    ghi lại trong "proxied" những chất lấy từ đó.
    """
    table = {}
    for path in paths:
        if not Path(path).exists():
            continue
        with open(path, encoding="utf-8-sig") as f:
            reader = csv.DictReader(f)
            absent = {"code", "name_vi", "category", *FIELDS} - set(reader.fieldnames or ())
            if absent:
                raise ValueError(f"thiếu cột {sorted(absent)}: {path}")
            for row in reader:
                code = row["code"].strip()
                if code in table:
                    raise ValueError(f"mã nguyên liệu trùng: {code}")
                values = {}
                for k in FIELDS:
                    raw = (row[k] or "").strip()
                    value = float(raw) if raw else None
                    if value is not None and QUARANTINED_NUTRIENTS.get((code, k)) == value:
                        value = None
                    elif value is not None and (not math.isfinite(value) or value < 0):
                        raise ValueError(f"giá trị dinh dưỡng không hợp lệ: {code} {k}={raw!r}")
                    values[k] = value
                table[code] = values | {"name": row["name_vi"], "category": row["category"], "proxied": []}
    if proxies:
        with open(proxies, encoding="utf-8-sig") as f:
            for row in csv.DictReader(f):
                code, field, value = row["code"], row["field"], float(row["value"])
                if table[code][field] is not None or (code, field) in QUARANTINED_NUTRIENTS:
                    raise ValueError(f"giá trị thay thế chỉ được điền ô trống: {code} {field}")
                if not (math.isfinite(value) and 0 <= value <= 100):
                    raise ValueError(f"giá trị thay thế không hợp lệ: {code} {field}={value}")
                table[code][field] = value
                table[code]["proxied"].append(field)
    return table


def load_recipes(path=ROOT / "data" / "recipes_sample.csv"):
    recipes = defaultdict(list)
    with open(path, encoding="utf-8-sig") as f:
        for row in csv.DictReader(f):
            recipes[row["ma_mon"]].append((row["ma_vdd"], float(row["gam_mac_dinh"])))
    return dict(recipes)


def dish_nutrition(lines, ingredients, scale=1.0):
    """lines: [(mã VDD, gam)] -> tổng kcal, đạm, béo, tinh bột cho khẩu phần đã nhân scale.

    Chất nào có nguyên liệu thiếu số liệu thì tổng là None. Kèm theo:
    "known": tổng phần có số liệu (chỉ là cận dưới); "missing": chất -> mã nguyên liệu thiếu.
    """
    known = dict.fromkeys(FIELDS, 0.0)
    missing = {}
    for code, grams in lines:
        ing = ingredients[code]  # KeyError nếu công thức dùng mã không có trong bảng
        for k in FIELDS:
            if ing[k] is not None:
                known[k] += ing[k] * grams * scale / 100
            elif grams * scale:
                missing.setdefault(k, []).append(code)
    total = {k: None if k in missing else known[k] for k in FIELDS}
    return total | {"known": known, "missing": missing}


def load_catalog(path=ROOT / "data" / "dishes_catalog.csv"):
    with open(path, encoding="utf-8-sig") as f:
        return {row["ma_mon"]: row for row in csv.DictReader(f)}


if __name__ == "__main__":
    ing, rec, cat = load_ingredients(), load_recipes(), load_catalog()
    print(f"{'Mã':5} {'Món':26} {'kcal':>6} {'Đạm':>6} {'Béo':>6} {'TB':>6}")
    uncertain = invalid_foods()
    for code, lines in rec.items():
        n = dish_nutrition(lines, ing)
        cells = [f"{'≥' if k in n['missing'] else ''}{n['known'][k]:.1f}" for k in FIELDS]
        print(f"{code:5} {cat[code]['ten_mon']:26}" + "".join(f" {c:>7}" for c in cells)
              + ("  [chưa chắc chắn: tổng thành phần vượt 100 g]" if any(c in uncertain for c, _ in lines) else ""))
