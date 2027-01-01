"""Sinh câu có nhãn theo mẫu và chia tập train/val/test cho M1.

Nguồn câu:
  - samples.jsonl (40 câu, scripts/build_nlp_samples.py) và handwritten.tsv (160 câu): câu viết tay, tự nhiên.
  - Câu sinh theo 75 mẫu với giá trị ngẫu nhiên.
Chia tập: mẫu được chia theo mẫu (một mẫu chỉ thuộc một tập) để tập test không trùng khuôn câu với train;
câu viết tay chia 25% train, 25% val, 50% test. Kết quả: data/nlp/{generated,train,val,test}.jsonl
"""
import json
import random
import re
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
from nlu import INTENTS, LABELS, NLP, record  # noqa: E402

SEED = 7
V = {
    "GIOI_TINH": ["nam", "nữ", "con trai", "con gái", "đàn ông", "phụ nữ", "Nam", "Nữ"],
    "TUOI": ["{n} tuổi", "{n} tuổi", "{n}t", "{n} tủi"],
    "CAN_NANG": ["{w}kg", "{w} kg", "{w} cân", "{w} ký", "{w}kí", "{w} ki lô"],
    "CHIEU_CAO": ["1m{c}", "1m{c}", "{h}cm", "{h} cm", "1 mét {c}"],
    "VAN_DONG": ["ít vận động", "ngồi văn phòng cả ngày", "tập gym {k} buổi một tuần", "chạy bộ mỗi sáng",
                 "đi làm công trường", "đá bóng cuối tuần", "tập yoga {k} buổi/tuần", "đi bộ 30 phút mỗi ngày",
                 "lao động chân tay", "gần như không tập thể dục", "tập thể thao hằng ngày", "bơi {k} buổi mỗi tuần",
                 "tập tạ {k} buổi một tuần", "làm việc văn phòng", "chạy xe ôm cả ngày", "đạp xe đi học"],
    "MUC_TIEU": ["giảm cân", "tăng cân", "giữ cân", "tăng cơ", "giảm mỡ", "giữ dáng", "giảm {k} kg", "tăng {k} cân",
                 "giảm mỡ bụng", "duy trì cân nặng", "siết cân", "giảm {k} ký", "tăng cơ giảm mỡ", "lên cân"],
    "CHE_DO_AN": ["ăn chay", "ăn thuần chay", "ăn keto", "keto", "low carb", "ít tinh bột", "eat clean",
                  "ăn theo kiểu Địa Trung Hải", "ăn paleo", "ăn chay có cá", "ăn chay linh hoạt", "ít đường",
                  "ít dầu mỡ", "ăn nhạt", "ít muối", "nhiều rau", "nhiều đạm", "ăn sạch"],
    "KIENG": ["dị ứng hải sản", "dị ứng tôm", "không ăn được thịt bò", "kiêng thịt lợn", "không ăn hành",
              "không ăn được cay", "dị ứng lạc", "không uống sữa", "kiêng đồ chiên rán", "không ăn nội tạng",
              "kiêng trứng", "không ăn cá", "dị ứng đậu nành", "kiêng thịt đỏ", "không ăn được mực", "kiêng đồ ngọt",
              "không có thịt", "không ăn được rau mùi"],
    "MON": ["phở bò", "phở gà", "bún chả", "bún bò Huế", "bún riêu", "cơm", "cơm rang", "cơm tấm", "xôi xéo",
            "xôi lạc", "bánh mì", "bánh mỳ patê", "bánh cuốn", "cháo sườn", "mỳ vằn thắn", "miến lươn", "nem rán",
            "gà luộc", "thịt kho trứng", "cá rô phi kho", "cá thu sốt cà chua", "đậu phụ sốt cà chua", "trứng rán",
            "rau muống xào tỏi", "rau muống luộc", "canh chua cá", "canh rau ngót", "canh bí đỏ", "sữa chua",
            "chuối", "táo", "cam", "khoai lang", "ngô luộc", "chè đỗ đen", "chè đỗ xanh", "sữa tươi", "lạc luộc",
            "bánh bao", "mì tôm", "cơm gà", "hủ tiếu", "bánh xèo", "gỏi cuốn", "trà sữa", "cà phê sữa", "ức gà",
            "sườn xào chua ngọt", "bò luộc", "tôm hấp", "mực xào", "bắp cải luộc", "đậu phụ rán", "bún đậu mắm tôm",
            "bún ốc", "bánh chưng", "xôi gấc", "nộm dưa chuột", "canh cua", "cháo gà", "bún cá", "sinh tố bơ"],
    "SO_LUONG": ["1", "1", "2", "3", "một", "hai", "nửa", "ba"],
    "SO_GAM": ["100", "150", "200", "250", "80", "300"],
    "DON_VI": ["bát", "bát", "đĩa", "suất", "phần", "cái", "quả", "cốc", "hộp", "ổ", "gói", "tô", "ly", "miếng",
               "chén", "củ", "xiên", "cuốn"],
    "DON_VI_GAM": ["gam", "g", "gram"],
    "BUA": ["sáng", "sáng nay", "bữa sáng", "trưa", "trưa nay", "bữa trưa", "tối", "tối qua", "tối nay", "bữa tối",
            "chiều", "buổi chiều", "bữa phụ", "đêm qua", "Sáng", "Trưa", "Tối"],
    "SO_BUA": ["2 bữa", "3 bữa", "4 bữa", "5 bữa", "6 bữa"],
    "NGAN_SACH": ["50 nghìn một ngày", "100k mỗi ngày", "dưới 80 nghìn/ngày", "70k một ngày",
                  "200 nghìn mỗi ngày", "60k/ngày", "120 nghìn một ngày"],
}

TEMPLATES = {
    "YEU_CAU_THUC_DON": [
        "Mình là {GIOI_TINH}, {TUOI}, nặng {CAN_NANG}, cao {CHIEU_CAO}, muốn {MUC_TIEU}",
        "{GIOI_TINH} {TUOI} {CAN_NANG} {CHIEU_CAO}, {VAN_DONG}, cần {MUC_TIEU}",
        "Lên thực đơn {MUC_TIEU} cho mình, mình {CHE_DO_AN}",
        "Gợi ý thực đơn {CHE_DO_AN} giúp mình, {KIENG} nhé",
        "Tôi {KIENG}, muốn {MUC_TIEU}",
        "Thực đơn {MUC_TIEU} với ngân sách {NGAN_SACH}",
        "Mình muốn {MUC_TIEU}, {VAN_DONG}, {KIENG}",
        "Cho em thực đơn cả tuần để {MUC_TIEU}, em {CHE_DO_AN}",
        "Hôm nay muốn ăn {MON} vào {BUA}, xếp phần còn lại giúp mình",
        "Em {TUOI}, {GIOI_TINH}, cao {CHIEU_CAO}, muốn {MUC_TIEU}",
        "Tư vấn thực đơn {SO_BUA} một ngày cho người {VAN_DONG}",
        "Mình {CHE_DO_AN} và {KIENG}, lên thực đơn hôm nay",
        "Thực đơn cho {GIOI_TINH} {TUOI}, {VAN_DONG}, muốn {MUC_TIEU}",
        "Tôi nặng {CAN_NANG}, cao {CHIEU_CAO}, {CHE_DO_AN}, mục tiêu {MUC_TIEU}",
        "Lập thực đơn {SO_BUA} giúp mình, {MUC_TIEU}, {KIENG}",
        "Cần thực đơn {CHE_DO_AN} khoảng {NGAN_SACH}",
        "mình {GIOI_TINH} {CAN_NANG} muốn {MUC_TIEU} thì nên ăn gì",
        "Có thực đơn nào {CHE_DO_AN} cho người {VAN_DONG} không",
        "Làm ơn gợi ý thực đơn {MUC_TIEU}, mình {TUOI}",
        "Tôi {VAN_DONG}, {CHE_DO_AN}, cần thực đơn {SO_BUA}",
        "Lên kế hoạch ăn uống {MUC_TIEU} trong tuần, {KIENG}",
        "Mình {CAN_NANG}, {CHIEU_CAO}, {GIOI_TINH}, {VAN_DONG}",
        "Giúp mình {MUC_TIEU} với, ngân sách {NGAN_SACH}, {CHE_DO_AN}",
        "Cho tôi thực đơn hôm nay, tôi {KIENG} và {KIENG}",
        "Muốn ăn {MON} {BUA} mai, lên thực đơn quanh món đó",
    ],
    "GHI_NHAT_KY": [
        "{BUA} mình ăn {SO_LUONG} {DON_VI} {MON}",
        "{BUA} ăn {SO_LUONG} {DON_VI} {MON} với {SO_LUONG} {DON_VI} {MON}",
        "Vừa ăn {MON} xong, khoảng {SO_LUONG} {DON_VI}",
        "Ghi lại giúp mình: {BUA} {SO_LUONG} {DON_VI} {MON}",
        "{BUA} đi ăn {MON}, hết {SO_LUONG} {DON_VI}",
        "Mình đã ăn {SO_LUONG} {DON_VI} {MON} lúc {BUA}",
        "{BUA} uống {SO_LUONG} {DON_VI} {MON}",
        "{BUA} ăn {SO_GAM} {DON_VI_GAM} {MON}",
        "Hôm nay {BUA} ăn {MON} và {MON}",
        "{BUA} có {MON}, {MON} với {SO_LUONG} {DON_VI} {MON}",
        "Em vừa ăn {SO_LUONG} {DON_VI} {MON}",
        "Nhật ký {BUA}: {SO_LUONG} {DON_VI} {MON}, {SO_LUONG} {DON_VI} {MON}",
        "{BUA} nay ăn {MON} thôi",
        "ăn {SO_GAM} {DON_VI_GAM} {MON} và {SO_GAM} {DON_VI_GAM} {MON} vào {BUA}",
        "{BUA} mình ăn hơi nhiều, {SO_LUONG} {DON_VI} {MON}",
        "Mới ăn {MON} {SO_LUONG} {DON_VI} {BUA} nay",
        "Ghi nhật ký giúp: {MON} {SO_LUONG} {DON_VI}",
        "{BUA} ăn ngoài, gọi {SO_LUONG} {DON_VI} {MON}",
        "Ăn {SO_LUONG} {DON_VI} {MON} {BUA}",
        "{BUA} uống {SO_LUONG} {DON_VI} {MON} rồi ăn {SO_LUONG} {DON_VI} {MON}",
        "Hôm qua {BUA} mình ăn {MON}",
        "{BUA} ăn {MON} ở căng tin, khoảng {SO_LUONG} {DON_VI}",
        "Cập nhật: {BUA} {MON}",
        "{BUA}: {MON} + {MON}",
        "Tính calo giúp mình, {BUA} ăn {SO_LUONG} {DON_VI} {MON}",
    ],
    "DOI_MON": [
        "Đổi {MON} sang món khác",
        "Mình không thích {MON}, thay bằng {MON} đi",
        "Bỏ {MON} ở {BUA} nhé",
        "Cho mình đổi {BUA} thành {MON}",
        "{MON} ăn chán rồi, gợi ý món khác",
        "Thay {MON} bằng {MON} được không",
        "{BUA} đổi sang món {KIENG} giúp mình",
        "Không muốn ăn {MON} nữa",
        "Đổi {MON} thành {MON}",
        "{MON} không hợp khẩu vị, đổi giúp mình",
        "Món {MON} {CHE_DO_AN} quá, đổi món khác",
        "Đổi giúp mình {BUA}",
        "Thay {MON} ở {BUA} bằng món khác",
        "Mình {KIENG} nên đổi {MON} đi",
        "Không ăn {MON} đâu, cho món khác",
        "{BUA} mai đổi {MON} thành {MON}",
        "Bỏ {MON} ra khỏi thực đơn",
        "Đổi món {BUA} sang {MON} nhé",
        "Món khác thay {MON} được không",
        "Mình ghét {MON}, đổi đi",
        "Đổi hết món {KIENG}",
        "{MON} nhiều dầu quá, đổi giúp",
        "Cho em đổi {MON} {BUA} nay",
        "Thay {MON} nhé, mình {CHE_DO_AN}",
        "Đừng cho mình ăn {MON} nữa",
    ],
}


def fill(template, rng):
    def value(label):
        if label == "SO_GAM":
            return "SO_LUONG", rng.choice(V["SO_GAM"])
        if label == "DON_VI_GAM":
            return "DON_VI", rng.choice(V["DON_VI_GAM"])
        if label == "SO_BUA":
            return "BUA", rng.choice(V["SO_BUA"])
        v = rng.choice(V[label])
        return label, v.format(n=rng.randint(17, 65), w=rng.randint(42, 98), c=rng.randint(45, 85),
                               h=rng.randint(148, 188), k=rng.randint(2, 6))
    return re.sub(r"\{([A-Z_]+)\}", lambda m: "[{1}]({0})".format(*value(m.group(1))), template)


def main():
    rng = random.Random(SEED)
    hand = [json.loads(line) | {"source": "viet_tay"} for line in open(NLP / "samples.jsonl", encoding="utf-8")]
    for line in open(NLP / "handwritten.tsv", encoding="utf-8"):
        if line.strip() and not line.startswith("#"):
            intent, marked = line.rstrip("\n").split("\t")
            hand.append(record(intent, marked, "viet_tay"))
    gen, tid = [], 0
    split_of_template = {}
    for intent, temps in TEMPLATES.items():
        order = list(range(len(temps)))
        rng.shuffle(order)
        for rank, k in enumerate(order):
            split_of_template[f"{intent}:{k}"] = "train" if rank < 0.7 * len(temps) else (
                "val" if rank < 0.85 * len(temps) else "test")
        for k, t in enumerate(temps):
            for _ in range(16):
                gen.append(record(intent, fill(t, rng), "sinh_mau", f"{intent}:{k}"))
    for r in hand + gen:
        assert r["intent"] in INTENTS
        assert all(e["label"] in LABELS for e in r["entities"]), r
    with open(NLP / "generated.jsonl", "w", encoding="utf-8") as f:
        for r in gen:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")

    rng.shuffle(hand)
    q = len(hand) // 4
    splits = {"train": hand[:q], "val": hand[q:2 * q], "test": hand[2 * q:]}
    for r in gen:
        splits[split_of_template[r["template"]]].append(r)
    for name, rows in splits.items():
        rng.shuffle(rows)
        with open(NLP / f"{name}.jsonl", "w", encoding="utf-8") as f:
            for r in rows:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")
        src = Counter(r["source"] for r in rows)
        print(f"{name}: {len(rows)} câu ({dict(src)}), ý định {dict(Counter(r['intent'] for r in rows))}")
    ent = Counter(e["label"] for rows in splits.values() for r in rows for e in r["entities"])
    print("Tổng:", sum(len(r) for r in splits.values()), "câu; thực thể:", dict(ent.most_common()))


if __name__ == "__main__":
    main()
