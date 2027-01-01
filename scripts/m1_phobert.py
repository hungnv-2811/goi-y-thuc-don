"""M1: fine-tune PhoBERT cho nhận diện thực thể (token classification) và ý định (sequence classification).

Cùng tập chia và siêu tham số với notebooks/m1_phobert_colab.ipynb; chạy được trên CPU (ví dụ trong WSL,
khi Windows chặn thư viện PyTorch) hoặc GPU.

    pip install torch --index-url https://download.pytorch.org/whl/cpu
    pip install transformers==4.46.3 seqeval==1.2.2 accelerate scikit-learn
    python scripts/m1_phobert.py                     # -> results/m1_phobert.json

Checkpoint ghi vào --out (mặc định ~/phobert_out, ngoài repo vì mỗi checkpoint khoảng 0,5 GB).
"""
import argparse
import json
import os
import platform
import random
import time
from pathlib import Path

import numpy as np
import torch
from seqeval.metrics import classification_report, f1_score
from sklearn.metrics import accuracy_score, f1_score as sk_f1
from transformers import (AutoModelForSequenceClassification, AutoModelForTokenClassification, AutoTokenizer,
                          DataCollatorForTokenClassification, DataCollatorWithPadding, Trainer, TrainingArguments)

ROOT = Path(__file__).resolve().parent.parent
LABELS = ["GIOI_TINH", "TUOI", "CAN_NANG", "CHIEU_CAO", "VAN_DONG", "MUC_TIEU", "CHE_DO_AN",
          "KIENG", "MON", "SO_LUONG", "DON_VI", "BUA", "NGAN_SACH"]
TAGS = ["O"] + [f"{p}-{lab}" for lab in LABELS for p in "BI"]
INTENTS = ["YEU_CAU_THUC_DON", "GHI_NHAT_KY", "DOI_MON"]
T2I = {t: i for i, t in enumerate(TAGS)}


def load(name):
    with open(ROOT / "data" / "nlp" / f"{name}.jsonl", encoding="utf-8") as f:
        return [json.loads(line) for line in f]


def device_name():
    if torch.cuda.is_available():
        return torch.cuda.get_device_name(0)
    cpu = platform.processor() or platform.machine()
    try:
        with open("/proc/cpuinfo") as f:
            cpu = next(line.split(":", 1)[1].strip() for line in f if line.startswith("model name"))
    except (OSError, StopIteration):
        pass
    return f"CPU ({cpu}, {torch.get_num_threads()} luồng)"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default="vinai/phobert-base-v2")
    ap.add_argument("--ner-epochs", type=int, default=15)
    ap.add_argument("--intent-epochs", type=int, default=6)
    ap.add_argument("--out", default=os.path.expanduser("~/phobert_out"))
    ap.add_argument("--ner-checkpoint", help="bỏ qua huấn luyện NER, nạp checkpoint đã có (ví dụ ~/phobert_out/ner/checkpoint-464)")
    ap.add_argument("--ner-train-seconds", type=float, help="thời gian huấn luyện NER đã đo, ghi vào kết quả khi dùng --ner-checkpoint")
    args = ap.parse_args()

    random.seed(0)
    np.random.seed(0)
    torch.manual_seed(0)
    train, val, test = load("train"), load("val"), load("test")
    tok = AutoTokenizer.from_pretrained(args.model)
    print(f"{len(train)}/{len(val)}/{len(test)} câu | thiết bị: {device_name()}", flush=True)

    # ---------- nhận diện thực thể: mảnh BPE đầu của mỗi âm tiết mang nhãn, các mảnh sau -100
    def encode_ner(r):
        ids, labels = [tok.cls_token_id], [-100]
        for w, t in zip(r["tokens"], r["tags"]):
            pieces = tok.encode(w, add_special_tokens=False) or [tok.unk_token_id]
            ids += pieces
            labels += [T2I[t]] + [-100] * (len(pieces) - 1)
        ids, labels = ids[:254] + [tok.sep_token_id], labels[:254] + [-100]
        return {"input_ids": ids, "attention_mask": [1] * len(ids), "labels": labels}

    ds = {n: [encode_ner(r) for r in rows] for n, rows in (("train", train), ("val", val))}

    def decode(pred_ids, enc):
        return [[TAGS[p] for p, lab in zip(ps, e["labels"]) if lab != -100] for ps, e in zip(pred_ids, enc)]

    def ner_metrics(p):
        gold = [[TAGS[lab] for lab in e["labels"] if lab != -100] for e in ds["val"]]
        return {"f1": f1_score(gold, decode(p.predictions.argmax(-1), ds["val"]))}

    common = dict(per_device_eval_batch_size=32, report_to=[], seed=0, disable_tqdm=True,
                  logging_strategy="epoch", use_cpu=not torch.cuda.is_available())
    ner = AutoModelForTokenClassification.from_pretrained(args.ner_checkpoint or args.model, num_labels=len(TAGS))
    targs = TrainingArguments(os.path.join(args.out, "ner"), learning_rate=5e-5, per_device_train_batch_size=16,
                              num_train_epochs=args.ner_epochs, weight_decay=0.01, warmup_ratio=0.1,
                              eval_strategy="epoch", save_strategy="epoch", load_best_model_at_end=True,
                              metric_for_best_model="f1", save_total_limit=1, **common)
    t0 = time.time()
    trainer = Trainer(model=ner, args=targs, train_dataset=ds["train"], eval_dataset=ds["val"],
                      data_collator=DataCollatorForTokenClassification(tok), compute_metrics=ner_metrics)
    if args.ner_checkpoint:
        ner_s = args.ner_train_seconds or 0.0
    else:
        trainer.train()
        ner_s = time.time() - t0
    print(f"NER xong sau {ner_s / 60:.1f} phút", flush=True)
    trainer.compute_metrics = None        # compute_metrics chấm theo nhãn của tập val; không dùng cho tập test

    subsets = {"test": test, "test_viet_tay": [r for r in test if r["source"] == "viet_tay"],
               "test_sinh_mau": [r for r in test if r["source"] == "sinh_mau"]}
    res = {}
    for name, rows in subsets.items():
        enc = [encode_ner(r) for r in rows]
        pred = decode(trainer.predict(enc).predictions.argmax(-1), enc)
        gold = [r["tags"] for r in rows]
        rep = classification_report(gold, pred, output_dict=True, zero_division=0)
        res[name] = {"n": len(rows), "ner_f1_micro": round(f1_score(gold, pred, average="micro"), 4),
                     "ner_f1_macro": round(f1_score(gold, pred, average="macro"), 4),
                     "per_label_f1": {k: round(v["f1-score"], 3) for k, v in rep.items() if not k.endswith("avg")}}
        print(name, res[name]["ner_f1_micro"], res[name]["ner_f1_macro"], flush=True)
    t0 = time.time()
    trainer.predict([encode_ner(r) for r in test])
    ms = 1000 * (time.time() - t0) / len(test)

    # ---------- ý định
    def encode_int(r):
        e = tok(r["text"], truncation=True, max_length=128)
        e["labels"] = INTENTS.index(r["intent"])
        return e

    di = {n: [encode_int(r) for r in rows] for n, rows in (("train", train), ("val", val))}
    clf = AutoModelForSequenceClassification.from_pretrained(args.model, num_labels=len(INTENTS))
    iargs = TrainingArguments(os.path.join(args.out, "intent"), learning_rate=3e-5, per_device_train_batch_size=16,
                              num_train_epochs=args.intent_epochs, eval_strategy="epoch", save_strategy="no", **common)
    t0 = time.time()
    tr_i = Trainer(model=clf, args=iargs, train_dataset=di["train"], eval_dataset=di["val"],
                   data_collator=DataCollatorWithPadding(tok))
    tr_i.train()
    int_s = time.time() - t0
    for name, rows in subsets.items():
        pred = tr_i.predict([encode_int(r) for r in rows]).predictions.argmax(-1)
        gold = [INTENTS.index(r["intent"]) for r in rows]
        res[name]["intent_acc"] = round(accuracy_score(gold, pred), 4)
        res[name]["intent_f1_macro"] = round(sk_f1(gold, pred, average="macro"), 4)

    out = {"model": args.model, "device": device_name(), "ner_epochs": args.ner_epochs, "intent_epochs": args.intent_epochs,
           "ner_train_seconds": round(ner_s, 1), "intent_train_seconds": round(int_s, 1),
           "ms_per_sentence": round(ms, 2), "results": res}
    path = ROOT / "results" / "m1_phobert.json"
    path.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({k: (v["ner_f1_micro"], v["intent_acc"]) for k, v in res.items()}), flush=True)
    print(f"-> {path.relative_to(ROOT)}", flush=True)


if __name__ == "__main__":
    main()
