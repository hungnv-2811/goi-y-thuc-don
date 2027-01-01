"""Lớp dịch vụ ghép 4 mô-đun cho ứng dụng web: M1 hiểu câu, M2/M4 điểm sở thích, M3 lập thực đơn.

Máy chủ là nơi giữ thực đơn: mỗi ngày của mỗi người dùng lưu một bản trong bảng plans; các thao tác giữ, đổi,
bỏ món, xác nhận đã ăn, ghi nhật ký đều đọc thực đơn đã lưu, sửa, giải lại phần cần thiết rồi lưu lại.
Dữ liệu lưu trong SQLite (store.py); danh mục món đọc từ CSV cộng chỉnh sửa của quản trị viên.
"""
import csv
import difflib
import functools
import io
import json
import math
import re
import secrets
import threading
import time
from collections import Counter
from contextlib import contextmanager
from datetime import date as Date, datetime, timedelta
from pathlib import Path

from allergens import CUE, missed_in_text, split_terms
from assistant import Assistant
from bandit import KINDS, PreferenceModel, dish_features
from diets import DIETS, update_diet
from dish_nutrition import FIELDS, load_catalog, load_ingredients
from nlu import NLU, DishMatcher, strip_accents
from planner import (_round_g, CHRONO, MEAL_KIND, MEAL_NAMES, ONE_DISH, STAPLE, Catalog, DayPlan, Line, NoPlan, Portion, day_cost,
                     load_prices, load_recipe_lines, menu_lines, plan_week, solve_day, targets_from_plan, with_extra_meals)
from recsys import AppCF
from shopping import pantry_coverage, shopping_list
from store import Store, check_password, hash_password, temp_password, valid_username
from tdee import ACTIVITY_FACTORS, GOAL_ADJUSTMENT, MEAL_SPLITS, Profile, cap_carb, plan_energy

ROOT = Path(__file__).resolve().parent.parent
_ALLERGY = re.compile(r"dị ứng|di ung|sốc phản vệ|soc phan ve|nổi mẩn|noi man", re.I)
_SWAP = re.compile(r"\b(?:đổi|doi|thay|món khác|mon khac)\b", re.I)
GRAM_UNITS = {"g": 1, "gam": 1, "gram": 1, "ml": 1, "lạng": 100, "kg": 1000, "lít": 1000}   # đơn vị -> gam (ml coi như gam)
MAX_SERVINGS, MAX_GRAMS = 20, 3000                    # một lần ghi nhiều hơn mức này thì gần như chắc chắn là gõ nhầm
DISCLAIMER = "Thực đơn chỉ mang tính tham khảo, không thay thế tư vấn của chuyên gia dinh dưỡng hay bác sĩ."
ACTIVITY_NAMES = {"it_van_dong": "Ít vận động", "nhe": "Nhẹ (1–3 buổi/tuần)", "vua": "Vừa (3–5 buổi/tuần)",
                  "nhieu": "Nhiều (6–7 buổi/tuần)", "rat_nhieu": "Rất nhiều (lao động nặng)"}
GOAL_NAMES = {"giam_can": "Giảm cân", "giu_can": "Giữ cân", "tang_can": "Tăng cân, tăng cơ"}
CF_RETRAIN_EVERY = 5          # huấn luyện lại MF sau mỗi 5 phản hồi mới (ALS trên ma trận nhỏ chỉ mất vài ms)


def load_cooked_ratio():
    """Mã món -> khối lượng chín / khối lượng sống của một suất. 41 món có suất tham chiếu theo Viện Dinh dưỡng
    (data/dish_servings.csv); cơm trắng theo mật độ năng lượng của gạo sống và cơm đã nấu (USDA). Món khác (thịt, cá,
    rau tự nấu) chưa có số liệu: coi như bằng nhau."""
    lines, ing = load_recipe_lines(), load_ingredients()
    raw = lambda code: sum(ln.default for ln in lines[code])  # noqa: E731
    with open(ROOT / "data" / "dish_servings.csv", encoding="utf-8-sig") as f:
        out = {r["ma_mon"]: float(r["gam_suat"]) / raw(r["ma_mon"]) for r in csv.DictReader(f)}
    out["M042"] = ing["1004"]["energy_kcal"] / ing["USDA-168878"]["energy_kcal"]
    return out


class VddDishes:
    """Bảng món ăn của Viện Dinh dưỡng (theo suất): dùng khi người dùng ghi món ngoài danh mục."""

    SUFFIX = " (theo bảng món ăn Viện Dinh dưỡng)"           # ghi vào tên món trong nhật ký

    def __init__(self, path=ROOT / "data" / "dishes_vdd.csv"):
        self.rows, self.by_code = {}, {}
        if path.exists():
            with open(path, encoding="utf-8-sig") as f:
                for r in csv.DictReader(f):
                    if r["energy_kcal"]:
                        self.rows.setdefault(strip_accents(r["name_vi"].strip()), r)
                        self.by_code[r["code"]] = r

    def nearest(self, text, n=3):
        return [self.rows[k] for k in difflib.get_close_matches(strip_accents(text), list(self.rows), n=n, cutoff=0.5)]

    @staticmethod
    def title(row):
        name = row["name_vi"].strip()
        return name[:1].upper() + name[1:]


# ---------------------------------------------------------------- chuyển đổi JSON
def portion_to_json(p):
    return {"dish": p.dish, "name": p.name, "eaten": p.eaten, "kept": p.kept, "src": p.src,
            "nutrients": {k: round(v, 1) for k, v in p.nutrients.items()},
            "grams": [{"code": c, "name": n, "g": g} for c, n, g in p.grams], **({"taken": p.taken} if p.taken else {})}


def portion_from_json(d):
    return Portion(d["dish"], d["name"], [(g["code"], g["name"], g["g"]) for g in d["grams"]],
                   dict(d["nutrients"]), d.get("eaten", False), d.get("kept", False), d.get("src", "plan"), d.get("taken", []))


def plan_to_json(plan, date=None, batch=None):
    out = {"meals": [{"key": m, "name": MEAL_NAMES.get(m, m), "target_kcal": round(plan.meal_targets[m]),
                      "eaten": bool(ps) and all(p.eaten for p in ps), "items": [portion_to_json(p) for p in ps]}
                     for m, ps in plan.meals.items()],
           "totals": {k: round(v, 1) for k, v in plan.totals.items()},
           "eaten_totals": {k: round(v, 1) for k, v in plan.eaten_totals.items()},
           "targets": {k: round(v, 1) for k, v in plan.targets.items()},
           "ok": plan.ok(), "status": plan.status, "seconds": round(plan.seconds, 3), "relaxed": bool(plan.relaxed),
           "cost": None if plan.cost is None else round(plan.cost), "budget": plan.budget}
    if date:
        out["date"] = date
    if batch:
        out["batch"] = batch
    return out


def plan_from_json(d):
    meals = {m["key"]: [portion_from_json(p) for p in m["items"]] for m in d["meals"]}
    plan = DayPlan(meals, dict(d["targets"]), {m["key"]: m["target_kcal"] for m in d["meals"]},
                   d.get("status", ""), d.get("seconds", 0.0))
    plan.budget = d.get("budget")
    return plan


def _parse_date(s):
    try:
        return Date.fromisoformat(s)
    except (TypeError, ValueError):
        raise ValueError(f"ngày không hợp lệ: {s}")


def _dates(start, n):
    d0 = _parse_date(start)
    return [(d0 + timedelta(days=i)).isoformat() for i in range(n)]


class Busy(RuntimeError):
    """Người này đang có một lượt lập thực đơn chưa xong."""


class NotFound(LookupError):
    """Thứ người dùng hỏi không có (khác với KeyError do lỗi trong mã)."""


class Attempts:
    """Chặn dò mật khẩu: đếm theo cặp (địa chỉ, tên đăng nhập) để người ở nơi khác không khóa được tài khoản của bạn.
    Sai FAILS lần thì chờ 1 phút, lần sau chờ gấp đôi, tối đa 15 phút; một giờ không sai nữa thì quên."""
    FAILS, WAIT, MAX_WAIT, FORGET, KEEP = 5, 60, 900, 3600, 5000

    def __init__(self):
        self.lock, self.rows = threading.Lock(), {}          # cặp -> (số lần sai, số lần đã khóa, khóa đến, lần sai cuối)

    def check(self, addr, name):
        left = self.rows.get((addr, name), (0, 0, 0, 0))[2] - time.time()
        if left > 0:
            raise PermissionError(f"Sai mật khẩu nhiều lần, hãy thử lại sau {math.ceil(left / 60)} phút")

    def fail(self, addr, name):
        now = time.time()
        with self.lock:
            n, rounds, until, last = self.rows.pop((addr, name), (0, 0, 0, now))
            if now - last > self.FORGET:
                n = rounds = 0
            n += 1
            if n >= self.FAILS:
                n, rounds, until = 0, rounds + 1, now + min(self.WAIT * 2 ** rounds, self.MAX_WAIT)
            self.rows[addr, name] = (n, rounds, until, now)  # luôn nằm cuối: đầu từ điển là dòng cũ nhất
            while len(self.rows) > self.KEEP or now - next(iter(self.rows.values()))[3] > self.FORGET:
                del self.rows[next(iter(self.rows))]

    def clear(self, name, addr=None):
        with self.lock:
            for k in [k for k in self.rows if k[1] == name and addr in (None, k[0])]:
                del self.rows[k]


def one_at_a_time(f):
    """Thao tác sửa dữ liệu của cùng một người chạy lần lượt (hai tab, hai máy). Mỗi người một khóa riêng, vì bộ giải
    chạy vài giây. Luôn lấy khóa này trước khóa của CSDL."""
    @functools.wraps(f)
    def run(self, uid, *a, **k):
        with self.lock:
            own = self.user_locks.setdefault(uid, threading.RLock())
        with own:
            return f(self, uid, *a, **k)
    return run


SIGNUPS_PER_HOUR = 30                                   # mỗi địa chỉ; cả lớp dùng chung một mạng Wi-Fi vẫn đăng ký được
TEMP_PW_S = 3 * 86400                                    # mật khẩu tạm chỉ dùng được trong 3 ngày


class Service:
    def __init__(self, db_path=ROOT / "data" / "app.db"):
        self.store = Store(db_path)
        self.lock = self.store.lock
        self.vdd = VddDishes()
        self.nlu = NLU(None)
        self.cf = AppCF()
        self.cf_new = 0
        self.cooked = load_cooked_ratio()
        self.attempts, self.signups = Attempts(), {}         # lần đăng nhập sai; địa chỉ -> giờ các lần đăng ký
        self.user_locks, self.planning = {}, set()           # khóa theo người dùng; ai đang lập thực đơn
        self.assistant = Assistant(self)
        self.reload_catalog()
        self.train_cf()

    # ------------------------------------------------------------ danh mục (CSV + chỉnh sửa của quản trị viên)
    def reload_catalog(self):
        ing, prices = load_ingredients(), load_prices()
        for code, d in self.store.overrides("ing").items():
            ing[code] = {"name": d["name"], "category": d["category"], **{k: float(d[k] or 0) for k in FIELDS}}
            if d.get("price_vnd_kg") not in (None, ""):
                prices[code] = float(d["price_vnd_kg"]) / 1000
        rows, lines = load_catalog(), load_recipe_lines()
        for code, d in self.store.overrides("dish").items():
            rows[code] = {"ma_mon": code, "ten_mon": d["name"], "nhom": d["nhom"], "bua": ";".join(d["meals"]),
                          "active": "1" if d.get("active", True) else "0"}
            lines[code] = [Line(ln["code"], ln.get("name") or ing[ln["code"]]["name"], float(ln["default"]),
                                float(ln["lo"]), float(ln["hi"])) for ln in d["lines"]]
        diets = self.store.overrides("diet")
        for key in DIETS:                                    # thay mỗi chế độ ăn đúng một lần, không đi qua bản gốc
            update_diet(key, diets.get(key))
        cat = Catalog(ing, rows, lines, prices)
        with self.lock:
            self.cat = cat
            self.nlu.matcher = DishMatcher(cat)
            self.features = dish_features(cat)

    # ------------------------------------------------------------ tài khoản
    def guest(self, legacy_uid=None):
        """Người dùng chưa có tài khoản. Ứng dụng không còn cấp phiên khách (phải đăng nhập mới dùng được); hàm này
        chỉ phục vụ kiểm thử và dữ liệu dùng thử từ bản trước."""
        uid = None
        if legacy_uid and re.fullmatch(r"u[a-z0-9]{6,12}", legacy_uid):
            u = self.store.user(legacy_uid)
            if u and not u["username"]:
                uid = legacy_uid
        uid = uid or self.store.create_user()
        return uid, self.store.new_session(uid)

    def _count_signup(self, addr):
        now = time.time()
        with self.lock:
            self.signups = {a: ts for a, ts in self.signups.items() if now - ts[-1] < 3600}
            recent = [t for t in self.signups.get(addr, []) if now - t < 3600]
            if len(recent) >= SIGNUPS_PER_HOUR:
                raise Busy("Mạng này vừa tạo quá nhiều tài khoản, hãy thử lại sau ít phút")
            self.signups[addr] = recent + [now]

    def sign_up(self, token, username, password, name="", addr=None):
        """Tạo tài khoản và đăng nhập luôn. Trình duyệt còn phiên dùng thử của bản trước thì tài khoản mới nhận lại
        dữ liệu đó. Trả về (uid, mã phiên mới, có nhận lại dữ liệu không)."""
        uid = self.user_id(token)
        if uid and self.store.user(uid)["username"]:
            uid = None                                       # phiên của tài khoản khác: tạo người dùng mới
        kept = bool(uid and self.store.user(uid)["profile"])
        uid = self.register(uid, username, password, name, addr)["id"]
        if token:
            self.store.end_session(token)
        return uid, self.store.new_session(uid), kept

    def register(self, uid, username, password, name="", addr=None):
        """uid = None: tạo người dùng mới (chỉ sau khi tên và mật khẩu hợp lệ)."""
        username = (username or "").strip().lower()
        if not valid_username(username):
            raise ValueError("Tên đăng nhập 3–32 ký tự, chỉ gồm chữ thường không dấu, số và . _ -")
        if len(password or "") < 6:
            raise ValueError("Mật khẩu cần ít nhất 6 ký tự")
        u = self.store.user(uid) if uid else None
        if uid and u is None:
            raise ValueError("Phiên không hợp lệ, hãy tải lại trang")
        if u and u["username"]:
            raise ValueError("Bạn đã có tài khoản; hãy đăng xuất trước khi tạo tài khoản khác")
        if self.store.by_username(username):
            raise ValueError("Tên đăng nhập đã có người dùng")
        pw = hash_password(password)                         # băm chậm có chủ đích: làm trước khi lấy khóa
        with self.lock:
            if self.store.by_username(username):
                raise ValueError("Tên đăng nhập đã có người dùng")
            if addr:
                self._count_signup(addr)
            uid = uid or self.store.create_user()
            self.store.update_user(uid, username=username, pw=pw, name=(name or username).strip()[:60])
        self.store.event(uid, "register", {})
        return self.me(uid)

    def login(self, username, password, addr=""):
        username = (username or "").strip().lower()
        self.attempts.check(addr, username)
        uid = self.store.by_username(username)
        u = self.store.user(uid) if uid else None
        if not u or not check_password(password or "", u["pw"]):
            self.attempts.fail(addr, username)
            raise PermissionError("Sai tên đăng nhập hoặc mật khẩu")
        self.attempts.clear(username, addr)
        if u["pw_temp"] and time.time() - u["pw_temp"] > TEMP_PW_S:
            raise PermissionError("Mật khẩu tạm đã hết hạn, hãy nhờ quản trị viên cấp lại")
        self.store.event(uid, "login", {})
        return uid, self.store.new_session(uid)

    def change_password(self, uid, current, new, addr=""):
        """Đổi mật khẩu: mọi phiên đang mở bị đóng, trả về mã phiên mới. Đang dùng mật khẩu tạm thì không hỏi lại
        mật khẩu hiện tại, vì vừa gõ nó để vào."""
        u = self.store.user(uid)
        if not u["pw_temp"]:
            self.attempts.check(addr, u["username"])
            if not check_password(current or "", u["pw"]):
                self.attempts.fail(addr, u["username"])
                raise PermissionError("Mật khẩu hiện tại chưa đúng")
        least = 8 if u["role"] == "admin" else 6
        if len(new or "") < least:
            raise ValueError(f"Mật khẩu mới cần ít nhất {least} ký tự")
        if check_password(new, u["pw"]):
            raise ValueError("Mật khẩu mới phải khác mật khẩu đang dùng")
        self.store.update_user(uid, pw=hash_password(new), pw_temp=None)
        self.attempts.clear(u["username"])
        self.store.end_user_sessions(uid)
        return self.store.new_session(uid)

    def reset_password(self, uid):
        """Cấp mật khẩu tạm cho người quên mật khẩu. Người đó phải đặt mật khẩu mới ngay lần đăng nhập tới."""
        u, temp = self.store.user(uid), temp_password()
        self.store.update_user(uid, pw=hash_password(temp), pw_temp=time.time())
        self.attempts.clear(u["username"])
        self.store.end_user_sessions(uid)
        return temp

    def logout(self, token):
        self.store.end_session(token)

    def user_id(self, token):
        return self.store.session_user(token)

    def is_admin(self, uid):
        u = self.store.user(uid) if uid else None
        return bool(u and u["role"] == "admin")

    def me(self, uid):
        u = self.store.user(uid)
        return {"id": uid, "username": u["username"], "name": u["name"], "role": u["role"], "guest": not u["username"],
                "profile": u["profile"], "pantry": u["pantry"],
                "bans": [{"code": c, "name": self.cat.dishes[c].name if c in self.cat.dishes else c} for c in u["bans"]]}

    def save_profile(self, uid, profile=None, pantry=None):
        fields = {}
        if profile is not None:
            self.energy(profile)                             # hồ sơ không tính được thì báo lỗi, không lưu
            fields["profile"] = profile
        if pantry is not None:
            fields["pantry"] = self._clean_pantry(pantry)
        if fields:
            self.store.update_user(uid, **fields)

    @one_at_a_time
    def update_profile(self, uid, profile=None, pantry=None, pantry_base=None):
        """Người dùng lưu hồ sơ: lưu rồi dọn món không còn hợp khỏi thực đơn đã lập. Trả về các ngày đã đổi.
        pantry_base: tủ mà màn hình đang hiện trước khi sửa; có thì chỉ ghi những dòng người dùng thật sự sửa."""
        if pantry is not None and pantry_base is not None:
            pantry = self._merge_pantry(self.store.user(uid)["pantry"], pantry_base, pantry)
        if profile is not None:
            self.cat.exclusions.require(profile.get("exclude", []))
        self.save_profile(uid, profile, pantry)
        return self.recheck_plans(uid) if profile is not None else []

    def recheck_plans(self, uid):
        """Thực đơn từ hôm nay trở đi: bữa chưa ăn có món phạm món kiêng hoặc chế độ ăn thì bỏ món đó và xếp lại bữa.
        Không xếp lại được thì vẫn bỏ món. Trả về các ngày đã đổi."""
        prof, changed = self.store.user(uid)["profile"], []
        diet, rules = prof.get("diet", "can_bang"), self.cat.exclusions.require(prof.get("exclude", []))

        def bad(p):
            d = self.cat.dishes.get(p.dish)
            return not p.eaten and d is not None and not self.cat.fits(d, diet, rules)
        for day, js in sorted(self.store.plans(uid, start=Date.today().isoformat(), end="9999-12-31").items()):
            plan = plan_from_json(js)
            hit = {m for m, ps in plan.meals.items() if any(bad(p) for p in ps)}
            if not hit:
                continue
            for m in hit:
                plan.meals[m] = [p for p in plan.meals[m] if not bad(p)]
            try:
                plan = self._resolve(uid, day, js, plan, hit)
            except NoPlan:
                pass
            with self.store.transaction():
                changed.append(self._save(uid, day, js, plan))
                self.store.event(uid, "recheck", {"date": day, "meals": sorted(hit)})
        return changed

    def _merge_pantry(self, stored, base, new):
        """Dòng (mã, hạn dùng) khác nhau giữa base và new là chỗ người dùng sửa: lấy theo new. Dòng khác giữ theo bản
        đang lưu, vì có thể vừa được trừ ở máy khác."""
        def total(items):
            out = {}
            for r in self._clean_pantry(items):
                out[r["code"], r["exp"]] = out.get((r["code"], r["exp"]), 0) + r["g"]
            return out
        now, old, want = total(stored), total(base), total(new)
        out = {k: (now if old.get(k) == want.get(k) else want).get(k, 0) for k in [*want, *now]}
        return [{"code": c, "g": g, "exp": exp} for (c, exp), g in out.items() if g > 0]

    def _clean_pantry(self, items):
        out = []
        for it in items or []:
            code, g = str(it.get("code", "")), float(it.get("g") or 0)
            if code in self.cat.ing and g > 0:
                exp = it.get("exp") or None
                if exp:
                    _parse_date(exp)
                out.append({"code": code, "g": g, "exp": exp})
        return out

    # ------------------------------------------------------------ meta, hiểu câu, năng lượng
    def meta(self):
        used = sorted({ln.code for d in self.cat.dishes.values() for ln in d.lines},
                      key=lambda c: self.cat.ing[c]["name"])
        return {"diets": [{"key": k, "name": d.name, "description": d.description} for k, d in DIETS.items()],
                "activities": [{"key": k, "name": ACTIVITY_NAMES[k]} for k in ACTIVITY_FACTORS],
                "goals": [{"key": k, "name": GOAL_NAMES[k]} for k in GOAL_ADJUSTMENT],
                "meals": sorted(MEAL_SPLITS), "disclaimer": DISCLAIMER,
                "ingredients": [{"code": c, "name": self.cat.ing[c]["name"]} for c in used]}

    def parse(self, text):
        """Mô hình hay xếp câu khai dị ứng, kiêng vào ý định đổi món; bỏ sót thì nguy hiểm, nên có dị ứng là đổi hồ sơ,
        còn kiêng, không ăn thì chỉ đổi món khi người dùng nói rõ muốn đổi."""
        out = self.nlu.parse(text)
        if out["intent"] == "DOI_MON" and (_ALLERGY.search(text) or (CUE.search(text) and not _SWAP.search(text))):
            out["intent"] = "YEU_CAU_THUC_DON"
        return out

    def explain_exclude(self, terms):
        """Giao diện hiện cách hệ thống hiểu từng món kiêng: loại món nào, hay không hiểu."""
        return {"terms": self.cat.exclusions.explain(terms)}

    def complete_exclude(self, parsed):
        """Câu có nhắc dị ứng/kiêng nhưng M1 trích thiếu: món nhận ra được thì thêm luôn vào parsed["exclude"]
        (thà loại thừa); phần không nhận ra trả về để người dùng tự điền."""
        missed = missed_in_text(self.cat.exclusions, parsed["text"], parsed.get("exclude", []))
        added = [t for t in missed if self.cat.exclusions.resolve(t)]
        parsed["exclude"] = list(parsed.get("exclude", [])) + added
        return {"added": added, "unclear": [t for t in missed if t not in added]}

    def _check_exclude(self, uid):
        """Dừng trước khi thay đổi gì nếu hồ sơ có món kiêng hệ thống không hiểu (UnknownExclusion)."""
        self.cat.exclusions.require(self.store.user(uid)["profile"].get("exclude", []))

    def energy(self, profile):
        p = Profile(profile["sex"], int(profile["age"]), float(profile["weight_kg"]), float(profile["height_cm"]),
                    profile["activity"], profile["goal"], profile.get("diet", "can_bang"), int(profile.get("meals", 4)))
        e = plan_energy(p)
        targets, meals = targets_from_plan(e)
        cap = DIETS[p.diet].carb_cap_g
        if profile.get("target_kcal"):                       # người dùng nêu thẳng số calo
            f = float(profile["target_kcal"]) / targets["energy_kcal"]
            targets = {k: v * f for k, v in targets.items()}
            meals = {k: v * f for k, v in meals.items()}
            if cap is not None:
                targets["fat_g"], targets["carb_g"] = cap_carb(targets["fat_g"], targets["carb_g"], cap)
        if profile.get("macros"):                            # người dùng tự chia % năng lượng đạm / béo / tinh bột
            m = {k: float(profile["macros"].get(k, 0)) for k in ("protein", "fat", "carb")}
            if abs(sum(m.values()) - 100) > 1 or not (10 <= m["protein"] <= 45 and 15 <= m["fat"] <= 75 and 5 <= m["carb"] <= 70):
                raise ValueError("Tỉ lệ đạm, béo, tinh bột chưa hợp lý: đạm 10–45%, béo 15–75%, tinh bột 5–70%, cộng lại bằng 100%")
            kcal = targets["energy_kcal"]
            fat_g, carb_g = kcal * m["fat"] / 900, kcal * m["carb"] / 400
            if cap is not None and carb_g > cap:
                top = math.ceil(cap * 400 / kcal)            # thanh kéo đi từng 1%: lệch chưa tới một nấc thì chỉ làm tròn
                if m["carb"] > max(top, 5):
                    raise ValueError(f"{DIETS[p.diet].name} chỉ cho tối đa {cap:g} g tinh bột mỗi ngày, khoảng {max(top, 5)}% năng "
                                     "lượng của bạn. Hãy giảm phần tinh bột")
                fat_g, carb_g = cap_carb(fat_g, carb_g, cap)
            targets.update(protein_g=kcal * m["protein"] / 400, fat_g=fat_g, carb_g=carb_g)
        info = {"bmr": round(e.bmr), "tdee": round(e.tdee), "floor_applied": e.floor_applied,
                **{k: round(v, 1) for k, v in targets.items()}}
        return targets, meals, info

    # ------------------------------------------------------------ sở thích (M2 + M4)
    def _prefs(self, uid):
        return PreferenceModel(self.cat, self.store.user(uid)["pref"], features=self.features)

    @contextmanager
    def _writing(self):
        """Ghi kết quả một thao tác cùng nhau; đủ phản hồi mới thì học lại MF sau khi đã nhả khóa CSDL."""
        with self.store.transaction():
            yield
        if self.cf_new >= CF_RETRAIN_EVERY:
            self.train_cf()

    def _feedback(self, uid, dish, reward, meal, action, day=None):
        """Đọc – cập nhật – lưu trạng thái LinUCB trong cùng một khóa để hai phản hồi liền nhau không ghi đè nhau.
        Cùng người, ngày, bữa, món, hành động chỉ tính một lần."""
        if dish not in self.cat.dishes:
            return
        with self.lock:
            if day and self.store.has_feedback(uid, dish, meal, action, day):
                return
            prefs = self._prefs(uid)
            prefs.feedback(dish, reward, MEAL_KIND.get(meal, "trua"))
            self.store.update_user(uid, pref=prefs.state())
            self.store.add_feedback(uid, dish, meal, action, reward, day)
            self.cf_new += 1

    def _unfeedback(self, uid, *actions, **where):
        """Hoàn tác một thao tác: gỡ luôn phản hồi sinh ra từ thao tác đó (where: date, meal, dish)."""
        with self.lock:
            if not self.store.drop_feedback(uid, actions, **where):
                return
            prefs = PreferenceModel(self.cat, features=self.features)      # học lại từ các phản hồi còn lại
            for dish, reward, m in self.store.user_feedback(uid):
                prefs.feedback(dish, reward, MEAL_KIND.get(m, "trua"))
            self.store.update_user(uid, pref=prefs.state())
            if uid in self.cf.users:                         # MF đã học cả phản hồi vừa gỡ: cho học lại ngay sau thao tác này
                self.cf_new = CF_RETRAIN_EVERY

    def train_cf(self):
        cf = AppCF().fit(self.store.positive_pairs(), self.features[0])
        with self.lock:
            self.cf, self.cf_new = cf, 0
            self.cf.info["at"] = datetime.now().isoformat(timespec="seconds")
        return self.cf.info

    def scores(self, uid, learn=()):
        """learn: [(món, thưởng, bữa)] phản hồi của thao tác đang làm, chưa ghi vào CSDL nhưng phải được tính tới.
        Trả về {loại bữa: {món: điểm}}: cùng một món có thể hợp bữa sáng mà không hợp bữa tối."""
        prefs = self._prefs(uid)
        for dish, reward, meal in learn:
            prefs.feedback(dish, reward, MEAL_KIND.get(meal, "trua"))
        mf, n = self.cf.scores(uid)
        return {k: prefs.scores(k, mf=mf, mf_n=n) for k in KINDS}

    # ------------------------------------------------------------ đồ có sẵn
    def _pantry(self, items, day):
        """-> gam theo mã, hệ số ưu tiên (đồ sắp hết hạn), ghi chú đồ đã hết hạn."""
        grams, weight, notes = {}, {}, []
        d0 = _parse_date(day)
        for it in items or []:
            code, g = it["code"], float(it["g"])
            if code not in self.cat.ing or g <= 0:
                continue
            if it.get("exp"):
                left = (_parse_date(it["exp"]) - d0).days
                if left < 0:
                    notes.append(f"Bỏ qua {self.cat.ing[code]['name']}: đã hết hạn ngày {it['exp']}")
                    continue
                weight[code] = max(weight.get(code, 1.0), 4.0 if left <= 1 else 2.5 if left <= 3 else 1.5 if left <= 7 else 1.0)
            grams[code] = grams.get(code, 0.0) + g
        return grams, weight, notes

    @staticmethod
    def _draw(rows, day, code, g):
        """Lấy g gam từ các dòng còn hạn vào ngày đó, đồ gần hết hạn trước; rows bị trừ tại chỗ. Trả về [[mã, gam, hạn]]."""
        out = []
        for r in sorted((r for r in rows if r["code"] == code and (not r.get("exp") or r["exp"] >= day)),
                        key=lambda r: r.get("exp") or "9999"):
            t = round(min(r["g"], g), 1)
            if t > 0:
                r["g"], g = round(r["g"] - t, 1), g - t
                out.append([code, t, r.get("exp")])
        return out

    def _use_up(self, rows, day, plan):
        """Trừ khỏi rows phần các món chưa ăn của một ngày sẽ dùng; trả về {mã: gam lấy từ tủ}."""
        used = Counter()
        for c, g in menu_lines(plan):
            for _, t, _ in self._draw(rows, day, c, g):
                used[c] += t
        return used

    def _stock(self, uid, day, pantry=None):
        """Tủ còn lại cho một ngày: trừ phần thực đơn từ hôm nay tới trước ngày đó sẽ dùng. pantry: xem _ctx."""
        rows = [dict(r) for r in (self.store.user(uid)["pantry"] if pantry is None else pantry)]
        now = Date.today().isoformat()
        if rows and day > now:
            before = (_parse_date(day) - timedelta(days=1)).isoformat()
            for d, js in sorted(self.store.plans(uid, start=now, end=before).items()):
                self._use_up(rows, d, plan_from_json(js))
        return rows

    def _take(self, uid, day, portions):
        """Ăn món theo thực đơn: trừ nguyên liệu khỏi tủ, đồ gần hết hạn trước, không xuống dưới 0. Lượng đã trừ ghi vào
        từng món để hoàn lại khi bỏ đánh dấu. Trả về (tủ mới, [{name, g}] đã trừ)."""
        rows, total = [dict(r) for r in self.store.user(uid)["pantry"]], Counter()
        for p in portions:
            p.taken = []
            for c, name, g in p.grams:
                for row in self._draw(rows, day, c, g):
                    p.taken.append(row)
                    total[name] += row[1]
        return [r for r in rows if r["g"] > 0], [{"name": n, "g": round(g)} for n, g in total.most_common()]

    def _give_back(self, uid, portions):
        rows = [dict(r) for r in self.store.user(uid)["pantry"]]
        for p in portions:
            for c, g, exp in p.taken:
                r = next((r for r in rows if r["code"] == c and (r.get("exp") or None) == exp), None)
                if r is None:
                    rows.append({"code": c, "g": g, "exp": exp})
                else:
                    r["g"] = round(r["g"] + g, 1)
            p.taken = []
        return rows

    # ------------------------------------------------------------ lập thực đơn
    def _ctx(self, uid, day, learn=(), pantry=None):
        """pantry: tủ sau thao tác đang làm (chưa ghi); None: tủ đang lưu."""
        u = self.store.user(uid)
        prof = u["profile"]
        grams, weight, notes = self._pantry(self._stock(uid, day, pantry), day)
        args = dict(diet=prof.get("diet", "can_bang"), exclude=prof.get("exclude", []), scores=self.scores(uid, learn),
                    pantry=grams, pantry_weight=weight, budget=prof.get("budget_vnd") or None)
        return u, args, notes

    def _carry(self, day_json, meal_targets, want):
        """Các món thỏa want(món) của thực đơn cũ cùng ngày, để lập lại mà vẫn giữ. Đổi số bữa thì món đã ăn ở nguyên bữa
        của nó (nhật ký ghi theo bữa đó), món chưa ăn đưa về bữa gần nhất."""
        out = {}
        for m, ps in (plan_from_json(day_json).meals if day_json else {}).items():
            for p in filter(want, ps):
                out.setdefault(m if p.eaten else self._meal_key(m, meal_targets), []).append(p)
        return out

    def _used_elsewhere(self, uid, batch, skip, diet):
        """Các ngày khác của cùng thực đơn tuần: số lần dùng từng món và số bữa có từng nhóm bị giới hạn theo tuần."""
        dishes, groups = Counter(), Counter()
        for d, js in (self.store.batch_plans(uid, batch) if batch else {}).items():
            if d in skip:
                continue
            for m in js["meals"]:
                codes = [p["dish"] for p in m["items"]]
                dishes.update(codes)
                has = set().union(*(self.cat.dishes[c].groups for c in codes if c in self.cat.dishes))
                groups.update(has & set(DIETS[diet].weekly_limits))
        return dishes, groups

    def plan(self, uid, profile, mode="day", pantry=None, start=None, seed=0):
        """profile, pantry = None: dùng bản đã lưu trên máy chủ, không ghi đè. Mỗi người một lượt: bộ giải tốn CPU."""
        with self.lock:
            if uid in self.planning:
                raise Busy("Đang lập thực đơn cho bạn rồi, chờ vài giây rồi thử lại nhé")
            self.planning.add(uid)
        try:
            return self._plan(uid, profile, mode, pantry, start, seed)
        finally:
            with self.lock:
                self.planning.discard(uid)

    @one_at_a_time
    def _plan(self, uid, profile, mode, pantry, start, seed):
        start = start or Date.today().isoformat()
        given, profile = profile, profile or self.store.user(uid)["profile"]
        if not profile:
            raise ValueError("Bạn chưa có hồ sơ, hãy điền hồ sơ trước khi lập thực đơn")
        self.cat.exclusions.require(profile.get("exclude", []))     # không hiểu món kiêng thì dừng ngay
        self.save_profile(uid, given, pantry)
        targets, meals, info = self.energy(profile)
        dates = _dates(start, 7 if mode == "week" else 1)
        old = self.store.plans(uid, dates)
        fixed = [self._carry(old.get(d), meals, lambda p: p.eaten) for d in dates]
        u, args, notes = self._ctx(uid, start)
        ban, batch = set(u["bans"]), secrets.token_hex(4)
        ok = {d.code for d in self.cat.candidates(args["diet"], args["exclude"])}      # món đã giữ nhưng nay phạm thì thôi
        keep = [self._carry(old.get(d), meals, lambda p: p.kept and not p.eaten and p.dish in ok) for d in dates]
        stock = self._stock(uid, start)

        def pantry_for_day(i, week):
            if i:
                self._use_up(stock, dates[i - 1], week[-1])
            return self._pantry(stock, dates[i])[:2]
        try:
            if mode == "week":
                days = plan_week(self.cat, targets, meals, seed=seed, ban=ban, fixed_by_day=fixed, keep_by_day=keep,
                                 pantry_for_day=pantry_for_day, **args)
            else:
                batch = old.get(dates[0], {}).get("batch") or batch     # lập lại một ngày: vẫn thuộc thực đơn tuần cũ
                used, groups = self._used_elsewhere(uid, batch, dates, args["diet"])
                days = [solve_day(self.cat, targets, meals, seed=seed, ban=ban, fixed=fixed[0] or None, keep=keep[0],
                                  used_dishes=used, used_groups=groups, **args)]
        except NoPlan:
            self.recheck_plans(uid)                          # hồ sơ mới đã lưu: thực đơn cũ cũng phải theo
            raise
        out = [plan_to_json(p, d, batch) for d, p in zip(dates, days)]
        with self.store.transaction():
            for js in out:
                self.store.save_plan(uid, js["date"], js)
            self.store.event(uid, "plan", {"mode": mode, "start": start, "profile": profile, "pantry": pantry})
        changed = self.recheck_plans(uid)                    # các ngày khác đã lập từ trước
        return {"mode": mode, "energy": info, "days": out, "changed": changed, "notes": notes,
                "shopping": self.shopping(uid, dates)}

    @one_at_a_time
    def plans(self, uid, dates):
        u, energy, changed = self.store.user(uid), None, []
        try:
            if u["profile"].get("sex"):
                energy = self.energy(u["profile"])[2]
                changed = self.recheck_plans(uid)            # thực đơn lập từ bản trước, hoặc công thức vừa được sửa
        except ValueError:                                   # hồ sơ sai lưu từ bản trước: vẫn mở được để sửa
            pass
        found = self.store.plans(uid, dates)
        return {"days": [found[d] for d in dates if d in found], "changed": changed, "energy": energy}

    def _load(self, uid, day):
        js = self.store.plans(uid, [day]).get(day)
        if js is None:
            raise NotFound(f"Chưa có thực đơn ngày {day}")
        return js, plan_from_json(js)

    def _save(self, uid, day, js_old, plan):
        plan.cost = day_cost(self.cat, plan, self._ctx_pantry(uid, day))
        js = plan_to_json(plan, day, js_old.get("batch"))
        js["seconds"] = round(plan.seconds, 3) if plan.seconds else js_old.get("seconds", 0)
        self.store.save_plan(uid, day, js)
        return js

    def _resolve(self, uid, day, js, plan, change, extra_ban=(), seed=None, learn=(), pantry=None):
        """Giải lại các bữa trong change (trừ bữa đã ăn); các bữa khác giữ nguyên; món đã "Giữ" ở nguyên."""
        u, args, _ = self._ctx(uid, day, learn, pantry)
        fixed = {m: ps for m, ps in plan.meals.items() if m not in change or any(p.eaten for p in ps)}
        # món đã giữ từ trước nhưng nay phạm món kiêng mới khai thì không giữ nữa
        safe = lambda p: p.dish in self.cat.dishes and not self.cat.is_excluded(self.cat.dishes[p.dish], args["exclude"])  # noqa: E731
        keep = {m: [p for p in ps if p.kept and safe(p)] for m, ps in plan.meals.items() if m not in fixed}
        if not set(plan.meals) - set(fixed):
            return plan
        used, groups = self._used_elsewhere(uid, js.get("batch"), {day}, args["diet"])      # mỗi món tối đa 2 lần một tuần
        ban = set(u["bans"]) | set(extra_ban)
        return solve_day(self.cat, plan.targets, plan.meal_targets, fixed=fixed, keep=keep, used_dishes=used,
                         used_groups=groups, ban=ban, seed=int(time.time()) % 1000 if seed is None else seed, **args)

    @one_at_a_time
    def act(self, uid, day, action, meal, dish=None):
        """Giữ / bỏ giữ / đổi / bỏ món, xác nhận đã ăn / hoàn tác một bữa."""
        js, plan = self._load(uid, day)
        if meal not in plan.meals:
            raise ValueError(f"không có bữa {meal}")
        items = plan.meals[meal]
        item = next((p for p in items if p.dish == dish), None)
        if action in ("keep", "swap", "remove", "drop") and (item is None or item.eaten):
            raise ValueError("món không có trong bữa hoặc đã ăn")
        u, todo, taken = self.store.user(uid), [], []                # todo: lệnh ghi, chỉ chạy khi đã có thực đơn mới
        later = lambda f, *a, **k: todo.append(lambda: f(*a, **k))  # noqa: E731
        if action in ("swap", "remove", "uneaten", "redo"):
            self._check_exclude(uid)
        if action == "keep":
            item.kept = not item.kept
            if item.kept:
                later(self._feedback, uid, dish, 1.0, meal, "keep", day)
            else:
                later(self._unfeedback, uid, "keep", date=day, meal=meal, dish=dish)
        elif action in ("swap", "remove"):
            later(self._feedback, uid, dish, 0.0, meal, action, day)
            if action == "remove" and dish not in u["bans"]:
                later(self.store.update_user, uid, bans=u["bans"] + [dish])
            plan.meals[meal] = [p for p in items if p.dish != dish]
            plan = self._resolve(uid, day, js, plan, {meal}, extra_ban={dish}, learn=[(dish, 0.0, meal)])
        elif action == "drop":                       # bỏ khỏi bữa này thôi, lần sau vẫn gợi ý
            plan.meals[meal] = [p for p in items if p.dish != dish]
        elif action == "redo":                       # gợi ý lại cả bữa; món đã giữ ở nguyên
            old = {p.dish for p in items if not p.kept and p.dish in self.cat.dishes and self.cat.dishes[p.dish].nhom != STAPLE}
            plan = self._resolve(uid, day, js, plan, {meal}, extra_ban=old)
        elif action == "eaten":
            pantry, taken = self._take(uid, day, [p for p in items if not p.eaten and p.src != "log"])
            if taken:
                later(self.store.update_user, uid, pantry=pantry)
            for p in items:
                if not p.eaten:
                    p.eaten = True
                    later(self.store.add_diary, uid, day, meal, p, source="xac_nhan")
                    if p.src == "plan" and not p.kept:
                        later(self._feedback, uid, p.dish, 1.0, meal, "eaten", day)
        elif action == "uneaten":
            later(self.store.delete_diary, uid, day, meal)
            later(self._unfeedback, uid, "eaten", "log", date=day, meal=meal)
            if any(p.taken for p in items):
                later(self.store.update_user, uid, pantry=self._give_back(uid, items))
            planned = [p for p in items if p.src != "log"]
            for p in planned:
                p.eaten = False
            plan.meals[meal] = planned
            if not plan.meal_targets.get(meal):              # bữa thêm ngoài số bữa của hồ sơ: bỏ luôn chỗ của nó
                del plan.meals[meal], plan.meal_targets[meal]
            elif not planned:
                try:
                    plan = self._resolve(uid, day, js, plan, {meal})
                except NoPlan:                               # không còn món hợp: vẫn hoàn tác, để bữa trống
                    pass
        else:
            raise ValueError(f"thao tác không hợp lệ: {action}")
        with self._writing():
            for write in todo:
                write()
            self.store.event(uid, action, {"date": day, "meal": meal, "dish": dish})
            return {"day": self._save(uid, day, js, plan), "taken": taken}

    # ------------------------------------------------------------ tự chọn món thay
    def _same_role(self, a, b, kind):
        """Hai món thay được cho nhau trong bữa: cơm–bún, món nước–món một đĩa, món mặn–món mặn, rau–canh."""
        role = lambda n: ("nen" if n == STAPLE else "mot_dia" if n in ONE_DISH  # noqa: E731
                          else "rau" if n in ("mon_rau", "canh") else n)
        return kind == "phu" or role(a.nhom) == role(b.nhom)

    def _sized(self, dish, kcal):
        """Khẩu phần của món gần mức calo cho trước nhất, trong khoảng gam của công thức."""
        base = self.cat.portion(dish.code).nutrients["energy_kcal"] or 1
        f = kcal / base
        return self.cat.portion(dish.code, grams=[_round_g(min(max(ln.default * f, ln.lo), ln.hi)) for ln in dish.lines])

    def alternatives(self, uid, day, meal, dish, n=6):
        """Các món thay được cho một món trong bữa, tốt nhất trước: hợp khẩu vị và gần lượng calo, đạm của món cũ."""
        self._check_exclude(uid)
        _, plan = self._load(uid, day)
        old = next((p for p in plan.meals.get(meal, []) if p.dish == dish), None)
        if old is None or old.eaten or dish not in self.cat.dishes:
            raise ValueError("món không có trong bữa hoặc đã ăn")
        u, args, _ = self._ctx(uid, day)
        kind, src = MEAL_KIND[meal], self.cat.dishes[dish]
        here = {p.dish for m, ps in plan.meals.items() for p in ps if p.dish == dish or m == meal
                or self.cat.dishes.get(p.dish) is None or self.cat.dishes[p.dish].nhom != STAPLE}
        out = []
        for d in self.cat.candidates(args["diet"], args["exclude"]):
            if d.code in here or d.code in u["bans"] or kind not in d.meals or not self._same_role(src, d, kind):
                continue
            p = self._sized(d, old.nutrients["energy_kcal"])
            diff = {k: p.nutrients[k] - old.nutrients[k] for k in FIELDS}
            gap = abs(diff["energy_kcal"]) / max(plan.targets["energy_kcal"], 1) * 4 + abs(diff["protein_g"]) / max(plan.targets["protein_g"], 1)
            have = sum(g for c, _, g in p.grams if args["pantry"].get(c, 0) >= g) / (sum(g for *_, g in p.grams) or 1)
            out.append((gap - 0.3 * args["scores"][kind].get(d.code, 0.5) - 0.05 * have,
                        {**portion_to_json(p), "cost": round(self.cat.cost(p.grams)), "diff_kcal": round(diff["energy_kcal"]),
                         "diff_protein": round(diff["protein_g"]), "in_pantry": have >= 0.6}))
        out.sort(key=lambda x: x[0])
        seen, pick = Counter(), []                   # danh sách ngắn mà đa dạng: mỗi kiểu (đậu phụ…, bò…) tối đa 2 món
        for _, o in out:
            kind_of = " ".join(strip_accents(o["name"]).lower().split()[:2 if o["name"].lower().startswith("đậu") else 1])
            seen[kind_of] += 1
            if seen[kind_of] <= 2 or n > 50:
                pick.append(o)
        return {"old": portion_to_json(old), "options": pick[:n]}

    @one_at_a_time
    def replace(self, uid, day, meal, dish, new):
        """Thay một món bằng món người dùng tự chọn; món tự chọn được giữ khi lập lại bữa."""
        opts = {o["dish"] for o in self.alternatives(uid, day, meal, dish, n=200)["options"]}
        if new not in opts:
            raise ValueError("món này không hợp với bữa, chế độ ăn hoặc món kiêng của bạn")
        js, plan = self._load(uid, day)
        items = plan.meals[meal]
        i = next(i for i, p in enumerate(items) if p.dish == dish)
        items[i] = self._sized(self.cat.dishes[new], items[i].nutrients["energy_kcal"])
        items[i].kept = True
        with self._writing():
            self._feedback(uid, dish, 0.0, meal, "swap", day)
            self._feedback(uid, new, 1.0, meal, "pick", day)
            self.store.event(uid, "replace", {"date": day, "meal": meal, "dish": dish, "new": new})
            return {"day": self._save(uid, day, js, plan)}

    # ------------------------------------------------------------ tự thêm món
    def _allowed(self, uid, code):
        u = self.store.user(uid)
        d = self.cat.dishes.get(code)
        if d is None or d not in self.cat.candidates(u["profile"].get("diet", "can_bang"), u["profile"].get("exclude", [])):
            raise ValueError("Món này không hợp chế độ ăn hoặc món kiêng của bạn")

    def pickable(self, uid, day, meal):
        """Món thêm được vào bữa: món hợp bữa đứng trước."""
        u, args, _ = self._ctx(uid, day)
        js = self.store.plans(uid, [day]).get(day)
        here = {i["dish"] for m in (js or {"meals": []})["meals"] if m["key"] == meal for i in m["items"]}
        out = []
        for d in self.cat.candidates(args["diet"], args["exclude"]):
            if d.code not in here:
                n = self.cat.portion(d.code).nutrients
                out.append({"dish": d.code, "name": d.name, "kcal": round(n["energy_kcal"]), "protein": round(n["protein_g"]),
                            "fit": MEAL_KIND.get(meal) in d.meals, "s": args["scores"][MEAL_KIND.get(meal, "trua")].get(d.code, 0.5)})
        out.sort(key=lambda x: (not x["fit"], -x.pop("s")))
        return {"dishes": out}

    @one_at_a_time
    def add_dish(self, uid, day, meal, code, around=False):
        """Thêm một món vào bữa. around: xếp lại cả bữa quanh món này (thêm cơm, rau, chỉnh gam) cho vừa phần còn lại."""
        self._allowed(uid, code)
        js, plan = self._load(uid, day)
        items = plan.meals.get(meal)
        if items is None or any(p.eaten for p in items):
            raise ValueError("Bữa này đã ăn. Hãy bỏ đánh dấu đã ăn trước khi sửa")
        if any(p.dish == code for p in items) and not around:
            raise ValueError("Bữa này đã có món đó")
        if around:
            p = self.assistant._fit(code, self.assistant._room(plan, meal)["energy_kcal"])
            p.kept = True
            plan.meals[meal] = [p]
            # lời giải tốt nhất khi món còn lại được chọn tự do; món này cố định
            plan = self._resolve(uid, day, js, plan, {meal})
        else:
            p = self.cat.portion(code)
            p.kept = True
            items.append(p)
        with self._writing():
            self._feedback(uid, code, 1.0, meal, "pick", day)
            self.store.event(uid, "add", {"date": day, "meal": meal, "dish": code, "around": around})
            return {"day": self._save(uid, day, js, plan)}

    def frequent(self, uid, day, meal):
        """Món người dùng hay ăn ở loại bữa này (60 ngày), để ghi bằng một lần bấm."""
        start = (_parse_date(day) - timedelta(days=60)).isoformat()
        c, name = Counter(), {}
        for r in self.store.diary(uid, start, day):
            ok = (r["dish"] in self.cat.dishes and r["dish"] not in self.cat.inactive and self.cat.dishes[r["dish"]].nhom != STAPLE) \
                or r["dish"][4:] in self.vdd.by_code
            if ok and MEAL_KIND.get(r["meal"]) == MEAL_KIND.get(meal):
                c[r["dish"]] += 1
                name[r["dish"]] = r["name"].replace(self.vdd.SUFFIX, "")
        return {"dishes": [{"dish": d, "name": name[d], "n": n} for d, n in c.most_common(4)]}

    def _ctx_pantry(self, uid, day):
        return self._pantry(self._stock(uid, day), day)[0]

    @one_at_a_time
    def restore(self, uid, dish):
        """Cho món đã bỏ được gợi ý lại."""
        u = self.store.user(uid)
        with self._writing():
            self.store.update_user(uid, bans=[d for d in u["bans"] if d != dish])
            self._unfeedback(uid, "remove", dish=dish)
            self.store.event(uid, "restore", {"dish": dish})
        return self.me(uid)

    # ------------------------------------------------------------ nhật ký ăn uống
    @staticmethod
    def _too_much(qty, unit):
        qty, g = float(qty or 1), GRAM_UNITS.get((unit or "").lower())
        return qty * g > MAX_GRAMS if g else qty > MAX_SERVINGS

    def _portion_for(self, code, qty=1.0, unit=None):
        qty = float(qty or 1)
        unit = (unit or "").lower()
        if code.startswith("VDD-"):
            r = self.vdd.by_code[code[4:]]
            # bảng này chỉ có số liệu theo suất, không biết một suất nặng bao nhiêu (choose báo cho người dùng)
            nut = {k: float(r[k] or 0) * (1 if unit in GRAM_UNITS else qty) for k in FIELDS}
            return Portion(code, self.vdd.title(r) + self.vdd.SUFFIX, [], nut, True, src="log")
        d = self.cat.dishes[code]
        raw = sum(ln.default for ln in d.lines)
        if not raw:
            raise ValueError(f"Công thức món {d.name} chưa có định lượng")
        # người dùng cân đồ đã nấu, công thức ghi gam sống
        factor = qty * GRAM_UNITS[unit] / (raw * self.cooked.get(code, 1.0)) if unit in GRAM_UNITS else qty
        return self.cat.portion(code, factor, eaten=True, src="log")

    def _candidates(self, text):
        """Món gần nhất trong danh mục và trong bảng món ăn Viện Dinh dưỡng, để người dùng tự chọn."""
        t = strip_accents(re.sub(r"\s+", " ", text.strip()))
        m = self.nlu.matcher
        keys = {**m.keys, **m.alias}
        out, seen = [], set()
        for k in difflib.get_close_matches(t, list(keys), n=6, cutoff=0.4):
            code = keys[k]
            if code in seen or code in self.cat.inactive:
                continue
            seen.add(code)
            p = self.cat.portion(code)
            out.append({"code": code, "name": self.cat.dishes[code].name, "source": "danh mục",
                        "kcal": round(p.nutrients["energy_kcal"])})
            if len(out) == 3:
                break
        for r in self.vdd.nearest(text, n=3):
            out.append({"code": "VDD-" + r["code"], "name": self.vdd.title(r), "source": "Viện Dinh dưỡng",
                        "kcal": round(float(r["energy_kcal"]))})
        return out

    @staticmethod
    def _meal_key(meal, keys):
        keys = list(keys)
        if meal in keys:
            return meal
        if meal == "phu":
            for k in keys:
                if MEAL_KIND[k] == "phu":
                    return k
        if meal in CHRONO:
            return min(keys, key=lambda k: abs(CHRONO.index(k) - CHRONO.index(meal)))
        return keys[0]

    def _log_key(self, meal, keys):
        """Bữa để ghi món đã ăn: bữa cùng loại trong thực đơn, không có thì mở bữa riêng, không đè lên bữa khác."""
        key = self._meal_key(meal, keys)
        if meal not in CHRONO or MEAL_KIND[key] == MEAL_KIND[meal]:
            return key
        return "phu" if MEAL_KIND[meal] == "phu" else meal

    @staticmethod
    def _open_meal(plan, meal):
        plan.meal_targets = with_extra_meals(plan.meal_targets, [meal])
        plan.meals = {m: plan.meals.get(m, []) for m in plan.meal_targets}

    @staticmethod
    def _meal_by_hour(hour):
        if hour is None:
            return "trua"
        return "sang" if hour < 10 else "trua" if hour < 14 else "phu_chieu" if hour < 17 else "toi"

    @one_at_a_time
    def log(self, uid, day, text, hour=None):
        """Ghi 'trưa ăn 1 bát phở': món nhận ra chắc chắn được ghi ngay; món chưa chắc trả về danh sách món gần nhất
        để người dùng chọn (sơ đồ hoạt động ghi nhật ký). 'ăn thêm ...' thì giữ các món đã có của bữa đó."""
        self._check_exclude(uid)
        parsed = self.parse(text)
        js, plan = self._load(uid, day)
        append = bool(re.search(r"\bthêm\b", text.lower()))
        eaten, pending, notes = {}, [], []
        for it in parsed["items"]:
            meal = self._log_key(it.get("meal") or self._meal_by_hour(hour), plan.meals)
            if self._too_much(it["qty"], it["unit"]):
                notes.append(f"Chưa ghi '{it['qty']:g} {it['unit'] or 'suất'} {it['text']}' vì nhiều bất thường, bạn xem lại số lượng nhé")
                continue
            if it.get("dish") and it.get("match_score", 0) >= 0.75 and it["dish"] not in self.cat.inactive:
                eaten.setdefault(meal, []).append((self._portion_for(it["dish"], it["qty"], it["unit"]), it))
                continue
            cands = self._candidates(it["text"])
            if cands:
                pending.append({"text": it["text"], "qty": it["qty"], "unit": it["unit"], "meal": meal,
                                "append": append, "candidates": cands})
            else:
                notes.append(f"Không nhận ra món '{it['text']}'")
        if not parsed["items"]:
            notes.append("Không tìm thấy món nào trong câu")
        if eaten:
            js = self._apply_eaten(uid, day, js, plan, eaten, append, text)
        self.store.event(uid, "log", {"date": day, "text": text, "parsed": parsed})
        return {"parsed": parsed, "notes": notes, "pending": pending, "day": js}

    @one_at_a_time
    def choose(self, uid, day, meal, code, qty=1, unit=None, text=None, append=False):
        """Người dùng chọn một món trong danh sách gần nhất cho phần chưa nhận ra của câu nhật ký."""
        self._check_exclude(uid)
        js, plan = self._load(uid, day)
        if meal not in plan.meals and meal not in CHRONO:
            raise ValueError(f"không có bữa {meal}")
        if not (code in self.cat.dishes or (code.startswith("VDD-") and code[4:] in self.vdd.by_code)):
            raise ValueError("món không hợp lệ")
        if self._too_much(qty, unit):
            raise ValueError("Số lượng nhiều bất thường, bạn xem lại nhé")
        p = self._portion_for(code, qty, unit)
        notes = ["Món này chỉ có số liệu theo suất nên được tính là 1 suất"] if code.startswith("VDD-") and (unit or "").lower() in GRAM_UNITS else []
        # bữa đã có món ghi nhật ký (cùng câu) thì thêm vào, không thay
        append = append or any(x.src == "log" for x in plan.meals.get(meal, []))
        js = self._apply_eaten(uid, day, js, plan, {meal: [(p, {"qty": qty, "unit": unit})]}, append, text)
        self.store.event(uid, "choose", {"date": day, "meal": meal, "dish": code, "text": text})
        return {"day": js, "notes": notes}

    def _apply_eaten(self, uid, day, js, plan, eaten, append, text):
        for m in eaten:
            self._open_meal(plan, m)
        order, confirmed = list(plan.meals), []
        for m, ps in eaten.items():
            current = plan.meals[m]
            if append:
                for p in current:
                    if not p.eaten:
                        p.eaten = True
                        confirmed.append((m, p))
                kept = current
            else:
                kept = [p for p in current if p.eaten]          # món đã ăn trước đó của bữa này vẫn giữ
            plan.meals[m] = kept + [p for p, _ in ps]
        pantry, taken = self._take(uid, day, [p for _, p in confirmed])
        last = max(order.index(m) for m in eaten)
        later = {m for m in order[last + 1:] if not any(p.eaten for p in plan.meals[m])}
        if later:
            plan = self._resolve(uid, day, js, plan, later, pantry=pantry,
                                 learn=[(p.dish, 1.0, m) for m, ps in eaten.items() for p, _ in ps])
        with self._writing():                                # có thực đơn mới rồi mới ghi
            if taken:
                self.store.update_user(uid, pantry=pantry)
            for m, p in confirmed:
                self.store.add_diary(uid, day, m, p, source="xac_nhan")
            for m, ps in eaten.items():
                for p, it in ps:
                    self.store.add_diary(uid, day, m, p, it.get("qty"), it.get("unit"), "nhat_ky", text)
                    self._feedback(uid, p.dish, 1.0, m, "log", day)
            return self._save(uid, day, js, plan)

    # ------------------------------------------------------------ đi chợ, lịch sử
    def shopping(self, uid, dates):
        found = self.store.plans(uid, dates)
        plans = [plan_from_json(found[d]) for d in dates if d in found]
        grams = Counter()                                    # phần lấy được từ tủ, tính theo từng ngày vì đồ có hạn dùng
        stock = self._stock(uid, min(found)) if found else []
        for d in sorted(found):
            grams.update(self._use_up(stock, d, plan_from_json(found[d])))
        # nguyên liệu quản trị viên đã xóa: dùng tên còn lưu trong thực đơn
        gone = {c: {"name": n, "category": "Khác"} for pl in plans for ps in pl.meals.values() for p in ps
                for c, n, _ in p.grams if c not in self.cat.ing}
        ing = {**gone, **self.cat.ing}
        rows = shopping_list(menu_lines(plans), ing, grams)
        total = 0
        for r in rows:
            price = self.cat.prices.get(r["code"])
            r["category"] = ing[r["code"]]["category"]
            r["need_g"], r["from_pantry_g"] = round(r["need_g"]), round(r["from_pantry_g"])
            r["cost"] = round(r["buy_g"] * price) if price is not None else None
            total += r["cost"] or 0
        return {"rows": rows, "pantry_coverage": round(pantry_coverage(rows), 3), "total_cost": total,
                "days": len(plans), "dates": [d for d in dates if d in found]}

    def history(self, uid, today, days=30):
        start = (_parse_date(today) - timedelta(days=days - 1)).isoformat()
        end = (_parse_date(today) + timedelta(days=6)).isoformat()
        plans = self.store.plans(uid, start=start, end=end)
        diary = self.store.diary(uid, start, end)
        by_date = {}
        for r in diary:
            by_date.setdefault(r["date"], []).append(r)
        out = []
        for d in sorted(set(plans) | set(by_date), reverse=True):
            js = plans.get(d)
            row = {"date": d, "diary": by_date.get(d, [])}
            if js:
                row.update({"targets": js["targets"], "planned": js["totals"],
                            "eaten": js.get("eaten_totals") or plan_to_json(plan_from_json(js))["eaten_totals"],
                            "meals": len(js["meals"]), "meals_eaten": sum(1 for m in js["meals"] if m.get("eaten")),
                            "cost": js.get("cost"), "budget": js.get("budget")})
            out.append(row)
        return {"days": out}

    # ------------------------------------------------------------ thống kê, xuất dữ liệu khảo sát
    def stats(self):
        return self.store.counts()

    EXPORT_PROFILE = ("sex", "age", "weight_kg", "height_cm", "activity", "goal", "diet", "meals", "exclude",
                      "target_kcal", "budget_vnd")

    def export_csv(self):
        """Mọi sự kiện kèm hồ sơ hiện tại của người dùng, mỗi sự kiện một dòng (UTF-8 có BOM để Excel đọc đúng dấu)."""
        # ô chữ bắt đầu bằng các dấu này bị Excel chạy như công thức
        safe = lambda v: "'" + v if isinstance(v, str) and v.startswith(("=", "+", "-", "@", "\t", "\r")) else v  # noqa: E731
        users = {u["id"]: u for u in self.store.users()}
        rows = self.store.events()
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(["stt", "thoi_gian", "ma_nguoi_dung", "tai_khoan", "su_kien", *self.EXPORT_PROFILE, "chi_tiet"])
        profiles = {}
        for eid, uid, ts, kind, payload in rows:
            if uid not in profiles:
                u = self.store.user(uid)
                profiles[uid] = u["profile"] if u else {}
            prof = profiles[uid]
            if kind == "register":                           # bản trước ghi cả tên đăng nhập vào sự kiện này
                payload = json.dumps({k: v for k, v in json.loads(payload).items() if k != "username"}, ensure_ascii=False)
            cells = [";".join(v) if isinstance(v, list) else ("" if v is None else v)
                     for v in (prof.get(k) for k in self.EXPORT_PROFILE)]
            w.writerow([eid, datetime.fromtimestamp(ts).isoformat(sep=" ", timespec="seconds"), uid,
                        "có" if users.get(uid, {}).get("username") else "khách", kind, *map(safe, cells), safe(payload)])
        return "﻿" + buf.getvalue()


def profile_from_parsed(parsed, base=None):
    """Gộp hồ sơ trích từ câu (M1) vào hồ sơ đang có trên form."""
    p = dict(base or {})
    p.update({k: v for k, v in parsed.get("profile", {}).items() if k in
              ("sex", "age", "weight_kg", "height_cm", "activity", "goal", "diet", "target_kcal", "budget_vnd")})
    if parsed.get("exclude"):
        p["exclude"] = sorted(set(p.get("exclude", [])) | set(split_terms(parsed["exclude"])))
    if parsed.get("meals_per_day") and 2 <= parsed["meals_per_day"] <= 6:
        p["meals"] = parsed["meals_per_day"]
    return p
