"""Dành cho nhóm phát triển: huấn luyện lại M1 (CRF) từ data/nlp, chỉ thay mô hình đang dùng khi không kém hơn.

    python scripts/cap_nhat_mo_hinh.py          huấn luyện, so với mô hình cũ trên tập val, thay nếu không kém hơn
    python scripts/cap_nhat_mo_hinh.py --thu    chỉ so, không thay
Khi so, cả hai mô hình chỉ học từ train; bản được chọn mới học lại trên train + val rồi đưa vào dùng. Tập test không
được đọc ở đây: điểm test trong báo cáo lấy từ scripts/m1_train_eval.py.
Khởi động lại ứng dụng để dùng mô hình mới. M2 và M4 tự học từ phản hồi trong ứng dụng nên không cần lệnh này.
"""
import json
import pickle
import shutil
import sys
from pathlib import Path

from seqeval.metrics import f1_score

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
from nlu import MODEL_PATH, NLU, CrfNLU, load_split  # noqa: E402

TRAIN_ONLY = MODEL_PATH.with_suffix(".train.pkl")     # bản chỉ học từ train của mô hình đang dùng, để so công bằng lần sau


def score(model, rows):
    f1 = f1_score([r["tags"] for r in rows], model.predict_tags([r["tokens"] for r in rows]), average="micro")
    acc = sum(a == r["intent"] for a, r in zip(model.predict_intent([r["text"] for r in rows]), rows)) / len(rows)
    return round(float(f1), 4), round(acc, 4)


def main():
    params = json.loads((ROOT / "results" / "m1_nlu.json").read_text(encoding="utf-8"))["crf_chosen"]
    train, val = load_split("train"), load_split("val")
    if TRAIN_ONLY.exists():
        old_model = pickle.loads(TRAIN_ONLY.read_bytes())
    else:                                                     # lần đầu: học lại bằng tham số của mô hình đang dùng
        used = NLU(None).model
        old_model = CrfNLU(used.c1, used.c2).fit(train)
    new_model = CrfNLU(**params).fit(train)
    old, new = score(old_model, val), score(new_model, val)
    print(f"Đang dùng: F1 thực thể {old[0]}, ý định {old[1]}\nVừa học : F1 thực thể {new[0]}, ý định {new[1]}")
    if "--thu" in sys.argv:
        return
    if new[0] < old[0] or new[1] < old[1]:                    # kém hơn ở một trong hai điểm là giữ bản cũ
        print("Mô hình mới kém hơn: giữ mô hình cũ.")
        return
    shutil.copy(MODEL_PATH, MODEL_PATH.with_suffix(".bak.pkl"))
    CrfNLU(**params).fit(train + val).save(MODEL_PATH)
    new_model.save(TRAIN_ONLY)
    print("Đã thay mô hình. Khởi động lại ứng dụng để áp dụng.")


if __name__ == "__main__":
    main()
