"""Kiểm thử M1–M4 và lớp dịch vụ (cần các gói trong requirements.txt: numpy, scipy, scikit-learn, sklearn-crfsuite)."""
import sys
import unittest
from collections import Counter
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from bandit import LinUCB, PreferenceModel  # noqa: E402
from diets import compatible  # noqa: E402
from nlu import NLU  # noqa: E402
from planner import STAPLE, Catalog, plan_week, solve_day, targets_from_plan, to_buy  # noqa: E402
from service import Service, profile_from_parsed  # noqa: E402
from tdee import Profile, plan_energy  # noqa: E402

CAT = Catalog()


def targets(diet="can_bang", meals=4, goal="giam_can"):
    p = Profile(sex="nu", age=22, weight_kg=55, height_cm=160, activity="nhe", goal=goal, diet=diet, meals=meals)
    return targets_from_plan(plan_energy(p))


class TestPlanner(unittest.TestCase):
    def test_day_hits_targets(self):
        for meals in (2, 3, 4, 5, 6):
            t, m = targets(meals=meals)
            plan = solve_day(CAT, t, m)
            self.assertLessEqual(abs(plan.deviation("energy_kcal")), 0.05, meals)
            self.assertEqual(list(plan.meals), list(m))
            self.assertLess(plan.seconds, 10)

    def test_diet_and_exclusions_respected(self):
        t, m = targets(diet="thuan_chay")
        plan = solve_day(CAT, t, m, diet="thuan_chay", exclude=["lạc"])
        for code in plan.dishes():
            self.assertTrue(compatible(set(CAT.dishes[code].groups), "thuan_chay"), code)
            self.assertFalse(any("lạc" in ln.name.lower() for ln in CAT.dishes[code].lines), code)

    def test_fixed_meal_kept_and_rest_replanned(self):
        t, m = targets()
        eaten = {"trua": [CAT.portion("M005", 1.0, eaten=True)]}          # bún chả ~736 kcal
        plan = solve_day(CAT, t, m, fixed=eaten)
        self.assertEqual([p.dish for p in plan.meals["trua"]], ["M005"])
        self.assertLessEqual(abs(plan.deviation("energy_kcal")), 0.05)
        self.assertNotIn("M005", [p.dish for k, ps in plan.meals.items() if k != "trua" for p in ps])

    def test_week_limits(self):
        t, m = targets(diet="dia_trung_hai")
        week = plan_week(CAT, t, m, diet="dia_trung_hai", days=7)
        counts = Counter(c for d in week for c in d.dishes() if CAT.dishes[c].nhom != STAPLE)
        self.assertLessEqual(max(counts.values()), 2)
        red = sum(any("thit_do" in CAT.dishes[p.dish].groups for p in ps) for d in week for ps in d.meals.values())
        self.assertLessEqual(red, 2)

    def test_budget_ignores_food_taken_from_pantry(self):
        cat = Catalog()
        cat.prices["QUY"] = 10_000.0                         # bữa trưa nấu từ đồ đắt tiền đã có sẵn trong tủ
        t, m = targets_from_plan(plan_energy(Profile("nu", 22, 55, 160, "nhe", "giu_can", meals=4)))
        lunch = cat.portion("M001", eaten=True)
        lunch.grams, lunch.taken = [("QUY", "đồ quý", 100.0)], [["QUY", 100.0, None]]
        free = solve_day(cat, t, m, fixed={"trua": [lunch]})
        plan = solve_day(cat, t, m, fixed={"trua": [lunch]}, budget=free.cost * 1.1)
        self.assertTrue(plan.ok())
        self.assertLessEqual(plan.cost, free.cost * 1.1 * 1.02)

    def test_pantry_covers_each_gram_once(self):
        a, b = CAT.portion("M042"), CAT.portion("M042")
        g = a.grams[0][2]
        buy, left = to_buy([a, b], {"1004": g * 1.5})
        self.assertAlmostEqual(buy["1004"], g * 0.5)
        self.assertEqual(left["1004"], 0)
        a.eaten, a.taken = True, [["1004", g, None]]         # đã ăn, đã trừ khỏi tủ: không lấy tủ lần nữa
        buy, left = to_buy([a, b], {"1004": g})
        self.assertEqual((buy["1004"], left["1004"]), (0, 0))

    def test_pantry_is_used(self):
        t, m = targets()
        plan = solve_day(CAT, t, m, pantry={"3025": 300})
        used = sum(g for ps in plan.meals.values() for p in ps for c, _, g in p.grams if c == "3025")
        self.assertGreater(used, 0)


class TestNLU(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.nlu = NLU(CAT)

    def test_profile_sentence(self):
        r = self.nlu.parse("Mình là nữ, 22 tuổi, nặng 55kg, cao 1m60, muốn giảm cân, dị ứng tôm")
        self.assertEqual(r["intent"], "YEU_CAU_THUC_DON")
        p = r["profile"]
        self.assertEqual((p["sex"], p["age"], p["weight_kg"], p["height_cm"], p["goal"]), ("nu", 22, 55, 160, "giam_can"))
        self.assertIn("tôm", r["exclude"])

    def test_log_sentence(self):
        r = self.nlu.parse("Trưa nay mình ăn 2 bát phở bò")
        self.assertEqual(r["intent"], "GHI_NHAT_KY")
        item = r["items"][0]
        self.assertEqual((item["dish"], item["qty"], item["unit"], item["meal"]), ("M001", 2, "bát", "trua"))


class TestBandit(unittest.TestCase):
    def test_linucb_learns_best_arm(self):
        rng = np.random.default_rng(0)
        arms = np.eye(5)
        model = LinUCB(5, alpha=0.3)
        for _ in range(300):
            j = model.choose(arms)
            model.update(arms[j], float(rng.random() < (0.9 if j == 3 else 0.2)))
        self.assertEqual(model.choose(arms), 3)

    def test_preference_depends_on_meal(self):
        pm = PreferenceModel(CAT)
        for _ in range(6):
            pm.feedback("M014", 1.0, "sang")
            pm.feedback("M014", 0.0, "toi")
        pm.disliked = []
        self.assertGreater(pm.scores("sang")["M014"], pm.scores("toi")["M014"])

    def test_activity_and_height_in_words(self):
        from nlu import ACTIVITY_WORDS, _height, _lookup
        self.assertEqual(_lookup("tập yoga 2 buổi một tuần", ACTIVITY_WORDS), "nhe")
        self.assertEqual(_lookup("tập tạ 5 buổi", ACTIVITY_WORDS), "vua")
        self.assertEqual({_height(s) for s in ("1.6m", "1 mét 60", "1m60", "1m6", "160 cm")}, {160})

    def test_preference_state_roundtrip(self):
        pm = PreferenceModel(CAT)
        pm.feedback("M001", 0.0)
        self.assertEqual(pm.scores()["M001"], 0)
        pm.feedback("M001", 1.0)                 # chê rồi thích lại
        self.assertGreater(pm.scores()["M001"], 0)
        pm.feedback("M001", 0.0)
        self.assertEqual(pm.scores()["M001"], 0)
        pm = PreferenceModel(CAT)
        pm.feedback("M001", 1.0, "sang")
        pm.feedback("M045", 0.0, "trua")
        pm2 = PreferenceModel(CAT, pm.state())
        self.assertEqual(pm2.n, 2)
        s = pm2.scores()
        self.assertEqual(s["M045"], 0.0)
        self.assertGreater(s["M002"], s["M045"])           # phở bò tái gần phở bò chín (đã thích)


if __name__ == "__main__":
    unittest.main()
