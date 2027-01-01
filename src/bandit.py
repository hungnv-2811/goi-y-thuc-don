"""M4. Học sở thích từ phản hồi bằng contextual bandit (LinUCB, Li và cộng sự 2010).

Mỗi lần hệ thống đưa một món vào bữa là một lượt kéo "cánh tay"; phần thưởng r = 1 nếu người dùng giữ món
(hoặc bấm thích), 0 nếu đổi/bỏ. Đặc trưng φ(món, bữa) gồm nhóm món, nguồn đạm, tỉ lệ macro và tương tác với
loại bữa, nên học được từ món này suy ra món tương tự (khác ε-greedy học riêng từng món).

LinUCB dùng chung tham số θ cho mọi món:  A = λI + Σ φφᵀ,  b = Σ r·φ,  θ = A⁻¹b
điểm = θᵀφ + α·sqrt(φᵀA⁻¹φ). A⁻¹ cập nhật bằng công thức Sherman–Morrison.
"""
import json

import numpy as np

NHOM = ["mon_nuoc", "mon_sang", "mon_chinh", "mon_man", "mon_rau", "canh", "tinh_bot", "trai_cay",
        "trang_mieng", "do_uong", "mon_phu"]
PROTEIN = ["thit_do", "thit", "thuy_san", "trung", "sua", "dau_do"]
KINDS = ["sang", "trua", "toi", "phu"]


def dish_vector(dish, catalog):
    """Đặc trưng nội dung của món (dùng cho cả content-based M2 và LinUCB)."""
    p = catalog.portion(dish.code)
    kcal = max(p.nutrients["energy_kcal"], 1)
    v = [1.0 if dish.nhom == n else 0.0 for n in NHOM]
    v += [1.0 if g in dish.groups else 0.0 for g in PROTEIN]
    v += [1.0 if "che_bien_san" in dish.groups else 0.0, 1.0 if "do_ngot" in dish.groups else 0.0]
    v += [p.nutrients["protein_g"] * 4 / kcal, p.nutrients["fat_g"] * 9 / kcal, p.nutrients["carb_g"] * 4 / kcal,
          min(kcal / 600, 1.5)]
    return np.array(v)


def context_features(x, kind):
    """φ = [x, x_macro ⊗ loại bữa, 1]: cùng món có thể hợp bữa sáng nhưng không hợp bữa tối. x: một món hoặc ma trận món."""
    k = np.array([1.0 if kind == m else 0.0 for m in KINDS])
    return np.concatenate([x, np.kron(k, x[..., -4:]), np.ones((*x.shape[:-1], 1))], axis=-1)


class LinUCB:
    def __init__(self, dim, alpha=0.5, lam=1.0):
        self.alpha = alpha
        self.A_inv = np.eye(dim) / lam
        self.b = np.zeros(dim)

    @property
    def theta(self):
        return self.A_inv @ self.b

    def scores(self, phis):
        phis = np.atleast_2d(phis)
        mean = phis @ self.theta
        width = np.sqrt(((phis @ self.A_inv) * phis).sum(axis=1))
        return mean + self.alpha * width, mean

    def choose(self, phis):
        return int(np.argmax(self.scores(phis)[0]))

    def update(self, phi, reward):
        av = self.A_inv @ phi
        self.A_inv -= np.outer(av, av) / (1.0 + phi @ av)
        self.b += reward * phi

    def to_json(self):
        return json.dumps({"alpha": self.alpha, "A_inv": self.A_inv.tolist(), "b": self.b.tolist()})

    @classmethod
    def from_json(cls, s):
        d = json.loads(s)
        m = cls(len(d["b"]), d["alpha"])
        m.A_inv, m.b = np.array(d["A_inv"]), np.array(d["b"])
        return m


class EpsilonGreedy:
    """Đối chứng: ước lượng tỉ lệ giữ của từng món riêng rẽ, khám phá ngẫu nhiên với xác suất ε."""

    def __init__(self, eps=0.1, rng=None):
        self.eps, self.rng = eps, rng or np.random.default_rng(0)
        self.n, self.s = {}, {}

    def choose(self, arms):
        if self.rng.random() < self.eps:
            return int(self.rng.integers(len(arms)))
        est = [self.s.get(a, 0) / self.n[a] if self.n.get(a) else 0.5 for a in arms]
        return int(np.argmax(est))

    def update(self, arm, reward):
        self.n[arm] = self.n.get(arm, 0) + 1
        self.s[arm] = self.s.get(arm, 0) + reward


def dish_features(catalog):
    """(mã món, ma trận đặc trưng) của cả danh mục; ứng dụng tính một lần cho mỗi phiên bản danh mục."""
    codes = sorted(c for c, d in catalog.dishes.items() if d.lines)
    return codes, np.array([dish_vector(catalog.dishes[c], catalog) for c in codes])


class PreferenceModel:
    """Điểm sở thích [0, 1] cho từng món, dùng làm s_j trong MILP (M3).

    M2 trong ứng dụng: content-based (độ tương đồng với món đã giữ/đổi), trộn với Matrix Factorization huấn luyện
    trên phản hồi của mọi người dùng khi đã đủ dữ liệu: (1 − a)·content + a·MF, a = n_u / (n_u + 5).
    M4: LinUCB; trọng số LinUCB tăng theo số phản hồi n: w = n / (n + 10)."""

    def __init__(self, catalog, state=None, alpha=0.5, features=None):
        self.codes, self.X = features if features is not None else dish_features(catalog)
        norms = np.linalg.norm(self.X, axis=1, keepdims=True)
        self.Xn = self.X / np.where(norms == 0, 1, norms)
        self.idx = {c: i for i, c in enumerate(self.codes)}
        dim = len(context_features(self.X[0], "trua"))
        st = json.loads(state) if state else {}
        self.bandit = LinUCB.from_json(st["bandit"]) if st.get("bandit") else LinUCB(dim, alpha)
        self.liked, self.disliked = st.get("liked", []), st.get("disliked", [])
        self.n = st.get("n", 0)

    def state(self):
        return json.dumps({"bandit": self.bandit.to_json(), "liked": self.liked, "disliked": self.disliked, "n": self.n})

    def feedback(self, dish_code, reward, kind="trua"):
        if dish_code not in self.idx:            # món ngoài danh mục (ghi theo bảng Viện Dinh dưỡng)
            return
        self.bandit.update(context_features(self.X[self.idx[dish_code]], kind), float(reward))
        if reward > 0.5:                         # đã thích lại thì không còn là món bị chê
            self.disliked = [c for c in self.disliked if c != dish_code]
        (self.liked if reward > 0.5 else self.disliked).append(dish_code)
        self.liked, self.disliked = self.liked[-50:], self.disliked[-50:]
        self.n += 1

    def content_scores(self):
        s = np.zeros(len(self.codes))
        liked = [self.idx[c] for c in self.liked if c in self.idx]
        disliked = [self.idx[c] for c in self.disliked if c in self.idx]
        if liked:
            s += self.Xn @ self.Xn[liked].mean(axis=0)
        if disliked:
            s -= self.Xn @ self.Xn[disliked].mean(axis=0)
        return s

    def scores(self, kind="trua", mf=None, mf_n=0):
        """mf: {mã món: điểm MF} của người dùng này (None nếu MF chưa huấn luyện hoặc người dùng chưa có trong MF)."""
        ucb, _ = self.bandit.scores(context_features(self.X, kind))
        w = self.n / (self.n + 10)
        m2 = _minmax(self.content_scores())
        if mf:
            a = mf_n / (mf_n + 5)
            m2 = (1 - a) * m2 + a * _minmax(np.array([mf.get(c, 0.0) for c in self.codes]))
        mix = w * _minmax(ucb) + (1 - w) * m2
        out = {c: float(v) for c, v in zip(self.codes, mix)}
        for c in self.disliked[-10:]:            # món vừa bị đổi: hạ điểm mạnh để không gợi ý lại ngay
            out[c] = 0.0
        return out


def _minmax(v):
    lo, hi = float(np.min(v)), float(np.max(v))
    return np.full_like(v, 0.5) if hi - lo < 1e-9 else (v - lo) / (hi - lo)
