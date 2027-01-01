"""Kiểm thử ứng dụng: tài khoản, thực đơn lưu theo ngày, giữ/đổi/bỏ món, đã ăn, nhật ký và chọn món gần nhất,
ngân sách, đồ có sẵn có hạn dùng, lịch sử, MF trong ứng dụng, chức năng quản trị, phân quyền API."""
import csv
import io
import json
import sys
import threading
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from admin import Admin  # noqa: E402
from allergens import UnknownExclusion, missed_in_text  # noqa: E402
from diets import DIETS, compatible  # noqa: E402
from planner import Catalog, NoPlan, solve_day, targets_from_plan  # noqa: E402
from service import Attempts, Busy, Service, profile_from_parsed  # noqa: E402
from store import hash_password  # noqa: E402
from tdee import Profile, plan_energy  # noqa: E402

DAY = "2026-11-20"
PROFILE = {"sex": "nu", "age": 22, "weight_kg": 55, "height_cm": 160, "activity": "nhe", "goal": "giam_can",
           "diet": "can_bang", "meals": 4, "exclude": []}
SVC = Service(db_path=":memory:")       # khởi tạo một lần (nạp CRF, danh mục) cho các ca dùng chung


def meal(day, key):
    return next(m for m in day["meals"] if m["key"] == key)


def new_user(svc=SVC):
    return svc.guest()[0]


class TestAccounts(unittest.TestCase):
    def test_guest_register_login(self):
        uid, token = SVC.guest()
        self.assertEqual(SVC.user_id(token), uid)
        SVC.plan(uid, PROFILE, "day", [], DAY, seed=1)
        me = SVC.register(uid, "Lan.Anh", "matkhau1", "Lan Anh")
        self.assertFalse(me["guest"])
        self.assertEqual(me["username"], "lan.anh")
        uid2, token2 = SVC.login("lan.anh", "matkhau1")
        self.assertEqual(uid2, uid)                           # đăng ký giữ nguyên dữ liệu đang có
        self.assertTrue(SVC.plans(uid2, [DAY])["days"])
        with self.assertRaises(PermissionError):
            SVC.login("lan.anh", "sai-mat-khau")
        with self.assertRaises(ValueError):
            SVC.register(new_user(), "lan.anh", "matkhau2")   # trùng tên
        with self.assertRaises(ValueError):
            SVC.register(new_user(), "a", "matkhau2")         # tên quá ngắn
        SVC.logout(token2)
        self.assertIsNone(SVC.user_id(token2))

    def test_legacy_browser_id_is_claimed_once(self):
        svc = Service(db_path=":memory:")
        svc.store.create_user("uabc12345")
        uid, _ = svc.guest("uabc12345")
        self.assertEqual(uid, "uabc12345")
        svc.register(uid, "nguoicu", "matkhau1")
        uid2, _ = svc.guest("uabc12345")                      # mã đã gắn tài khoản thì không nhận lại được
        self.assertNotEqual(uid2, "uabc12345")

    def test_password_is_hashed(self):
        uid = new_user()
        SVC.register(uid, "bimat", "matkhau1")
        stored = SVC.store.user(uid)["pw"]
        self.assertTrue(stored.startswith("pbkdf2$"))
        self.assertNotIn("matkhau1", stored)


class TestPasswords(unittest.TestCase):
    def setUp(self):
        SVC.attempts.rows.clear()
        self.n = f"mk{SVC.store.counts()['users']}"
        self.uid, self.token, _ = SVC.sign_up("", self.n, "matkhau1")

    def test_change_closes_other_sessions(self):
        _, other = SVC.login(self.n, "matkhau1")
        token = SVC.change_password(self.uid, "matkhau1", "matkhau2")
        self.assertEqual(SVC.user_id(token), self.uid)
        self.assertIsNone(SVC.user_id(other))
        self.assertIsNone(SVC.user_id(self.token))
        with self.assertRaises(PermissionError):
            SVC.login(self.n, "matkhau1")

    def test_change_checks_current_and_new(self):
        for new in ("123", "matkhau1"):                       # quá ngắn; trùng mật khẩu cũ
            with self.assertRaises(ValueError):
                SVC.change_password(self.uid, "matkhau1", new)
        for _ in range(5):
            with self.assertRaises(PermissionError):
                SVC.change_password(self.uid, "sai", "matkhau2")
        with self.assertRaises(PermissionError):              # sai nhiều lần: đúng cũng phải chờ
            SVC.change_password(self.uid, "matkhau1", "matkhau2")
        self.assertEqual(SVC.user_id(self.token), self.uid)

    def test_lockout_is_per_address(self):
        for _ in range(5):
            with self.assertRaises(PermissionError):
                SVC.login(self.n, "sai", "1.1.1.1")
        with self.assertRaisesRegex(PermissionError, "sau 1 phút"):
            SVC.login(self.n, "matkhau1", "1.1.1.1")
        SVC.login(self.n, "matkhau1", "2.2.2.2")              # người ở địa chỉ khác không bị khóa lây
        a = Attempts()
        for i in range(a.KEEP + 50):
            a.fail("1.1.1.1", f"bia{i}")
        self.assertEqual(len(a.rows), a.KEEP)
        for _ in range(5):
            a.fail("x", "y")
        a.rows["x", "y"] = (0, 1, 0, a.rows["x", "y"][3])     # hết giờ chờ: lại có đủ 5 lần thử
        for _ in range(4):
            a.fail("x", "y")
        a.check("x", "y")
        a.fail("x", "y")
        with self.assertRaisesRegex(PermissionError, "sau 2 phút"):
            a.check("x", "y")

    def test_signups_limited_per_address(self):
        from unittest import mock
        with mock.patch("service.SIGNUPS_PER_HOUR", 2):
            for i in range(2):
                SVC.sign_up("", f"{self.n}.{i}", "matkhau1", addr="9.9.9.9")
            with self.assertRaises(Busy):
                SVC.sign_up("", self.n + ".x", "matkhau1", addr="9.9.9.9")
            SVC.sign_up("", self.n + ".y", "matkhau1", addr="8.8.8.8")

    def test_hashing_does_not_hold_the_lock(self):
        from unittest import mock
        free = []

        def slow(pw):
            t = threading.Thread(target=lambda: free.append(SVC.lock.acquire(timeout=1) and not SVC.lock.release()))
            t.start()
            t.join()
            return hash_password(pw)
        with mock.patch("service.hash_password", side_effect=slow):
            SVC.register(None, self.n + ".bam", "matkhau1")
        self.assertEqual(free, [True])

    def test_idle_sessions_are_cleaned(self):
        db = SVC.store.db
        db.execute("UPDATE sessions SET seen = 0 WHERE user_id = ?", (self.uid,))
        _, token = SVC.login(self.n, "matkhau1")
        self.assertEqual(db.execute("SELECT COUNT(*) FROM sessions WHERE user_id = ?", (self.uid,)).fetchone()[0], 1)
        self.assertEqual(SVC.user_id(token), self.uid)
        plan = db.execute("EXPLAIN QUERY PLAN SELECT COUNT(*) FROM events WHERE user_id = 'x'").fetchall()
        self.assertIn("events_user_ts", plan[0]["detail"])

    def test_temp_password_expires(self):
        temp = SVC.reset_password(self.uid)
        SVC.store.db.execute("UPDATE users SET pw_temp = pw_temp - 4 * 86400 WHERE id = ?", (self.uid,))
        with self.assertRaises(PermissionError):
            SVC.login(self.n, temp)

    def test_admin_cannot_reset_self_or_other_admin(self):
        adm, other = Admin(SVC), SVC.sign_up("", self.n + "b", "matkhau1")[0]
        SVC.store.update_user(other, role="admin")
        for actor, uid in ((self.uid, self.uid), (self.uid, other), (self.uid, new_user())):
            with self.assertRaises(ValueError):
                adm.reset_password(actor, uid)
        SVC.reset_password(self.uid)
        with self.assertRaises(ValueError):                   # còn mật khẩu tạm thì chưa được cấp quyền quản trị
            adm.set_role(other, self.uid, "admin")


class TestPlanActions(unittest.TestCase):
    def setUp(self):
        self.uid = new_user()
        self.day = SVC.plan(self.uid, PROFILE, "day", [{"code": "1004", "g": 1000}], DAY, seed=3)["days"][0]

    def test_plan_saved_and_reloaded(self):
        self.assertTrue(self.day["ok"])
        again = SVC.plans(self.uid, [DAY])["days"][0]
        self.assertEqual([i["dish"] for m in again["meals"] for i in m["items"]],
                         [i["dish"] for m in self.day["meals"] for i in m["items"]])

    def test_keep_survives_swap(self):
        lunch = meal(self.day, "trua")
        kept, other = lunch["items"][1]["dish"], lunch["items"][2]["dish"]
        SVC.act(self.uid, DAY, "keep", "trua", kept)
        day = SVC.act(self.uid, DAY, "swap", "trua", other)["day"]
        dishes = [i["dish"] for i in meal(day, "trua")["items"]]
        self.assertIn(kept, dishes)
        self.assertNotIn(other, dishes)
        # các bữa khác không đổi
        self.assertEqual([i["dish"] for i in meal(day, "sang")["items"]], [i["dish"] for i in meal(self.day, "sang")["items"]])

    def test_remove_bans_dish_for_future_plans(self):
        dish = meal(self.day, "trua")["items"][-1]["dish"]
        SVC.act(self.uid, DAY, "remove", "trua", dish)
        self.assertIn(dish, [b["code"] for b in SVC.me(self.uid)["bans"]])
        week = SVC.plan(self.uid, PROFILE, "week", [], DAY, seed=4)["days"]
        self.assertNotIn(dish, [i["dish"] for d in week for m in d["meals"] for i in m["items"]])
        SVC.restore(self.uid, dish)
        self.assertNotIn(dish, [b["code"] for b in SVC.me(self.uid)["bans"]])

    def test_eaten_and_undo(self):
        day = SVC.act(self.uid, DAY, "eaten", "sang")["day"]
        self.assertTrue(meal(day, "sang")["eaten"])
        self.assertAlmostEqual(day["eaten_totals"]["energy_kcal"],
                               sum(i["nutrients"]["energy_kcal"] for i in meal(day, "sang")["items"]), delta=1)
        self.assertEqual(len(SVC.store.diary(self.uid, DAY, DAY)), len(meal(day, "sang")["items"]))
        day = SVC.act(self.uid, DAY, "uneaten", "sang")["day"]
        self.assertFalse(meal(day, "sang")["eaten"])
        self.assertEqual(day["eaten_totals"]["energy_kcal"], 0)
        self.assertEqual(SVC.store.diary(self.uid, DAY, DAY), [])

    def test_replan_keeps_eaten_meals(self):
        SVC.act(self.uid, DAY, "eaten", "sang")
        breakfast = [i["dish"] for i in meal(self.day, "sang")["items"]]
        day = SVC.plan(self.uid, PROFILE, "day", [], DAY, seed=9)["days"][0]
        self.assertEqual([i["dish"] for i in meal(day, "sang")["items"]], breakfast)
        self.assertTrue(meal(day, "sang")["eaten"])


class TestAlternatives(unittest.TestCase):
    def setUp(self):
        self.uid = new_user()
        self.prof = {**PROFILE, "exclude": ["đậu nành"]}
        self.day = SVC.plan(self.uid, self.prof, "day", [], DAY, seed=3)["days"][0]

    def test_options_respect_rules_and_replace(self):
        for m in self.day["meals"]:
            for it in m["items"]:
                r = SVC.alternatives(self.uid, DAY, m["key"], it["dish"])
                if SVC.cat.dishes[it["dish"]].nhom != "do_uong":          # danh mục chỉ có một đồ uống
                    self.assertTrue(r["options"], it["name"])
                for o in r["options"]:
                    self.assertFalse({g["code"] for g in o["grams"]} & {"3025", "13022", "6010"})
                    self.assertNotEqual(o["dish"], it["dish"])
        it = meal(self.day, "trua")["items"][1]
        new = SVC.alternatives(self.uid, DAY, "trua", it["dish"])["options"][0]["dish"]
        day = SVC.replace(self.uid, DAY, "trua", it["dish"], new)["day"]
        got = meal(day, "trua")["items"][1]
        self.assertEqual((got["dish"], got["kept"]), (new, True))
        with self.assertRaises(ValueError):
            SVC.replace(self.uid, DAY, "trua", new, "M006")               # bún cua có đậu phụ: phạm món kiêng

    def test_many_kept_dishes_never_block_planning(self):
        mains = [c for c, d in sorted(SVC.cat.dishes.items()) if d.nhom == "mon_man"][:5]
        uid = new_user()
        SVC.plan(uid, PROFILE, "day", [], DAY, seed=1)
        for c in mains:                                       # năm món mặn giữ trong một bữa
            if c not in {i["dish"] for i in meal(SVC.plans(uid, [DAY])["days"][0], "trua")["items"]}:
                SVC.add_dish(uid, DAY, "trua", c)
        kept = {i["dish"] for i in meal(SVC.plans(uid, [DAY])["days"][0], "trua")["items"] if i["kept"]}
        new = SVC.act(uid, DAY, "redo", "trua")["day"]
        self.assertLessEqual(kept, {i["dish"] for i in meal(new, "trua")["items"]})
        uid = new_user()
        SVC.plan(uid, PROFILE, "day", [], DAY, seed=1)
        for m in ("trua", "toi"):                             # cùng một món giữ ở hai bữa
            if "M045" not in {i["dish"] for i in meal(SVC.plans(uid, [DAY])["days"][0], m)["items"]}:
                SVC.add_dish(uid, DAY, m, "M045")
            else:
                SVC.act(uid, DAY, "keep", m, "M045")
        new = SVC.log(uid, DAY, "sáng ăn 1 bát phở bò")["day"]
        for m in ("trua", "toi"):
            self.assertIn("M045", {i["dish"] for i in meal(new, m)["items"]})

    def test_concurrent_actions_all_kept(self):
        from concurrent.futures import ThreadPoolExecutor
        for s in range(5):
            uid = new_user()
            keys = [m["key"] for m in SVC.plan(uid, PROFILE, "day", [], DAY, seed=s)["days"][0]["meals"]]
            with ThreadPoolExecutor(len(keys)) as ex:
                list(ex.map(lambda k: SVC.act(uid, DAY, "eaten", k), keys))
            now = SVC.plans(uid, [DAY])["days"][0]["meals"]
            self.assertTrue(all(m["eaten"] for m in now), s)
            self.assertEqual({r["meal"] for r in SVC.store.diary(uid, DAY, DAY)}, set(keys))

    def test_one_planning_run_per_user(self):
        import threading
        from unittest import mock
        import service
        uid, inside, go, real = new_user(), threading.Event(), threading.Event(), service.solve_day

        def slow(*a, **k):
            inside.set()
            go.wait(10)
            return real(*a, **k)
        with mock.patch("service.solve_day", side_effect=slow):
            t = threading.Thread(target=SVC.plan, args=(uid, PROFILE, "day", [], DAY))
            t.start()
            inside.wait(10)
            with self.assertRaises(Busy):
                SVC.plan(uid, None, "day", None, DAY)
            go.set()
            t.join()
        self.assertTrue(SVC.plan(uid, None, "day", None, DAY)["days"])                # xong lượt trước thì lập được

    def test_weekly_group_limit_survives_redo(self):
        uid = new_user()
        days = [d["date"] for d in SVC.plan(uid, {**PROFILE, "diet": "dia_trung_hai"}, "week", [], DAY, seed=1)["days"]]

        def meals_with(g):
            return sum(any(g in SVC.cat.dishes[i["dish"]].groups for i in m["items"])
                       for d in SVC.store.plans(uid, days).values() for m in d["meals"])
        limits = DIETS["dia_trung_hai"].weekly_limits
        for i, d in enumerate(days):
            if i % 2:
                SVC.plan(uid, None, "day", None, d, seed=i)                            # gợi ý lại cả ngày
            else:
                for m in ("trua", "toi"):
                    SVC.act(uid, d, "redo", m)
        for g, n in limits.items():
            self.assertLessEqual(meals_with(g), n, g)

    def test_replan_day_keeps_kept_dish(self):
        uid = new_user()
        dish = meal(SVC.plan(uid, PROFILE, "day", [], DAY, seed=1)["days"][0], "trua")["items"][1]
        SVC.act(uid, DAY, "keep", "trua", dish["dish"])
        for s in range(5):
            day = SVC.plan(uid, None, "day", None, DAY, seed=s)["days"][0]
            self.assertIn(dish["dish"], [i["dish"] for i in meal(day, "trua")["items"] if i["kept"]])
        week = SVC.plan(uid, None, "week", None, DAY, seed=9)["days"][0]
        self.assertIn(dish["dish"], [i["dish"] for i in meal(week, "trua")["items"]])
        term = SVC.cat.ing[dish["grams"][0]["code"]]["name"].split(",")[0]
        day = SVC.plan(uid, {**PROFILE, "exclude": [term]}, "day", None, DAY, seed=1)["days"][0]
        self.assertNotIn(dish["dish"], [i["dish"] for m in day["meals"] for i in m["items"]])

    def test_redo_meal_keeps_kept_dish(self):
        items = meal(self.day, "trua")["items"]
        SVC.act(self.uid, DAY, "keep", "trua", items[1]["dish"])
        new = [i["dish"] for i in meal(SVC.act(self.uid, DAY, "redo", "trua")["day"], "trua")["items"]]
        self.assertIn(items[1]["dish"], new)
        self.assertFalse({i["dish"] for i in items[2:]} & set(new))


class TestAssistant(unittest.TestCase):
    def setUp(self):
        self.uid = new_user()
        self.day = SVC.plan(self.uid, {**PROFILE, "exclude": ["tôm"]}, "day", [], DAY, seed=3)["days"][0]

    def ask(self, text, hour=18):
        return SVC.assistant.answer(self.uid, DAY, text, hour)

    def test_only_questions_are_answered(self):
        for t in ("trưa ăn 1 bát phở bò", "đổi món cá", "từ nay mình ăn chay", "sáng nay không ăn gì", "trưa nay ăn 1 bát bún chả"):
            self.assertIsNone(self.ask(t), t)
        for t in ("tối nay ăn gì", "hôm nay còn bao nhiêu calo", "phở hay bún chả hợp hơn?", "hôm nay tốn bao nhiêu tiền"):
            self.assertTrue(self.ask(t)["text"], t)

    def test_protein_suggestion_uses_real_numbers_and_respects_allergy(self):
        r = self.ask("tối nay ăn gì để đủ đạm")
        self.assertEqual(r["meal"], "toi")
        self.assertEqual(len(r["options"]), 3)
        for o in r["options"]:
            self.assertGreater(o["protein"] * 4 / o["kcal"], 0.3)
            self.assertFalse(SVC.cat.is_excluded(SVC.cat.dishes[o["dish"]], ["tôm"]))
        room = self.day["targets"]["energy_kcal"] - sum(i["nutrients"]["energy_kcal"] for m in self.day["meals"] if m["key"] != "toi" for i in m["items"])
        self.assertIn(f"{round(room)} kcal", r["text"])

    def test_common_words_are_not_dishes(self):
        def names(t):
            return [SVC.cat.dishes[c].name for c in SVC.assistant._dishes(t)]
        for t in ("chế độ ăn keto là gì", "sửa thực đơn thế nào", "đưa mình món khác", "che do an keto la gi", "sua thuc don the nao"):
            self.assertEqual(names(t), [], t)
        for t in ("chè đỗ xanh bao nhiêu calo", "che do xanh bao nhieu calo", "Chè đỗ xanh?", "che đỗ xanh bao nhiêu calo"):
            self.assertEqual(names(t), ["Chè đỗ xanh"], t)
        self.assertEqual(len(names("pho hay bun cha")), 2)
        self.assertEqual(len(names("trứng, sữa chua")), 2)

    def test_dish_facts_and_compare(self):
        r = self.ask("phở bò chín bao nhiêu calo")
        self.assertIn(str(round(SVC.cat.portion("M001").nutrients["energy_kcal"])), r["text"])
        self.assertIn("kiêng", self.ask("tôm rang ăn được không")["text"])
        self.assertEqual(len(self.ask("bữa tối ăn bún chả hay phở bò chín")["options"]), 2)

    def test_build_meal_around_pick(self):
        pick = self.ask("tối nay ăn gì để đủ đạm")["options"][0]["dish"]
        day = SVC.add_dish(self.uid, DAY, "toi", pick, around=True)["day"]
        items = meal(day, "toi")["items"]
        self.assertIn(pick, [i["dish"] for i in items])
        self.assertLess(abs(day["totals"]["energy_kcal"] / day["targets"]["energy_kcal"] - 1), 0.08)

    def test_add_drop_and_block_allergen(self):
        r = SVC.pickable(self.uid, DAY, "trua")["dishes"]
        new = r[0]["dish"]
        self.assertIn(new, [i["dish"] for i in meal(SVC.add_dish(self.uid, DAY, "trua", new)["day"], "trua")["items"]])
        self.assertNotIn(new, [i["dish"] for i in meal(SVC.act(self.uid, DAY, "drop", "trua", new)["day"], "trua")["items"]])
        self.assertEqual(SVC.me(self.uid)["bans"], [])
        tom = next(c for c, d in SVC.cat.dishes.items() if "Tôm" in d.name)
        with self.assertRaises(ValueError):
            SVC.add_dish(self.uid, DAY, "trua", tom)

    def test_custom_macros(self):
        t, _, _ = SVC.energy({**PROFILE, "macros": {"protein": 30, "fat": 30, "carb": 40}})
        self.assertAlmostEqual(t["protein_g"] * 4 / t["energy_kcal"], 0.30, places=3)
        self.assertAlmostEqual(t["carb_g"] * 4 / t["energy_kcal"], 0.40, places=3)
        for bad in ({"protein": 60, "fat": 20, "carb": 20}, {"protein": 30, "fat": 30, "carb": 30}):
            with self.assertRaises(ValueError):
                SVC.energy({**PROFILE, "macros": bad})

    def test_frequent_dishes(self):
        SVC.log(self.uid, DAY, "trưa ăn 1 bát bún chả")
        self.assertEqual(SVC.frequent(self.uid, DAY, "trua")["dishes"][0]["name"], "Bún chả")
        self.assertEqual(SVC.frequent(self.uid, DAY, "sang")["dishes"], [])


class TestDiary(unittest.TestCase):
    def setUp(self):
        self.uid = new_user()
        SVC.plan(self.uid, PROFILE, "day", [], DAY, seed=5)

    def test_log_replaces_meal_and_replans_later_meals(self):
        r = SVC.log(self.uid, DAY, "trưa ăn 1 bát bún chả")
        self.assertEqual([i["dish"] for i in meal(r["day"], "trua")["items"]], ["M005"])
        self.assertTrue(meal(r["day"], "trua")["eaten"])
        self.assertLess(abs(r["day"]["totals"]["energy_kcal"] / r["day"]["targets"]["energy_kcal"] - 1), 0.1)

    def test_unknown_dish_offers_nearest_choices(self):
        r = SVC.log(self.uid, DAY, "trưa nay ăn 1 đĩa cơm rang dưa bò")
        self.assertEqual(len(r["pending"]), 1)
        p = r["pending"][0]
        self.assertTrue(any(c["source"] == "Viện Dinh dưỡng" for c in p["candidates"]))
        vdd = next(c for c in p["candidates"] if c["source"] == "Viện Dinh dưỡng")
        day = SVC.choose(self.uid, DAY, p["meal"], vdd["code"], p["qty"], p["unit"], p["text"], p["append"])["day"]
        self.assertIn(vdd["code"], [i["dish"] for i in meal(day, p["meal"])["items"]])

    def test_eat_more_keeps_planned_dishes(self):
        before = [i["dish"] for i in meal(SVC.plans(self.uid, [DAY])["days"][0], "trua")["items"]]
        r = SVC.log(self.uid, DAY, "trưa ăn thêm 1 quả chuối")
        after = [i["dish"] for i in meal(r["day"], "trua")["items"]]
        self.assertEqual(after[:len(before)], before)
        self.assertEqual(len(after), len(before) + 1)

    def test_failure_leaves_no_partial_data(self):
        from unittest import mock
        uid = new_user()
        day = SVC.plan(uid, PROFILE, "day", [], DAY, seed=1)["days"][0]
        dish = meal(day, "trua")["items"][0]["dish"]
        state = lambda: ["\n".join(SVC.store.db.iterdump()), SVC.store.user(uid)]  # noqa: E731
        before = state()
        acts = {"log": lambda: SVC.log(uid, DAY, "sáng ăn 1 bát phở bò"), "add": lambda: SVC.add_dish(uid, DAY, "trua", "M045", around=True),
                "remove": lambda: SVC.act(uid, DAY, "remove", "trua", dish), "eaten": lambda: SVC.act(uid, DAY, "eaten", "trua")}
        for name in ("log", "add", "remove"):                 # lỗi khi xếp thực đơn
            with mock.patch("service.solve_day", side_effect=NoPlan("x")), self.assertRaises(NoPlan):
                acts[name]()
            self.assertEqual(state(), before, name)
        for name in acts:                                     # lỗi ở lệnh ghi cuối cùng
            with mock.patch.object(SVC.store, "save_plan", side_effect=OSError("đầy ổ đĩa")), self.assertRaises(OSError):
                acts[name]()
            self.assertEqual(state(), before, name)
        acts["log"]()                                         # sau lỗi vẫn ghi được, đúng một lần
        self.assertEqual(len(SVC.store.diary(uid, DAY, DAY)), 1)
        self.assertFalse(SVC.store.db.in_transaction)

    def test_eating_takes_from_pantry_and_undo_returns_it(self):
        uid = new_user()
        day = SVC.plan(uid, PROFILE, "day", [], DAY, seed=1)["days"][0]
        g = {}
        for i in meal(day, "trua")["items"]:
            for x in i["grams"]:
                g[x["code"]] = g.get(x["code"], 0) + x["g"]
        a, b = sorted(g, key=g.get)[-2:]
        start = [{"code": a, "g": g[a] + 100, "exp": None}, {"code": b, "g": g[b] / 2, "exp": "2026-11-21"},
                 {"code": a, "g": 5.0, "exp": "2026-11-22"}, {"code": a, "g": 50.0, "exp": "2026-11-01"}]
        SVC.update_profile(uid, None, start)
        cost = SVC.act(uid, DAY, "keep", "toi", meal(day, "toi")["items"][0]["dish"])["day"]["cost"]
        r = SVC.act(uid, DAY, "eaten", "trua")
        self.assertEqual({x["g"] for x in r["taken"]}, {round(g[a]), round(g[b] / 2)})
        self.assertEqual(SVC.me(uid)["pantry"], [{"code": a, "g": 105.0, "exp": None},           # đồ gần hết hạn dùng trước
                                                 {"code": a, "g": 50.0, "exp": "2026-11-01"}])   # đồ đã hết hạn không dùng
        self.assertLessEqual(abs(r["day"]["cost"] - cost), 1)                                    # tiền chợ trong ngày không đổi
        SVC.plan(uid, None, "day", None, DAY, seed=2)                                            # lập lại ngày vẫn nhớ lượng đã trừ
        SVC.act(uid, DAY, "uneaten", "trua")
        key = lambda x: (x["code"], x["exp"] or "")  # noqa: E731
        self.assertEqual(sorted(SVC.me(uid)["pantry"], key=key), sorted(start, key=key))
        before = SVC.me(uid)["pantry"]
        SVC.log(uid, DAY, "tối ăn 1 bát phở bò")                                                # món ăn ngoài: không trừ
        self.assertEqual(SVC.me(uid)["pantry"], before)

    def test_stale_pantry_page_does_not_undo_deduction(self):
        uid = new_user()
        code = {"gao": "1004", "trung": "9012", "moi": "3025"}
        row = lambda k, g, exp=None: {"code": code[k], "g": g, "exp": exp}  # noqa: E731
        seen = [row("gao", 500), row("trung", 300)]                          # điện thoại đang hiện bản này
        SVC.update_profile(uid, None, seen)
        SVC.update_profile(uid, None, [row("gao", 400), row("trung", 300)])  # máy tính: đã ăn, trừ 100 g gạo
        mine = [row("gao", 500), row("trung", 250), row("moi", 200)]         # điện thoại: sửa trứng, thêm một món
        for _ in range(2):                                                   # gửi lại cũng không đổi gì thêm
            SVC.update_profile(uid, None, mine, seen)
            self.assertEqual(SVC.me(uid)["pantry"], [row("gao", 400), row("trung", 250), row("moi", 200)])
        SVC.update_profile(uid, None, [row("gao", 500), row("moi", 200)], mine)                # xóa một dòng
        self.assertEqual(SVC.me(uid)["pantry"], [row("gao", 400), row("moi", 200)])

    def test_undo_restores_disliked_dish(self):
        uid = new_user()
        SVC.plan(uid, PROFILE, "day", [], DAY, seed=1)
        dish = meal(SVC.plans(uid, [DAY])["days"][0], "trua")["items"][0]["dish"]
        SVC._feedback(uid, dish, 0.0, "trua", "swap", "2026-11-01")
        before = (json.loads(SVC.store.user(uid)["pref"])["disliked"], SVC.scores(uid))
        SVC.act(uid, DAY, "eaten", "trua")
        self.assertEqual(json.loads(SVC.store.user(uid)["pref"])["disliked"], [])
        SVC.act(uid, DAY, "uneaten", "trua")
        self.assertEqual((json.loads(SVC.store.user(uid)["pref"])["disliked"], SVC.scores(uid)), before)

    def test_grams_mean_cooked_food(self):
        k = lambda c, *a: SVC._portion_for(c, *a).nutrients["energy_kcal"]  # noqa: E731
        self.assertAlmostEqual(k("M042", 200, "g"), 260, delta=8)
        self.assertAlmostEqual(k("M042", 1, "bát"), SVC.cat.portion("M042").nutrients["energy_kcal"])
        self.assertAlmostEqual(k("M001", 630, "g"), k("M001", 1, "bát"), delta=1)                # một suất phở 630 g

    def test_undo_and_redo_eaten_counts_feedback_once(self):
        uid = new_user()
        SVC.plan(uid, PROFILE, "day", [], DAY, seed=1)
        n = lambda: SVC.store.db.execute("SELECT COUNT(*) FROM feedback WHERE user_id = ?", (uid,)).fetchone()[0]  # noqa: E731
        SVC.act(uid, DAY, "eaten", "trua")
        once, liked = n(), json.loads(SVC.store.user(uid)["pref"])["liked"]
        SVC.act(uid, DAY, "uneaten", "trua")
        self.assertEqual((n(), json.loads(SVC.store.user(uid)["pref"])["n"]), (0, 0))
        SVC.act(uid, DAY, "eaten", "trua")
        self.assertEqual((n(), json.loads(SVC.store.user(uid)["pref"])["liked"]), (once, liked))
        for _ in range(3):                                    # bấm giữ, bỏ giữ nhiều lần
            SVC.act(uid, DAY, "keep", "toi", meal(SVC.plans(uid, [DAY])["days"][0], "toi")["items"][0]["dish"])
        self.assertEqual(n(), once + 1)

    def test_units_and_unusual_amounts(self):
        def kcal(text):
            uid = new_user()
            SVC.plan(uid, PROFILE, "day", [], DAY, seed=1)
            r = SVC.log(uid, DAY, text)
            return round(sum(x["energy_kcal"] for x in SVC.store.diary(uid, DAY, DAY))), r["notes"]
        self.assertEqual(kcal("sáng uống 250 ml sữa tươi"), kcal("sáng uống 250 g sữa tươi"))
        self.assertLess(kcal("sáng uống 250 ml sữa tươi")[0], 300)
        self.assertEqual(kcal("trưa ăn 1 kg cơm"), kcal("trưa ăn 1000 g cơm"))
        for text in ("trưa ăn 300 bát cơm", "trưa ăn 50 kg cơm"):
            n, notes = kcal(text)
            self.assertEqual((n, len(notes)), (0, 1), text)
        uid = new_user()
        SVC.plan(uid, PROFILE, "day", [], DAY, seed=1)
        p = SVC.log(uid, DAY, "trưa ăn 200 g bò né")["pending"][0]
        vdd = next(c for c in p["candidates"] if c["code"].startswith("VDD-"))
        self.assertIn("1 suất", SVC.choose(uid, DAY, "trua", vdd["code"], p["qty"], p["unit"])["notes"][0])
        with self.assertRaises(ValueError):
            SVC.choose(uid, DAY, "toi", vdd["code"], 300, "bát")

    def test_history(self):
        SVC.act(self.uid, DAY, "eaten", "sang")
        h = SVC.history(self.uid, DAY)["days"]
        self.assertEqual(h[0]["date"], DAY)
        self.assertGreater(h[0]["eaten"]["energy_kcal"], 0)
        self.assertEqual(h[0]["meals_eaten"], 1)
        self.assertTrue(h[0]["diary"])


class TestBudgetPantry(unittest.TestCase):
    def test_budget_constraint_lowers_cost(self):
        p = Profile(sex="nu", age=22, weight_kg=55, height_cm=160, activity="nhe", goal="giam_can", meals=4)
        t, m = targets_from_plan(plan_energy(p))
        free = solve_day(SVC.cat, t, m, seed=1)
        tight = solve_day(SVC.cat, t, m, seed=1, budget=40000)
        self.assertLessEqual(tight.cost, 40000 * 1.02)
        self.assertLess(tight.cost, free.cost)
        self.assertTrue(tight.ok())

    def test_budget_from_sentence(self):
        parsed = SVC.parse("tôi nữ 25 tuổi 50kg cao 1m55 muốn giữ cân, ngân sách 70k một ngày")
        self.assertEqual(profile_from_parsed(parsed)["budget_vnd"], 70000)

    def test_expired_pantry_ignored(self):
        uid = new_user()
        out = SVC.plan(uid, PROFILE, "day", [{"code": "3025", "g": 300, "exp": "2026-11-01"},
                                              {"code": "9012", "g": 300, "exp": "2026-11-21"}], DAY, seed=2)
        self.assertTrue(any("hết hạn" in n for n in out["notes"]))
        rows = {r["code"]: r for r in out["shopping"]["rows"]}
        if "3025" in rows:
            self.assertEqual(rows["3025"]["from_pantry_g"], 0)

    def test_shopping_has_prices(self):
        uid = new_user()
        out = SVC.plan(uid, PROFILE, "day", [], DAY, seed=2)
        shop = out["shopping"]
        self.assertGreater(shop["total_cost"], 0)
        self.assertEqual(shop["total_cost"], sum(r["cost"] or 0 for r in shop["rows"]))


class TestExclusions(unittest.TestCase):
    """Lọc dị ứng: thà loại thừa còn hơn sót, từ không hiểu thì dừng."""

    def left_with(self, term, *codes):
        return [d.name for d in SVC.cat.candidates(exclude=[term]) if any(ln.code in codes for ln in d.lines)]

    def test_groups_cover_hidden_ingredients(self):
        for terms, codes in ((("đậu nành", "đậu tương", "dau nanh", "dị ứng đậu nành"), ("3025", "13022", "6010")),
                             (("gluten", "lúa mì", "bột mì"), ("1012", "1018", "1022", "13022")),
                             (("hải sản", "thủy sản", "hai san"), ("13011", "13017", "8051", "8052", "8053", "8040", "8034")),
                             (("tôm", "tom", "giáp xác", "tôm cua"), ("8051", "8052", "8053", "13011")),
                             (("lạc", "lac", "đậu phộng"), ("3017",)), (("sữa", "sữa bò", "sua"), ("10001", "10008", "10036")),
                             (("trứng", "trung", "trứng sữa"), ("9004", "9012")), (("nội tạng",), ("7041", "7046", "7057", "USDA-172930"))):
            for t in terms:
                self.assertEqual(self.left_with(t, *codes), [], t)

    def test_specific_words_do_not_overreach(self):
        names = {d.name for d in SVC.cat.candidates(exclude=["đậu phụ"])}
        self.assertNotIn("Đậu phụ rán", names)
        self.assertGreater(len(names), 85)
        self.assertEqual(len(SVC.cat.candidates(exclude=["mì chính"])), 100)      # mì chính không phải mì
        self.assertEqual(len(SVC.cat.candidates(exclude=["bơ"])), 100)

    def test_all_training_phrases_understood(self):
        from nlu import load_split
        terms = {e["text"] for s in ("train", "val", "test") for r in load_split(s) for e in r["entities"] if e["label"] == "KIENG"}
        self.assertEqual(SVC.cat.exclusions.resolve_all(terms)[1], [])

    def test_unknown_term_stops_everything(self):
        uid = new_user()
        for bad in ("xenon", "xenon tôm"):
            with self.assertRaises(UnknownExclusion):
                SVC.plan(uid, {**PROFILE, "exclude": ["tôm", bad]}, "day", [], DAY)
        self.assertEqual(SVC.plans(uid, [DAY])["days"], [])
        SVC.plan(uid, PROFILE, "day", [], DAY, seed=1)
        SVC.save_profile(uid, {**PROFILE, "exclude": ["xenon"]})
        with self.assertRaises(UnknownExclusion):
            SVC.log(uid, DAY, "trưa ăn 1 bát bún chả")
        self.assertEqual(SVC.store.diary(uid, DAY, DAY), [])

    def test_week_never_contains_allergen(self):
        for term, codes in (("đậu nành", {"3025", "13022", "6010"}), ("hải sản", {"13011", "13017", "8051", "8052", "8053"})):
            days = SVC.plan(new_user(), {**PROFILE, "exclude": [term]}, "week", [], DAY, seed=2)["days"]
            used = {g["code"] for d in days for m in d["meals"] for i in m["items"] for g in i["grams"]}
            self.assertFalse(used & codes, term)

    def test_kept_dish_dropped_when_newly_excluded(self):
        uid = new_user()
        day = SVC.plan(uid, PROFILE, "day", [], DAY, seed=3)["days"][0]
        lunch = meal(day, "trua")["items"]
        ing = next(g["name"] for g in lunch[1]["grams"])
        SVC.act(uid, DAY, "keep", "trua", lunch[1]["dish"])
        code = lunch[1]["grams"][0]["code"]
        SVC.save_profile(uid, {**PROFILE, "exclude": [SVC.cat.ing[code]["name"].split(",")[0]]})
        new = SVC.act(uid, DAY, "swap", "trua", lunch[2]["dish"])["day"]
        self.assertNotIn(code, {g["code"] for i in meal(new, "trua")["items"] for g in i["grams"]}, ing)

    def test_new_allergy_cleans_saved_plans(self):
        from datetime import date, timedelta
        from unittest import mock
        days = [(date.today() + timedelta(days=i)).isoformat() for i in range(7)]
        egg = {**PROFILE, "exclude": ["trứng"]}

        def bad(uid):
            return {(d["date"], m["key"]) for d in SVC.store.plans(uid, days).values() for m in d["meals"] for i in m["items"]
                    if SVC.cat.is_excluded(SVC.cat.dishes[i["dish"]], ["trứng"])}
        uid = new_user()
        SVC.plan(uid, PROFILE, "week", [], days[0], seed=1)
        day, key = min(bad(uid))
        self.assertGreater(len({d for d, _ in bad(uid)}), 1)
        SVC.act(uid, day, "eaten", key)
        before = SVC.store.plans(uid, days)
        changed = {d["date"] for d in SVC.update_profile(uid, egg)}                   # chỉ lưu hồ sơ
        self.assertEqual(bad(uid), {(day, key)})                                      # bữa đã ăn giữ nguyên
        after = SVC.store.plans(uid, days)
        self.assertEqual(changed, {d for d in days if before[d] != after[d]})
        self.assertEqual(SVC.update_profile(uid, egg), [])                            # lần sau không còn gì để đổi
        uid = new_user()
        SVC.plan(uid, PROFILE, "week", [], days[0], seed=1)
        with mock.patch("service.solve_day", side_effect=NoPlan("hết cách")):   # không xếp lại được: vẫn bỏ món
            SVC.update_profile(uid, egg)
        self.assertEqual(bad(uid), set())
        uid = new_user()
        SVC.plan(uid, PROFILE, "week", [], days[0], seed=1)
        SVC.plan(uid, egg, "day", [], days[0], seed=1)                                # lập lại một ngày: ngày khác cũng sạch
        self.assertEqual(bad(uid), set())
        with self.assertRaises(UnknownExclusion):
            SVC.update_profile(uid, {**PROFILE, "exclude": ["xenon"]})
        self.assertEqual(SVC.me(uid)["profile"], egg)

    def test_planning_without_profile_uses_saved_one(self):
        uid, egg = new_user(), {**PROFILE, "exclude": ["trứng"]}
        with self.assertRaises(ValueError):
            SVC.plan(uid, None, "day", None, DAY)                                     # chưa có hồ sơ
        SVC.update_profile(uid, egg, [{"code": "1004", "g": 500}])
        day = SVC.plan(uid, None, "day", None, DAY, seed=1)["days"][0]
        self.assertFalse([i for m in day["meals"] for i in m["items"] if SVC.cat.is_excluded(SVC.cat.dishes[i["dish"]], ["trứng"])])
        me = SVC.me(uid)
        self.assertEqual((me["profile"], [p["g"] for p in me["pantry"]]), (egg, [500]))

    def test_diet_change_cleans_saved_plans(self):
        from datetime import date
        uid, today = new_user(), date.today().isoformat()
        day = SVC.plan(uid, PROFILE, "day", [], today, seed=1)["days"][0]
        meat = next((m["key"], i["dish"]) for m in day["meals"] for i in m["items"] if "thit" in SVC.cat.dishes[i["dish"]].groups)
        SVC.act(uid, today, "keep", *meat)
        SVC.update_profile(uid, {**PROFILE, "diet": "an_chay"})
        now = SVC.plans(uid, [today])["days"][0]
        self.assertTrue(all(compatible(set(SVC.cat.dishes[i["dish"]].groups), "an_chay") for m in now["meals"] for i in m["items"]))

    def test_sentence_with_missed_allergy_warns(self):
        idx = SVC.cat.exclusions
        self.assertEqual(missed_in_text(idx, "tôi dị ứng tôm và lạc", ["tôm"]), ["lạc"])
        self.assertEqual(missed_in_text(idx, "tôi dị ứng tôm và lạc, muốn giảm cân", ["tôm", "lạc"]), [])
        self.assertTrue(missed_in_text(idx, "ăn vào là nổi mẩn", []))
        self.assertEqual(missed_in_text(idx, "nữ 22 tuổi muốn giảm cân", []), [])
        self.assertEqual(missed_in_text(idx, "không ăn thịt đỏ, chỉ ăn gà và cá", ["thịt đỏ"]), [])
        self.assertEqual(missed_in_text(idx, "sáng không ăn gì, trưa ăn 1 suất cơm tấm", []), [])
        parsed = {"text": "mình dị ứng hải sản và lạc", "exclude": ["hải sản"]}
        self.assertEqual(SVC.complete_exclude(parsed), {"added": ["lạc"], "unclear": []})
        self.assertEqual(parsed["exclude"], ["hải sản", "lạc"])


class TestAppCF(unittest.TestCase):
    def test_mf_trains_when_enough_users(self):
        svc = Service(db_path=":memory:")
        self.assertFalse(svc.cf.info["trained"])
        for i in range(4):
            uid = svc.store.create_user(f"ucf{i}")
            for d in ("M001", "M002", "M043", f"M0{10 + i}"):
                svc._feedback(uid, d, 1.0, "trua", "keep")
        svc.train_cf()
        self.assertTrue(svc.cf.info["trained"])
        mf, n = svc.cf.scores("ucf0")
        self.assertEqual(n, 4)
        self.assertEqual(len(mf), len(svc.features[0]))
        s = svc.scores("ucf0")
        self.assertTrue(all(0 <= v <= 1 for by_meal in s.values() for v in by_meal.values()))

    def test_concurrent_feedback(self):
        svc = Service(db_path=":memory:")
        users = [svc.store.create_user(f"uc{k}") for k in range(3)]
        errors = []

        def worker(i):
            try:
                for d in ("M001", "M002", "M043"):
                    svc._feedback(users[i % 3], d, 1.0, "trua", "keep")
            except Exception as e:          # noqa: BLE001
                errors.append(e)
        threads = [threading.Thread(target=worker, args=(i,)) for i in range(12)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(errors, [])
        self.assertEqual(svc.stats()["feedback"], 36)                        # không mất phản hồi nào
        from bandit import PreferenceModel
        self.assertEqual(sum(PreferenceModel(svc.cat, svc.store.user(u)["pref"]).n for u in users), 36)


class TestAdmin(unittest.TestCase):
    def setUp(self):
        self.svc = Service(db_path=":memory:")
        self.adm = Admin(self.svc)

    def tearDown(self):
        for key in list(DIETS):                 # trả cấu hình chế độ ăn về mặc định cho các ca khác
            self.adm.reset_diet(key)

    def test_ingredient_price_change_and_reset(self):
        old = self.svc.cat.prices["7018"]
        row = next(r for r in self.adm.ingredients("thịt lợn, nửa nạc")["rows"] if r["code"] == "7018")
        self.adm.save_ingredient("7018", {**row, "price_vnd_kg": 200000})
        self.assertAlmostEqual(self.svc.cat.prices["7018"], 200.0)
        self.adm.reset_ingredient("7018")
        self.assertAlmostEqual(self.svc.cat.prices["7018"], old)

    def test_new_ingredient_and_dish(self):
        code = self.adm.save_ingredient(None, {"name": "Nấm đùi gà, tươi", "category": "Rau, quả, củ dùng làm rau",
                                               "energy_kcal": 35, "protein_g": 3, "fat_g": 0.4, "carb_g": 6,
                                               "price_vnd_kg": 60000})["code"]
        d = self.adm.save_dish(None, {"name": "Nấm đùi gà xào", "nhom": "mon_rau", "meals": ["trua", "toi"],
                                      "lines": [{"code": code, "default": 150, "lo": 100, "hi": 250},
                                                {"code": "6010", "default": 5, "lo": 3, "hi": 8}]})
        self.assertIn(d["code"], [x.code for x in self.svc.cat.candidates("thuan_chay")])
        self.assertEqual(self.adm.check()["errors"], 0)
        hidden = self.adm.save_dish(d["code"], {**d, "active": False})
        self.assertNotIn(hidden["code"], [x.code for x in self.svc.cat.candidates()])
        with self.assertRaises(ValueError):
            self.adm.reset_ingredient(code)       # đang dùng trong công thức

    def test_shopping_survives_deleted_ingredient(self):
        uid = self.svc.guest()[0]
        self.svc.plan(uid, PROFILE, "day", [], DAY, seed=1)
        code = self.adm.save_ingredient(None, {"name": "Nấm lạ", "category": "Rau, quả, củ dùng làm rau", "energy_kcal": 35,
                                               "protein_g": 3, "fat_g": 0.4, "carb_g": 6})["code"]
        dish = self.adm.save_dish(None, {"name": "Nấm lạ xào", "nhom": "mon_rau", "meals": ["trua"],
                                         "lines": [{"code": code, "default": 150, "lo": 100, "hi": 250}]})["code"]
        self.svc.add_dish(uid, DAY, "trua", dish)
        self.adm.reset_dish(dish)
        self.adm.reset_ingredient(code)
        self.assertIn("Nấm lạ", [r["name"] for r in self.svc.shopping(uid, [DAY])["rows"]])

    def test_zero_gram_recipe_rejected(self):
        d = self.adm.dish("M001")
        zero = {**d, "lines": [{**ln, "default": 0, "lo": 0} for ln in d["lines"]]}
        with self.assertRaisesRegex(ValueError, "lớn hơn 0"):
            self.adm.save_dish("M001", zero)
        with self.assertRaisesRegex(ValueError, "số gam ít nhất phải là số"):
            self.adm.save_dish("M001", {**d, "lines": [{**d["lines"][0], "lo": "abc"}]})
        self.assertEqual(self.adm.dish("M001")["lines"], d["lines"])

    def test_reload_never_shows_original_diet(self):
        self.adm.save_diet("an_chay", {"exclude": ["thit", "thuy_san", "mo_dong_vat", "trung"]})
        seen, stop = set(), threading.Event()

        def watch():
            while not stop.is_set():
                seen.add("trung" in DIETS["an_chay"].exclude)
        t = threading.Thread(target=watch)
        t.start()
        for _ in range(15):
            self.svc.reload_catalog()
        stop.set()
        t.join()
        self.assertEqual(seen, {True})

    def test_invalid_recipe_rejected(self):
        with self.assertRaises(ValueError):
            self.adm.save_dish("M001", {"name": "Phở", "nhom": "mon_nuoc", "meals": ["sang"],
                                        "lines": [{"code": "1013", "default": 300, "lo": 400, "hi": 500}]})
        with self.assertRaises(ValueError):
            self.adm.save_dish("M001", {"name": "Phở", "nhom": "mon_nuoc", "meals": ["sang"],
                                        "lines": [{"code": "KHONG-CO", "default": 100, "lo": 50, "hi": 150}]})

    def test_diet_rule_edit(self):
        before = self.adm.diets()
        n0 = next(d for d in before["diets"] if d["key"] == "an_chay")["dishes"]
        self.adm.save_diet("an_chay", {"exclude": ["thit", "thuy_san", "mo_dong_vat", "trung"]})
        self.assertIn("trung", DIETS["an_chay"].exclude)
        n1 = next(d for d in self.adm.diets()["diets"] if d["key"] == "an_chay")["dishes"]
        self.assertLess(n1, n0)
        for d in self.svc.cat.candidates("an_chay"):
            self.assertNotIn("trung", d.groups)
        with self.assertRaises(ValueError):
            self.adm.save_diet("an_chay", {"exclude": ["khong_co_nhom"]})
        self.adm.reset_diet("an_chay")
        self.assertNotIn("trung", DIETS["an_chay"].exclude)

    def test_data_check_clean_on_shipped_data(self):
        r = self.adm.check()
        self.assertEqual(r["errors"], 0, [i for i in r["issues"] if i["level"] == "loi"])
        self.assertEqual(r["dishes"], 100)

    def test_overview_helps_curate_catalog(self):
        uid = self.svc.guest()[0]
        day = self.svc.plan(uid, PROFILE, "day", [], DAY, seed=1)["days"][0]
        bad = meal(day, "trua")["items"][1]["dish"]
        self.svc.act(uid, DAY, "remove", "trua", bad)
        o = self.adm.overview()
        self.assertEqual(o["disliked"][0]["dish"], bad)
        self.assertEqual((o["errors"], o["dishes"]), (0, 100))
        self.assertFalse({"models", "jobs", "m1", "cf"} & set(o))         # quản trị viên không phải lo mô hình

    def test_role_needs_registered_account(self):
        uid = self.svc.guest()[0]
        with self.assertRaises(ValueError):
            self.adm.set_role("x", uid, "admin")
        self.svc.register(uid, "quantri", "matkhau1")
        _, token = self.svc.login("quantri", "matkhau1")
        self.adm.set_role("x", uid, "admin")
        self.assertTrue(self.svc.is_admin(uid))
        self.assertIsNone(self.svc.user_id(token))                         # đổi quyền thì phiên cũ hết hiệu lực
        with self.assertRaises(ValueError):
            self.adm.set_role(uid, uid, "user")                            # không tự tước quyền của mình

    def test_idle_admin_session_expires(self):
        uid = self.svc.guest()[0]
        self.svc.register(uid, "quantri2", "matkhau1")
        self.svc.store.update_user(uid, role="admin")
        _, token = self.svc.login("quantri2", "matkhau1")
        self.svc.store.db.execute("UPDATE sessions SET seen = seen - 9 * 3600")
        self.assertIsNone(self.svc.user_id(token))

    def test_export_hides_username_and_formulas(self):
        uid = self.svc.register(None, "ten_rieng", "matkhau1")["id"]
        self.svc.store.event(uid, "register", {"username": "ten_rieng"})              # sự kiện của bản trước
        self.svc.save_profile(uid, {**PROFILE, "exclude": ['=HYPERLINK("http://x")']})
        out = self.svc.export_csv()
        self.assertNotIn("ten_rieng", out)
        cells = [c for r in csv.reader(io.StringIO(out)) for c in r]
        self.assertTrue(any("HYPERLINK" in c for c in cells))
        self.assertFalse([c for c in cells if c.startswith("=")])

    def test_export_csv(self):
        uid = self.svc.guest()[0]
        self.svc.plan(uid, PROFILE, "day", [], DAY, seed=1)
        rows = list(csv.reader(io.StringIO(self.svc.export_csv().lstrip("﻿"))))
        self.assertEqual(rows[0][:5], ["stt", "thoi_gian", "ma_nguoi_dung", "tai_khoan", "su_kien"])
        self.assertEqual(rows[1][4], "plan")


class TestApiAccess(unittest.TestCase):
    """Phân quyền ở tầng API (không cần máy chủ chạy)."""

    @classmethod
    def setUpClass(cls):
        import os
        sys.path.insert(0, str(ROOT))
        os.environ["THUC_DON_DB"] = ":memory:"              # không đụng tới data/app.db thật
        import importlib
        from fastapi import HTTPException
        cls.HTTPException = HTTPException
        cls.main = importlib.import_module("app.main")

    @staticmethod
    def req(host, headers=()):
        from starlette.requests import Request
        return Request({"type": "http", "client": (host, 5000),
                        "headers": [(k.encode(), v.encode()) for k, v in headers]})

    def test_admin_needs_admin_login_even_on_server(self):
        m = self.main
        uid, token = m.svc.guest()
        for r in (self.req("127.0.0.1"), self.req("203.0.113.5"), self.req("127.0.0.1", [("authorization", "Bearer " + token)])):
            with self.assertRaises(self.HTTPException) as e:
                m._admin(r)
            self.assertEqual(e.exception.status_code, 401)
        m.svc.register(uid, "admin_thu_api", "matkhau1")
        m.svc.store.update_user(uid, role="admin")
        m._admin(self.req("203.0.113.5", [("authorization", "Bearer " + token)]))   # tài khoản quản trị: được

    def test_user_endpoints_need_session(self):
        with self.assertRaises(self.HTTPException):
            self.main._uid(self.req("203.0.113.5"))
        with self.assertRaises(self.HTTPException):
            self.main._uid(self.req("203.0.113.5", [("authorization", "Bearer sai")]))

    def call(self, method, path, token=None, body=b"{}", extra=()):
        """Gọi thẳng ứng dụng qua ASGI, đi qua đủ lớp chặn như khi chạy thật."""
        import asyncio
        sent, headers = [], [(b"content-type", b"application/json"), *extra]
        if token:
            headers.append((b"authorization", b"Bearer " + token.encode()))

        async def receive():
            return {"type": "http.request", "body": body, "more_body": False}

        async def send(m):
            sent.append(m)
        asyncio.run(self.main.app({"type": "http", "http_version": "1.1", "method": method, "path": path, "raw_path": path.encode(),
                                   "query_string": b"today=2026-11-20", "root_path": "", "scheme": "http", "headers": headers,
                                   "client": ("203.0.113.5", 5000), "server": ("test", 80)}, receive, send))
        return sent[0]["status"], b"".join(m.get("body", b"") for m in sent[1:])

    def test_every_api_needs_an_account(self):
        m = self.main
        routes = [(x, r.path.replace("{", "").replace("}", "")) for r in m.app.routes
                  if r.path.startswith("/api/") and r.path not in m.PUBLIC_API for x in r.methods]
        self.assertGreater(len(routes), 30)
        _, guest = m.svc.guest()
        for method, path in routes:
            self.assertEqual(self.call(method, path)[0], 401, path)
            self.assertEqual(self.call(method, path, "sai")[0], 401, path)
            self.assertEqual(self.call(method, path, guest)[0], 403, path)     # phiên dùng thử của bản trước
        self.assertIn(self.call("POST", "/api/auth/guest")[0], (401, 404))     # không còn cấp phiên khách

    def test_sign_up_then_use(self):
        import json
        body = json.dumps({"username": "nguoi_moi", "password": "matkhau1"}).encode()
        status, out = self.call("POST", "/api/auth/register", body=body)
        token = json.loads(out)["token"]
        self.assertEqual((status, json.loads(out)["kept"]), (200, False))
        self.assertEqual(self.call("GET", "/api/me", token)[0], 200)
        self.assertEqual(self.call("GET", "/api/admin/users", token)[0], 403)
        n = self.main.svc.store.counts()["users"]
        self.assertEqual(self.call("POST", "/api/auth/register", body=body)[0], 400)     # trùng tên
        self.assertEqual(self.main.svc.store.counts()["users"], n)                       # không sinh người dùng rác
        self.assertEqual(self.call("POST", "/api/auth/logout", token)[0], 200)
        self.assertEqual(self.call("GET", "/api/me", token)[0], 401)

    def test_invalid_profile_is_never_saved(self):
        import json
        svc = self.main.svc
        uid = svc.register(None, "tuoi_sai", "matkhau1")["id"]
        token = svc.store.new_session(uid)
        send = lambda method, path, body: self.call(method, path, token, json.dumps(body).encode())  # noqa: E731
        svc.save_profile(uid, PROFILE)
        for bad in ({"age": 16}, {"age": 85}, {"diet": "xyz"}):
            p = {**PROFILE, **bad}
            self.assertEqual(send("POST", "/api/plan", {"profile": p, "start": DAY})[0], 400, bad)
            self.assertEqual(send("PUT", "/api/me", {"profile": p})[0], 400, bad)
            self.assertEqual(svc.me(uid)["profile"], PROFILE, bad)
        svc.store.update_user(uid, profile={**PROFILE, "age": 16})         # hồ sơ sai lưu từ bản trước
        status, out = send("POST", "/api/plans", {"dates": [DAY]})
        self.assertEqual((status, json.loads(out)["energy"]), (200, None))
        self.assertEqual(send("PUT", "/api/me", {"profile": PROFILE})[0], 200)

    def test_no_plan_is_a_clear_message(self):
        import json
        from unittest import mock
        svc = self.main.svc
        uid = svc.register(None, "het_cach", "matkhau1")["id"]
        svc.plan(uid, PROFILE, "day", [], DAY, seed=1)
        with mock.patch("service.solve_day", side_effect=NoPlan("Không xếp được")):
            for path, body in (("/api/act", {"action": "redo", "meal": "trua"}), ("/api/log", {"text": "sáng ăn 1 bát phở bò"}),
                               ("/api/plan", {"start": DAY})):
                status, out = self.call("POST", path, svc.store.new_session(uid), json.dumps({"date": DAY, **body}).encode())
                self.assertEqual((status, json.loads(out)["detail"]), (400, "Không xếp được"), path)

    def test_only_real_not_found_is_404(self):
        import json
        from unittest import mock
        token = self.main.svc.store.new_session(self.main.svc.register(None, "khong_thay", "matkhau1")["id"])
        body = json.dumps({"date": DAY, "action": "redo", "meal": "trua"}).encode()
        self.assertEqual(self.call("POST", "/api/act", token, body)[0], 404)          # chưa có thực đơn
        with mock.patch.object(self.main.svc, "act", side_effect=KeyError("ND001")), self.assertRaises(KeyError):
            self.call("POST", "/api/act", token, body)                                # lỗi trong mã: không giả thành 404

    def test_request_size_limits(self):
        import json
        token = self.main.svc.store.new_session(self.main.svc.register(None, "gui_nhieu", "matkhau1")["id"])
        for body in ({"profile": {**PROFILE, "exclude": ["tôm"] * 5000}}, {"profile": {**PROFILE, "exclude": ["x" * 81]}},
                     {"pantry": [{"code": "1004", "g": 1}] * 201}):
            self.assertEqual(self.call("PUT", "/api/me", token, json.dumps(body).encode())[0], 422)
        self.assertEqual(self.call("PUT", "/api/me", token, b"{}", [(b"content-length", b"9000000")])[0], 413)
        self.assertEqual(self.call("PUT", "/api/me", token, json.dumps({"profile": PROFILE}).encode())[0], 200)

    def test_address_trusts_cloudflare_header_only_from_tunnel(self):
        from starlette.requests import Request

        def addr(host, cf=None):
            return self.main._addr(Request({"type": "http", "client": (host, 1), "headers": [(b"cf-connecting-ip", cf)] if cf else []}))
        self.assertEqual(addr("127.0.0.1", b"1.2.3.4"), "1.2.3.4")
        self.assertEqual(addr("192.168.1.9", b"1.2.3.4"), "192.168.1.9")
        self.assertEqual(addr("127.0.0.1", b"2001:db8::1"), addr("127.0.0.1", b"2001:db8::2"))
        self.assertEqual(addr("127.0.0.1", b"linh tinh"), "127.0.0.1")

    def test_address_behind_host_proxy(self):
        from unittest import mock

        from starlette.requests import Request

        def addr(xff):
            return self.main._addr(Request({"type": "http", "client": ("10.0.0.5", 1), "headers": [(b"x-forwarded-for", xff)] if xff else []}))
        self.assertEqual(addr(b"1.2.3.4"), "10.0.0.5")        # không khai proxy thì không tin header
        with mock.patch.object(self.main, "PROXY_HOPS", 1):
            self.assertEqual(addr(b"1.2.3.4"), "1.2.3.4")
            self.assertEqual(addr(b"9.9.9.9, 1.2.3.4"), "1.2.3.4")   # phần đầu do người gửi tự ghi
            self.assertEqual(addr(None), "10.0.0.5")

    def test_admin_edits_are_validated(self):
        svc = self.main.svc
        uid = svc.register(None, "sep_nhap", "matkhau1")["id"]
        svc.store.update_user(uid, role="admin")
        token = svc.store.new_session(uid)
        put = lambda path, body: self.call("PUT", "/api/admin/" + path, token, json.dumps(body).encode())  # noqa: E731
        d = self.main.adm.dish("M001")
        self.assertEqual(put("dishes", {**d, "lines": "abc"})[0], 422)
        self.assertEqual(put("dishes", {**d, "lines": [{**ln, "default": 0, "lo": 0} for ln in d["lines"]]})[0], 400)
        self.assertEqual(put("ingredients", {"name": "x", "category": "y", "energy_kcal": "abc"})[0], 400)
        self.assertEqual(put("diets/keto", {"carb_share": "abc"})[0], 400)
        self.assertEqual(put("diets/keto", {"weekly_limits": {"thit": "abc"}})[0], 400)
        self.assertEqual(self.main.adm.dish("M001")["lines"], d["lines"])
        self.assertEqual(put("dishes", d)[0], 200)            # bản đúng vẫn lưu được
        self.main.adm.reset_dish("M001")

    def test_choose_by_weight(self):
        import json
        svc = self.main.svc
        uid = svc.register(None, "chon_gam", "matkhau1")["id"]
        svc.plan(uid, PROFILE, "day", [], DAY, seed=1)
        body = {"date": DAY, "meal": "trua", "code": "M042", "qty": 200, "unit": "g", "text": "cơm"}
        self.assertEqual(self.call("POST", "/api/choose", svc.store.new_session(uid), json.dumps(body).encode())[0], 200)
        self.assertEqual(svc.store.diary(uid, DAY, DAY)[0]["energy_kcal"], svc._portion_for("M042", 200, "g").nutrients["energy_kcal"])

    def test_temp_password_only_allows_setting_a_new_one(self):
        import json
        svc = self.main.svc
        uid, admin_token, _ = svc.sign_up("", "sep_lon", "matkhau1")
        svc.store.update_user(uid, role="admin")
        uid2, old, _ = svc.sign_up("", "hay_quen", "matkhau1")
        self.assertEqual(self.call("POST", f"/api/admin/users/{uid2}/password", old)[0], 403)      # người thường không cấp được
        status, out = self.call("POST", f"/api/admin/users/{uid2}/password", admin_token)
        temp = json.loads(out)["password"]
        self.assertEqual(status, 200)
        self.assertEqual(self.call("GET", "/api/me", old)[0], 401)                                 # phiên cũ bị đóng
        self.assertNotIn(temp, str(svc.store.insights()["edits"]))                                 # nhật ký không lộ mật khẩu
        _, token = svc.login("hay_quen", temp)
        self.assertEqual(self.call("GET", "/api/me", token)[0], 403)
        self.assertEqual(self.call("POST", "/api/auth/password", token, json.dumps({"new": temp}).encode())[0], 400)
        status, out = self.call("POST", "/api/auth/password", token, json.dumps({"new": "matkhaumoi"}).encode())
        self.assertEqual(status, 200)
        self.assertEqual(self.call("GET", "/api/me", json.loads(out)["token"])[0], 200)
        svc.login("hay_quen", "matkhaumoi")

    def test_sign_up_keeps_trial_data(self):
        svc = self.main.svc
        uid, old = svc.guest()
        svc.plan(uid, PROFILE, "day", [], DAY, seed=1)
        uid2, token, kept = svc.sign_up(old, "nguoi_thu", "matkhau1")
        self.assertEqual((uid2, kept), (uid, True))
        self.assertTrue(svc.plans(uid2, [DAY])["days"])
        self.assertIsNone(svc.user_id(old))                                    # phiên cũ hết hiệu lực
        uid3, _, kept3 = svc.sign_up(token, "nguoi_khac", "matkhau1")          # không lấy được dữ liệu của tài khoản khác
        self.assertNotEqual(uid3, uid)
        self.assertFalse(kept3)


if __name__ == "__main__":
    unittest.main()
