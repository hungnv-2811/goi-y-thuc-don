"""M2. Các mô hình gợi ý dùng chung cho Food.com (đánh giá) và món Việt (ứng dụng).

- Popularity: xếp theo số lượt tương tác.
- ContentModel: biểu diễn món bằng TF-IDF đặc trưng (nguyên liệu, thẻ); hồ sơ người dùng = tổng vector
  các món đã tương tác; điểm = cosine.
- ALS: Matrix Factorization cho phản hồi ngầm (Hu, Koren, Volinsky 2008), độ tin cậy c = 1 + alpha.
- Hybrid: z-score từng người dùng rồi trộn alpha_u * MF + (1 - alpha_u) * content, alpha_u = n_u / (n_u + k):
  người dùng ít tương tác dựa nhiều vào content, nhiều tương tác dựa vào MF.
"""
import math

import numpy as np
import scipy.sparse as sp


def build_matrix(pairs, n_users, n_items):
    rows, cols = zip(*pairs) if pairs else ((), ())
    m = sp.csr_matrix((np.ones(len(rows), dtype=np.float32), (rows, cols)), shape=(n_users, n_items))
    m.data[:] = 1.0          # cặp trùng tính một lần
    return m


class Popularity:
    def fit(self, X):
        self.pop = np.asarray(X.sum(axis=0)).ravel().astype(np.float32)
        return self

    def score(self, users):
        return np.tile(self.pop, (len(users), 1))


class ContentModel:
    def __init__(self, item_features):
        f = sp.csr_matrix(item_features, dtype=np.float32)
        norms = np.sqrt(np.asarray(f.multiply(f).sum(axis=1)).ravel())
        norms[norms == 0] = 1
        self.F = sp.diags(1 / norms) @ f

    def fit(self, X):
        self.X = X
        return self

    def profile(self, users):
        p = self.X[users] @ self.F
        norms = np.sqrt(np.asarray(p.multiply(p).sum(axis=1)).ravel())
        norms[norms == 0] = 1
        return sp.diags(1 / norms) @ p

    def score(self, users):
        return (self.profile(users) @ self.F.T).toarray().astype(np.float32)


class ALS:
    def __init__(self, factors=64, reg=1.0, alpha=20.0, iterations=15, seed=0):
        self.factors, self.reg, self.alpha, self.iterations, self.seed = factors, reg, alpha, iterations, seed

    def fit(self, X, verbose=False):
        rng = np.random.default_rng(self.seed)
        n_u, n_i = X.shape
        self.U = (rng.standard_normal((n_u, self.factors)) * 0.01).astype(np.float64)
        self.V = (rng.standard_normal((n_i, self.factors)) * 0.01).astype(np.float64)
        Xt = X.T.tocsr()
        for it in range(self.iterations):
            self.U = self._half(X, self.V)
            self.V = self._half(Xt, self.U)
            if verbose:
                print(f"  ALS vòng {it + 1}/{self.iterations}")
        self.U, self.V = self.U.astype(np.float32), self.V.astype(np.float32)
        return self

    def _half(self, M, F):
        ftf = F.T @ F
        eye = self.reg * np.eye(self.factors)
        out = np.zeros((M.shape[0], self.factors))
        indptr, indices = M.indptr, M.indices
        for r in range(M.shape[0]):
            idx = indices[indptr[r]:indptr[r + 1]]
            if len(idx) == 0:
                continue
            fu = F[idx]
            out[r] = np.linalg.solve(ftf + self.alpha * (fu.T @ fu) + eye, (1 + self.alpha) * fu.sum(axis=0))
        return out

    def score(self, users):
        return self.U[users] @ self.V.T


def zscore(s):
    mu = s.mean(axis=1, keepdims=True)
    sd = s.std(axis=1, keepdims=True)
    sd[sd == 0] = 1
    return (s - mu) / sd


class Hybrid:
    """alpha_u * z(MF) + (1 - alpha_u) * z(content) [+ beta * z(log độ phổ biến)], alpha_u = n_u / (n_u + k)."""

    def __init__(self, mf, content, k=10.0, beta=0.0):
        self.mf, self.content, self.k, self.beta = mf, content, k, beta

    def fit(self, X):
        self.n = np.asarray(X.sum(axis=1)).ravel()
        pop = np.log1p(np.asarray(X.sum(axis=0)).ravel())
        self.zpop = ((pop - pop.mean()) / (pop.std() or 1)).astype(np.float32)
        return self

    def score(self, users):
        a = (self.n[users] / (self.n[users] + self.k))[:, None] if self.k > 0 else 1.0
        s = a * zscore(self.mf.score(users)) + (1 - a) * zscore(self.content.score(users))
        return s + self.beta * self.zpop[None, :] if self.beta else s


def evaluate(model, seen, targets, users=None, ks=(10, 20), batch=1000):
    """Xếp hạng toàn bộ món (bỏ món đã thấy), mỗi người dùng một món đích (leave-one-out).

    Trả về {k: (Recall@k, NDCG@k)} và mảng hạng của món đích (để phân tích theo nhóm người dùng)."""
    users = np.arange(seen.shape[0]) if users is None else np.asarray(users)
    kmax = max(ks)
    ranks = np.full(len(users), kmax + 1)
    for start in range(0, len(users), batch):
        u = users[start:start + batch]
        s = np.asarray(model.score(u), dtype=np.float32)
        s[seen[u].nonzero()] = -np.inf
        top = np.argpartition(-s, kmax, axis=1)[:, :kmax]
        order = np.take_along_axis(top, np.argsort(-np.take_along_axis(s, top, axis=1), axis=1), axis=1)
        hit = order == targets[u][:, None]
        has = hit.any(axis=1)
        ranks[start:start + len(u)][has] = hit[has].argmax(axis=1) + 1
    return metrics_from_ranks(ranks, ks), ranks


def metrics_from_ranks(ranks, ks=(10, 20)):
    out = {}
    for k in ks:
        hit = ranks <= k
        out[k] = (float(hit.mean()), float(np.where(hit, 1 / np.log2(ranks + 1), 0).mean()))
    return out


def recall_ci(ranks, k=10, z=1.96):
    """Khoảng tin cậy 95% của Recall@k (xấp xỉ chuẩn)."""
    p = float((ranks <= k).mean())
    half = z * math.sqrt(p * (1 - p) / len(ranks))
    return p - half, p + half


class AppCF:
    """Collaborative filtering trong ứng dụng: ALS trên phản hồi dương của mọi người dùng (giữ món, đã ăn, ghi
    nhật ký món trong danh mục). Chỉ huấn luyện khi đủ dữ liệu; trước đó M2 dùng content-based."""

    MIN_USERS, MIN_PER_USER = 3, 2

    def __init__(self, factors=8, reg=0.5, alpha=5.0, iterations=12):
        self.params = dict(factors=factors, reg=reg, alpha=alpha, iterations=iterations)
        self.model, self.users, self.items, self.n = None, {}, {}, {}
        self.info = {"trained": False, "reason": "chưa huấn luyện"}

    def fit(self, pairs, item_codes):
        """pairs: [(mã người dùng, mã món)] phản hồi dương; item_codes: các món trong danh mục."""
        import time
        t0 = time.perf_counter()
        items = {c: i for i, c in enumerate(item_codes)}
        per_user = {}
        for u, d in pairs:
            if d in items:
                per_user.setdefault(u, set()).add(d)
        per_user = {u: ds for u, ds in per_user.items() if len(ds) >= self.MIN_PER_USER}
        n_pairs = sum(len(ds) for ds in per_user.values())
        if len(per_user) < self.MIN_USERS:
            self.model = None
            self.info = {"trained": False, "users": len(per_user), "interactions": n_pairs,
                         "reason": f"cần ít nhất {self.MIN_USERS} người dùng, mỗi người ≥ {self.MIN_PER_USER} món đã giữ/ăn"}
            return self
        users = {u: i for i, u in enumerate(sorted(per_user))}
        X = build_matrix([(users[u], items[d]) for u, ds in per_user.items() for d in ds], len(users), len(items))
        self.model = ALS(**self.params).fit(X)
        self.users, self.items = users, items
        self.n = {u: len(ds) for u, ds in per_user.items()}
        self.info = {"trained": True, "users": len(users), "items": len(items), "interactions": n_pairs,
                     "density": round(n_pairs / (len(users) * len(items)), 4), "seconds": round(time.perf_counter() - t0, 3),
                     **self.params}
        return self

    def scores(self, uid):
        """{mã món: điểm} và số phản hồi dương của người dùng; (None, 0) nếu chưa có trong mô hình."""
        if self.model is None or uid not in self.users:
            return None, 0
        s = self.model.score(np.array([self.users[uid]]))[0]
        return {c: float(s[i]) for c, i in self.items.items()}, self.n[uid]
