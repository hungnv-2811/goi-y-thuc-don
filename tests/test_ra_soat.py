"""Các lỗi tìm được khi rà soát mã: mỗi ca là một tình huống đã làm hỏng ứng dụng trước khi sửa."""
import json
import sys
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from admin import Admin  # noqa: E402
from nlu import _activity, chosen_params, parse_budget, to_request  # noqa: E402
from planner import NoPlan  # noqa: E402
from service import Service  # noqa: E402

DAY = date.today().isoformat()
NEXT = (date.today() + timedelta(days=1)).isoformat()
PROFILE = {"sex": "nu", "age": 22, "weight_kg": 55, "height_cm": 160, "activity": "nhe", "goal": "giu_can",
           "diet": "can_bang", "meals": 4, "exclude": []}


class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.svc = Service(":memory:")
        cls.adm = Admin(cls.svc)

    def plan(self, mode="day", pantry=None, uid=None, **profile):
        uid = uid or self.svc.guest()[0]
        return uid, self.svc.plan(uid, {**PROFILE, **profile}, mode, pantry, DAY, 1)["days"]

    def meals(self, uid, day=DAY):
        return {m["key"]: m for m in self.svc.plans(uid, [day])["days"][0]["meals"]}

    def diary(self, uid):
        return [(r["meal"], r["name"]) for r in self.svc.store.diary(uid, DAY, DAY)]


class TestSentences(Base):
    def test_allergy_statement_is_not_a_question(self):
        uid, _ = self.plan()
        ask = lambda t: self.svc.assistant.answer(uid, DAY, t, 12)  # noqa: E731
        for t in ("mình dị ứng hải sản, không ăn được món nào có tôm cua", "mình không ăn món nào có tôm",
                  "mình kiêng món nào có đậu phộng", "không ăn được thứ gì có sữa"):
            self.assertIsNone(ask(t), t)
        for t in ("mình dị ứng tôm, tối nay ăn gì?", "không ăn tôm thì ăn món nào", "tối nay ăn món nào", "kiêng tôm nên ăn gì"):
            self.assertIsNotNone(ask(t), t)

    def test_allergy_goes_to_profile_not_to_swap(self):
        for t, term in (("mình dị ứng hải sản, không ăn được món nào có tôm cua", "hải sản"), ("mình dị ứng tôm", "tôm"),
                        ("mình không ăn món nào có tôm", "tôm"),
                        ("không ăn gì có tôm", "tôm"), ("Mình dị ứng tôm nên đổi tôm hấp đi", "tôm")):
            p = self.svc.parse(t)
            self.svc.complete_exclude(p)
            self.assertNotEqual(p["intent"], "DOI_MON", t)
            want = self.svc.cat.exclusions.resolve(term).codes
            self.assertLessEqual(want, set().union(*(m.codes for m in self.svc.cat.exclusions.resolve_all(p["exclude"])[0])), t)
        for t in ("đổi món cá", "Không ăn phở bò đâu, cho món khác", "Mình không ăn được mướp đắng, đổi món khác nhé"):
            self.assertEqual(self.svc.parse(t)["intent"], "DOI_MON", t)

    def test_numbers_with_thousand_separators(self):
        for t, want in (("1.500.000 một tuần", 214286), ("1.000.000đ/tuần", 142857), ("70.000đ", 70000), ("70k một ngày", 70000),
                        ("1,5 triệu một tuần", 214286), ("1.5 triệu một tuần", 214286)):
            self.assertEqual(parse_budget(t), want, t)
        for t, want in (("thực đơn 1.800 kcal cho mình", 1800), ("lên thực đơn 2.500 kcal", 2500),
                        ("thực đơn 1800 kcal cho mình", 1800), ("Mình muốn ăn 1.800 calo mỗi ngày", 1800)):
            p = self.svc.parse(t)["profile"]
            self.assertEqual(p.get("target_kcal"), want, t)
            self.assertNotIn("activity", p, t)

    def test_calories_survive_wrong_labels(self):
        t = "thực đơn 1800 kcal cho mình"
        for ents in ([], [("BUA", 9, 18)]):                  # mô hình bỏ sót hoặc gắn nhãn sai
            self.assertEqual(to_request(t, "YEU_CAU_THUC_DON", ents)["profile"], {"target_kcal": 1800})
        self.assertEqual(to_request("trưa ăn bánh mì 400 kcal", "GHI_NHAT_KY", [])["profile"], {})

    def test_new_machine_trains_with_reported_params(self):
        saved = json.loads((ROOT / "results" / "m1_nlu.json").read_text(encoding="utf-8"))
        self.assertEqual(chosen_params(), saved["crf_chosen"])

    def test_daily_walk_is_light(self):
        for t, want in (("đi bộ mỗi ngày", "nhe"), ("đi bộ 30 phút hằng ngày", "nhe"), ("tập gym mỗi ngày", "nhieu"),
                        ("tập gym và đi bộ mỗi ngày", "nhieu"), ("yoga 6 buổi", "nhieu")):
            self.assertEqual(_activity(t), want, t)

    def test_answer_names_the_day_it_used(self):
        uid, _ = self.plan("week")
        self.assertIn("hôm nay", self.svc.assistant.answer(uid, DAY, "tốn bao nhiêu tiền?")["text"])
        self.assertNotIn("hôm nay", self.svc.assistant.answer(uid, NEXT, "tốn bao nhiêu tiền?")["text"])


class TestTargets(Base):
    def test_keto_cap_survives_custom_calories_and_macros(self):
        e = self.svc.energy({**PROFILE, "diet": "keto", "target_kcal": 3000})[0]
        self.assertLessEqual(e["carb_g"], 50)
        self.assertAlmostEqual(4 * e["protein_g"] + 9 * e["fat_g"] + 4 * e["carb_g"], 3000)
        with self.assertRaisesRegex(ValueError, "50 g"):
            self.svc.energy({**PROFILE, "diet": "keto", "macros": {"protein": 20, "fat": 25, "carb": 55}})
        for kcal in (1200, 1759, 3000, 5000):                # nấc nhỏ nhất của thanh kéo luôn dùng được
            e = self.svc.energy({**PROFILE, "diet": "keto", "target_kcal": kcal, "macros": {"protein": 25, "fat": 70, "carb": 5}})[0]
            self.assertLessEqual(e["carb_g"], 50)

    def test_admin_carb_cap_reaches_targets(self):
        self.addCleanup(self.adm.reset_diet, "can_bang")
        self.adm.save_diet("can_bang", {"carb_cap_g": 100})
        e = self.svc.energy(PROFILE)[0]
        self.assertEqual(e["carb_g"], 100)
        self.assertAlmostEqual(4 * e["protein_g"] + 9 * e["fat_g"] + 4 * e["carb_g"], e["energy_kcal"])

    def test_impossible_diet_is_not_saved(self):
        before = self.svc.energy(PROFILE)[0]
        with self.assertRaisesRegex(ValueError, "quá cao"):
            self.adm.save_diet("can_bang", {"fat_share": 0.7})
        self.assertEqual(self.svc.energy(PROFILE)[0], before)
        for d in self.adm.diets()["diets"]:                  # cấu hình gốc luôn lưu lại được
            self.adm.save_diet(d["key"], d)
            self.adm.reset_diet(d["key"])


class TestMeals(Base):
    def test_snack_does_not_replace_dinner(self):
        uid, _ = self.plan(meals=3)
        day = self.svc.log(uid, DAY, "chiều ăn 1 quả chuối", 15)["day"]
        m = {x["key"]: x for x in day["meals"]}
        self.assertEqual(list(m), ["sang", "trua", "phu", "toi"])
        self.assertTrue(m["phu"]["eaten"])
        self.assertFalse(m["toi"]["eaten"])
        self.assertTrue(m["toi"]["items"])
        self.assertLess(abs(day["totals"]["energy_kcal"] / day["targets"]["energy_kcal"] - 1), 0.1)
        self.plan(uid=uid, meals=3)                          # lập lại ngày vẫn giữ món đã ăn
        self.assertTrue(self.meals(uid)["phu"]["eaten"])
        self.svc.act(uid, DAY, "uneaten", "phu")
        self.assertEqual(list(self.meals(uid)), ["sang", "trua", "toi"])
        self.assertEqual(self.diary(uid), [])

    def test_choose_opens_missing_meal(self):
        uid, _ = self.plan(meals=2)
        self.svc.choose(uid, DAY, "sang", "M001")
        self.assertEqual(list(self.meals(uid)), ["sang", "trua", "toi"])
        with self.assertRaises(ValueError):
            self.svc.choose(uid, DAY, "linh_tinh", "M001")

    def test_changing_meal_count_keeps_diary_in_step(self):
        for old, new, key in ((4, 3, "phu"), (5, 4, "phu_sang"), (3, 2, "sang")):
            uid, _ = self.plan(meals=old)
            self.svc.act(uid, DAY, "eaten", key)
            n = len(self.diary(uid))
            self.plan(uid=uid, meals=new)
            self.assertEqual([k for k, m in self.meals(uid).items() if m["eaten"]], [key])
            self.assertEqual(len(self.diary(uid)), n)
            self.svc.act(uid, DAY, "uneaten", key)
            self.assertEqual(self.diary(uid), [])
            self.assertEqual(len(self.meals(uid)), new)

    def test_undo_works_when_no_dish_fits(self):
        uid, _ = self.plan()
        self.svc.log(uid, DAY, "sáng ăn 1 bát phở bò", 8)
        with mock.patch("service.solve_day", side_effect=NoPlan("hết món")):
            self.svc.act(uid, DAY, "uneaten", "sang")
        self.assertEqual(self.diary(uid), [])
        self.assertEqual(self.meals(uid)["sang"]["items"], [])

    def test_undo_ban_and_heart(self):
        uid, days = self.plan()
        dish = next(m for m in days[0]["meals"] if m["key"] == "trua")["items"][0]["dish"]
        before = self.svc.scores(uid)
        self.svc.act(uid, DAY, "keep", "trua", dish)
        self.svc.act(uid, DAY, "keep", "trua", dish)
        self.assertEqual(self.svc.store.user_feedback(uid), [])
        self.svc.act(uid, DAY, "remove", "trua", dish)
        self.svc.restore(uid, dish)
        self.assertEqual(self.svc.store.user_feedback(uid), [])
        self.assertEqual(self.svc.scores(uid), before)


    def test_undo_also_leaves_the_shared_model(self):
        users = [self.plan()[0] for _ in range(3)]
        for u in users[1:]:
            self.svc.act(u, DAY, "eaten", "trua")
        before = self.svc.scores(users[0])
        self.svc.act(users[0], DAY, "eaten", "trua")
        self.svc.train_cf()                                  # MF học lại đúng giữa lúc đánh dấu và lúc hoàn tác
        self.assertIn(users[0], self.svc.cf.users)
        self.svc.act(users[0], DAY, "uneaten", "trua")
        self.assertEqual(self.svc.scores(users[0]), before)


class TestPantryByDay(Base):
    def test_expired_food_is_bought_again(self):
        uid, days = self.plan("week")
        last = days[-1]
        need = {}
        for m in last["meals"]:
            for i in m["items"]:
                for g in i["grams"]:
                    need[g["code"]] = need.get(g["code"], 0) + g["g"]
        code = max(need, key=need.get)
        row = lambda exp: [{"code": code, "g": 5000, "exp": exp}]  # noqa: E731
        dates = [d["date"] for d in days]
        get = lambda: next(r for r in self.svc.shopping(uid, dates)["rows"] if r["code"] == code)  # noqa: E731
        self.svc.save_profile(uid, pantry=row(dates[-1]))
        self.assertEqual(get()["buy_g"], 0)
        self.svc.save_profile(uid, pantry=row(dates[-2]))
        self.assertGreaterEqual(get()["buy_g"], need[code] - 1)

    def test_food_used_today_is_not_free_tomorrow(self):
        uid, days = self.plan("week")
        use = self.svc._use_up([{"code": c, "g": 1e6, "exp": None} for c in self.svc.cat.ing], DAY,
                               __import__("service").plan_from_json(days[0]))
        code, g = use.most_common(1)[0]
        self.svc.save_profile(uid, pantry=[{"code": code, "g": g, "exp": None}])
        self.assertAlmostEqual(self.svc._ctx(uid, DAY)[1]["pantry"][code], g, 1)
        self.assertNotIn(code, self.svc._ctx(uid, NEXT)[1]["pantry"])

    def test_week_plan_does_not_count_expired_food(self):
        pantry = [{"code": "1004", "g": 5000, "exp": DAY}, {"code": "9012", "g": 300, "exp": None}]
        seen = []
        real = __import__("planner").solve_day

        def spy(*a, **k):
            seen.append(dict(a[6]))
            return real(*a, **k)
        with mock.patch("planner.solve_day", spy):
            self.plan("week", pantry)
        self.assertIn("1004", seen[0])
        self.assertFalse(any("1004" in p for p in seen[1:]))


class TestAdminEdits(Base):
    def dish(self, name):
        return self.adm.save_dish(None, {"name": name, "nhom": "mon_man", "meals": ["trua"],
                                         "lines": [{"code": "1004", "default": 100, "lo": 50, "hi": 150}]})["code"]

    def test_deleted_codes_are_never_reused(self):
        a = self.dish("Mon A")
        self.adm.reset_dish(a)
        b = self.dish("Mon B")
        self.adm.reset_dish(b)
        self.assertNotEqual(a, b)
        ing = {"name": "X", "category": "Khác", "energy_kcal": 1, "protein_g": 0, "fat_g": 0, "carb_g": 0}
        x = self.adm.save_ingredient(None, ing)["code"]
        self.adm.reset_ingredient(x)
        self.assertNotEqual(self.adm.save_ingredient(None, ing)["code"], x)

    def test_saving_dish_keeps_ingredient_names(self):
        d = self.adm.dish("M006")
        self.addCleanup(self.adm.reset_dish, "M006")
        lines = [{k: ln[k] for k in ("code", "default", "lo", "hi")} for ln in d["lines"]]
        out = self.adm.save_dish("M006", {**d, "lines": lines[1:]})
        self.assertEqual([ln["name"] for ln in out["lines"]], [ln["name"] for ln in d["lines"]][1:])


if __name__ == "__main__":
    unittest.main()
