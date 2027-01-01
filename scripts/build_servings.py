"""Suất tham chiếu theo Viện Dinh dưỡng cho 41 món có mã món 15xxx (cột ma_vdd của danh mục).

Dùng để đối chiếu calo của công thức nguyên liệu trong data/recipes.csv (tests/test_data.py).
Bảng thành phần thực phẩm (mã 15xxx) cho giá trị trên 100 g món; bảng món ăn của Viện Dinh dưỡng
(data/dishes_vdd.csv, chạy scripts/fetch_vdd_dishes.py) cho giá trị trên một suất. Suất tham chiếu:

    gam_suat = trung vị kcal/suất của các bản ghi cùng tên (mọi vùng) / kcal trên 100 g x 100

làm tròn đến 10 g. Món không có bản ghi cùng tên dùng bản ghi gần nhất ghi trong NEAR; món không có
bản ghi phù hợp dùng suất ước lượng trong ESTIMATE. gam_min, gam_max = 0,5 và 1,5 suất.
Kết quả: data/dish_servings.csv
"""
import csv
import re
import statistics
import sys
import unicodedata
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
from dish_nutrition import load_catalog, load_ingredients  # noqa: E402

# Món không trùng tên: dùng các bản ghi cùng loại món trong bảng của Viện Dinh dưỡng
NEAR = {
    "M007": ["Bún đậu mắm tôm"],
    "M011": ["Bánh cuốn nhân thịt", "Bánh cuốn thịt"],
    "M023": ["Miến lươn (nước)", "Miến lươn nước"],
    "M025": ["Mỳ xào thập cẩm"],
    "M026": ["Cơm rang thập cẩm"],
    "M032": ["Bánh chưng cỡ vừa"],
    "M040": ["Chè hạt sen long nhãn"],
}
# Món không có bản ghi phù hợp (hoặc bản ghi gần nhất là món khác hẳn): suất ước lượng
ESTIMATE = {
    "M006": (600, "1 bát; bản ghi gần nhất là bún cua thập cẩm (595 kcal) nhiều topping hơn"),
    "M012": (130, "1 ổ bánh mỳ khoảng 70 g kèm patê, dưa, rau"),
    "M013": (250, "1 ổ bánh mỳ kèm 3-4 viên xíu mại và nước sốt"),
    "M031": (200, "1 đĩa nhỏ; bản ghi nộm tai heo thập cẩm (505 kcal) là đĩa lớn nhiều thành phần"),
    "M033": (250, "1 chiếc bánh kèm rau sống và nước chấm"),
}


def norm(s):
    s = unicodedata.normalize("NFC", s).lower().replace("mì", "mỳ")
    return re.sub(r"\s+", " ", s).strip()


def r10(x):
    return int(round(x / 10) * 10)


def main():
    ing, cat = load_ingredients(), load_catalog()
    by_name = {}
    with open(ROOT / "data" / "dishes_vdd.csv", encoding="utf-8-sig") as f:
        for d in csv.DictReader(f):
            if d["energy_kcal"]:
                by_name.setdefault(norm(d["name_vi"]), []).append(d)

    rows = []
    for code, dish in cat.items():
        if not dish["ma_vdd"]:
            continue
        per100 = ing[dish["ma_vdd"]]["energy_kcal"]
        if code in ESTIMATE:
            grams, note = ESTIMATE[code]
            source = "uoc_luong"
        else:
            names = NEAR.get(code, [dish["ten_mon"]])
            recs = [d for n in names for d in by_name.get(norm(n), [])]
            if not recs:
                raise SystemExit(f"{code} {dish['ten_mon']}: không có bản ghi, cần thêm vào NEAR hoặc ESTIMATE")
            kcal = statistics.median(float(d["energy_kcal"]) for d in recs)
            grams = r10(kcal / per100 * 100)
            source = "vdd_suat" if code not in NEAR else "vdd_suat_gan"
            note = f"trung vị {kcal:.0f} kcal/suất của {len(recs)} bản ghi: {'; '.join(names)}"
        rows.append([code, dish["ten_mon"], dish["ma_vdd"], grams, r10(grams * 0.5), r10(grams * 1.5),
                     round(per100 * grams / 100), source, note])

    out = ROOT / "data" / "dish_servings.csv"
    with out.open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["ma_mon", "ten_mon", "ma_vdd", "gam_suat", "gam_min", "gam_max", "kcal_suat", "nguon", "ghi_chu"])
        w.writerows(rows)
    for r in rows:
        print(f"{r[0]} {r[1]:26} {r[3]:4} g {r[6]:4} kcal  {r[7]}")
    print(f"{len(rows)} món -> {out.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
