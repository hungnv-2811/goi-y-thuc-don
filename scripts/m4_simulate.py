"""Thực nghiệm M4: LinUCB so với chọn ngẫu nhiên và ε-greedy trên 500 người dùng mô phỏng.

Mỗi người dùng có vector sở thích ẩn θ* trên đặc trưng món; xác suất giữ món p = sigmoid(θ*ᵀx + c).
Mỗi lượt: chọn ngẫu nhiên loại bữa, lấy 8 món ứng viên hợp bữa đó, chính sách chọn 1 món, nhận r ~ Bernoulli(p).
Regret lượt t = max p (trong 8 ứng viên) − p (món được chọn). 200 lượt mỗi người dùng.
Kết quả: results/m4_bandit.json (regret tích lũy theo lượt để vẽ biểu đồ).
"""
import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
from bandit import KINDS, EpsilonGreedy, LinUCB, context_features, dish_vector  # noqa: E402
from planner import MEAL_KIND, Catalog  # noqa: E402

USERS, ROUNDS, CANDS = 500, 200, 8
OUT = ROOT / "results" / "m4_bandit.json"


def main():
    cat = Catalog()
    codes = sorted(cat.dishes)
    X = np.array([dish_vector(cat.dishes[c], cat) for c in codes])
    by_kind = {k: [i for i, c in enumerate(codes) if k in cat.dishes[c].meals] for k in KINDS}
    dim = len(context_features(X[0], "trua"))
    policies = ["Ngẫu nhiên", "ε-greedy (ε=0,1)", "LinUCB α=0,1", "LinUCB α=0,5", "LinUCB α=1,0"]
    regret = {p: np.zeros((USERS, ROUNDS)) for p in policies}
    reward = {p: np.zeros((USERS, ROUNDS)) for p in policies}
    for u in range(USERS):
        rng = np.random.default_rng(u)
        theta = rng.normal(0, 1.5, X.shape[1])
        bias = rng.normal(-0.3, 0.5)
        meal_bias = {k: rng.normal(0, 0.5, 4) for k in KINDS}          # khẩu vị theo bữa (tương tác bữa × macro)
        # cùng chuỗi ngữ cảnh và ứng viên cho mọi chính sách (so sánh ghép cặp)
        ctx = [(KINDS[rng.integers(4)]) for _ in range(ROUNDS)]
        cands = [rng.choice(by_kind[k], size=min(CANDS, len(by_kind[k])), replace=False) for k in ctx]
        noise = rng.random((ROUNDS, CANDS))
        for name in policies:
            prng = np.random.default_rng(10_000 + u)
            if name.startswith("LinUCB"):
                model = LinUCB(dim, alpha=float(name.split("=")[1].replace(",", ".")))
            elif name.startswith("ε"):
                model = EpsilonGreedy(0.1, prng)
            for t in range(ROUNDS):
                arms, kind = cands[t], ctx[t]
                p = 1 / (1 + np.exp(-(X[arms] @ theta + X[arms][:, -4:] @ meal_bias[kind] + bias)))
                if name == "Ngẫu nhiên":
                    j = int(prng.integers(len(arms)))
                elif name.startswith("ε"):
                    j = model.choose(list(arms))
                else:
                    phis = np.array([context_features(X[a], kind) for a in arms])
                    j = model.choose(phis)
                r = float(noise[t, j] < p[j])
                if name.startswith("ε"):
                    model.update(int(arms[j]), r)
                elif name.startswith("LinUCB"):
                    model.update(context_features(X[arms[j]], kind), r)
                regret[name][u, t] = p.max() - p[j]
                reward[name][u, t] = r
        if (u + 1) % 100 == 0:
            print(f"{u + 1}/{USERS} người dùng")
    res = {"users": USERS, "rounds": ROUNDS, "candidates": CANDS, "feature_dim": int(dim), "policies": {}}
    for p in policies:
        cum = regret[p].cumsum(axis=1)
        res["policies"][p] = {
            "regret_tich_luy_tb": round(float(cum[:, -1].mean()), 2),
            "regret_tich_luy_sd": round(float(cum[:, -1].std()), 2),
            "ti_le_giu_mon_%": round(100 * float(reward[p].mean()), 1),
            "ti_le_giu_mon_50_luot_cuoi_%": round(100 * float(reward[p][:, -50:].mean()), 1),
            "duong_regret": [round(float(v), 3) for v in cum.mean(axis=0)[::5]],
        }
        print(p, {k: v for k, v in res["policies"][p].items() if k != "duong_regret"})
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"-> {OUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
