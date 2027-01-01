"""Kiểm tra chất lượng dữ liệu danh mục (chức năng 6.5): chạy sau mỗi lần quản trị viên sửa nguyên liệu, món,
công thức hay chế độ ăn. Trả về danh sách lỗi (làm hỏng việc lập thực đơn) và cảnh báo (nên xem lại)."""
from collections import Counter

from diets import DIETS
from dish_nutrition import FIELDS

NHOM_MON = {"mon_nuoc": "Món nước", "mon_sang": "Món sáng", "mon_chinh": "Món chính một đĩa", "mon_man": "Món mặn",
            "mon_rau": "Món rau", "canh": "Canh", "tinh_bot": "Tinh bột (cơm, bún, khoai)", "trai_cay": "Trái cây",
            "trang_mieng": "Tráng miệng", "do_uong": "Đồ uống", "mon_phu": "Món phụ"}
BUA = {"sang": "Sáng", "trua": "Trưa", "toi": "Tối", "phu": "Phụ"}


def check(cat):
    issues = []

    def add(level, what, detail):
        issues.append({"level": level, "what": what, "detail": detail})

    active = {c: d for c, d in cat.dishes.items() if c not in cat.inactive}
    used = Counter(ln.code for d in active.values() for ln in d.lines)

    for code, d in sorted(cat.dishes.items()):
        name = f"{code} {d.name}"
        if not d.lines:
            add("loi", "Món chưa có công thức", name)
            continue
        if d.nhom not in NHOM_MON:
            add("loi", "Nhóm món không hợp lệ", f"{name}: {d.nhom}")
        if not d.meals or set(d.meals) - set(BUA):
            add("loi", "Bữa phù hợp không hợp lệ", f"{name}: {';'.join(sorted(d.meals))}")
        for ln in d.lines:
            if ln.code not in cat.ing:
                add("loi", "Công thức dùng nguyên liệu không có trong bảng", f"{name}: {ln.code}")
            if not 0 <= ln.lo <= ln.default <= ln.hi:
                add("loi", "Khoảng gam sai (cần 0 ≤ min ≤ mặc định ≤ max)",
                    f"{name}: {ln.name} {ln.lo:g}/{ln.default:g}/{ln.hi:g}")
        kcal = cat.portion(code).nutrients["energy_kcal"]
        if code in active and not 20 <= kcal <= 1500:
            add("canh_bao", "Năng lượng khẩu phần mặc định bất thường", f"{name}: {kcal:.0f} kcal")

    names = Counter(d.name.strip().lower() for d in active.values())
    for n, k in names.items():
        if k > 1:
            add("canh_bao", "Trùng tên món", f"{n} ({k} món)")

    for code in sorted(used):
        ing = cat.ing.get(code)
        if not ing:
            continue
        if any(ing[k] < 0 for k in FIELDS):
            add("loi", "Giá trị dinh dưỡng âm", f"{code} {ing['name']}")
        atwater = 4 * ing["protein_g"] + 9 * ing["fat_g"] + 4 * ing["carb_g"]
        if ing["energy_kcal"] >= 50 and abs(atwater - ing["energy_kcal"]) / ing["energy_kcal"] > 0.25:
            add("canh_bao", "Năng lượng lệch > 25% so với 4·đạm + 9·béo + 4·tinh bột",
                f"{code} {ing['name']}: {ing['energy_kcal']:.0f} so với {atwater:.0f} kcal/100 g")
        if code not in cat.prices:
            add("canh_bao", "Nguyên liệu chưa có giá (không tính được ngân sách)", f"{code} {ing['name']}")

    for key, diet in DIETS.items():
        pool = cat.candidates(key)
        for kind, kind_name in BUA.items():
            n = sum(kind in d.meals for d in pool)
            if n == 0:
                add("loi", "Chế độ ăn không có món nào cho bữa", f"{diet.name} – bữa {kind_name}")
            elif n < 3:
                add("canh_bao", "Chế độ ăn có ít hơn 3 món cho bữa", f"{diet.name} – bữa {kind_name}: {n} món")

    return {"errors": sum(i["level"] == "loi" for i in issues), "warnings": sum(i["level"] == "canh_bao" for i in issues),
            "dishes": len(active), "ingredients_used": len(used), "issues": issues}
