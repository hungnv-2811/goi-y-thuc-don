"""M3. Lập thực đơn ngày và tuần bằng quy hoạch nguyên hỗn hợp (MILP, bộ giải HiGHS qua SciPy).

Biến:  y[m, j] ∈ {0, 1}  món j có trong bữa m
       x[m, j, l] ≥ 0     số gam nguyên liệu dòng l của món j, lo_l·y ≤ x ≤ hi_l·y
Mục tiêu (cực tiểu):
       Σ_k w_k |Σ n_k·x − T_k| / T_k              lệch kcal, đạm, béo, tinh bột so với mục tiêu ngày
     + Σ_m p·(lệch calo bữa m ngoài ±10%) / T_m   phạt bữa quá lệch
     − λ Σ (s_j − 0,5) y                          điểm sở thích từ M2/M4
     − μ Σ_i h_i u_i / 100                        thưởng dùng thực phẩm có sẵn (u_i ≤ lượng có sẵn; h_i lớn hơn
                                                  với đồ sắp hết hạn)
     + ρ·s_B / B                                  phạt vượt ngân sách B (chi phí = Σ giá·x − Σ giá·u, s_B ≥ 0)
Ràng buộc: cấu trúc bữa Việt (cơm + món mặn + rau/canh, hoặc một món nước), loại nhóm thực phẩm theo
chế độ ăn và món kiêng, mỗi món tối đa 2 lần/tuần, giới hạn nhóm theo tuần (ví dụ thịt đỏ ≤ 2 bữa).
Món người dùng bấm "Giữ" được cố định (y = 1, gam giữ nguyên) khi lập lại các món còn lại của bữa.
Giá trị tuyệt đối tuyến tính hóa bằng biến lệch dương/âm. Vô nghiệm thì nới ràng buộc theo thứ tự.
Đề cương chọn OR-Tools; bản cài đặt dùng HiGHS (scipy.optimize.milp) vì máy phát triển chặn DLL của OR-Tools,
mô hình toán giữ nguyên.
"""
import csv
import random
import time
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import scipy.sparse as sp
from scipy.optimize import Bounds, LinearConstraint, milp

from allergens import ExclusionIndex
from diets import DIETS, compatible, dish_groups
from dish_nutrition import FIELDS, load_catalog, load_ingredients

ROOT = Path(__file__).resolve().parent.parent

MEAL_KIND = {"sang": "sang", "trua": "trua", "toi": "toi",
             "phu": "phu", "phu_sang": "phu", "phu_chieu": "phu", "phu_toi": "phu"}
MEAL_NAMES = {"sang": "Bữa sáng", "phu_sang": "Phụ sáng", "trua": "Bữa trưa", "phu_chieu": "Phụ chiều",
              "toi": "Bữa tối", "phu": "Bữa phụ", "phu_toi": "Phụ tối"}
CHRONO = ["sang", "phu_sang", "trua", "phu_chieu", "phu", "toi", "phu_toi"]      # thứ tự trong ngày
STAPLE = "tinh_bot"                                       # cơm, bún, khoai: được lặp mỗi ngày
ONE_DISH = ("mon_nuoc", "mon_sang", "mon_chinh")          # ăn một mình thành bữa
BASE = {STAPLE, *ONE_DISH}                                # món nền của bữa chính

WEIGHTS = {"energy_kcal": 4.0, "protein_g": 1.0, "fat_g": 1.0, "carb_g": 1.0}
MEAL_TOL, MEAL_PENALTY = 0.10, 2.0
PREF_WEIGHT, PANTRY_WEIGHT, NOISE = 0.03, 0.01, 0.15
CARB_CAP_PENALTY = 5.0
BUDGET_PENALTY = 10.0     # vượt ngân sách 10% bị phạt 1,0 (bằng lệch 25% calo): chỉ vượt khi không còn cách khác
MIP_GAP = 0.02            # dừng khi lời giải cách cận dưới không quá 2% (đủ tốt, nhanh hơn nhiều so với 0,1%)


@dataclass
class Line:
    code: str
    name: str
    default: float
    lo: float
    hi: float


@dataclass
class Dish:
    code: str
    name: str
    nhom: str
    meals: frozenset
    lines: list
    groups: frozenset


@dataclass
class Portion:
    dish: str
    name: str
    grams: list                 # [(mã nguyên liệu, tên, gam)]
    nutrients: dict
    eaten: bool = False
    kept: bool = False          # người dùng bấm "Giữ": lập lại bữa thì món này ở nguyên
    src: str = "plan"           # plan: hệ thống gợi ý; log: người dùng ghi nhật ký món khác
    taken: list = field(default_factory=list)   # [[mã, gam, hạn dùng]] đã trừ khỏi đồ có sẵn khi đánh dấu đã ăn


def sum_nutrients(portions):
    ps = list(portions)
    return {k: sum(p.nutrients[k] for p in ps) for k in FIELDS}


@dataclass
class DayPlan:
    meals: dict                 # bữa -> [Portion]
    targets: dict
    meal_targets: dict
    status: str
    seconds: float
    relaxed: list = field(default_factory=list)
    cost: float | None = None   # chi phí ước tính (đồng), không tính phần lấy từ đồ có sẵn
    budget: float | None = None

    @property
    def totals(self):
        return sum_nutrients(p for ps in self.meals.values() for p in ps)

    @property
    def eaten_totals(self):
        return sum_nutrients(p for ps in self.meals.values() for p in ps if p.eaten)

    def deviation(self, key):
        return self.totals[key] / self.targets[key] - 1 if self.targets[key] else 0.0

    def ok(self, kcal_tol=0.05, macro_tol=0.10):
        return abs(self.deviation("energy_kcal")) <= kcal_tol and all(
            abs(self.deviation(k)) <= macro_tol for k in ("protein_g", "fat_g", "carb_g"))

    def dishes(self):
        return [p.dish for ps in self.meals.values() for p in ps]


def load_recipe_lines(path=ROOT / "data" / "recipes.csv"):
    lines = defaultdict(list)
    with open(path, encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            lines[r["ma_mon"]].append(Line(r["ma_vdd"], r["nguyen_lieu"], float(r["gam_mac_dinh"]),
                                           float(r["gam_min"]), float(r["gam_max"])))
    return lines


def load_prices(path=ROOT / "data" / "gia_nguyen_lieu.csv"):
    """Giá bán lẻ ước lượng (đồng/kg) -> đồng/g."""
    if not Path(path).exists():
        return {}
    with open(path, encoding="utf-8-sig") as f:
        return {r["ma_nl"]: float(r["gia_vnd_kg"]) / 1000 for r in csv.DictReader(f) if r["gia_vnd_kg"]}


class Catalog:
    """Danh mục món kèm công thức, nhóm thực phẩm và dinh dưỡng trên 1 g nguyên liệu.

    Mặc định đọc từ data/*.csv; ứng dụng truyền thêm bảng đã qua chỉnh sửa của quản trị viên (ing, rows, lines,
    prices). Món có active = 0 vẫn tra được (thực đơn cũ còn hiển thị) nhưng không được gợi ý nữa."""

    def __init__(self, ing=None, rows=None, lines=None, prices=None):
        self.ing = ing if ing is not None else load_ingredients()
        lines = lines if lines is not None else load_recipe_lines()
        rows = rows if rows is not None else load_catalog()
        self.prices = prices if prices is not None else load_prices()      # mã nguyên liệu -> đồng/g
        self.dishes, self.inactive = {}, set()
        for code, row in rows.items():
            groups = dish_groups([(ln.code, ln.default) for ln in lines.get(code, [])], self.ing)
            self.dishes[code] = Dish(code, row["ten_mon"], row["nhom"], frozenset(row["bua"].split(";")),
                                     list(lines.get(code, [])), frozenset(groups))
            if str(row.get("active", "1")) in ("0", "False", "false"):
                self.inactive.add(code)

    def cost(self, grams):
        """[(mã, tên, gam)] -> đồng (nguyên liệu chưa có giá tính 0)."""
        return sum(self.prices.get(c, 0.0) * g for c, _, g in grams)

    def per_gram(self, code, key):
        return self.ing[code][key] / 100

    def portion(self, dish_code, factor=1.0, grams=None, eaten=False, src="plan"):
        """Một khẩu phần: theo hệ số nhân định lượng mặc định, hoặc theo danh sách gam cho từng dòng."""
        d = self.dishes[dish_code]
        g = grams if grams is not None else [ln.default * factor for ln in d.lines]
        items = [(ln.code, ln.name, round(x, 1)) for ln, x in zip(d.lines, g) if x > 0.05]
        nut = {k: sum(self.per_gram(c, k) * x for c, _, x in items) for k in FIELDS}
        return Portion(dish_code, d.name, items, nut, eaten, src=src)

    @property
    def exclusions(self):
        """Bộ hiểu món kiêng / dị ứng trên danh mục này (allergens.py)."""
        if getattr(self, "_excl", None) is None:
            self._excl = ExclusionIndex(self)
        return self._excl

    def is_excluded(self, dish, terms):
        """Món có phạm món kiêng không. Từ không hiểu: báo lỗi UnknownExclusion, không bỏ qua."""
        return any(self.exclusions.hits(m, dish) for m in self.exclusions.require(terms))

    def fits(self, dish, diet, rules):
        """Món có hợp chế độ ăn và món kiêng không; rules = exclusions.require(các món kiêng)."""
        return compatible(set(dish.groups), diet) and not any(self.exclusions.hits(m, dish) for m in rules)

    def candidates(self, diet="can_bang", exclude=()):
        rules = self.exclusions.require(exclude) if exclude else []
        return [d for d in self.dishes.values() if d.code not in self.inactive and d.lines and self.fits(d, diet, rules)]


def targets_from_plan(energy):
    """EnergyPlan (tdee.py) -> mục tiêu ngày và mục tiêu calo từng bữa."""
    targets = {"energy_kcal": energy.target_kcal, "protein_g": energy.protein_g,
               "fat_g": energy.fat_g, "carb_g": energy.carb_g}
    return targets, dict(energy.meals)


class NoPlan(RuntimeError):
    """Không có thực đơn nào thỏa các điều kiện, kể cả khi đã nới."""


def with_extra_meals(meal_targets, keys):
    """Bữa đã ăn nhưng không nằm trong số bữa của hồ sơ (ăn vặt khi chọn 3 bữa) có chỗ riêng, mục tiêu 0 kcal."""
    if set(keys) <= set(meal_targets):
        return meal_targets
    return {m: meal_targets.get(m, 0.0) for m in CHRONO if m in meal_targets or m in keys}


def solve_day(cat, targets, meal_targets, diet="can_bang", exclude=(), scores=None, pantry=None, fixed=None,
              used_dishes=None, used_groups=None, max_per_week=2, seed=0, time_limit=2.0, ban=(),
              keep=None, budget=None, pantry_weight=None):
    """Lập thực đơn một ngày. fixed: {bữa: [Portion]} các bữa đã ăn/giữ nguyên, chỉ tối ưu các bữa còn lại;
    ban: mã món không được chọn (món người dùng vừa đổi hoặc đã bỏ, món đã có ở bữa khác);
    keep: {bữa: [Portion]} món người dùng giữ trong các bữa còn tối ưu (cố định cả gam);
    budget: ngân sách cả ngày (đồng), tính cả phần đã chi cho các bữa cố định;
    pantry_weight: {mã nguyên liệu: hệ số thưởng}, đồ sắp hết hạn có hệ số lớn hơn 1."""
    t0 = time.perf_counter()
    meal_targets = with_extra_meals(meal_targets, fixed or {})
    keep = {m: [p for p in ps if p.dish in cat.dishes] for m, ps in (keep or {}).items()
            if m not in (fixed or {}) and m in meal_targets}
    relax_steps = [{}, {"max_per_week": max_per_week + 1}, {"max_per_week": 99, "group_limits": False},
                   {"max_per_week": 99, "group_limits": False, "structure": False}]
    relaxed = []
    for step in relax_steps:
        plan = _solve(cat, targets, meal_targets, diet, exclude, scores or {}, pantry or {}, fixed or {},
                      used_dishes or Counter(), used_groups or Counter(), seed, time_limit, set(ban),
                      step.get("max_per_week", max_per_week), step.get("group_limits", True), step.get("structure", True),
                      keep, budget, pantry_weight or {})
        if plan is not None:
            plan.relaxed = relaxed
            plan.seconds = time.perf_counter() - t0
            return plan
        relaxed.append(step)
    raise NoPlan("Không xếp được thực đơn với lựa chọn hiện tại. Bạn thử bỏ giữ bớt món hoặc đổi chế độ ăn nhé")


class _Model:
    """Bộ dựng MILP tối giản cho scipy.optimize.milp: biểu thức tuyến tính là dict {chỉ số biến: hệ số}."""

    def __init__(self):
        self.c, self.lb, self.ub, self.integer = [], [], [], []
        self.rows, self.cols, self.vals, self.rlo, self.rhi = [], [], [], [], []

    def var(self, lb=0.0, ub=np.inf, integer=False):
        self.c.append(0.0)
        self.lb.append(lb)
        self.ub.append(ub)
        self.integer.append(1 if integer else 0)
        return len(self.c) - 1

    def cost(self, v, w):
        self.c[v] += w

    def add(self, expr, lo=-np.inf, hi=np.inf):
        r = len(self.rlo)
        for v, a in expr.items():
            if a:
                self.rows.append(r)
                self.cols.append(v)
                self.vals.append(a)
        self.rlo.append(lo)
        self.rhi.append(hi)

    def solve(self, time_limit):
        a = sp.csr_matrix((self.vals, (self.rows, self.cols)), shape=(len(self.rlo), len(self.c)))
        res = milp(np.array(self.c), integrality=np.array(self.integer), bounds=Bounds(self.lb, self.ub),
                   constraints=LinearConstraint(a, self.rlo, self.rhi),
                   options={"time_limit": time_limit, "disp": False, "mip_rel_gap": MIP_GAP})
        return res.x if res.x is not None and res.status in (0, 1) else None, res.status


def _expr(*parts):
    """Cộng các biểu thức: mỗi phần là (danh sách biến, hệ số)."""
    out = defaultdict(float)
    for vs, coef in parts:
        for v in vs:
            out[v] += coef
    return out


def _pref(scores, kind, code):
    """Điểm sở thích của món; scores là {món: điểm}, hoặc {loại bữa: {món: điểm}} khi điểm khác nhau theo bữa."""
    return scores.get(kind, scores).get(code, 0.5)


def meals_with_group(cat, g, meals):
    """Số bữa có nhóm thực phẩm g: cách đếm của giới hạn theo tuần."""
    return sum(any(p.dish in cat.dishes and g in cat.dishes[p.dish].groups for p in ps) for ps in meals.values())


def _solve(cat, targets, meal_targets, diet, exclude, scores, pantry, fixed, used_dishes, used_groups,
           seed, time_limit, ban, max_per_week, group_limits, structure, keep, budget, pantry_weight):
    md = _Model()
    rng = random.Random(seed)
    d_cfg = DIETS[diet]

    eaten = sum_nutrients(p for ps in fixed.values() for p in ps)
    free_meals = [m for m in meal_targets if m not in fixed]
    in_fixed = {p.dish for ps in fixed.values() for p in ps}          # món đã có ở bữa giữ nguyên
    kept_in = {(m, p.dish): p for m, ps in keep.items() for p in ps}
    kept = {d for _, d in kept_in}
    pool = [d for d in cat.candidates(diet, exclude)
            if d.code not in ban and d.code not in kept
            and (d.nhom == STAPLE or (used_dishes[d.code] < max_per_week and d.code not in in_fixed))]
    pool += [cat.dishes[c] for c in sorted(kept)]       # món giữ luôn có mặt, kể cả khi đã đổi chế độ ăn
    noise = {d.code: rng.uniform(-NOISE, NOISE) for d in pool}

    # mục tiêu bữa còn lại: chia phần calo chưa ăn theo tỉ lệ ban đầu
    share = sum(meal_targets[m] for m in free_meals) or 1
    left_kcal = max(targets["energy_kcal"] - eaten["energy_kcal"], 0)
    m_target = {m: left_kcal * meal_targets[m] / share for m in free_meals}

    y, x = {}, {}
    nut = {k: defaultdict(float) for k in FIELDS}
    meal_kcal = {m: defaultdict(float) for m in free_meals}
    by_code = defaultdict(list)          # mã nguyên liệu -> biến gam (để tính dùng đồ có sẵn)
    for m in free_meals:
        kind = MEAL_KIND[m]
        for d in pool:
            held = kept_in.get((m, d.code))
            if d.code in kept and held is None:
                continue                                # món giữ chỉ nằm ở đúng bữa của nó
            if kind not in d.meals and held is None:
                continue
            yv = y[m, d.code] = md.var(1 if held else 0, 1, integer=True)
            md.cost(yv, -PREF_WEIGHT * (_pref(scores, kind, d.code) - 0.5 + noise[d.code]))
            held_g = {}
            if held:
                for c, _, g in held.grams:
                    held_g[c] = held_g.get(c, 0.0) + g
            for li, ln in enumerate(d.lines):
                if held:                                # gam giữ nguyên như lúc người dùng bấm "Giữ"
                    g = held_g.pop(ln.code, 0.0)
                    v = x[m, d.code, li] = md.var(g, g)
                else:
                    v = x[m, d.code, li] = md.var(0, ln.hi)
                    md.add({v: 1, yv: -ln.lo}, lo=0)
                    md.add({v: 1, yv: -ln.hi}, hi=0)
                for k in FIELDS:
                    nut[k][v] += cat.per_gram(ln.code, k)
                meal_kcal[m][v] += cat.per_gram(ln.code, "energy_kcal")
                by_code[ln.code].append(v)

    def ys(m, pred):
        return [y[m, d.code] for d in pool if (m, d.code) in y and pred(d)]

    for m in free_meals:
        kind = MEAL_KIND[m]
        allv = ys(m, lambda d: True)
        if not allv:
            return None
        if not structure:
            md.add(_expr((allv, 1)), lo=1, hi=max(4, sum(k == m for k, _ in kept_in)))
            continue
        if kind == "phu":
            md.add(_expr((allv, 1)), lo=1, hi=1)
            continue
        base = ys(m, lambda d: d.nhom in BASE)
        tb = ys(m, lambda d: d.nhom == STAPLE)
        man = ys(m, lambda d: d.nhom == "mon_man")
        rau = ys(m, lambda d: d.nhom == "mon_rau")
        canh = ys(m, lambda d: d.nhom == "canh")
        other = ys(m, lambda d: d.nhom not in BASE | {"mon_man", "mon_rau", "canh", "do_uong"})
        if other:
            md.add(_expr((other, 1)), hi=0)
        md.add(_expr((ys(m, lambda d: d.nhom == "do_uong"), 1)), hi=1)
        if base:
            md.add(_expr((base, 1)), lo=1, hi=1)
            if kind == "sang":
                md.add(_expr((man, 1), (tb, -1)), hi=0)
            else:
                md.add(_expr((man, 1), (tb, -1)), lo=0)
                md.add(_expr((man, 1), (tb, -2)), hi=0)
                md.add(_expr((rau, 1), (tb, -1)), hi=0)
                md.add(_expr((canh, 1)), hi=1)
                md.add(_expr((rau, 1), (canh, 1), (tb, -1)), lo=0)
        else:                                   # keto, paleo: không có món nền tinh bột
            md.add(_expr((man, 1)), lo=1, hi=2)
            if kind != "sang":
                md.add(_expr((rau, 1)), hi=1)
                md.add(_expr((canh, 1)), hi=1)
                md.add(_expr((rau, 1), (canh, 1)), lo=1)

    # mỗi món tối đa 1 lần/ngày (món nền tinh bột 2 lần), và không vượt hạn mức tuần
    for d in pool:
        vs = [y[m, d.code] for m in free_meals if (m, d.code) in y]
        if vs:
            cap = 2 if d.nhom == STAPLE else min(1, max_per_week - used_dishes[d.code])
            if d.code in kept:
                cap = max(cap, sum(c == d.code for _, c in kept_in))      # giữ ở mấy bữa thì được có mặt ở mấy bữa
            md.add(_expr((vs, 1)), hi=cap)

    # giới hạn nhóm theo tuần (số bữa có nhóm đó), tính cả bữa cố định của ngày này
    if group_limits:
        for g, limit in d_cfg.weekly_limits.items():
            zs = []
            for m in free_meals:
                z = md.var(0, 1, integer=True)
                for d in pool:
                    if (m, d.code) in y and g in d.groups:
                        md.add({z: 1, y[m, d.code]: -1}, lo=0)
                zs.append(z)
            md.add(_expr((zs, 1)), hi=max(limit - used_groups[g] - meals_with_group(cat, g, fixed),
                                         meals_with_group(cat, g, keep)))

    for k in FIELDS:
        ep, en = md.var(), md.var()
        md.add({**nut[k], ep: -1, en: 1}, lo=targets[k] - eaten[k], hi=targets[k] - eaten[k])
        md.cost(ep, WEIGHTS[k] / max(targets[k], 1))
        md.cost(en, WEIGHTS[k] / max(targets[k], 1))
    if d_cfg.carb_cap_g is not None:
        slack = md.var()
        md.add({**nut["carb_g"], slack: -1}, hi=d_cfg.carb_cap_g - eaten["carb_g"])
        md.cost(slack, CARB_CAP_PENALTY / d_cfg.carb_cap_g)
    for m in free_meals:
        spv, snv = md.var(), md.var()
        md.add({**meal_kcal[m], spv: -1}, hi=(1 + MEAL_TOL) * m_target[m])
        md.add({**meal_kcal[m], snv: 1}, lo=(1 - MEAL_TOL) * m_target[m])
        md.cost(spv, MEAL_PENALTY / max(m_target[m], 1))
        md.cost(snv, MEAL_PENALTY / max(m_target[m], 1))
    fixed_buy, pantry_left = to_buy((p for ps in fixed.values() for p in ps), pantry)
    used_pantry = {}
    for code, amount in pantry_left.items():
        if code in by_code and amount > 0:
            u = used_pantry[code] = md.var(0, amount)
            md.add(_expr(([u], 1), (by_code[code], -1)), hi=0)
            md.cost(u, -PANTRY_WEIGHT * pantry_weight.get(code, 1.0) / 100)
    if budget:
        # chi phí = giá × gam cần mua; phần lấy từ đồ có sẵn (u) không tốn tiền. Các bữa cố định đã chi trước.
        spent = _price(cat, fixed_buy)
        cost = defaultdict(float)
        for code, vs in by_code.items():
            for v in vs:
                cost[v] += cat.prices.get(code, 0.0)
        for code, u in used_pantry.items():
            cost[u] -= cat.prices.get(code, 0.0)
        over = md.var()
        md.add({**cost, over: -1}, hi=max(budget - spent, 0.0))
        md.cost(over, BUDGET_PENALTY / budget)

    sol, status = md.solve(time_limit)
    if sol is None:
        return None

    meals = {}
    for m in meal_targets:
        if m in fixed:
            meals[m] = list(fixed[m])
            continue
        meals[m] = []
        for d in pool:
            if (m, d.code) in y and sol[y[m, d.code]] > 0.5:
                held = kept_in.get((m, d.code))
                if held:
                    meals[m].append(held)
                    continue
                grams = [_round_g(sol[x[m, d.code, li]]) for li in range(len(d.lines))]
                meals[m].append(cat.portion(d.code, grams=grams))
        meals[m].sort(key=lambda p: _ORDER.get(cat.dishes[p.dish].nhom, 9) if p.dish in cat.dishes else 9)
    plan = DayPlan(meals, dict(targets), dict(meal_targets), "OPTIMAL" if status == 0 else "TIME_LIMIT", 0.0)
    plan.cost, plan.budget = day_cost(cat, plan, pantry), budget
    return plan


def day_cost(cat, plan, pantry=None):
    """Chi phí ước tính của cả ngày (đồng), trừ phần nguyên liệu lấy từ đồ có sẵn."""
    return _price(cat, to_buy((p for ps in plan.meals.values() for p in ps), pantry)[0])


def _price(cat, grams):
    return sum(cat.prices.get(c, 0.0) * g for c, g in grams.items())


def to_buy(portions, pantry=None):
    """-> ({mã: gam phải mua}, đồ còn lại trong tủ). Món đã ăn chỉ được bớt phần đã trừ khỏi tủ lúc đánh dấu (taken);
    món chưa ăn lấy từ tủ trước, thiếu mới mua."""
    buy, left = defaultdict(float), dict(pantry or {})
    for p in portions:
        taken = defaultdict(float)
        for c, g, _ in p.taken:
            taken[c] += g
        src = taken if p.eaten else left
        for c, _, g in p.grams:
            use = min(src.get(c, 0.0), g)
            if use:
                src[c] -= use
            buy[c] += g - use
    return buy, left


_ORDER = {"mon_nuoc": 0, "mon_sang": 0, "mon_chinh": 0, "tinh_bot": 0, "mon_man": 1, "mon_rau": 2, "canh": 3}


def _round_g(v):
    """Làm tròn gam để dễ cân: dưới 20 g lấy 1 g, còn lại 5 g."""
    if v < 0.5:
        return 0.0
    return float(round(v)) if v < 20 else float(5 * round(v / 5))


def plan_week(cat, targets, meal_targets, diet="can_bang", exclude=(), scores=None, pantry=None,
              days=7, seed=0, max_per_week=2, ban=(), budget=None, pantry_weight=None, fixed_by_day=None,
              keep_by_day=None, pantry_for_day=None):
    """Thực đơn tuần: giải từng ngày, mang theo số lần đã dùng mỗi món và mỗi nhóm có giới hạn.
    fixed_by_day: [{bữa: [Portion]}] các bữa đã ăn của từng ngày (khi lập lại tuần đang dùng dở);
    keep_by_day: tương tự, món người dùng đã giữ;
    pantry_for_day(i, các ngày đã xếp) -> (đồ còn dùng được vào ngày i, hệ số ưu tiên): khi đồ trong tủ có hạn dùng."""
    used_d, used_g, week = Counter(), Counter(), []
    pantry_left = dict(pantry or {})
    for day in range(days):
        fixed = (fixed_by_day or [None] * days)[day] or None
        if pantry_for_day:
            pantry_left, pantry_weight = pantry_for_day(day, week)
        plan = solve_day(cat, targets, meal_targets, diet, exclude, scores, pantry_left, fixed,
                         used_d, used_g, max_per_week, seed=seed + day, ban=ban, budget=budget,
                         pantry_weight=pantry_weight, keep=(keep_by_day or [None] * days)[day])
        week.append(plan)
        for ps in plan.meals.values():
            for p in ps:
                used_d[p.dish] += 1
                for c, _, g in [] if p.eaten else p.grams:          # món đã ăn đã trừ khỏi tủ từ lúc đánh dấu
                    if c in pantry_left:
                        pantry_left[c] = max(pantry_left[c] - g, 0)
        for g in DIETS[diet].weekly_limits:
            used_g[g] += meals_with_group(cat, g, plan.meals)
    return week


def menu_lines(plans):
    """Gộp mọi dòng nguyên liệu của một hay nhiều ngày -> [(mã, gam)] cho shopping.shopping_list."""
    plans = plans if isinstance(plans, list) else [plans]
    return [(c, g) for plan in plans for ps in plan.meals.values() for p in ps if not p.eaten for c, _, g in p.grams]


def format_day(plan):
    out = []
    for m, ps in plan.meals.items():
        kcal = sum(p.nutrients["energy_kcal"] for p in ps)
        out.append(f"{MEAL_NAMES.get(m, m)} ({kcal:.0f} / {plan.meal_targets[m]:.0f} kcal)")
        for p in ps:
            items = ", ".join(f"{n} {g:g} g" for _, n, g in p.grams)
            out.append(f"  - {p.name}{' (đã ăn)' if p.eaten else ''}: {items}")
    t, g = plan.totals, plan.targets
    out.append(f"Tổng: {t['energy_kcal']:.0f}/{g['energy_kcal']:.0f} kcal | đạm {t['protein_g']:.0f}/{g['protein_g']:.0f} g | "
               f"béo {t['fat_g']:.0f}/{g['fat_g']:.0f} g | tinh bột {t['carb_g']:.0f}/{g['carb_g']:.0f} g | "
               f"{plan.status}, {plan.seconds:.2f} s")
    return "\n".join(out)


if __name__ == "__main__":
    from tdee import Profile, plan_energy
    cat = Catalog()
    p = Profile(sex="nu", age=22, weight_kg=55, height_cm=160, activity="nhe", goal="giam_can", meals=4)
    targets, meals = targets_from_plan(plan_energy(p))
    day = solve_day(cat, targets, meals)
    print(format_day(day))
    eaten = {"trua": [cat.portion("M001", 1.0, eaten=True)], "sang": day.meals["sang"]}
    print("\nSau khi ghi 'trưa ăn 1 bát phở bò chín':")
    print(format_day(solve_day(cat, targets, meals, fixed=eaten)))
