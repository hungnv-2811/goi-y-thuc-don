"""Thực nghiệm M3: MILP so với GA và chọn ngẫu nhiên + co giãn khẩu phần.

- 200 hồ sơ ngẫu nhiên (20 hồ sơ cho mỗi chế độ ăn, 2–6 bữa): tỉ lệ thực đơn đạt (kcal ±5%, mỗi macro ±10%),
  độ lệch trung bình, thời gian giải.
- Ablation: thưởng dùng đồ có sẵn (bật/tắt), trọng số sở thích (0 / mặc định / cao).
- Thực đơn tuần cho 30 hồ sơ: số món khác nhau, số lần lặp tối đa, giới hạn nhóm theo tuần.
Kết quả: results/m3_planner.json
"""
import json
import random
import statistics
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
import planner  # noqa: E402
from diets import DIETS  # noqa: E402
from planner import Catalog, menu_lines, plan_week, solve_day, targets_from_plan  # noqa: E402
from planner_baselines import genetic, random_scaled  # noqa: E402
from shopping import pantry_coverage, shopping_list  # noqa: E402
from tdee import ACTIVITY_FACTORS, GOAL_ADJUSTMENT, Profile, plan_energy  # noqa: E402

OUT = ROOT / "results" / "m3_planner.json"
MACROS = ("protein_g", "fat_g", "carb_g")
PANTRY_POOL = {"1004": 2000, "9012": 600, "3025": 400, "7018": 500, "4016": 500, "4005": 300, "7013": 500,
               "8024": 500, "4083": 500, "6010": 1000, "1020": 600, "4010": 500, "7003": 400, "5007": 500}


def random_profiles(n, seed=0):
    rng, out, diets = random.Random(seed), [], list(DIETS)
    while len(out) < n:
        sex = rng.choice(["nam", "nu"])
        h = rng.uniform(155, 185) if sex == "nam" else rng.uniform(148, 172)
        w = rng.uniform(18.5, 30) * (h / 100) ** 2
        p = Profile(sex, rng.randint(18, 60), round(w, 1), round(h), rng.choice(list(ACTIVITY_FACTORS)),
                    rng.choice(list(GOAL_ADJUSTMENT)), diet=diets[len(out) % len(diets)], meals=rng.randint(2, 6))
        try:
            out.append((p, plan_energy(p)))
        except ValueError:
            continue
    return out


def summarize(plans):
    dev = lambda k: [abs(p.deviation(k)) * 100 for p in plans]  # noqa: E731
    secs = sorted(p.seconds for p in plans)
    meal_ok = [abs(sum(x.nutrients["energy_kcal"] for x in ps) / p.meal_targets[m] - 1) <= 0.10
               for p in plans for m, ps in p.meals.items()]
    return {
        "n": len(plans),
        "dat_ca_kcal_va_macro_%": round(100 * statistics.mean(p.ok() for p in plans), 1),
        "kcal_trong_5%_%": round(100 * statistics.mean(abs(p.deviation("energy_kcal")) <= 0.05 for p in plans), 1),
        "bua_trong_10%_%": round(100 * statistics.mean(meal_ok), 1),
        "lech_tb_kcal_%": round(statistics.mean(dev("energy_kcal")), 2),
        **{f"lech_tb_{k.split('_')[0]}_%": round(statistics.mean(dev(k)), 2) for k in MACROS},
        "thoi_gian_tb_s": round(statistics.mean(secs), 3),
        "thoi_gian_p95_s": round(secs[int(0.95 * (len(secs) - 1))], 3),
        "thoi_gian_max_s": round(secs[-1], 3),
    }


def main():
    cat = Catalog()
    profiles = random_profiles(200)
    res = {"profiles": len(profiles)}
    methods = {"MILP (HiGHS)": lambda t, m, p, s: solve_day(cat, t, m, diet=p.diet, seed=s),
               "GA": lambda t, m, p, s: genetic(cat, t, m, diet=p.diet, seed=s),
               "Ngẫu nhiên + co giãn": lambda t, m, p, s: random_scaled(cat, t, m, diet=p.diet, seed=s)}
    by_method, by_diet = {}, defaultdict(list)
    for name, f in methods.items():
        plans = []
        for s, (p, e) in enumerate(profiles):
            t, m = targets_from_plan(e)
            plan = f(t, m, p, s)
            plans.append(plan)
            if name.startswith("MILP"):
                by_diet[p.diet].append(plan)
        by_method[name] = summarize(plans)
        print(name, by_method[name])
    res["so_sanh_phuong_phap"] = by_method
    res["milp_theo_che_do_an"] = {DIETS[d].name: summarize(ps) for d, ps in by_diet.items()}
    res["milp_so_lan_noi_rang_buoc"] = sum(bool(p.relaxed) for ps in by_diet.values() for p in ps)

    # ---- ablation: đồ có sẵn ----
    rng = random.Random(1)
    pantry_rows = []
    for flag in (True, False):
        old = planner.PANTRY_WEIGHT
        planner.PANTRY_WEIGHT = old if flag else 0.0
        cov, oks = [], []
        for s, (p, e) in enumerate(profiles[:100]):
            r = random.Random(s)
            pantry = {c: PANTRY_POOL[c] for c in r.sample(sorted(PANTRY_POOL), 5)}
            t, m = targets_from_plan(e)
            plan = solve_day(cat, t, m, diet=p.diet, pantry=pantry, seed=s)
            cov.append(pantry_coverage(shopping_list(menu_lines(plan), cat.ing, pantry)))
            oks.append(plan.ok())
        planner.PANTRY_WEIGHT = old
        pantry_rows.append({"thuong_do_co_san": flag, "ti_le_khoi_luong_lay_tu_do_co_san_%": round(100 * statistics.mean(cov), 1),
                            "dat_%": round(100 * statistics.mean(oks), 1)})
    res["ablation_do_co_san"] = pantry_rows
    print(pantry_rows)

    # ---- ablation: trọng số sở thích ----
    pref_rows = []
    for w in (0.0, planner.PREF_WEIGHT, 0.10, 0.30):
        old = planner.PREF_WEIGHT
        planner.PREF_WEIGHT = w
        mean_scores, oks = [], []
        for s, (p, e) in enumerate(profiles[:100]):
            r = random.Random(100 + s)
            scores = {c: r.random() for c in cat.dishes}
            t, m = targets_from_plan(e)
            plan = solve_day(cat, t, m, diet=p.diet, scores=scores, seed=s)
            chosen = [scores[c] for c in plan.dishes() if cat.dishes[c].nhom != planner.STAPLE]
            mean_scores.append(statistics.mean(chosen) if chosen else 0.5)
            oks.append(plan.ok())
        planner.PREF_WEIGHT = old
        pref_rows.append({"trong_so_so_thich": w, "diem_so_thich_tb_mon_duoc_chon": round(statistics.mean(mean_scores), 3),
                          "dat_%": round(100 * statistics.mean(oks), 1)})
    res["ablation_so_thich"] = pref_rows
    print(pref_rows)

    # ---- thực đơn tuần ----
    week_rows = []
    for s, (p, e) in enumerate(profiles[:30]):
        t, m = targets_from_plan(e)
        week = plan_week(cat, t, m, diet=p.diet, seed=1000 * s)
        counts = Counter(c for d in week for c in d.dishes() if cat.dishes[c].nhom != planner.STAPLE)
        groups_ok = all(
            sum(any(g in cat.dishes[x.dish].groups for x in ps) for d in week for ps in d.meals.values()) <= lim
            for g, lim in DIETS[p.diet].weekly_limits.items())
        week_rows.append({"distinct": len(counts), "max_repeat": max(counts.values()), "groups_ok": groups_ok,
                          "days_ok": sum(d.ok() for d in week), "seconds": sum(d.seconds for d in week),
                          "relaxed_days": sum(bool(d.relaxed) for d in week)})
    res["thuc_don_tuan"] = {
        "so_ho_so": len(week_rows),
        "so_mon_khac_nhau_tb": round(statistics.mean(r["distinct"] for r in week_rows), 1),
        "lap_toi_da_2_lan_%": round(100 * statistics.mean(r["max_repeat"] <= 2 for r in week_rows), 1),
        "dung_gioi_han_nhom_%": round(100 * statistics.mean(r["groups_ok"] for r in week_rows), 1),
        "ngay_dat_%": round(100 * sum(r["days_ok"] for r in week_rows) / (7 * len(week_rows)), 1),
        "ngay_phai_noi_rang_buoc": sum(r["relaxed_days"] for r in week_rows),
        "thoi_gian_tb_moi_tuan_s": round(statistics.mean(r["seconds"] for r in week_rows), 2),
    }
    print(res["thuc_don_tuan"])
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"-> {OUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
