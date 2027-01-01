"""Lập thực đơn một ngày: chọn món và gam từng nguyên liệu bằng MILP (OR-Tools / SCIP).

Ràng buộc cứng: chế độ ăn, món/nguyên liệu/nhóm phải tránh, khoảng gam của công thức, năng lượng
ngày và từng bữa, giới hạn tuần, và tinh bột với chế độ ít tinh bột/keto. Không tự nới ràng buộc:
không giải được thì báo lý do. Ô dinh dưỡng thiếu không bao giờ được coi là 0.
Ngưỡng và giả định: docs/MENU_PLANNING.md.
"""
import copy
import csv
import json
import math
import sys
import time
from collections import Counter, deque
from collections.abc import Mapping

from ortools.linear_solver import pywraplp

from diets import DIETS, dish_groups, ingredient_group_metadata_complete
from dish_nutrition import (FIELDS, QUARANTINED_NUTRIENTS, RAW_VDD, ROOT, dish_nutrition, invalid_foods,
                            load_catalog, load_ingredients, over_100)
from tdee import MIN_CALORIES, Profile, plan_energy

DAY_KCAL_TOL = 0.05   # đề cương: calo ngày lệch không quá ±5%
MEAL_KCAL_TOL = 0.10  # đề cương, mục MILP: calo từng bữa ±10%
MACRO_TOL = 0.10      # đề cương: mỗi macro ±10%
MACROS = ("protein_g", "fat_g", "carb_g")
DISHES_PER_MEAL = {"sang": (1, 2), "trua": (2, 4), "toi": (2, 4), "phu": (1, 2)}
REPEATABLE_GROUPS = {"tinh_bot"}  # cơm, khoai được lặp giữa các bữa trong ngày
DISH_WEEKLY_MAX = 2  # đề cương: mỗi món không lặp quá 2 lần/tuần (tinh bột chính được miễn: giả định)
# Alias lịch sử cho cùng một món; tránh đếm hai mã dữ liệu như hai món khác nhau.
SAME_DISH_CODES = {"T026": "M143"}


def _canonical_dish_counts(history):
    counts = Counter()
    for dish, times in (history or {}).items():
        if not isinstance(dish, str) or type(times) is not int or times < 0:
            raise ValueError(f"lịch sử tuần phải là số nguyên không âm: {history}")
        counts[SAME_DISH_CODES.get(dish, dish)] += times
    return counts
PROXIES = ROOT / "data" / "usda_proxies.csv"
USDA_DISHES, USDA_RECIPES, USDA_INGREDIENTS = (ROOT / "data" / f"usda_{n}.csv"
                                               for n in ("dishes", "recipes", "ingredients"))
# món một nguyên liệu VDD đã nấu/ăn ngay, KHẨU PHẦN GIẢ ĐỊNH (chủ dự án cho phép thử), chỉ nạp khi bật
TRIAL_FOODS = ROOT / "data" / "mon_don_thu_nghiem.csv"
E001_FOODS = ROOT / "data" / "e001_thu_nghiem.csv"
E002_FOODS = ROOT / "data" / "e002_thu_nghiem.csv"
TRIAL_NOTE = "món thử nghiệm: dữ liệu/khẩu phần chưa đủ xác nhận để nghiệm thu (số dinh dưỡng theo bảng VDD)"
# Thử nghiệm riêng, mặc định tắt kể cả khi bật món đơn: cho các món hạt này ăn ở bữa trưa, tối (vốn chỉ bữa phụ)
NUT_DISHES = tuple(f"T00{i}" for i in range(1, 9))
NUT_MAIN_NOTE = "giả định thử nghiệm: hạt ăn ở bữa chính, chưa đủ căn cứ, không dùng để nghiệm thu"
BALANCE_TOL = 0.5                 # 99,4% thực phẩm VDD đủ số khép cân bằng trong mức này
# ngân sách chung cho MỘT lần gọi plan_day: lượt strict (tối đa một nửa), lượt chính, giải lại và chẩn đoán
# dùng chung một hạn chót. Không phải chặn cứng: dựng mô hình và báo cáo nằm ngoài giới hạn của SCIP.
TIME_BUDGET_S = 10.0
VERIFY_TOL = 1e-5  # sai số cho phép khi kiểm lại nghiệm của bộ giải trên chính mô hình
# dừng khi nghiệm cách tối ưu không quá mức này; chỉ ảnh hưởng độ đẹp, không nới ràng buộc cứng
# tắt sinh lát cắt: trên 7 ca chậm nhất tổng thời gian giảm từ 7,0 s xuống 2,2 s
# gap 10% (trước là 5%): trạng thái của 400 lượt trong ma trận không đổi, ít lượt quá 2 s hơn
SOLVER_PARAMS = ("limits/absgap = 0.05\nlimits/gap = 0.1\n"
                 "separating/maxrounds = 0\nseparating/maxroundsroot = 0\n")
# OPTIMAL chỉ là tối ưu TRONG dung sai trên (absgap 0,05 lớn so với mục tiêu cỡ 0,03-0,4), không phải tối ưu thật.
# dừng tối ưu mục tiêu mềm khi 200 nút liền không cải thiện (A/B: docs/MENU_PLANNING.md); tất định,
# khác giới hạn thời gian. Có thể dừng trước khi có nghiệm, nên _solve giải lại không giới hạn khi đó.
STALL_NODES = 200
WEEK_SEARCH_SOLVES = 40  # số lượt plan_day tối đa khi tìm tổ hợp tuần; đo 0,5-2: còn lần tăng ở đúng lượt 40
# ngân sách chung cho các lượt đó, không tính lượt tham lam và lập ngày còn lại. Đo 0,5-2: 30 s không mất ngày nào,
# 20 s mất 6 ngày; 60 s để chừa máy chậm (một lượt đo với 40 s mất 1 ngày). Kiểm trước mỗi lượt nên có thể quá tối đa một lượt (TIME_BUDGET_S)
WEEK_SEARCH_BUDGET_S = 60.0
DATA_OPTIONS = ("use_usda_proxies", "use_usda_dishes", "use_vdd_bounds", "use_trial_foods", "use_nut_main", "use_e001", "use_e002")  # thứ tự của load_data
LARGE_PORTION = 1.25  # cảnh báo khi món nặng hơn suất mặc định quá mức này; ngưỡng kỹ thuật, không phải dinh dưỡng
# Thử nghiệm, mặc định tắt: nhân CẢ MÓN suất cố định với một hệ số (giữ tỉ lệ nguyên liệu). Không nguồn
# dinh dưỡng nào cho các hệ số này; chủ dự án cho phép giả định để thử (26/12/2026).
PORTION_DEFAULT = (0.75, 1.25)  # khi bật mà không nêu khoảng
PORTION_LIMITS = (0.5, 2.0)  # không nhận khoảng rộng hơn


def scalable(lines):
    """Món được phép nhân hệ số: mọi dòng đang cố định. Món đã có khoảng thì giữ nguyên khoảng đó."""
    return all(lo == hi for *_, lo, hi in lines)


def parse_portions(args):
    """--portions hoặc --portions=0.5:1.5 -> (min, max); không có cờ -> None."""
    for a in args:
        if a == "--portions":
            return PORTION_DEFAULT
        if a.startswith("--portions="):
            low, high = map(float, a.split("=", 1)[1].split(":"))
            return low, high
    return None
GROUPS = {"thit", "thit_do", "thuy_san", "trung", "sua", "mo_dong_vat", "ngu_coc", "khoai_cu",
          "dau_do", "do_ngot", "qua_chin", "che_bien_san"}
EPS = 1e-6


def load_formulas(path=ROOT / "data" / "recipes_sample.csv"):
    """mã món -> [(mã nguyên liệu, gam mặc định, min, max)]."""
    formulas = {}
    with open(path, encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            formulas.setdefault(r["ma_mon"], []).append(
                (r["ma_vdd"], *(float(r[k]) for k in ("gam_mac_dinh", "gam_min", "gam_max"))))
    return formulas


def blocked_codes(path=ROOT / "data" / "ingredients_flags.csv"):
    """Nguyên liệu bị gắn cờ, bị cách ly hoặc tổng thành phần vượt 100 g: không được đưa vào thực đơn."""
    with open(path, encoding="utf-8-sig") as f:  # thiếu tệp cờ thì phải lỗi, không bỏ qua
        flagged = {r["code"] for r in csv.DictReader(f)}
    return flagged | set(invalid_foods()) | {code for code, _ in QUARANTINED_NUTRIENTS}


def load_estimates(recipes=ROOT / "data" / "recipes_sample.csv", sources=ROOT / "data" / "recipe_sources.csv"):
    """(mã món -> lý do ở mức món, (mã món, mã nguyên liệu) -> lý do ở mức dòng), đọc từ cột uoc_tinh.

    Công thức trong recipes mà không có dòng nguồn thì coi là ước tính. Món USDA không nằm ở đây:
    mọi giá trị của chúng đã được đánh dấu trong "proxied".
    """
    with open(sources, encoding="utf-8-sig") as f:
        dishes = {r["ma_mon"]: r["uoc_tinh"] for r in csv.DictReader(f)}
    lines = {}
    with open(recipes, encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            dishes.setdefault(r["ma_mon"], "công thức không có hồ sơ nguồn")
            if r["uoc_tinh"]:
                lines[r["ma_mon"], r["ma_vdd"]] = r["uoc_tinh"]
    dishes.update(dict.fromkeys(set(load_trial_foods()[1]) | set(load_trial_foods(E001_FOODS)[1]) |
                                set(load_trial_foods(E002_FOODS)[1]), TRIAL_NOTE))
    return {d: why for d, why in dishes.items() if why}, lines


def load_trial_foods(path=TRIAL_FOODS):
    """(công thức với gam giả định, danh mục) của món thử nghiệm."""
    formulas, names = {}, {}
    with open(path, encoding="utf-8-sig") as f:
        for row in csv.DictReader(f):
            formulas.setdefault(row["ma_mon"], []).append(
                (row["ma_vdd"], *[float(row["gam_gia_dinh"])] * 3))
            names[row["ma_mon"]] = {k: row[k] for k in ("ten_mon", "nhom", "bua")}
    return formulas, names

def _estimate_notes(menu):
    """mã món -> các lý do ước tính, chỉ tính nguyên liệu thật sự có trong thực đơn."""
    dishes, lines = load_estimates()
    notes = {}
    for meal, served in menu.items():
        for d, grams in served.items():
            why = [dishes[d]] if d in dishes and any(grams.values()) else []
            why += [NUT_MAIN_NOTE] if d in NUT_DISHES and meal in ("trua", "toi") else []
            why += [lines[d, c] for c, g in grams.items() if g and (d, c) in lines]
            if why:
                notes[d] = "; ".join(dict.fromkeys(why))
    return notes


def add_bounds(ingredients, path=RAW_VDD):
    """Ghi "upper" (cận trên, g/100 g) cho ô macro VDD còn trống; ô vẫn là None.

    Cân bằng khối lượng trên số của chính bảng VDD: chất thiếu <= 100 - (các phần đã biết) + dung sai.
    Thiếu nước hoặc tro thì cận chỉ rộng hơn, không sai. Tinh bột VDD là "by difference" (đã gồm xơ)
    nên không cộng xơ. Thực phẩm trong invalid_foods không được cấp cận.
    """
    with open(path, encoding="utf-8") as f:
        raw = {x["code"]: {n["key"]: n["value"] for n in x["nutrition"]} for x in json.load(f)}
    skip = set(invalid_foods(path)) | {c for c, _ in QUARANTINED_NUTRIENTS}
    for code, row in ingredients.items():
        blank = [k for k in MACROS if row[k] is None]
        if code not in raw or code in skip or not blank:
            continue
        known = sum(raw[code].get(k, 0) for k in ("water", "ash"))
        known += sum(row[k] for k in MACROS if row[k] is not None)
        row["upper"] = dict.fromkeys(blank, max(100 - known, 0) + BALANCE_TOL)


def _drop_impossible_proxies(ingredients, path=RAW_VDD):
    """Giá trị thay thế (lấy từ mẫu khác) làm tổng vượt 100 g thì bỏ, ô trở lại là thiếu."""
    with open(path, encoding="utf-8") as f:
        raw = {x["code"]: {n["key"]: n["value"] for n in x["nutrition"]} for x in json.load(f)}
    for code, row in ingredients.items():
        if code in raw and row["proxied"]:
            values = [raw[code][k] for k in ("water", "ash") if k in raw[code]]
            if over_100(values + [row[k] for k in MACROS if row[k] is not None]):
                row.update(dict.fromkeys(row["proxied"]))
                row["proxied"] = []


def _top(ingredient, k):
    """Cận trên của chất k trên 100 g; None nếu không biết."""
    return ingredient[k] if ingredient[k] is not None else ingredient.get("upper", {}).get(k)


def load_data(use_usda_proxies=False, use_usda_dishes=False, use_vdd_bounds=False, use_trial_foods=False,
              use_nut_main=False, use_e001=False, use_e002=False):
    """(nguyên liệu, công thức, danh mục). Món USDA là tuỳ chọn; số của chúng được đánh dấu ước tính."""
    ingredients = load_ingredients(proxies=PROXIES if use_usda_proxies else None)
    formulas, catalog = load_formulas(), load_catalog()
    if use_usda_proxies:
        _drop_impossible_proxies(ingredients)
    if use_usda_dishes:
        extra = load_ingredients((USDA_INGREDIENTS,))
        for row in extra.values():
            row["proxied"] = list(FIELDS)
        ingredients |= extra
        formulas |= load_formulas(USDA_RECIPES)
        catalog |= load_catalog(USDA_DISHES)
    if use_trial_foods:
        extra, names = load_trial_foods()
        formulas |= extra
        catalog |= names
        if use_nut_main:
            catalog |= {d: catalog[d] | {"bua": "phu;trua;toi"} for d in NUT_DISHES}
    if use_e001:
        extra, names = load_trial_foods(E001_FOODS)
        formulas |= extra
        catalog |= names
    if use_e002:
        extra, names = load_trial_foods(E002_FOODS)
        formulas |= extra
        catalog |= names
    if use_vdd_bounds:
        add_bounds(ingredients)
    return ingredients, formulas, catalog


def _candidates(diet, formulas, ingredients, blocked, avoid_dishes, avoid_codes, avoid_groups,
                need_complete):
    usable, excluded, invalid = {}, {}, invalid_foods()
    for dish, lines in formulas.items():
        codes = {line[0] for line in lines}
        groups = dish_groups([line[:2] for line in lines], ingredients)
        missing = [k for k in FIELDS if any(_top(ingredients[c], k) is None for c in codes)]
        if dish in avoid_dishes or codes & avoid_codes or groups & avoid_groups:
            excluded[dish] = "người dùng yêu cầu tránh"
        elif diet in ("an_chay", "thuan_chay") and any(
                not ingredient_group_metadata_complete(ingredients[line[0]]["name"], ingredients[line[0]]["category"])
                for line in lines):
            excluded[dish] = "thiếu metadata nhóm nguyên liệu để xác nhận chế độ chay"
        elif groups & DIETS[diet].exclude:
            excluded[dish] = f"chế độ ăn loại nhóm {sorted(groups & DIETS[diet].exclude)}"
        elif codes & invalid.keys():
            excluded[dish] = "dữ liệu VDD chưa chắc chắn, tổng thành phần vượt 100 g: " + ", ".join(
                f"{c} = {invalid[c]} g" for c in sorted(codes & invalid.keys()))
        elif codes & blocked:
            excluded[dish] = f"dùng nguyên liệu bị gắn cờ {sorted(codes & blocked)}"
        elif "energy_kcal" in missing:
            excluded[dish] = "thiếu năng lượng"
        elif set(missing) & need_complete:
            excluded[dish] = f"thiếu số liệu bắt buộc {sorted(set(missing) & need_complete)}"
        else:
            usable[dish] = groups
    return usable, excluded


def _solve(plan, sex, diet, meals, usable, formulas, ingredients, catalog, week_left, strict, drop, deadline, stall=None, scale=None, info=None, solver_params=None, item_scores=None, preference_lambda=0.0):
    """Trả về (trạng thái, {bữa: {món: {mã: gam}}}). drop: tên ràng buộc bỏ đi khi chẩn đoán."""
    s = pywraplp.Solver.CreateSolver("SCIP")
    cost, pick, gram = [], {}, {}
    total = {k: [] for k in FIELDS}
    top_total = {k: [] for k in MACROS}
    for meal in meals:
        kind = meal.split("_")[0]
        meal_total = {k: [] for k in FIELDS}
        meal_top = {k: [] for k in MACROS}
        for dish in usable:
            if kind not in catalog[dish]["bua"].split(";"):
                continue
            x = pick[meal, dish] = s.BoolVar(f"x_{meal}_{dish}")
            score = (item_scores or {}).get(dish, 0.0)
            if preference_lambda and score:
                cost.append(-preference_lambda * score * x)
            z = None
            if scale and scalable(formulas[dish]):
                z = s.NumVar(0, scale[1], f"z_{meal}_{dish}")
                s.Add(z >= scale[0] * x)
                s.Add(z <= scale[1] * x)
            for code, default, lo, hi in formulas[dish]:
                top_g = hi if z is None else math.ceil(default * scale[1])
                g = gram[meal, dish, code] = s.IntVar(0, top_g, f"g_{meal}_{dish}_{code}")
                if z is None:
                    s.Add(g >= lo * x)
                    s.Add(g <= hi * x)
                else:  # gam nguyên gần default*z nhất, nên tỉ lệ công thức chỉ lệch do làm tròn
                    s.Add(g - default * z <= 0.5 * x)
                    s.Add(default * z - g <= 0.5 * x)
                for k in FIELDS:
                    if ingredients[code][k] is not None:
                        meal_total[k].append(ingredients[code][k] / 100 * g)
                for k in MACROS:
                    if _top(ingredients[code], k) is not None:
                        meal_top[k].append(_top(ingredients[code], k) / 100 * g)
                # ưu tiên nhẹ khẩu phần gần mặc định
                off = s.NumVar(0, s.infinity(), "")
                s.Add(off >= g - default * x)
                s.Add(off >= default * x - g)
                cost.append(0.001 / max(default, 1) * off)
        here = [(dish, x) for (m, dish), x in pick.items() if m == meal]
        low, high = DISHES_PER_MEAL[kind]
        s.Add(s.Sum([x for _, x in here]) >= low)
        s.Add(s.Sum([x for _, x in here]) <= high)
        for group in sorted({catalog[d]["nhom"] for d, _ in here}):  # thứ tự ràng buộc đổi thì SCIP chọn thực đơn khác
            s.Add(s.Sum([x for d, x in here if catalog[d]["nhom"] == group]) <= 1)
        target = plan.meals[meal]
        kcal = s.Sum(meal_total["energy_kcal"])
        if "meal_kcal" not in drop:
            s.Add(kcal >= (1 - MEAL_KCAL_TOL) * target)
            s.Add(kcal <= (1 + MEAL_KCAL_TOL) * target)
        off = s.NumVar(0, s.infinity(), "")
        s.Add(off >= kcal - target)
        s.Add(off >= target - kcal)
        cost.append(off * (1 / target))
        for k in FIELDS:
            total[k] += meal_total[k]
        for k in MACROS:
            top_total[k] += meal_top[k]

    if "repeat" not in drop:
        for dish in usable:
            if catalog[dish]["nhom"] not in REPEATABLE_GROUPS:
                s.Add(s.Sum([x for (_, d), x in pick.items() if d == dish]) <= 1)
    if "weekly" not in drop:
        for group, left in week_left.items():
            flags = []
            for meal in meals:
                y = s.BoolVar(f"y_{meal}_{group}")
                flags.append(y)
                for (m, d), x in pick.items():
                    if m == meal and group in usable[d]:
                        s.Add(y >= x)
            s.Add(s.Sum(flags) <= left)

    day = {k: s.Sum(v) for k, v in total.items()}
    top = {k: s.Sum(v) for k, v in top_total.items()}  # bằng day khi không có ô trống
    if "day_kcal" not in drop:  # cận dưới không được thấp hơn mức calo tối thiểu
        s.Add(day["energy_kcal"] >= max((1 - DAY_KCAL_TOL) * plan.target_kcal, MIN_CALORIES[sex]))
        s.Add(day["energy_kcal"] <= (1 + DAY_KCAL_TOL) * plan.target_kcal)
    if "carb" not in drop and DIETS[diet].carb_share is not None:
        s.Add(top["carb_g"] <= _carb_limit(plan, diet))
    for k in MACROS:
        target = getattr(plan, k)
        if strict and "macros" not in drop:
            s.Add(day[k] >= (1 - MACRO_TOL) * target)
            s.Add(top[k] <= (1 + MACRO_TOL) * target)
        # Mục tiêu mềm. Phần đã biết vượt mục tiêu thì chắc chắn vượt; thiếu chỉ phạt với đạm
        # (đạm đã biết đạt mức nào thì chắc chắn có ít nhất mức đó).
        over, under = s.NumVar(0, s.infinity(), ""), s.NumVar(0, s.infinity(), "")
        s.Add(over >= day[k] - target)
        s.Add(under >= target - day[k])
        cost.append(over * (1 / max(target, 1)))
        if k == "protein_g":
            cost.append(under * (1 / max(target, 1)))

    if not drop:  # lượt chẩn đoán chỉ hỏi có nghiệm hay không, không cần tối ưu
        s.Minimize(s.Sum(cost))
    stall = STALL_NODES if stall is None else stall
    left_ms = int((deadline - time.monotonic()) * 1000)
    if left_ms <= 0:
        return "khong_xac_dinh", None
    s.SetTimeLimit(left_ms)
    s.SetSolverSpecificParametersAsString((SOLVER_PARAMS if solver_params is None else solver_params) + f"limits/stallnodes = {stall}\n")
    status = s.Solve()
    if status == pywraplp.Solver.INFEASIBLE:  # chỉ khi bộ giải chứng minh được; hết giờ không vào đây
        return "khong_kha_thi", None
    if (status not in (pywraplp.Solver.OPTIMAL, pywraplp.Solver.FEASIBLE)
            or not s.VerifySolution(VERIFY_TOL, False)):
        if stall == -1:
            return "khong_xac_dinh", None
        # dựng mô hình mới: giải lại trên cùng đối tượng làm SCIP báo "No memory" và từng sập tiến trình
        return _solve(plan, sex, diet, meals, usable, formulas, ingredients, catalog, week_left, strict, drop,
                      deadline, -1, scale, info, solver_params, item_scores, preference_lambda)
    if info is not None:
        info["proven"] = status == pywraplp.Solver.OPTIMAL
    menu = {meal: {} for meal in meals}
    for (meal, dish), x in pick.items():
        if x.solution_value() > 0.5:
            menu[meal][dish] = {code: round(gram[meal, dish, code].solution_value())
                                for code, *_ in formulas[dish]}
    return "ok", menu


def _sodium(menu, ingredients):
    """Bảng CSV đang dùng không có cột natri (raw VDD chỉ có một phần), nên không tính; chỉ nêu gia vị mặn thấy được."""
    salty = sorted({ingredients[c]["name"] for dishes in menu.values() for grams in dishes.values()
                    for c, g in grams.items()
                    if g and any(w in ingredients[c]["name"].lower() for w in ("muối", "mắm", "xì dầu", "nước tương"))})
    return {"value": None, "state": "khong_tinh_duoc", "salty_ingredients": salty}


def _portion_check(menu, formulas):
    """Tổng gam trong ngày và các món nặng hơn suất mặc định quá LARGE_PORTION lần."""
    total, large = 0, []
    for meal, dishes in menu.items():
        for dish, grams in dishes.items():
            weight, default = sum(grams.values()), sum(d for _, d, _, _ in formulas[dish])
            total += weight
            if weight > LARGE_PORTION * default:
                large.append({"meal": meal, "dish": dish, "grams": weight, "default_grams": round(default)})
    return {"food_grams": total, "large": large}


def _carb_limit(plan, diet):
    cap = DIETS[diet].carb_cap_g
    limit = (1 + MACRO_TOL) * plan.carb_g
    return limit if cap is None else min(limit, cap)


def _report(plan, sex, diet, menu, ingredients, formulas, scale=None):
    """Tính lại dinh dưỡng từ số gam đã làm tròn, kiểm tra lại ràng buộc và phân loại macro."""
    lines, meals = [], {}
    for meal, dishes in menu.items():
        here = [(c, g) for grams in dishes.values() for c, g in grams.items() if g]
        kcal = dish_nutrition(here, ingredients)["energy_kcal"]
        meals[meal] = {"dishes": dishes, "kcal": kcal, "target_kcal": plan.meals[meal]}
        lines += here
        if not (1 - MEAL_KCAL_TOL) * plan.meals[meal] - EPS <= kcal <= (1 + MEAL_KCAL_TOL) * plan.meals[meal] + EPS:
            raise RuntimeError(f"lời giải vi phạm calo bữa {meal}: {kcal}")
    n = dish_nutrition(lines, ingredients)
    tops = {k: None if any(g and _top(ingredients[c], k) is None for c, g in lines)
            else sum(_top(ingredients[c], k) * g / 100 for c, g in lines if g) for k in MACROS}
    low = max((1 - DAY_KCAL_TOL) * plan.target_kcal, MIN_CALORIES[sex])
    if not low - EPS <= n["energy_kcal"] <= (1 + DAY_KCAL_TOL) * plan.target_kcal + EPS:
        raise RuntimeError(f"lời giải vi phạm calo ngày: {n['energy_kcal']}")
    if DIETS[diet].carb_share is not None and not (
            tops["carb_g"] is not None and tops["carb_g"] <= _carb_limit(plan, diet) + EPS):
        raise RuntimeError("lời giải vi phạm giới hạn tinh bột")
    macros = {}
    for k in MACROS:
        target, known = getattr(plan, k), n["known"][k]
        bounded = sorted({c for c, g in lines if g and ingredients[c][k] is None
                          and k in ingredients[c].get("upper", {})})
        if known > (1 + MACRO_TOL) * target + EPS:
            state = "vuot"  # đúng cả khi thiếu số liệu vì phần thiếu không âm
        elif (n[k] is None and bounded and tops[k] is not None and known >= (1 - MACRO_TOL) * target - EPS
              and tops[k] <= (1 + MACRO_TOL) * target + EPS):
            state = "dat"  # đạt với mọi giá trị của ô trống trong cận
        elif n[k] is None:
            state = "khong_kiem_chung_duoc"
        else:
            state = "dat" if known >= (1 - MACRO_TOL) * target - EPS else "thieu"
        macros[k] = {"target": target, "value": n[k], "known_min": known, "state": state,
                     "max": tops[k], "bounded": bounded,
                     "missing": n["missing"].get(k, []),
                     "proxied": sorted({c for c, g in lines if g and k in ingredients[c].get("proxied", ())})}
    estimated = _estimate_notes(menu)
    assumed = {}  # bữa -> món -> hệ số đã chọn; chỉ món có gam nằm ngoài khoảng gốc
    for meal, dishes in menu.items():
        for dish, grams in dishes.items() if scale else ():
            if all(lo <= grams[c] <= hi for c, _, lo, hi in formulas[dish]):
                continue
            factor = round(sum(grams.values()) / sum(d for _, d, _, _ in formulas[dish]), 2)
            assumed.setdefault(meal, {})[dish] = {"factor": factor, "range": list(scale)}
            note = f"suất ×{factor:g} theo khoảng giả định {scale[0]:g}–{scale[1]:g}, không có nguồn"
            estimated[dish] = f"{estimated[dish]}; {note}" if dish in estimated else note
    # mọi số của thực đơn (kể cả kcal) chỉ là ước tính khi có công thức, giá trị thay thế hoặc cận
    is_estimate = bool(estimated) or any(ingredients[c].get("proxied") for c, g in lines if g) \
        or any(m["bounded"] for m in macros.values())
    status = "dat_nang_luong"
    if all(m["state"] == "dat" for m in macros.values()):
        status = "dat_uoc_tinh" if is_estimate else "dat"
    return {**({"portion_assumed": assumed} if assumed else {}),
            "sodium": _sodium(menu, ingredients), "portion_check": _portion_check(menu, formulas),
            "status": status, "estimated": is_estimate, "estimated_recipes": estimated,
            "kcal": n["energy_kcal"], "target_kcal": plan.target_kcal, "meals": meals, "macros": macros}


def plan_day(profile: Profile, avoid_dishes=(), avoid_codes=(), avoid_groups=(), week_counts=None,
             strict_macros=False, use_usda_proxies=False, use_usda_dishes=False, use_vdd_bounds=False, _diagnose=True,
             _deadline=None, week_dishes=None, portion_scale=None, _scale=None, use_trial_foods=False, use_nut_main=False,
             use_e001=False, use_e002=False, use_pscost_day=False, _loaded_data=None,
             item_scores=None, preference_lambda=0.0):
    """Thực đơn một ngày cho hồ sơ.

    week_counts: nhóm -> số bữa đã ăn trong tuần (cho chế độ có giới hạn tuần).
    week_dishes: mã món -> số lần đã ăn trong tuần; món đã đủ DISH_WEEKLY_MAX lần bị loại.
    strict_macros: bắt buộc đủ số liệu và cả ba macro trong ±10%.
    use_trial_foods: thêm món đơn VDD với khẩu phần giả định (TRIAL_FOODS), THỬ NGHIỆM, mặc định tắt; món được
    chọn nằm trong "estimated_recipes" nên kết quả đạt là "dat_uoc_tinh".
    use_e002: thêm riêng công thức thử nghiệm NVC1.08 đúng sáu nguyên liệu; mặc định tắt.
    item_scores/preference_lambda: điểm món tùy chọn [0,1] và lambda hữu hạn trong [0, 1000]; thiếu điểm=0,
    mục tiêu trừ lambda * sum(score * y). lambda mặc định 0 giữ nguyên mục tiêu cũ; chỉ plan_day nhận điểm.
    use_nut_main: thử nghiệm riêng, mặc định tắt, chỉ dùng cùng use_trial_foods; cho hạt (NUT_DISHES) ăn ở bữa
    trưa, tối. Chưa đủ căn cứ, không tính cho nghiệm thu.
    status: "dat" (mọi mục tiêu kiểm chứng được), "dat_nang_luong" (đạt ràng buộc cứng nhưng có macro
    lệch hoặc không kiểm chứng được), "khong_kha_thi" (bộ giải chứng minh được), "khong_xac_dinh" (hết
    TIME_BUDGET_S hoặc bộ giải lỗi, chưa kết luận được),
    "dat_uoc_tinh" (như "dat" nhưng có macro dựa trên giá trị thay thế, hoặc có món trong
    "estimated_recipes": công thức ghép nguyên liệu hay khẩu phần ước tính).
    optimality (khi có thực đơn): "toi_uu_trong_dung_sai" (bộ giải báo OPTIMAL với SOLVER_PARAMS);
    "chua_chung_minh" (nghiệm khả thi, bộ giải dừng trước hạn đo ở đây: do stallnodes hoặc đồng hồ riêng của
    SCIP, không phân biệt được); "het_gio" (nghiệm khả thi khi đã hết hạn). Hai loại sau thỏa ràng buộc cứng
    nhưng có thể khác giữa các máy. Ngay loại đầu cũng không bảo đảm tái lập. Hết giờ mà không có nghiệm là
    status "khong_xac_dinh". sodium: luôn không tính được. portion_check: cảnh báo suất lớn, không phải đánh giá
    dinh dưỡng.
    portion_scale: (min, max) hệ số nhân cả món, THỬ NGHIỆM, mặc định tắt. Suất gốc được thử trước; chỉ khi
    không đạt đủ macro mới thử hệ số. Món bị chỉnh nằm trong "portion_assumed" và kết quả là ước tính.
    Ràng buộc calo, macro, chế độ ăn, dữ liệu bị chặn không đổi. "portion_trial": kết cục lượt thử khi
    không cứu được (khong_xac_dinh nghĩa là chưa kết luận, không phải không khả thi).
    use_usda_proxies: điền ô VDD trống bằng data/usda_proxies.csv; kết quả chỉ là ước tính.
    use_usda_dishes: thêm món từ công thức USDA FNDDS; kết quả chỉ là ước tính.
    use_vdd_bounds: ô macro trống được chặn trên bằng cân bằng khối lượng (add_bounds); macro chỉ đạt
    khi đạt với mọi giá trị trong cận. Kết quả chỉ là ước tính.
    """
    deadline = time.monotonic() + TIME_BUDGET_S if _deadline is None else _deadline
    profile.validate()
    try:
        finite_lambda = (math.isfinite(float(preference_lambda))
                         if not isinstance(preference_lambda, bool) else False)
    except (OverflowError, TypeError, ValueError):
        finite_lambda = False
    if (isinstance(preference_lambda, bool) or not isinstance(preference_lambda, (int, float))
            or not finite_lambda or not 0 <= preference_lambda <= 1000):
        raise ValueError("preference_lambda must be finite and in [0, 1000]")
    if item_scores is not None:
        if not isinstance(item_scores, Mapping):
            raise ValueError("item_scores must be a mapping of dish ID to score in [0, 1]")
        for dish, score in item_scores.items():
            try:
                finite_score = (math.isfinite(float(score))
                                if not isinstance(score, bool) else False)
            except (OverflowError, TypeError, ValueError):
                finite_score = False
            if (not isinstance(dish, str) or isinstance(score, bool)
                    or not isinstance(score, (int, float)) or not finite_score
                    or not 0 <= score <= 1):
                raise ValueError("item_scores values must be finite numbers in [0, 1]")
    if use_nut_main and not use_trial_foods:
        raise ValueError("use_nut_main chỉ dùng cùng use_trial_foods")
    if _loaded_data is None:
        _loaded_data = load_data(use_usda_proxies, use_usda_dishes, use_vdd_bounds, use_trial_foods,
                                 use_nut_main, use_e001, use_e002)
    if portion_scale is not None:
        low, high = portion_scale
        if not PORTION_LIMITS[0] <= low <= 1 <= high <= PORTION_LIMITS[1]:
            raise ValueError(f"khoảng hệ số phải chứa 1 và nằm trong {PORTION_LIMITS}: {portion_scale}")
        same = dict(avoid_dishes=avoid_dishes, avoid_codes=avoid_codes, avoid_groups=avoid_groups,
                    week_counts=week_counts, week_dishes=week_dishes, use_usda_proxies=use_usda_proxies,
                    use_usda_dishes=use_usda_dishes, use_vdd_bounds=use_vdd_bounds, use_trial_foods=use_trial_foods,
                    use_nut_main=use_nut_main, use_e001=use_e001, use_e002=use_e002, use_pscost_day=use_pscost_day,
                    _loaded_data=_loaded_data, item_scores=item_scores,
                    preference_lambda=preference_lambda)
        for scale, share in ((None, 0.5), (tuple(portion_scale), 0.75)):  # suất gốc trước, rồi mới đến giả định
            trial = plan_day(profile, strict_macros=True, _diagnose=False, _scale=scale,
                             _deadline=deadline - TIME_BUDGET_S * (1 - share), **same)
            if trial["status"] in ("dat", "dat_uoc_tinh"):
                return trial
            if scale is None:
                base = trial
        # lượt cuối trùng hệt lượt suất gốc khi strict và không chẩn đoán; chỉ dùng lại chứng minh, không dùng lại timeout
        if strict_macros and not _diagnose and base["status"] == "khong_kha_thi":
            return base | {"portion_trial": trial["status"]}
        result = plan_day(profile, strict_macros=strict_macros, _diagnose=_diagnose, _deadline=deadline, **same)
        return result | {"portion_trial": trial["status"]}
    for history in (week_counts or {}, week_dishes or {}):  # số âm sẽ âm thầm nới giới hạn tuần
        if not all(type(n) is int and n >= 0 for n in history.values()):
            raise ValueError(f"lịch sử tuần phải là số nguyên không âm: {history}")
    ingredients, formulas, catalog = (_loaded_data if _loaded_data is not None else
                                      load_data(use_usda_proxies, use_usda_dishes, use_vdd_bounds, use_trial_foods,
                                                use_nut_main, use_e001, use_e002))
    if item_scores is not None:
        unknown_scores = set(item_scores) - set(catalog)
        if unknown_scores:
            raise ValueError(f"item_scores contains unknown dish IDs: {sorted(unknown_scores)}")
    week_counts = week_counts or {}
    week_dishes = _canonical_dish_counts(week_dishes)
    avoid_dishes, avoid_codes, avoid_groups = set(avoid_dishes), set(avoid_codes), set(avoid_groups)
    unknown = sorted(((avoid_dishes | set(week_dishes)) - set(catalog)) | (avoid_codes - set(ingredients))
                     | (avoid_groups - GROUPS) | (set(week_counts) - GROUPS))
    if unknown:  # gõ sai mã mà bỏ qua thì người dùng vẫn bị gợi ý món cần tránh
        raise ValueError(f"mã món, nguyên liệu hoặc nhóm không tồn tại: {unknown}")
    unresolved = False
    if not strict_macros:  # mục tiêu mềm có thể bỏ lỡ nghiệm đạt cả ba macro, nên tìm nghiệm đó trước
        result = plan_day(profile, avoid_dishes, avoid_codes, avoid_groups, week_counts, True, use_usda_proxies,
                          use_usda_dishes, use_vdd_bounds, _diagnose=False,  # chỉ cần biết đạt hay không
                          _deadline=(time.monotonic() + deadline) / 2,  # chừa nửa còn lại cho lượt chính
                          week_dishes=week_dishes, use_trial_foods=use_trial_foods, use_nut_main=use_nut_main,
                          use_e001=use_e001, use_e002=use_e002, use_pscost_day=use_pscost_day,
                          item_scores=item_scores, preference_lambda=preference_lambda,
                          _loaded_data=_loaded_data)
        if result["status"] in ("dat", "dat_uoc_tinh"):
            return result
        unresolved = result["status"] == "khong_xac_dinh"
    try:
        plan = plan_energy(profile)
    except ValueError as e:
        return {"status": "khong_kha_thi", "reasons": [str(e)], "excluded": {}}

    diet = profile.diet
    need = set(MACROS) if strict_macros else set()
    if DIETS[diet].carb_share is not None:
        need.add("carb_g")
    usable, excluded = _candidates(diet, formulas, ingredients, blocked_codes(), avoid_dishes,
                                   avoid_codes, avoid_groups, need)
    for dish, times in week_dishes.items():
        if times >= DISH_WEEKLY_MAX and catalog[dish]["nhom"] not in REPEATABLE_GROUPS and usable.pop(dish, None) is not None:
            excluded[dish] = f"đã ăn {times} lần trong tuần (tối đa {DISH_WEEKLY_MAX})"
    week_left = {g: max(limit - week_counts.get(g, 0), 0) for g, limit in DIETS[diet].weekly_limits.items()}
    meals = list(plan.meals)
    args = (plan, profile.sex, diet, meals, usable, formulas, ingredients, catalog, week_left, strict_macros)

    info = {}
    solver_params = SOLVER_PARAMS + "branching/pscost/priority = 1000000\n" if use_pscost_day else None
    status, menu = _solve(*args, drop=(), deadline=deadline, scale=_scale, info=info,
                          solver_params=solver_params, item_scores=item_scores,
                          preference_lambda=preference_lambda)
    truncated = time.monotonic() >= deadline
    if status == "ok":
        result = _report(plan, profile.sex, diet, menu, ingredients, formulas, _scale)
        if strict_macros and result["status"] not in ("dat", "dat_uoc_tinh"):
            raise RuntimeError("lời giải vi phạm macro ở chế độ strict")
        if unresolved:  # macro lệch ở đây không chứng minh là không đạt được
            result["strict_unresolved"] = True
        result["optimality"] = ("toi_uu_trong_dung_sai" if info.get("proven")
                                else "het_gio" if truncated else "chua_chung_minh")
        return result | {"excluded": excluded}

    reasons = []
    if not _diagnose:
        pass
    elif status == "khong_xac_dinh":
        reasons.append("bộ giải hết ngân sách thời gian hoặc lỗi, chưa kết luận được khả thi hay không")
    else:
        slots = Counter(m.split("_")[0] for m in meals)
        for kind in slots:
            count = sum(kind in catalog[d]["bua"].split(";") for d in usable)
            if count < DISHES_PER_MEAL[kind][0]:
                reasons.append(f"bữa {kind}: còn {count} món hợp lệ, cần ít nhất {DISHES_PER_MEAL[kind][0]}")
        if not reasons:
            # day_kcal để cuối: bỏ nó ra mô hình khó nhất (đo được >7 s), chạy trước thì các lượt sau hết giờ
            names = {"meal_kcal": "năng lượng từng bữa", "repeat": "không lặp món trong ngày",
                     "weekly": "giới hạn tuần", "carb": "giới hạn tinh bột", "macros": "macro ±10%",
                     "day_kcal": "năng lượng cả ngày"}
            tried = {key: _solve(*args, drop=(key,), deadline=deadline, solver_params=solver_params)[0] for key in names}
            reasons = [f"xung đột có liên quan đến: {names[key]}" for key, got in tried.items() if got == "ok"]
            open_ = [names[key] for key, got in tried.items() if got == "khong_xac_dinh"]
            if open_:
                reasons.append("chẩn đoán chưa xong trong ngân sách thời gian, chưa kết luận được khi bỏ: "
                               + ", ".join(open_))
        reasons = reasons or ["nhiều ràng buộc cùng xung đột với các món còn lại"]
    return {"status": status, "reasons": reasons, "excluded": excluded}


def _meal_groups(result, ingredients, formulas):
    """Số bữa có mỗi nhóm thực phẩm trong một ngày (mỗi nhóm tính một lần mỗi bữa)."""
    counts = Counter()
    for info in result["meals"].values():
        counts.update(set().union(*(dish_groups([line[:2] for line in formulas[d]], ingredients)
                                    for d in info["dishes"])))
    return counts


def _pack(columns, days, eaten, left):
    """Số lần dùng mỗi thực đơn ngày để nhiều ngày nhất mà không quá giới hạn món và nhóm của tuần."""
    eaten = _canonical_dish_counts(eaten)
    s = pywraplp.Solver.CreateSolver("SCIP")
    n = [s.IntVar(0, days, f"n{i}") for i in range(len(columns))]
    s.Add(s.Sum(n) <= days)
    for dish in sorted({d for _, used, _ in columns for d in used}):
        s.Add(s.Sum([n[i] for i, (_, used, _) in enumerate(columns) if dish in used])
              <= DISH_WEEKLY_MAX - eaten.get(dish, 0))
    for group, limit in left.items():
        s.Add(s.Sum([groups[group] * n[i] for i, (_, _, groups) in enumerate(columns)]) <= limit)
    s.Maximize(s.Sum(n))
    s.SetTimeLimit(2000)
    if s.Solve() not in (pywraplp.Solver.OPTIMAL, pywraplp.Solver.FEASIBLE):
        return [0] * len(columns)
    return [round(v.solution_value()) for v in n]


def _week_search(profile, days, counts, eaten, options):
    """Sinh nhiều thực đơn ngày đạt macro rồi chọn tổ hợp cho cả tuần. Trả về (các ngày, thông tin tìm kiếm).

    Mỗi thực đơn ra từ plan_day strict nên giữ mọi ràng buộc ngày; _pack giữ giới hạn tuần. Tìm kiếm có giới hạn
    WEEK_SEARCH_SOLVES lượt và WEEK_SEARCH_BUDGET_S giây: không đạt thêm ngày không chứng minh là không thể.
    stopped: "du_ngay", "het_nhanh" (hết nhánh sinh được), "het_luot", "het_ngan_sach". complete chỉ đúng khi dừng
    do hai lý do đầu và không lượt nào hết giờ.
    """
    eaten = _canonical_dish_counts(eaten)
    ingredients, formulas, catalog = load_data(*(options.get(k, False) for k in DATA_OPTIONS))
    weekly = DIETS[profile.diet].weekly_limits
    left = {g: max(limit - counts.get(g, 0), 0) for g, limit in weekly.items()}
    avoid_dishes, avoid_groups = set(options.get("avoid_dishes", ())), set(options.get("avoid_groups", ()))
    rest = {k: v for k, v in options.items() if k not in ("avoid_dishes", "avoid_groups", "strict_macros")}
    rest["_loaded_data"] = (ingredients, formulas, catalog)
    start = (frozenset(), frozenset())
    queue, seen, columns, use, solves = deque([start]), {start}, [], [], 0
    in_group = {g: {d for d, lines in formulas.items() if g in dish_groups([x[:2] for x in lines], ingredients)}
                for g in weekly}
    in_group.update({g: {d for d, lines in formulas.items()
                         if g in dish_groups([x[:2] for x in lines], ingredients)} for g in avoid_groups})
    infeasible, reused, unknown = set(), 0, 0  # infeasible: tập món bị loại đã CHỨNG MINH không có thực đơn
    deadline = time.monotonic() + WEEK_SEARCH_BUDGET_S
    while (queue and solves < WEEK_SEARCH_SOLVES and sum(use) < days
           and time.monotonic() < deadline):
        dishes, groups = queue.popleft()
        # tránh một nhóm cũng chỉ là tránh các món của nhóm, nên cùng tập món bị loại là cùng một bài toán
        removed = frozenset(avoid_dishes | dishes).union(*(in_group[g] for g in avoid_groups | groups))
        if removed in infeasible:
            reused += 1
            continue
        result = plan_day(profile, week_counts=dict(counts), week_dishes=dict(eaten), strict_macros=True,
                          avoid_dishes=avoid_dishes | dishes, avoid_groups=avoid_groups | groups,
                          _diagnose=False, **rest)
        solves += 1
        if "meals" not in result:
            if result["status"] == "khong_kha_thi" and result.get("portion_trial") != "khong_xac_dinh":
                infeasible.add(removed)
            else:
                unknown += 1
            continue
        used = {d for info in result["meals"].values() for d in info["dishes"]
                if catalog[d]["nhom"] not in REPEATABLE_GROUPS}
        meal_groups = _meal_groups(result, ingredients, formulas)
        columns.append((result, used, meal_groups))
        packed = _pack(columns, days, eaten, left)
        if sum(packed) >= sum(use):  # giữ tổ hợp tốt nhất, kể cả khi _pack bị cắt giờ ở lượt sau
            use = packed
        # thử trước: bỏ các món mà tổ hợp hiện tại đã dùng hết lượt; rồi bỏ cả thực đơn, từng nhóm, từng món
        spent = Counter()
        for (_, other, _), n in zip(columns, use):
            spent.update({d: n for d in other})
        full = {d for d, n in spent.items() if n + eaten.get(d, 0) >= DISH_WEEKLY_MAX}
        first = (frozenset(full), frozenset())
        if full and first not in seen:
            seen.add(first)
            queue.appendleft(first)
        for child in ([(dishes | used, groups)] + [(dishes, groups | {g}) for g in weekly if meal_groups[g]]
                      + [(dishes | {d}, groups) for d in sorted(used)]):
            if child not in seen:
                seen.add(child)
                queue.append(child)
    chosen = [(columns[i][0], n) for i, n in enumerate(use) if n]
    # xen kẽ để thực đơn giống nhau không nằm liền ngày
    stopped = ("du_ngay" if sum(use) >= days else "het_nhanh" if not queue
               else "het_luot" if solves >= WEEK_SEARCH_SOLVES else "het_ngan_sach")
    info = {"solves": solves, "reused_infeasible": reused, "unknown_solves": unknown, "stopped": stopped,
            "complete": stopped in ("du_ngay", "het_nhanh") and not unknown}
    return [copy.deepcopy(r) for k in range(days) for r, n in chosen if k < n], info


def plan_week(profile: Profile, days=7, week_counts=None, week_dishes=None, week_search=False, **options):
    """Lập lần lượt từng ngày trong một tuần, cộng lịch sử món và nhóm thực phẩm sang ngày sau.

    days: số ngày còn lại của tuần (1-7). week_counts, week_dishes: phần đã ăn trước đó, như plan_day.
    options: các tham số còn lại của plan_day (avoid_*, strict_macros, use_*, portion_scale).
    Tham lam, không tối ưu cả tuần: một ngày không có thực đơn **không** chứng minh cả tuần không khả thi,
    và không có ràng buộc nào được nới. Ngày đó không cộng gì vào lịch sử. Mỗi ngày có ngân sách riêng.
    status: "du_ngay" (ngày nào cũng có thực đơn, chưa chắc đạt macro) hoặc "thieu_ngay".
    week_search: mặc định tắt. Khi bật và tham lam đạt thiếu ngày (nhưng ít nhất một), tìm tổ hợp nhiều ngày đạt
    hơn bằng _week_search; chỉ thay kết quả khi tăng met_days. Đã tìm thì có "week_search" (greedy_met_days,
    improved, solves, reused_infeasible, unknown_solves, stopped, complete). Chậm hơn, thực đơn các ngày có thể
    giống nhau (tham lam cũng vậy). Do ngân sách tính theo giây, máy chậm có thể ra ít ngày đạt hơn.
    Trả về days (kết quả plan_day từng ngày), met_days (số ngày đạt cả calo và ba macro), infeasible_days,
    unknown_days (số thứ tự ngày, từ 1) và week_counts, week_dishes đã cộng để lập tiếp.
    """
    if options.get("use_pscost_day"):
        raise ValueError("use_pscost_day chỉ dành cho lời gọi plan_day độc lập")
    if options.get("item_scores") is not None or options.get("preference_lambda", 0) != 0:
        raise ValueError("item preference scoring chỉ áp dụng cho plan_day độc lập")
    if days not in range(1, 8):
        raise ValueError("số ngày phải từ 1 đến 7")
    counts, eaten = Counter(week_counts or {}), _canonical_dish_counts(week_dishes)
    ingredients, formulas, catalog = load_data(*(options.get(k, False) for k in DATA_OPTIONS))
    def add(result, counts, eaten):
        if "meals" in result:
            eaten.update(d for info in result["meals"].values() for d in info["dishes"])
            counts.update(_meal_groups(result, ingredients, formulas))

    def fill(rows, counts, eaten):
        while len(rows) < days:
            # ngày đã chứng minh không khả thi không cộng gì vào lịch sử, nên ngày sau là đúng bài toán đó
            if (rows and rows[-1]["status"] == "khong_kha_thi"
                    and rows[-1].get("portion_trial") != "khong_xac_dinh"):
                result = copy.deepcopy(rows[-1])
            else:  # khong_xac_dinh (hết giờ) thì vẫn thử lại
                result = plan_day(profile, week_counts=dict(counts), week_dishes=dict(eaten), **options)
            rows.append(result)
            add(result, counts, eaten)

    results = []
    fill(results, counts, eaten)
    met = lambda rows: sum(r["status"] in ("dat", "dat_uoc_tinh") for r in rows)
    note = {}
    if week_search and 0 < met(results) < days:
        history = Counter(week_counts or {}), _canonical_dish_counts(week_dishes)
        found, info = _week_search(profile, days, *history, options)
        new_counts, new_eaten = history
        for result in found:  # excluded của thực đơn tìm được gồm cả món bỏ tạm khi tìm, không phải của người dùng
            result["excluded"] = dict(results[0]["excluded"])
            add(result, new_counts, new_eaten)
        if found:  # không tìm được gì thì khỏi lập lại đúng tuần tham lam
            fill(found, new_counts, new_eaten)  # ngày còn lại lập như tham lam, trên lịch sử đã gồm các ngày tìm được
        note = {"week_search": {"greedy_met_days": met(results), "improved": met(found) > met(results), **info}}
        if met(found) > met(results):
            results, counts, eaten = found, new_counts, new_eaten
    return {
        **note,
        "status": "du_ngay" if all("meals" in r for r in results) else "thieu_ngay",
        "days": results,
        "met_days": met(results),
        "infeasible_days": [i for i, r in enumerate(results, 1) if r["status"] == "khong_kha_thi"],
        "unknown_days": [i for i, r in enumerate(results, 1) if r["status"] == "khong_xac_dinh"],
        "week_counts": dict(counts), "week_dishes": dict(eaten),
    }


def _print_day(result, ing, cat):
    print("Trạng thái:", result["status"], *result.get("reasons", []), sep=" ")
    for meal, info in result.get("meals", {}).items():
        print(f"\n{meal}: {info['kcal']:.0f} / {info['target_kcal']:.0f} kcal")
        for dish, grams in info["dishes"].items():
            note = result["estimated_recipes"].get(dish)
            print(f"  {cat[dish]['ten_mon']}: " + ", ".join(f"{ing[c]['name']} {g} g" for c, g in grams.items() if g)
                  + (f"  [ước tính: {note}]" if note else ""))
    if "meals" not in result:
        return
    label = " (ƯỚC TÍNH, chưa xác minh)" if result["estimated"] else ""
    print(f"\nCả ngày: {result['kcal']:.0f} / {result['target_kcal']:.0f} kcal{label}")
    for k, m in result["macros"].items():
        value = f"≥{m['known_min']:.0f}" if m["value"] is None else f"{m['value']:.0f}"
        note = f" (ước tính USDA: {', '.join(m['proxied'])})" if m["proxied"] else ""
        if m["bounded"] and m["max"] is not None:
            value = f"{m['known_min']:.0f}–{m['max']:.0f}"
            note += f" (ô trống được chặn trên: {', '.join(m['bounded'])})"
        print(f"  {k}: {value} / {m['target']:.0f} g -> {m['state']}{note}")
    print("Số tính từ bảng thành phần thực phẩm, chưa được xác minh dinh dưỡng.")
    salty = result["sodium"]["salty_ingredients"]
    print("Natri: KHÔNG TÍNH ĐƯỢC (bảng đang dùng không có số liệu)"
          + (f"; có gia vị mặn: {', '.join(salty)}" if salty else "; món vẫn có thể được nêm muối khi nấu"))
    check = result["portion_check"]
    print(f"Tổng khối lượng món: {check['food_grams']} g")
    for x in check["large"]:
        print(f"  CẢNH BÁO suất lớn: {cat[x['dish']]['ten_mon']} {x['grams']} g (mặc định {x['default_grams']} g)")
    if result["optimality"] != "toi_uu_trong_dung_sai":
        print("Nghiệm thỏa ràng buộc nhưng chưa được chứng minh tối ưu"
              + (" (hết giờ)" if result["optimality"] == "het_gio" else "") + "; chạy lại có thể ra thực đơn khác.")
    if result.get("strict_unresolved"):
        print("Hết ngân sách trước khi kết luận được có thực đơn đạt cả ba macro hay không.")


if __name__ == "__main__":
    args = sys.argv[1:]
    ing, _, cat = load_data("--usda" in args, "--dishes" in args, "--bounds" in args, "--mon-thu" in args,
                          "--hat-bua-chinh" in args, "--e001" in args, "--e002" in args)
    demo = Profile(sex="nu", age=22, weight_kg=55, height_cm=160, activity="nhe", goal="giam_can")
    options = {"strict_macros": "--strict" in args, "use_usda_proxies": "--usda" in args,
               "use_usda_dishes": "--dishes" in args, "use_vdd_bounds": "--bounds" in args,
               "portion_scale": parse_portions(args), "use_trial_foods": "--mon-thu" in args,
               "use_nut_main": "--hat-bua-chinh" in args, "use_e001": "--e001" in args,
               "use_e002": "--e002" in args}
    if "--week" not in args:
        _print_day(plan_day(demo, **options), ing, cat)
    else:
        week = plan_week(demo, week_search="--week-search" in args, **options)
        for i, result in enumerate(week["days"], 1):
            print(f"\n===== Ngày {i} =====")
            _print_day(result, ing, cat)
        print(f"\nTuần: {week['status']}; đạt cả calo và ba macro {week['met_days']}/7 ngày"
              f"; không khả thi: {week['infeasible_days']}; chưa kết luận: {week['unknown_days']}")
        if not week.get("week_search", {}).get("complete", True):
            print(f"Tìm tổ hợp tuần CHƯA XONG ({week['week_search']['stopped']}); đang giữ phương án tốt nhất đã thấy.")
        if week["status"] == "thieu_ngay":
            print("Lập lần lượt từng ngày: ngày thiếu thực đơn không chứng minh cả tuần không khả thi.")
