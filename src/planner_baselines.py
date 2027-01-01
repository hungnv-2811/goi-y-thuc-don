"""Phương pháp đối chứng cho M3: chọn món ngẫu nhiên rồi co giãn khẩu phần, và thuật toán di truyền (GA).

Hai phương pháp dùng chung tập món ứng viên, cấu trúc bữa và hàm mục tiêu với MILP (planner.py)
để so sánh công bằng. Định lượng: mỗi món có hệ số nhân f, gam từng dòng = clip(f x mặc định, min, max).
"""
import random
import time

from diets import DIETS
from dish_nutrition import FIELDS
from planner import BASE, MEAL_KIND, MEAL_PENALTY, MEAL_TOL, PREF_WEIGHT, STAPLE, WEIGHTS, CARB_CAP_PENALTY, DayPlan

DUP_PENALTY = 1.0


def _pool_by_kind(cat, diet, exclude):
    pool = cat.candidates(diet, exclude)
    return {k: [d for d in pool if k in d.meals] for k in ("sang", "trua", "toi", "phu")}


def sample_meal(kind, pools, rng):
    """Một tổ hợp món hợp cấu trúc bữa Việt (cùng quy tắc với MILP)."""
    cands = pools[kind]
    if kind == "phu":
        return [rng.choice(cands)]
    pick = lambda nhom: [d for d in cands if d.nhom == nhom]  # noqa: E731
    base = [d for d in cands if d.nhom in BASE]
    man, rau, canh, uong = pick("mon_man"), pick("mon_rau"), pick("canh"), pick("do_uong")
    meal = []
    if base:
        b = rng.choice(base)
        meal.append(b)
        if b.nhom == STAPLE:
            if kind == "sang":
                if man and rng.random() < 0.6:
                    meal.append(rng.choice(man))
            else:
                meal += rng.sample(man, min(len(man), rng.choice((1, 2))))
                meal += _veg(rau, canh, rng)
    else:
        meal += rng.sample(man, min(len(man), rng.choice((1, 2))))
        if kind != "sang":
            meal += _veg(rau, canh, rng)
    if kind == "sang" and uong and rng.random() < 0.3:
        meal.append(rng.choice(uong))
    return meal


def _veg(rau, canh, rng):
    options = [o for o in ([rng.choice(rau)] if rau else None, [rng.choice(canh)] if canh else None,
                           [rng.choice(rau), rng.choice(canh)] if rau and canh else None) if o]
    return rng.choice(options) if options else []


def _grams(dish, f):
    return [min(max(ln.default * f, ln.lo), ln.hi) for ln in dish.lines]


def _evaluate(cat, ind, targets, m_target, diet, scores):
    """ind: {bữa: [(Dish, hệ số)]} -> (giá trị mục tiêu, tổng dinh dưỡng)."""
    tot = dict.fromkeys(FIELDS, 0.0)
    obj, seen = 0.0, []
    for m, items in ind.items():
        kcal_m = 0.0
        for d, f in items:
            for ln, g in zip(d.lines, _grams(d, f)):
                for k in FIELDS:
                    v = cat.per_gram(ln.code, k) * g
                    tot[k] += v
                    if k == "energy_kcal":
                        kcal_m += v
            obj -= PREF_WEIGHT * (scores.get(d.code, 0.5) - 0.5)
            if d.nhom != STAPLE:
                seen.append(d.code)
        over = abs(kcal_m - m_target[m]) - MEAL_TOL * m_target[m]
        obj += MEAL_PENALTY * max(over, 0) / m_target[m]
    for k in FIELDS:
        obj += WEIGHTS[k] * abs(tot[k] - targets[k]) / max(targets[k], 1)
    cap = DIETS[diet].carb_cap_g
    if cap is not None and tot["carb_g"] > cap:
        obj += CARB_CAP_PENALTY * (tot["carb_g"] - cap) / cap
    obj += DUP_PENALTY * (len(seen) - len(set(seen)))
    return obj, tot


def _to_plan(cat, ind, targets, meal_targets, seconds, status):
    meals = {m: [cat.portion(d.code, grams=_grams(d, f)) for d, f in items] for m, items in ind.items()}
    return DayPlan(meals, dict(targets), dict(meal_targets), status, seconds)


def random_scaled(cat, targets, meal_targets, diet="can_bang", exclude=(), seed=0):
    """Chọn món ngẫu nhiên theo cấu trúc bữa, rồi nhân khẩu phần cả bữa cho khớp calo bữa."""
    t0, rng = time.perf_counter(), random.Random(seed)
    pools = _pool_by_kind(cat, diet, exclude)
    ind = {}
    for m, tm in meal_targets.items():
        meal = sample_meal(MEAL_KIND[m], pools, rng)
        kcal = sum(cat.per_gram(ln.code, "energy_kcal") * ln.default for d in meal for ln in d.lines)
        f = min(max(tm / kcal, 0.5), 1.5) if kcal else 1.0
        ind[m] = [(d, f) for d in meal]
    return _to_plan(cat, ind, targets, meal_targets, time.perf_counter() - t0, "RANDOM")


def genetic(cat, targets, meal_targets, diet="can_bang", exclude=(), scores=None, seed=0,
            pop_size=60, generations=150, p_meal=0.15, p_factor=0.3):
    t0, rng, scores = time.perf_counter(), random.Random(seed), scores or {}
    pools = _pool_by_kind(cat, diet, exclude)
    meals = list(meal_targets)

    def new_meal(m):
        return [(d, rng.uniform(0.7, 1.3)) for d in sample_meal(MEAL_KIND[m], pools, rng)]

    def fitness(ind):
        return _evaluate(cat, ind, targets, meal_targets, diet, scores)[0]

    pop = [{m: new_meal(m) for m in meals} for _ in range(pop_size)]
    fit = [fitness(i) for i in pop]
    for _ in range(generations):
        order = sorted(range(pop_size), key=fit.__getitem__)
        nxt = [pop[order[0]], pop[order[1]]]                      # giữ 2 cá thể tốt nhất
        while len(nxt) < pop_size:
            a, b = (min(rng.sample(range(pop_size), 3), key=fit.__getitem__) for _ in range(2))
            child = {m: list(pop[a][m] if rng.random() < 0.5 else pop[b][m]) for m in meals}
            for m in meals:
                if rng.random() < p_meal:
                    child[m] = new_meal(m)
                else:
                    child[m] = [(d, min(max(f + rng.gauss(0, 0.1), 0.5), 1.5)) if rng.random() < p_factor else (d, f)
                                for d, f in child[m]]
            nxt.append(child)
        pop, fit = nxt, [fitness(i) for i in nxt]
    best = min(range(pop_size), key=fit.__getitem__)
    return _to_plan(cat, pop[best], targets, meal_targets, time.perf_counter() - t0, "GA")
