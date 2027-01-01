"""Đánh giá thử nghiệm hệ số suất giả định (mặc định tắt trong planner).

python -X utf8 scripts/portion_report.py            # 200 hồ sơ một ngày ở 4 mức, ba tuỳ chọn ước tính
python -X utf8 scripts/portion_report.py --ranges   # ghi lại docs/KHOANG_KHAU_PHAN_GIA_DINH.csv
"""
import csv
import math
import sys
import time
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "scripts")]

import planner  # noqa: E402
from diets import DIETS  # noqa: E402
from feasibility_matrix import PROFILES  # noqa: E402
from tdee import Profile  # noqa: E402

LEVELS = (None, planner.PORTION_DEFAULT, (0.5, 1.5), planner.PORTION_LIMITS)
RANGES = ROOT / "docs" / "KHOANG_KHAU_PHAN_GIA_DINH.csv"
SOURCE = "giả định thử nghiệm, chủ dự án cho phép 26/12/2026; hệ số do nhóm chọn, không có nguồn dinh dưỡng"
OPTIONS = dict(use_usda_proxies=True, use_usda_dishes=True, use_vdd_bounds=True)


def range_rows():
    ingredients, formulas, catalog = planner.load_data(True, True, True)
    header = ["ma_mon", "ten_mon", "nhom", "ma_vdd", "nguyen_lieu", "gam_mac_dinh", "duoc_nhan_he_so"]
    header += [f"gam_{end}_{lo:g}_{hi:g}" for lo, hi in LEVELS[1:] for end in ("min", "max")] + ["nguon_khoang"]
    rows = [header]
    for dish in sorted(formulas):
        scaled = planner.scalable(formulas[dish])
        for code, default, low, high in formulas[dish]:
            row = [dish, catalog[dish]["ten_mon"], catalog[dish]["nhom"], code, ingredients[code]["name"],
                   f"{default:g}", "co" if scaled else "khong"]
            for lo, hi in LEVELS[1:]:  # gam nguyên gần default*z nhất với z trong khoảng
                row += ([math.ceil(default * lo - 0.5), math.floor(default * hi + 0.5)] if scaled
                        else [f"{low:g}", f"{high:g}"])
            rows.append([str(v) for v in row] + [SOURCE if scaled else "giữ khoảng đã có trong công thức"])
    return rows


def pct(values, q):
    values = sorted(values)
    return values[min(int(q * len(values)), len(values) - 1)] if values else 0


def evaluate(level):
    ingredients, _, catalog = planner.load_data(True, True, True)
    oils = {c for c, v in ingredients.items() if v["category"] == "Dầu, mỡ, bơ"}
    met, assumed, status, times = Counter(), Counter(), Counter(), []
    factors, by_group, days = [], {}, {True: [], False: []}
    proof, flagged = Counter(), Counter()
    ratios, heaviest = [], 0
    worst = []
    for diet in DIETS:
        for name, body in PROFILES.items():
            for meals in (2, 3, 4, 5, 6):
                start = time.perf_counter()
                r = planner.plan_day(Profile(*body, diet=diet, meals=meals), portion_scale=level, **OPTIONS)
                times.append(time.perf_counter() - start)
                status[r["status"]] += 1
                if r.get("portion_trial") == "khong_xac_dinh":
                    status["luot_thu_chua_ket_luan"] += 1
                if r["status"] not in ("dat", "dat_uoc_tinh"):
                    continue
                used = r.get("portion_assumed", {})
                proof[r["optimality"]] += 1
                large = r["portion_check"]["large"]
                flagged["ngay_co_suat_lon"] += bool(large)
                flagged["ngay_co_mon_tren_1.5_lan"] += any(x["grams"] > 1.5 * x["default_grams"] for x in large)
                ratios += [x["grams"] / x["default_grams"] for x in large]
                heaviest = max([heaviest] + [x["grams"] for x in large])
                flagged["ngay_co_gia_vi_man"] += bool(r["sodium"]["salty_ingredients"])
                met[diet] += 1
                assumed[diet] += bool(used)
                dishes = [(d, g) for info in r["meals"].values() for d, g in info["dishes"].items()]
                days[bool(used)].append((sum(sum(g.values()) for _, g in dishes),
                                         sum(x for _, g in dishes for c, x in g.items() if c in oils),
                                         max(sum(g.values()) for _, g in dishes)))
                for info in used.values():
                    for dish, chosen in info.items():
                        factors.append(chosen["factor"])
                        by_group.setdefault(catalog[dish]["nhom"], []).append(chosen["factor"])
                        grams = next(g for d, g in dishes if d == dish)
                        worst.append((sum(grams.values()), chosen["factor"], catalog[dish]["ten_mon"],
                                      f"{diet}/{name}/{meals}"))
    print(f"\n=== hệ số {level or 'TẮT (suất gốc)'} ===")
    print("trạng thái:", dict(status))
    print("độ chắc của nghiệm (ngày đạt):", dict(proof), "| cảnh báo:", dict(flagged), "| natri: không tính được")
    print(f"suất lớn so với mặc định: tối đa {max(ratios, default=0):.2f} lần, món lớn nặng nhất {heaviest} g")
    print(f"đạt {sum(met.values())}/200, trong đó nhờ giả định {sum(assumed.values())}")
    print("theo chế độ (đạt/nhờ giả định, trên 20):", {d: f"{met[d]}/{assumed[d]}" for d in DIETS})
    for flag, label in ((False, "ngày đạt bằng suất gốc"), (True, "ngày đạt nhờ giả định")):
        if days[flag]:
            for i, what in enumerate(("tổng gam thức ăn", "gam dầu mỡ", "món nặng nhất (g)")):
                v = [x[i] for x in days[flag]]
                print(f"  {label}: {what}: trung vị {pct(v, .5):.0f}, p95 {pct(v, .95):.0f}, tối đa {max(v):.0f}")
    if factors:
        low, high = level
        print(f"món bị chỉnh: {len(factors)} lượt; hệ số trung vị {pct(factors, .5):g}, p5 {pct(factors, .05):g}, "
              f"p95 {pct(factors, .95):g}; sát biên dưới {sum(f <= low + .05 for f in factors)}, "
              f"sát biên trên {sum(f >= high - .05 for f in factors)}; >1,5: {sum(f > 1.55 for f in factors)}")
        print("theo nhóm món (lượt, trung vị, tối đa):",
              {g: (len(v), pct(v, .5), max(v)) for g, v in sorted(by_group.items())})
        print("5 món chỉnh nặng nhất:")
        for row in sorted(worst, reverse=True)[:5]:
            print(f"   {row[2]}: {row[0]:.0f} g (×{row[1]:g}) ở {row[3]}")
    times.sort()
    print(f"thời gian: trung vị {pct(times, .5):.2f}s, p95 {pct(times, .95):.2f}s, tối đa {times[-1]:.2f}s, "
          f"quá 2 s: {sum(t > 2 for t in times)}/200")


if __name__ == "__main__":
    if "--ranges" in sys.argv:
        with open(RANGES, "w", encoding="utf-8-sig", newline="") as f:
            csv.writer(f, lineterminator="\n").writerows(range_rows())
        print(RANGES)
    else:
        for level in LEVELS:
            evaluate(level)
