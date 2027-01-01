"""Ma trận khả thi: 4 hồ sơ x 10 chế độ x 2-6 bữa x (mặc định, strict) = 400 lần lập thực đơn.

Cách chạy: python -X utf8 scripts/feasibility_matrix.py [--usda] [--dishes] [--bounds] [--portions[=0.5:1.5]] [--mon-thu] [--e001] [--e002] [--hat-bua-chinh]
"""
import sys
import time
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from diets import DIETS  # noqa: E402
from planner import parse_portions, plan_day  # noqa: E402
from tdee import Profile  # noqa: E402

PROFILES = {
    "nu_giam": ("nu", 22, 55, 160, "nhe", "giam_can"),
    "nam_giu": ("nam", 30, 70, 175, "vua", "giu_can"),
    "nam_tang": ("nam", 20, 60, 172, "nhieu", "tang_can"),
    "nu_it_van_dong": ("nu", 70, 45, 150, "it_van_dong", "giam_can"),
}

if __name__ == "__main__":
    usda, dishes, bounds = "--usda" in sys.argv, "--dishes" in sys.argv, "--bounds" in sys.argv
    portions = parse_portions(sys.argv)
    trial = "--mon-thu" in sys.argv
    e002 = "--e002" in sys.argv
    nut_main = "--hat-bua-chinh" in sys.argv
    if trial:
        print("THỬ NGHIỆM: món đơn VDD trong nhánh thử; dữ liệu/khẩu phần chưa xác nhận để nghiệm thu")
    times, slow = [], []
    if portions:
        print("THỬ NGHIỆM: hệ số suất giả định", portions, "(không có nguồn)")
    for strict in (False, True):
        print("strict" if strict else "mặc định", "+ giá trị thay thế USDA" if usda else "",
              "+ món USDA" if dishes else "", "+ cận ô trống VDD" if bounds else "")
        total, assumed = Counter(), Counter()
        for diet in DIETS:
            count = Counter()
            for name, body in PROFILES.items():
                for meals in (2, 3, 4, 5, 6):
                    start = time.perf_counter()
                    r = plan_day(Profile(*body, diet=diet, meals=meals), strict_macros=strict,
                                 use_usda_proxies=usda, use_usda_dishes=dishes,
                                 use_vdd_bounds=bounds, portion_scale=portions,
                                 use_trial_foods=trial, use_nut_main=nut_main, use_e001="--e001" in sys.argv,
                                 use_e002=e002)
                    if r.get("portion_assumed"):
                        assumed[diet] += 1
                    times.append(time.perf_counter() - start)
                    count[r["status"]] += 1
                    if times[-1] > 2:
                        slow.append(f"{diet} {name} {meals} bữa strict={strict}: {times[-1]:.2f}s")
            total += count
            print(f"  {diet:14} {dict(count)}")
        print(f"  TỔNG {dict(total)}")
        if portions:
            print(f"  trong đó đạt NHỜ khoảng giả định: {sum(assumed.values())} {dict(assumed)}")
    times.sort()
    print(f"thời gian: trung vị {times[len(times) // 2]:.2f}s, p95 {times[int(.95 * len(times))]:.2f}s, "
          f"tối đa {times[-1]:.2f}s, quá 2 s: {len(slow)}/{len(times)}")
    print(*slow, sep="\n")
