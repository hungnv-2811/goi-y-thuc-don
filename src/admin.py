"""Chức năng của quản trị viên: người chăm danh mục, không phải người làm mô hình.

Nguyên liệu và giá, món và công thức, chế độ ăn, kiểm tra dữ liệu, người dùng và phân quyền. Chỉnh sửa lưu trong bảng
overrides (CSV gốc giữ nguyên, khôi phục được) rồi nạp lại danh mục. Huấn luyện và đánh giá mô hình là việc của nhóm
phát triển (scripts/cap_nhat_mo_hinh.py và các script thực nghiệm); ứng dụng tự học từ phản hồi.
"""
import json
from collections import Counter
from itertools import product

from data_check import BUA, NHOM_MON, check
from diets import DEFAULT_DIETS, DIETS, GROUP_NAMES, build_diet, compatible, diet_to_json, update_diet
from dish_nutrition import FIELDS, load_catalog, load_ingredients
from nlu import strip_accents
from service import NotFound
from tdee import GOAL_ADJUSTMENT, Profile, plan_energy


NUT_NAMES = {"energy_kcal": "năng lượng", "protein_g": "đạm", "fat_g": "béo", "carb_g": "tinh bột"}


def _num(v, name, lo, hi, allow_none=False):
    if v in (None, ""):
        if allow_none:
            return None
        raise ValueError(f"thiếu {name}")
    try:
        v = float(v)
    except (TypeError, ValueError):
        raise ValueError(f"{name} phải là số")
    if not lo <= v <= hi:
        raise ValueError(f"{name} phải trong khoảng {lo:g}–{hi:g}")
    return v


class Admin:
    def __init__(self, svc):
        self.svc = svc
        self.base_ing = set(load_ingredients())
        self.base_dishes = set(load_catalog())

    # ------------------------------------------------------------ 6.1 nguyên liệu
    def ingredients(self, q="", scope="used"):
        cat = self.svc.cat
        used = Counter(ln.code for c, d in cat.dishes.items() if c not in cat.inactive for ln in d.lines)
        over = self.svc.store.overrides("ing")
        qn = strip_accents(q.strip())
        rows = []
        for code, ing in cat.ing.items():
            if scope == "used" and code not in used and code not in over:
                continue
            if qn and qn not in strip_accents(ing["name"]) and qn not in code.lower():
                continue
            price = cat.prices.get(code)
            rows.append({"code": code, "name": ing["name"], "category": ing["category"],
                         **{k: round(ing[k], 2) for k in FIELDS},
                         "price_vnd_kg": round(price * 1000) if price is not None else None, "used": used.get(code, 0),
                         "modified": code in over, "new": code not in self.base_ing})
        rows.sort(key=lambda r: (-r["used"], r["name"]))
        cats = sorted({i["category"] for i in cat.ing.values()})
        return {"rows": rows, "total": len(rows), "categories": cats}

    def save_ingredient(self, code, data):
        cat = self.svc.cat
        name = str(data.get("name") or "").strip()
        category = str(data.get("category") or "").strip()
        if not name or not category:
            raise ValueError("cần tên và nhóm thực phẩm")
        rec = {"name": name[:120], "category": category[:80],
               **{k: _num(data.get(k), NUT_NAMES.get(k, k), 0, 900) for k in FIELDS},
               "price_vnd_kg": _num(data.get("price_vnd_kg"), "giá", 0, 5_000_000, allow_none=True)}
        if not code:                                   # nguyên liệu mới
            n = self.svc.store.next_number("ing", [0, *(int(c[2:]) for c in cat.ing if c.startswith("ND") and c[2:].isdigit())])
            code = f"ND{n:03d}"
        elif code not in cat.ing:
            raise ValueError(f"không có nguyên liệu {code}")
        self.svc.store.set_override("ing", code, rec)
        self.svc.reload_catalog()
        return {"code": code}

    def reset_ingredient(self, code):
        cat = self.svc.cat
        if code not in self.base_ing and any(ln.code == code for d in cat.dishes.values() for ln in d.lines):
            raise ValueError("nguyên liệu mới đang được dùng trong công thức, hãy bỏ khỏi công thức trước")
        self.svc.store.set_override("ing", code, None)
        self.svc.reload_catalog()
        return {"code": code}

    # ------------------------------------------------------------ 6.2 món và công thức
    def dishes(self):
        cat = self.svc.cat
        over = self.svc.store.overrides("dish")
        rows = []
        for code, d in sorted(cat.dishes.items()):
            p = cat.portion(code) if d.lines else None
            rows.append({"code": code, "name": d.name, "nhom": d.nhom, "meals": sorted(d.meals), "lines": len(d.lines),
                         "kcal": round(p.nutrients["energy_kcal"]) if p else 0,
                         "cost": round(cat.cost(p.grams)) if p else 0, "active": code not in cat.inactive,
                         "modified": code in over, "new": code not in self.base_dishes})
        return {"rows": rows, "nhom": NHOM_MON, "bua": BUA}

    def dish(self, code):
        cat = self.svc.cat
        d = cat.dishes.get(code)
        if d is None:
            raise NotFound(f"không có món {code}")
        p = cat.portion(code) if d.lines else None
        return {"code": code, "name": d.name, "nhom": d.nhom, "meals": sorted(d.meals), "active": code not in cat.inactive,
                "lines": [{"code": ln.code, "name": ln.name, "ing_name": cat.ing[ln.code]["name"], "default": ln.default,
                           "lo": ln.lo, "hi": ln.hi} for ln in d.lines],
                "nutrients": {k: round(v, 1) for k, v in p.nutrients.items()} if p else None,
                "cost": round(cat.cost(p.grams)) if p else 0, "groups": sorted(d.groups),
                "diets": [DIETS[k].name for k in DIETS if compatible(set(d.groups), k)],
                "modified": code in self.svc.store.overrides("dish"), "new": code not in self.base_dishes}

    def save_dish(self, code, data):
        cat = self.svc.cat
        name = str(data.get("name") or "").strip()
        if not name:
            raise ValueError("cần tên món")
        nhom = data.get("nhom")
        if nhom not in NHOM_MON:
            raise ValueError("nhóm món không hợp lệ")
        meals = sorted(set(data.get("meals") or []))
        if not meals or set(meals) - set(BUA):
            raise ValueError("chọn ít nhất một bữa phù hợp")
        lines, names = [], {}                            # names: tên riêng trong công thức cũ ("Cà chua"), giữ khi chỉ sửa gam
        for ln in cat.dishes[code].lines if code in cat.dishes else []:
            names.setdefault(ln.code, []).append(ln.name)
        for ln in data.get("lines") or []:
            c = str(ln.get("code") or "")
            if c not in cat.ing:
                raise ValueError(f"nguyên liệu {c} không có trong bảng")
            lo, de, hi = (_num(ln.get(k), f"{cat.ing[c]['name']}: số gam {n}", 0, 2000)
                          for k, n in (("lo", "ít nhất"), ("default", "thường dùng"), ("hi", "nhiều nhất")))
            if not lo <= de <= hi:
                raise ValueError(f"{cat.ing[c]['name']}: cần ít nhất ≤ thường dùng ≤ nhiều nhất")
            old = names[c].pop(0) if names.get(c) else None
            lines.append({"code": c, "name": str(ln.get("name") or old or cat.ing[c]["name"]).strip()[:80],
                          "default": de, "lo": lo, "hi": hi})
        if not lines:
            raise ValueError("công thức cần ít nhất một nguyên liệu")
        if sum(ln["default"] for ln in lines) <= 0:
            raise ValueError("tổng số gam thường dùng phải lớn hơn 0")
        if not code:
            n = self.svc.store.next_number("dish", [0, *(int(c[1:]) for c in cat.dishes if c[1:].isdigit())])
            code = f"M{n:03d}"
        elif code not in cat.dishes:
            raise ValueError(f"không có món {code}")
        self.svc.store.set_override("dish", code, {"name": name[:80], "nhom": nhom, "meals": meals,
                                                   "active": bool(data.get("active", True)), "lines": lines})
        self.svc.reload_catalog()
        return self.dish(code)

    def reset_dish(self, code):
        self.svc.store.set_override("dish", code, None)
        self.svc.reload_catalog()
        return {"code": code, "deleted": code not in self.base_dishes}

    # ------------------------------------------------------------ 6.3 chế độ ăn và quy tắc
    def diets(self):
        cat = self.svc.cat
        out = []
        for key, d in DIETS.items():
            js = diet_to_json(d)
            js["dishes"] = len(cat.candidates(key))
            out.append(js)
        return {"diets": out, "groups": GROUP_NAMES}

    def save_diet(self, key, data):
        self._try_diet(build_diet(key, data))        # kiểm tra hợp lệ trước khi áp dụng
        update_diet(key, data)
        d = diet_to_json(DIETS[key])
        self.svc.store.set_override("diet", key, {k: d[k] for k in ("name", "description", "exclude", "carb_share",
                                                                     "carb_cap_g", "fat_share", "weekly_limits")})
        self.svc.reload_catalog()
        return diet_to_json(DIETS[key])

    @staticmethod
    def _try_diet(diet):
        """Tính thử với các hồ sơ thường gặp: tỉ lệ quá cao thì một số người không lập được thực đơn nào."""
        for sex, name, heights in (("nu", "nữ", (150, 160, 170)), ("nam", "nam", (160, 170, 180))):
            for h, bmi, age, goal in product(heights, (19, 25, 32), (20, 45, 70), GOAL_ADJUSTMENT):
                w = round(bmi * (h / 100) ** 2)
                try:
                    plan_energy(Profile(sex, age, w, h, "it_van_dong", goal), diet)
                except ValueError:
                    raise ValueError(f"Tỉ lệ này quá cao: có người sẽ không lập được thực đơn (ví dụ {name} {age} tuổi, {w} kg, "
                                     f"{h} cm), vì phần còn lại không đủ cho đạm. Hãy giảm tỉ lệ béo hoặc tinh bột")

    def reset_diet(self, key):
        if key not in DEFAULT_DIETS:
            raise ValueError(f"không có chế độ ăn {key}")
        self.svc.store.set_override("diet", key, None)
        self.svc.reload_catalog()
        return diet_to_json(DIETS[key])

    # ------------------------------------------------------------ 6.5 kiểm tra dữ liệu
    def check(self):
        return check(self.svc.cat)

    # ------------------------------------------------------------ người dùng
    def overview(self):
        """Trang đầu của quản trị viên: tình hình sử dụng và việc nên làm với danh mục."""
        name = lambda c: self.svc.cat.dishes[c].name if c in self.svc.cat.dishes else c  # noqa: E731
        x = self.svc.store.insights()
        for k in ("disliked", "liked"):
            x[k] = [{**r, "name": name(r["dish"])} for r in x[k]]
        for e in x["edits"]:
            e["payload"] = json.loads(e["payload"])
        chk = self.check()
        return {"stats": self.svc.stats(), **x, "errors": chk["errors"], "warnings": chk["warnings"], "dishes": chk["dishes"]}

    def users(self):
        return {"users": self.svc.store.users()}

    def set_role(self, actor, uid, role):
        if role not in ("user", "admin"):
            raise ValueError("vai trò không hợp lệ")
        u = self.svc.store.user(uid)
        if not u or not u["username"]:
            raise ValueError("chỉ tài khoản đã đăng ký mới được làm quản trị viên")
        if role == "admin" and u["pw_temp"]:
            raise ValueError("người này còn dùng mật khẩu tạm; hãy chờ họ đặt mật khẩu mới rồi cấp quyền")
        if role == "user" and uid == actor:
            raise ValueError("bạn không thể tự thu hồi quyền của mình; hãy nhờ quản trị viên khác")
        self.svc.store.update_user(uid, role=role)
        self.svc.store.end_user_sessions(uid)            # đổi quyền thì các phiên đang mở phải đăng nhập lại
        return {"id": uid, "role": role, "username": u["username"]}

    def reset_password(self, actor, uid):
        u = self.svc.store.user(uid)
        if not u or not u["username"]:
            raise ValueError("không có tài khoản này")
        if uid == actor:
            raise ValueError("hãy đổi mật khẩu của bạn bằng nút Đổi mật khẩu")
        if u["role"] == "admin":                         # tránh quản trị viên chiếm tài khoản của nhau
            raise ValueError("mật khẩu quản trị viên chỉ đặt lại được trên máy chủ, bằng scripts/tao_quan_tri.py")
        return {"id": uid, "username": u["username"], "password": self.svc.reset_password(uid)}
