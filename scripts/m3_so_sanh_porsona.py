"""So planner của nhóm (src/planner.py, MILP HiGHS) với planner của Porsona (nhánh update-final-project, MILP SCIP)
trên CÙNG danh mục 100 món, CÙNG 200 hồ sơ của m3_eval.py, chấm bằng CÙNG một hàm.

Hai mô-đun trùng tên nên chạy ở hai tiến trình riêng. Cần ortools cho planner Porsona (máy Windows chặn thì chạy WSL).
  python scripts/m3_so_sanh_porsona.py data  <thư mục nhánh Porsona>      # đổ dữ liệu của nhóm vào bản sao nhánh đó
  python scripts/m3_so_sanh_porsona.py chay  <cua-minh|porsona|porsona-noi-chay> <nhánh> <giây> <phần>/<tổng> <ra.json>
  python scripts/m3_so_sanh_porsona.py cham  <ra1.json> ...               # -> results/m3_so_sanh_porsona.json
porsona-noi-chay: tắt điều kiện "rau củ chưa phân nhóm thì coi là chưa chắc chay" của Porsona.
"""
import csv
import json
import random
import shutil
import statistics
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MACROS = ("protein_g", "fat_g", "carb_g")


def profiles(n=200, seed=0):
    """Giống hệt random_profiles trong m3_eval.py."""
    from diets import DIETS
    from tdee import ACTIVITY_FACTORS, GOAL_ADJUSTMENT, Profile, plan_energy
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


def prepare(branch):
    d = Path(branch) / "data"
    for f in ("dishes_catalog.csv", "ingredients_vdd.csv", "ingredients_supplement.csv", "ingredients_flags.csv"):
        shutil.copy(ROOT / "data" / f, d / f)
    shutil.copy(ROOT / "data" / "raw" / "vdd_foods.json", d / "raw" / "vdd_foods.json")
    rows = list(csv.DictReader(open(ROOT / "data" / "recipes.csv", encoding="utf-8-sig")))

    def write(name, cols, data=()):
        with open(d / name, "w", encoding="utf-8-sig", newline="") as f:
            w = csv.writer(f)
            w.writerow(cols)
            w.writerows(data)
    cols = ["ma_mon", "ma_vdd", "nguyen_lieu", "gam_mac_dinh", "gam_min", "gam_max"]
    write("recipes_sample.csv", cols + ["uoc_tinh"], [[r[c] for c in cols] + [""] for r in rows])
    write("recipe_sources.csv", ["ma_mon", "uoc_tinh"], [[m, ""] for m in dict.fromkeys(r["ma_mon"] for r in rows)])
    for name in ("mon_don_thu_nghiem.csv", "e001_thu_nghiem.csv", "e002_thu_nghiem.csv"):
        write(name, ["ma_mon", "ma_vdd", "ten_mon", "nhom", "bua", "gam_gia_dinh"])


def run(who, branch, limit, part, out):
    sys.path.insert(0, str((ROOT if who == "cua-minh" else Path(branch)) / "src"))
    import planner
    k, n = map(int, part.split("/"))
    rows = []
    cat = planner.Catalog() if who == "cua-minh" else None
    if who == "porsona-noi-chay":
        planner.ingredient_group_metadata_complete = lambda *_: True
    planner.TIME_BUDGET_S = float(limit)
    loaded = None if cat else planner.load_data()
    for i, (p, e) in enumerate(profiles()):
        if i % n != k:
            continue
        t0 = time.perf_counter()
        if cat:
            t, m = planner.targets_from_plan(e)
            plan = planner.solve_day(cat, t, m, diet=p.diet, seed=i, time_limit=float(limit))
            menu = {b: {x.dish: {c: g for c, _, g in x.grams} for x in ps} for b, ps in plan.meals.items()}
            status = "noi_rang_buoc" if plan.relaxed else "ok"
        else:
            r = planner.plan_day(p, _loaded_data=loaded, _diagnose=False)
            menu = {b: x["dishes"] for b, x in r["meals"].items()} if "meals" in r else None
            status = r["status"]
        rows.append({"i": i, "diet": p.diet, "status": status, "menu": menu, "seconds": time.perf_counter() - t0})
    Path(out).write_text(json.dumps({"who": who, "limit": float(limit), "rows": rows}, ensure_ascii=False), encoding="utf-8")


def score(files):
    sys.path.insert(0, str(ROOT / "src"))
    from diets import DIETS, compatible
    from planner import Catalog, targets_from_plan
    cat, profs, runs = Catalog(), profiles(), {}
    for f in files:
        d = json.loads(Path(f).read_text(encoding="utf-8"))
        runs.setdefault(f"{d['who']} ({d['limit']:g} s)", []).extend(d["rows"])
    res = {}
    for name, rows in sorted(runs.items()):
        assert sorted(r["i"] for r in rows) == list(range(len(profs))), (name, len(rows))
        for r in rows:
            r.update(menu_ok=False, kcal_ok=False, meals_ok=0, n_meals=0, viet=0, main=0, diet_ok=True)
            if not r["menu"]:
                continue
            t, mt = targets_from_plan(profs[r["i"]][1])
            tot = dict.fromkeys(t, 0.0)
            for b, ds in r["menu"].items():
                kcal = 0.0
                for dish, grams in ds.items():
                    for c, g in grams.items():
                        for k in tot:
                            tot[k] += cat.per_gram(c, k) * g
                        kcal += cat.per_gram(c, "energy_kcal") * g
                    r["diet_ok"] &= compatible(set(cat.dishes[dish].groups), r["diet"])
                r["n_meals"] += 1
                r["meals_ok"] += abs(kcal / mt[b] - 1) <= 0.10
                if b in ("trua", "toi"):                      # bữa Việt: một món nền; ăn cơm thì có món mặn và rau/canh
                    nh = [cat.dishes[x].nhom for x in ds]
                    base = [x for x in nh if x in ("tinh_bot", "mon_nuoc", "mon_sang", "mon_chinh")]
                    low = r["diet"] in ("keto", "paleo")
                    good = ((len(base) == 1 or (low and not base)) and set(nh) <= {"tinh_bot", "mon_nuoc", "mon_sang", "mon_chinh",
                            "mon_man", "mon_rau", "canh", "do_uong"})
                    if base == ["tinh_bot"] or low:
                        good = good and "mon_man" in nh and ("mon_rau" in nh or "canh" in nh)
                    r["main"] += 1
                    r["viet"] += good
            r["kcal_ok"] = abs(tot["energy_kcal"] / t["energy_kcal"] - 1) <= 0.05
            r["menu_ok"] = r["kcal_ok"] and all(abs(tot[k] / t[k] - 1) <= 0.10 for k in MACROS)
        pct = lambda a, b: round(100 * a / b, 1) if b else None  # noqa: E731
        have, secs = [r for r in rows if r["menu"]], sorted(r["seconds"] for r in rows)
        res[name] = {
            "co_thuc_don_%": pct(len(have), len(rows)),
            "dat_ca_kcal_va_macro_%": pct(sum(r["menu_ok"] for r in rows), len(rows)),
            "dat_va_duoi_2s_%": pct(sum(r["menu_ok"] and r["seconds"] < 2.1 for r in rows), len(rows)),
            "kcal_trong_5%_%": pct(sum(r["kcal_ok"] for r in rows), len(rows)),
            "bua_trong_10%_%": pct(sum(r["meals_ok"] for r in have), sum(r["n_meals"] for r in have)),
            "bua_trua_toi_dung_kieu_viet_%": pct(sum(r["viet"] for r in have), sum(r["main"] for r in have)),
            "dung_che_do_an_%": pct(sum(r["diet_ok"] for r in have), len(have)),
            "thoi_gian_tb_s": round(statistics.mean(secs), 2), "thoi_gian_p95_s": round(secs[int(.95 * (len(secs) - 1))], 2),
            "dat_theo_che_do_an": {DIETS[k].name: sum(r["menu_ok"] for r in rows if r["diet"] == k) for k in DIETS},
            "khong_co_thuc_don_theo_che_do_an": {DIETS[k].name: n for k in DIETS
                                                 if (n := sum(not r["menu"] for r in rows if r["diet"] == k))},
        }
    (ROOT / "results" / "m3_so_sanh_porsona.json").write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(res, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    {"data": lambda a: prepare(*a), "chay": lambda a: run(*a), "cham": score}[sys.argv[1]](sys.argv[2:])
