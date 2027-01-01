"""Kiểm tra tính nhất quán của danh mục món, công thức và suất tham chiếu."""
import csv
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from diets import compatible, dish_groups  # noqa: E402
from dish_nutrition import dish_nutrition, load_catalog, load_ingredients, load_recipes  # noqa: E402

ING, REC, CAT = load_ingredients(), load_recipes(), load_catalog()


def read_csv(name):
    with open(ROOT / "data" / name, encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


class TestDishData(unittest.TestCase):
    def test_every_dish_has_recipe(self):
        self.assertEqual(set(CAT), set(REC))

    def test_recipe_rows_are_valid(self):
        flagged = {r["code"] for r in read_csv("ingredients_flags.csv")}
        for r in read_csv("recipes.csv"):
            self.assertIn(r["ma_vdd"], ING, r)
            self.assertNotIn(r["ma_vdd"], flagged, r)
            self.assertFalse(r["ma_vdd"].startswith("15"), f"{r}: mã 15xxx là cả món, không phải nguyên liệu")
            lo, default, hi = float(r["gam_min"]), float(r["gam_mac_dinh"]), float(r["gam_max"])
            self.assertTrue(0 <= lo <= default <= hi and hi > 0, r)

    def test_serving_energy_is_plausible(self):
        for code, lines in REC.items():
            kcal = dish_nutrition(lines, ING)["energy_kcal"]
            self.assertTrue(40 <= kcal <= 1000, f"{code} {CAT[code]['ten_mon']}: {kcal:.0f} kcal")

    def test_recipes_match_vdd_reference(self):
        """Calo một suất theo công thức lệch không quá 20% so với suất tham chiếu của Viện Dinh dưỡng."""
        refs = read_csv("dish_servings.csv")
        self.assertEqual({r["ma_mon"] for r in refs}, {c for c, d in CAT.items() if d["ma_vdd"]})
        for r in refs:
            kcal = dish_nutrition(REC[r["ma_mon"]], ING)["energy_kcal"]
            ref = float(r["kcal_suat"])
            self.assertLessEqual(abs(kcal / ref - 1), 0.20, f"{r['ma_mon']} {r['ten_mon']}: {kcal:.0f} / {ref:.0f}")

    def test_catalog_flags_match_ingredients(self):
        for code, lines in REC.items():
            groups, dish = dish_groups(lines, ING), CAT[code]
            if dish["chay"] == "1":
                self.assertTrue(compatible(groups, "an_chay"), f"{code} {dish['ten_mon']}: {groups}")
            if dish["thuy_san"] == "1":
                self.assertIn("thuy_san", groups, f"{code} {dish['ten_mon']}")


if __name__ == "__main__":
    unittest.main()
