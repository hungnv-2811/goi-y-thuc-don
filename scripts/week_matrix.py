"""Benchmark lập tuần: 200 cấu hình x 7 ngày.

200 cấu hình = 4 hồ sơ (PROFILES trong feasibility_matrix.py) x 10 chế độ ăn x số bữa 2..6. Đây là ma trận
của nhóm dự án; đề cương không định nghĩa "200 hồ sơ". Mỗi cấu hình lập một tuần bằng plan_week, lịch sử trống.

"Đạt" = trạng thái dat hoặc dat_uoc_tinh (calo và cả ba macro trong ngưỡng). khong_kha_thi (bộ giải chứng
minh được) và khong_xac_dinh (hết ngân sách hoặc lỗi) đếm riêng.

Cách chạy: python -X utf8 scripts/week_matrix.py [--usda] [--dishes] [--bounds] [--strict] [--portions[=0.5:1.5]] [--week-search] [--mon-thu] [--e001] [--e002] [--hat-bua-chinh] > log.txt
Không bảo đảm tái lập. "trang_thai_sha256" chỉ băm trạng thái từng ngày. "ket_qua_sha256" băm cấu hình, ngày,
trạng thái và thực đơn (mã món, gam); không băm kcal, cờ, lý do, "week_search", thời gian. Dòng "DAU cấu hình|ngày"
là 12 ký tự đầu sha256 của đúng bản ghi đó; dòng "TIM" ghi "week_search". So hai log: compare_week_logs.py.
Bộ giải dùng giới hạn thời gian, nên trên máy chậm thực đơn (và về nguyên tắc cả trạng thái) có thể khác;
chỉ so hai lần chạy thật mới biết chúng có trùng nhau hay không.
"""
import hashlib
import json
import os
import platform
import subprocess
import sys
import time
from collections import Counter
from datetime import datetime
from importlib.metadata import version
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "scripts")]

import planner  # noqa: E402
from diets import DIETS  # noqa: E402
from feasibility_matrix import PROFILES  # noqa: E402
from tdee import Profile  # noqa: E402

FLAGS = {"--usda": "use_usda_proxies", "--dishes": "use_usda_dishes", "--bounds": "use_vdd_bounds",
         "--strict": "strict_macros", "--mon-thu": "use_trial_foods",
         "--hat-bua-chinh": "use_nut_main", "--e001": "use_e001", "--e002": "use_e002"}
MET = ("dat", "dat_uoc_tinh")


def git(*args):
    try:
        return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, encoding="utf-8",
                              check=True).stdout.rstrip()
    except (OSError, subprocess.CalledProcessError):
        return "không có git"


def header(argv):
    print("# benchmark tuần;", datetime.now().isoformat(timespec="seconds"), "; tham số:", " ".join(argv) or "(không)")
    # hash() của một chuỗi cố định khác nhau giữa các seed, nên ghi được cả khi seed ngẫu nhiên
    print("PYTHONHASHSEED", os.environ.get("PYTHONHASHSEED", "không đặt (ngẫu nhiên)"), "| hash('seed')", hash("seed"))
    print("Python", platform.python_version(), "| OR-Tools", version("ortools"), "|", platform.platform())
    print("ngân sách/plan_day", planner.TIME_BUDGET_S, "s | STALL_NODES", planner.STALL_NODES,
          "| SOLVER_PARAMS", planner.SOLVER_PARAMS.split("\n")[:-1])
    print("git HEAD", git("rev-parse", "HEAD"))
    print("git status --porcelain:\n" + git("-c", "core.quotepath=off", "status", "--porcelain"))
    print("sha256 (16 ký tự đầu, byte trên đĩa):")
    files = [p for pattern in ("src/*.py", "scripts/*_matrix.py", "data/*.csv", "data/raw/*.json")
             for p in ROOT.glob(pattern)]
    for p in sorted(files):
        print(f"  {hashlib.sha256(p.read_bytes()).hexdigest()[:16]}  {p.relative_to(ROOT).as_posix()}")
    print("hồ sơ (giới tính, tuổi, kg, cm, vận động, mục tiêu):")
    for name, body in PROFILES.items():
        print(f"  {name}: {body}")
    print("chế độ ăn:", ", ".join(DIETS), "| số bữa: 2..6 | số ngày: 7")


def violations(week, diet, catalog):
    """Kiểm lại độc lập với planner: lặp trong ngày, quá 2 lần/tuần, quá giới hạn nhóm."""
    staple = lambda d: catalog[d]["nhom"] in planner.REPEATABLE_GROUPS
    found = [f"món {d} {n} lần/tuần" for d, n in week["week_dishes"].items()
             if n > planner.DISH_WEEKLY_MAX and not staple(d)]
    found += [f"nhóm {g} {week['week_counts'][g]} bữa" for g, limit in DIETS[diet].weekly_limits.items()
              if week["week_counts"].get(g, 0) > limit]
    for i, day in enumerate(week["days"], 1):
        today = Counter(d for info in day.get("meals", {}).values() for d in info["dishes"])
        found += [f"ngày {i} lặp món {d}" for d, n in today.items() if n > 1 and not staple(d)]
    return found


def main(argv):
    portions = planner.parse_portions(argv)
    search = "--week-search" in argv
    unknown = {a for a in argv if a not in ("--portions", "--week-search") and not a.startswith("--portions=")} - set(FLAGS)
    if unknown:
        raise SystemExit(f"tham số không hiểu: {sorted(unknown)}")
    options = {key: flag in argv for flag, key in FLAGS.items()}
    catalog = planner.load_data(*(options[k] for k in planner.DATA_OPTIONS))[2]
    options["portion_scale"] = portions
    options["week_search"] = search
    searched, stops = [], Counter()
    header(argv)
    if portions:
        print("THỬ NGHIỆM: hệ số suất giả định", portions, "(không có nguồn)")
    digest, statuses = hashlib.sha256(), hashlib.sha256()
    by_day = [Counter() for _ in range(7)]
    met_weeks, flags, bad, times = Counter(), Counter(), [], []
    print("\ncấu hình | ngày | trạng thái | kcal/mục tiêu | cờ | thực đơn {bữa: {món: {mã: gam}}}")
    for diet in DIETS:
        for name, body in PROFILES.items():
            for meals in (2, 3, 4, 5, 6):
                cfg = f"{diet}/{name}/{meals}"
                start = time.perf_counter()
                week = planner.plan_week(Profile(*body, diet=diet, meals=meals), **options)
                times.append(time.perf_counter() - start)
                met_weeks[week["met_days"]] += 1
                if info := week.get("week_search"):
                    stops.update([info["stopped"]])
                    stops.update({k: info[k] for k in ("reused_infeasible", "unknown_solves")})
                    if info["improved"]:
                        searched.append(week["met_days"] - info["greedy_met_days"])
                bad += [f"{cfg}: {v}" for v in violations(week, diet, catalog)]
                for i, day in enumerate(week["days"], 1):
                    status = day["status"]
                    menu = {m: info["dishes"] for m, info in day.get("meals", {}).items()}
                    by_day[i - 1][status] += 1
                    marks = ["strict_unresolved"] if day.get("strict_unresolved") else []
                    if day.get("portion_assumed"):
                        marks.append("gia_dinh")
                    if day.get("optimality") in ("het_gio", "chua_chung_minh"):
                        marks.append(day["optimality"])
                    if day.get("portion_check", {}).get("large"):
                        marks.append("suat_lon")
                    if any("chẩn đoán chưa xong" in r for r in day.get("reasons", [])):
                        marks.append("chan_doan_do")
                    flags.update(marks)
                    text = json.dumps(menu, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
                    record = f"{cfg}|{i}|{status}|{text}\n".encode()
                    digest.update(record)
                    statuses.update(f"{cfg}|{i}|{status}\n".encode())
                    kcal = f"{day['kcal']:.0f}/{day['target_kcal']:.0f}" if menu else "-"
                    print(f"{cfg} | {i} | {status} | {kcal} | {','.join(marks) or '-'} | {text}")
                    print(f"DAU {cfg}|{i} {hashlib.sha256(record).hexdigest()[:12]}")
                print(f"{cfg} | tuần: {week['status']}, đạt {week['met_days']}/7, {times[-1]:.1f}s")
                if "week_search" in week:
                    print(f"TIM {cfg} {json.dumps(week['week_search'], sort_keys=True)}")

    total = sum(by_day, Counter())
    print("\n== TỔNG HỢP ==")
    for i, count in enumerate(by_day, 1):
        print(f"ngày {i}: đạt {sum(count[s] for s in MET)}/200 | {dict(sorted(count.items()))}")
    print(f"ngày đạt: {sum(total[s] for s in MET)}/1400")
    print(f"không khả thi (khong_kha_thi): {total['khong_kha_thi']}/1400")
    print(f"hết ngân sách hoặc lỗi (khong_xac_dinh): {total['khong_xac_dinh']}/1400")
    print(f"chỉ đạt ràng buộc cứng (dat_nang_luong): {total['dat_nang_luong']}/1400")
    print(f"cờ strict_unresolved: {flags['strict_unresolved']} | chẩn đoán dở: {flags['chan_doan_do']} | "
          f"khả thi chưa chứng minh tối ưu: {flags['chua_chung_minh']} | khả thi khi hết giờ: {flags['het_gio']}")
    print(f"ngày có món lớn hơn {planner.LARGE_PORTION:g} lần suất mặc định: {flags['suat_lon']} | natri: không tính được")
    if portions:
        print(f"ngày đạt NHỜ khoảng giả định: {flags['gia_dinh']}/1400")
    print(f"tuần đạt đủ 7 ngày: {met_weeks[7]}/200 | phân bố số ngày đạt: {dict(sorted(met_weeks.items()))}")
    if search:
        print(f"tìm tổ hợp tuần: tăng ở {len(searched)} cấu hình, thêm {sum(searched)} ngày đạt")
        print(f"tìm kiếm dừng và đếm: {dict(sorted(stops.items()))}")
    print(f"vi phạm ràng buộc tuần: {len(bad)}", *bad[:20], sep="\n  ")
    times.sort()
    print(f"thời gian một tuần: trung vị {times[len(times) // 2]:.1f}s, tối đa {times[-1]:.1f}s")
    print("trang_thai_sha256", statuses.hexdigest())
    print("ket_qua_sha256", digest.hexdigest())


if __name__ == "__main__":
    main(sys.argv[1:])
