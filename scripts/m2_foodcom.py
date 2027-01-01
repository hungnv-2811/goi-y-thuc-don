"""Thực nghiệm M2 trên Food.com: Popularity, Content-based, ALS (Matrix Factorization), Hybrid.

Giao thức: leave-one-out theo thời gian (scripts/prepare_foodcom.py), xếp hạng toàn bộ 37.851 món, bỏ món đã
tương tác. Chọn siêu tham số trên val (huấn luyện trên train); đánh giá test sau khi huấn luyện lại trên train + val.
Kết quả: results/m2_foodcom.json
"""
import csv
import json
import os
import sys
import time
from pathlib import Path

for _v in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS"):   # tránh tranh luồng BLAS
    os.environ.setdefault(_v, "4")

import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
from recsys import ALS, ContentModel, Hybrid, Popularity, build_matrix, evaluate, recall_ci  # noqa: E402

DATA = ROOT / "data" / "foodcom" / "processed"
OUT = ROOT / "results" / "m2_foodcom.json"
BUCKETS = [(0, 5, "≤5"), (6, 20, "6–20"), (21, 10 ** 9, ">20")]


def load(name):
    with open(DATA / f"{name}.csv", encoding="utf-8", newline="") as f:
        return [(r["user_id"], r["recipe_id"]) for r in csv.DictReader(f)]


def main():
    t_all = time.time()
    train, val, test = load("train"), load("val"), load("test")
    users = sorted({u for u, _ in train})
    uix = {u: i for i, u in enumerate(users)}
    recipes = {}
    with open(DATA / "recipes.csv", encoding="utf-8", newline="") as f:
        for r in csv.DictReader(f):
            recipes[r["recipe_id"]] = r
    items = sorted(recipes)
    iix = {i: k for k, i in enumerate(items)}
    nu, ni = len(users), len(items)

    tr = [(uix[u], iix[i]) for u, i in train]
    X_tr = build_matrix(tr, nu, ni)
    X_trval = build_matrix(tr + [(uix[u], iix[i]) for u, i in val], nu, ni)
    t_val = np.zeros(nu, dtype=np.int64)
    t_test = np.zeros(nu, dtype=np.int64)
    for u, i in val:
        t_val[uix[u]] = iix[i]
    for u, i in test:
        t_test[uix[u]] = iix[i]

    docs = []
    for i in items:
        r = recipes[i]
        toks = ["ing_" + t.strip().replace(" ", "_") for t in r["ingredients"].split("|") if t.strip()]
        toks += ["tag_" + t.strip() for t in r["tags"].split("|") if t.strip()]
        docs.append(" ".join(toks))
    feats = TfidfVectorizer(token_pattern=r"\S+", min_df=2, sublinear_tf=True).fit_transform(docs)
    print(f"{nu} người dùng, {ni} món, {feats.shape[1]} đặc trưng nội dung")

    res = {"setup": {"users": nu, "items": ni, "train": len(train), "val": len(val), "test": len(test),
                     "content_features": int(feats.shape[1])}, "val": {}, "test": {}}

    def run(name, model, X, targets, split):
        t0 = time.time()
        m, ranks = evaluate(model, X, targets)
        res[split][name] = {"recall@10": m[10][0], "ndcg@10": m[10][1], "recall@20": m[20][0], "ndcg@20": m[20][1],
                            "eval_seconds": round(time.time() - t0, 1)}
        print(f"[{split}] {name:28} R@10 {m[10][0]:.4f}  N@10 {m[10][1]:.4f}  R@20 {m[20][0]:.4f}  ({time.time() - t0:.0f} s)")
        return m, ranks

    # ---------- chọn siêu tham số trên val ----------
    run("Popularity", Popularity().fit(X_tr), X_tr, t_val, "val")
    cb_tr = ContentModel(feats).fit(X_tr)
    run("Content-based", cb_tr, X_tr, t_val, "val")

    grid = [(64, 1.0, 2.0), (64, 1.0, 5.0), (64, 1.0, 10.0), (64, 10.0, 5.0), (64, 10.0, 10.0), (32, 1.0, 5.0)]
    best = None
    for f, reg, alpha in grid:
        t0 = time.time()
        als = ALS(f, reg, alpha, iterations=10).fit(X_tr)
        fit_s = time.time() - t0
        m, _ = run(f"ALS f={f} reg={reg} a={alpha}", als, X_tr, t_val, "val")
        res["val"][f"ALS f={f} reg={reg} a={alpha}"]["fit_seconds"] = round(fit_s, 1)
        if best is None or m[10][1] > best[0]:
            best = (m[10][1], f, reg, alpha, als)
    _, f, reg, alpha, als_best = best
    res["chosen"] = {"factors": f, "reg": reg, "alpha": alpha}

    best_k = None
    for k in (1, 3, 10, 30, 100):
        m, _ = run(f"Hybrid k={k}", Hybrid(als_best, cb_tr, k).fit(X_tr), X_tr, t_val, "val")
        if best_k is None or m[10][1] > best_k[0]:
            best_k = (m[10][1], k)
    res["chosen"]["hybrid_k"] = best_k[1]
    best_b = None
    for beta in (0.1, 0.25, 0.5, 1.0):
        m, _ = run(f"Hybrid k={best_k[1]} beta={beta}", Hybrid(als_best, cb_tr, best_k[1], beta).fit(X_tr), X_tr, t_val, "val")
        if best_b is None or m[10][1] > best_b[0]:
            best_b = (m[10][1], beta)
    res["chosen"]["hybrid_beta"] = best_b[1]

    # ---------- test: huấn luyện lại trên train + val ----------
    n_train = np.asarray(X_trval.sum(axis=1)).ravel()
    pop = Popularity().fit(X_trval)
    cb = ContentModel(feats).fit(X_trval)
    t0 = time.time()
    als = ALS(f, reg, alpha, iterations=15).fit(X_trval)
    fit_s = time.time() - t0
    models = {"Popularity": pop, "Content-based": cb, f"MF (ALS, f={f})": als,
              f"Hybrid MF + content (k={best_k[1]})": Hybrid(als, cb, best_k[1]).fit(X_trval),
              f"Hybrid + phổ biến (β={best_b[1]})": Hybrid(als, cb, best_k[1], best_b[1]).fit(X_trval)}
    by_bucket = {}
    for name, model in models.items():
        _, ranks = run(name, model, X_trval, t_test, "test")
        lo, hi = recall_ci(ranks)
        res["test"][name]["recall@10_ci95"] = [round(lo, 4), round(hi, 4)]
        by_bucket[name] = {}
        for a, b, label in BUCKETS:
            mask = (n_train >= a) & (n_train <= b)
            by_bucket[name][label] = {"users": int(mask.sum()), "recall@10": float((ranks[mask] <= 10).mean())}
    res["test_by_activity"] = by_bucket
    res["als_fit_seconds"] = round(fit_s, 1)
    res["total_minutes"] = round((time.time() - t_all) / 60, 1)
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(by_bucket, ensure_ascii=False, indent=1))
    print(f"-> {OUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
