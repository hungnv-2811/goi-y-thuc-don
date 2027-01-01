"""Tổng hợp số liệu mô tả dữ liệu và một thực đơn mẫu cho báo cáo -> results/thong_ke.json."""
import csv
import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
from diets import DIETS  # noqa: E402
from dish_nutrition import dish_nutrition, load_catalog, load_ingredients, load_recipes  # noqa: E402
from nlu import load_split  # noqa: E402
from planner import MEAL_NAMES, Catalog, solve_day, targets_from_plan  # noqa: E402
from tdee import Profile, plan_energy  # noqa: E402

GROUP_VI = {"thit": "thịt", "thit_do": "thịt đỏ", "thuy_san": "thủy sản (kể cả nước mắm)", "trung": "trứng", "sua": "sữa",
            "mo_dong_vat": "mỡ động vật", "ngu_coc": "ngũ cốc", "khoai_cu": "khoai củ", "dau_do": "đậu đỗ",
            "do_ngot": "đồ ngọt", "qua_chin": "quả chín", "che_bien_san": "đồ chế biến sẵn"}


def main():
    ing, rec, cat = load_ingredients(), load_recipes(), load_catalog()
    out = {}
    out["diets"] = [{"key": d.key, "name": d.name, "description": d.description,
                     "exclude": [GROUP_VI[g] for g in sorted(d.exclude)],
                     "carb_share": d.carb_share, "carb_cap_g": d.carb_cap_g, "fat_share": d.fat_share,
                     "weekly_limits": {GROUP_VI[g]: v for g, v in d.weekly_limits.items()}} for d in DIETS.values()]
    out["dishes_by_group"] = dict(Counter(r["nhom"] for r in cat.values()))
    with open(ROOT / "data" / "recipes.csv", encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    out["recipe_lines"] = len(rows)
    out["distinct_ingredients"] = len({r["ma_vdd"] for r in rows})
    out["ingredients_total"] = len(ing)
    with open(ROOT / "data" / "ingredients_flags.csv", encoding="utf-8-sig") as f:
        out["flagged"] = dict(Counter(r["co"] for r in csv.DictReader(f)))
    with open(ROOT / "data" / "dish_servings.csv", encoding="utf-8-sig") as f:
        refs = list(csv.DictReader(f))
    devs = []
    for r in refs:
        k = dish_nutrition(rec[r["ma_mon"]], ing)["energy_kcal"]
        devs.append(abs(k / float(r["kcal_suat"]) - 1))
    out["recipe_vs_vdd"] = {"n": len(devs), "within_5": sum(d <= 0.05 for d in devs), "within_10": sum(d <= 0.10 for d in devs),
                            "within_15": sum(d <= 0.15 for d in devs), "max_dev_%": round(100 * max(devs), 1),
                            "sources": dict(Counter(r["nguon"] for r in refs))}
    with open(ROOT / "data" / "dishes_vdd.csv", encoding="utf-8-sig") as f:
        vdd = list(csv.DictReader(f))
    out["vdd_dishes"] = {"n": len(vdd), "regions": dict(Counter(r["region"] for r in vdd))}
    nlp = {s: load_split(s) for s in ("train", "val", "test")}
    out["nlp"] = {s: {"n": len(v), "viet_tay": sum(r["source"] == "viet_tay" for r in v),
                      "intents": dict(Counter(r["intent"] for r in v))} for s, v in nlp.items()}
    out["nlp_entities"] = dict(Counter(e["label"] for v in nlp.values() for r in v for e in r["entities"]).most_common())
    out["foodcom"] = json.loads((ROOT / "data" / "foodcom" / "processed" / "stats.json").read_text(encoding="utf-8"))

    c = Catalog()
    p = Profile(sex="nu", age=22, weight_kg=55, height_cm=160, activity="nhe", goal="giam_can", meals=4)
    t, m = targets_from_plan(plan_energy(p))
    day = solve_day(c, t, m, seed=3)
    out["sample_day"] = {"profile": "nữ, 22 tuổi, 55 kg, 160 cm, vận động nhẹ, giảm cân, cân bằng, 4 bữa",
                         "targets": {k: round(v, 1) for k, v in t.items()},
                         "totals": {k: round(v, 1) for k, v in day.totals.items()},
                         "meals": [{"meal": MEAL_NAMES[k], "target": round(m[k]),
                                    "items": [{"name": x.name, "kcal": round(x.nutrients["energy_kcal"]),
                                               "grams": ", ".join(f"{n} {g:g} g" for _, n, g in x.grams)} for x in ps]}
                                   for k, ps in day.meals.items()]}
    (ROOT / "results" / "thong_ke.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({k: v for k, v in out.items() if k not in ("diets", "sample_day", "foodcom")}, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
