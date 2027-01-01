"""Thực nghiệm M1: luật (từ điển + regex) và CRF cho nhận diện thực thể; luật và hồi quy logistic cho ý định.

Chọn c1, c2 của CRF trên val; báo cáo F1 theo thực thể (seqeval, khớp đúng cả biên và nhãn) trên test, tách riêng
câu viết tay và câu sinh theo mẫu. PhoBERT: notebooks/m1_phobert_colab.ipynb (chạy trên Colab), cùng tập chia.
Kết quả: results/m1_nlu.json; mô hình CRF cuối (huấn luyện trên train + val): models/m1_crf.pkl
"""
import json
import sys
import time
from pathlib import Path

from seqeval.metrics import classification_report, f1_score
from sklearn.metrics import accuracy_score, f1_score as sk_f1

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
from nlu import CrfNLU, RuleNLU, load_split  # noqa: E402

OUT = ROOT / "results" / "m1_nlu.json"


def scores(model, rows):
    pred_tags = model.predict_tags([r["tokens"] for r in rows])
    gold = [r["tags"] for r in rows]
    pred_int = model.predict_intent([r["text"] for r in rows])
    gold_int = [r["intent"] for r in rows]
    rep = classification_report(gold, pred_tags, output_dict=True, zero_division=0)
    return {
        "n": len(rows),
        "ner_f1_micro": round(f1_score(gold, pred_tags, average="micro", zero_division=0), 4),
        "ner_f1_macro": round(f1_score(gold, pred_tags, average="macro", zero_division=0), 4),
        "intent_acc": round(accuracy_score(gold_int, pred_int), 4),
        "intent_f1_macro": round(sk_f1(gold_int, pred_int, average="macro"), 4),
        "per_label_f1": {k: round(v["f1-score"], 3) for k, v in rep.items() if not k.endswith("avg")},
    }


def main():
    train, val, test = load_split("train"), load_split("val"), load_split("test")
    res = {"sizes": {"train": len(train), "val": len(val), "test": len(test)}, "crf_grid": []}
    best = None
    for c1 in (0.0, 0.05, 0.2):
        for c2 in (0.01, 0.05, 0.2):
            m = CrfNLU(c1, c2).fit(train)
            f = f1_score([r["tags"] for r in val], m.predict_tags([r["tokens"] for r in val]), average="micro")
            res["crf_grid"].append({"c1": c1, "c2": c2, "val_f1": round(f, 4)})
            print(f"c1={c1} c2={c2} val F1={f:.4f}")
            if best is None or f > best[0]:
                best = (f, c1, c2)
    _, c1, c2 = best
    res["crf_chosen"] = {"c1": c1, "c2": c2}
    t0 = time.time()
    crf = CrfNLU(c1, c2).fit(train)
    res["crf_train_seconds"] = round(time.time() - t0, 2)

    subsets = {"test": test, "test_viet_tay": [r for r in test if r["source"] == "viet_tay"],
               "test_sinh_mau": [r for r in test if r["source"] == "sinh_mau"]}
    res["results"] = {}
    for name, model in (("Luật (từ điển + regex)", RuleNLU()), ("CRF", crf)):
        res["results"][name] = {}
        for sname, rows in subsets.items():
            s = scores(model, rows)
            res["results"][name][sname] = s
            print(f"{name:24} {sname:15} NER F1 micro {s['ner_f1_micro']:.3f} macro {s['ner_f1_macro']:.3f} | "
                  f"ý định acc {s['intent_acc']:.3f}")
    t0 = time.time()
    crf.predict_tags([r["tokens"] for r in test])
    res["crf_ms_per_sentence"] = round(1000 * (time.time() - t0) / len(test), 2)

    final = CrfNLU(c1, c2).fit(train + val)
    final.save()
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(res["results"]["CRF"]["test_viet_tay"]["per_label_f1"], ensure_ascii=False))
    print(f"-> {OUT.relative_to(ROOT)}, models/m1_crf.pkl")


if __name__ == "__main__":
    main()
