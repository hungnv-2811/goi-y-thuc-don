"""Tải bảng giá trị dinh dưỡng món ăn của Viện Dinh dưỡng (công cụ "Tra cứu giá trị dinh dưỡng của món ăn").

Nguồn: https://viendinhduong.vn/vi/cong-cu-va-tien-ich/gia-tri-dinh-duong-mon-an
Kết quả:
    data/raw/vdd_dishes.json   dữ liệu gốc
    data/dishes_vdd.csv        mã, tên, nhóm, vùng, năng lượng, đạm, béo, tinh bột, xơ
"""
import csv
import json
import time
import urllib.request
from pathlib import Path

API = "https://viendinhduong.vn/api/fe/tool/getPageFoodData?page={page}&pageSize={size}"
PAGE_SIZE = 200
ROOT = Path(__file__).resolve().parent.parent
FIELDS = {"nang-luong": "energy_kcal", "chat-dam": "protein_g", "chat-beo": "fat_g", "chat-bot-duong": "carb_g", "xo": "fiber_g"}


def get(url):
    req = urllib.request.Request(url, headers={"Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=60) as resp:
        return json.load(resp)


def main():
    regions = {r["id"]: r["name_vi"] for r in get("https://viendinhduong.vn/api/fe/food/regions")}
    dishes, page = [], 1
    while True:
        data = get(API.format(page=page, size=PAGE_SIZE))
        dishes.extend(data["data"])
        if page >= data["last_page"]:
            break
        page += 1
        time.sleep(1)

    raw = ROOT / "data" / "raw" / "vdd_dishes.json"
    raw.write_text(json.dumps(dishes, ensure_ascii=False, indent=1), encoding="utf-8")
    out = ROOT / "data" / "dishes_vdd.csv"
    with out.open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["code", "name_vi", "name_en", "category", "region", *FIELDS.values()])
        for d in sorted(dishes, key=lambda x: x["code"]):
            v = {n["key"]: n["amount"] for n in d.get("nutritional_components", [])}
            w.writerow([d["code"], d["name_vi"].strip(), d.get("name_en", ""), d.get("category_name", ""),
                        regions.get(d.get("food_area_id"), ""), *(v.get(k, "") for k in FIELDS)])
    print(f"{len(dishes)} món -> {out.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
