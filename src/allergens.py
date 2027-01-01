"""Hiểu món kiêng / dị ứng người dùng gõ và chỉ ra nguyên liệu, món phải loại.

Nguyên tắc: thà loại thừa còn hơn bỏ sót, và không bao giờ im lặng bỏ qua từ không hiểu.
- Nhóm dị ứng (đậu nành, gluten, hải sản, sữa…) gồm cả nguyên liệu không mang tên đó: đậu phụ, xì dầu, nước mắm…
- Gõ không dấu ("tom", "dau nanh") vẫn nhận; từ không dấu có nhiều nghĩa ("bo": bò hoặc bơ) thì loại mọi nghĩa.
- So theo cả từ: "cá" không khớp "cái", "bơ" không khớp "Cá thờn bơn".
- Từ không hiểu: resolve() trả về None, nơi gọi phải báo người dùng (UnknownExclusion).
Chỉ dựa trên công thức trong danh mục; không biết được nhiễm chéo hay thành phần ẩn của đồ mua sẵn.
Ý tưởng dừng khi gặp từ lạ và nhóm đồng nghĩa: bộ lọc của Porsona (nhánh update-final-project).
"""
import re
import unicodedata
from dataclasses import dataclass

from diets import food_groups
from nlu import strip_accents as fold

THIT, THUY_SAN = "Thịt và sản phẩm chế biến", "Thủy sản và sản phẩm chế biến"
TRUNG, SUA, DAU_MO = "Trứng và sản phẩm chế biến", "Sữa và sản phẩm chế biến", "Dầu, mỡ, bơ"


class UnknownExclusion(ValueError):
    """Có món kiêng / dị ứng mà hệ thống không hiểu: phải dừng, không được gợi ý như thể đã lọc."""

    def __init__(self, terms):
        self.terms = list(terms)
        super().__init__("Chưa hiểu món kiêng/dị ứng: " + ", ".join(f"“{t}”" for t in self.terms) +
                         ". Hãy sửa lại bằng tên nguyên liệu (ví dụ: đậu nành, tôm, sữa) hoặc xóa đi; "
                         "hệ thống không lập thực đơn khi chưa chắc đã lọc đúng.")


def norm(s):
    """Chữ thường NFC, bỏ dấu câu, gộp khoảng trắng; mỳ = mì."""
    s = unicodedata.normalize("NFC", str(s)).lower()
    s = re.sub(r"[^\w\s]", " ", s, flags=re.UNICODE)
    return re.sub(r"\s+", " ", s).strip().replace("mỳ", "mì")


def _words(name):
    return norm(name.lower().replace("bỏ da", "").replace("bỏ xương", ""))


def _has(text, phrase):
    return f" {phrase} " in f" {text} "


@dataclass(frozen=True)
class Group:
    """Một nhóm: tên gọi người dùng hay dùng, và cách nhận nguyên liệu (từ trong tên, nhóm VDD, nhóm chế độ ăn)."""
    label: str
    names: tuple
    words: tuple = ()
    cats: tuple = ()
    food: tuple = ()
    within: tuple = ()          # chỉ xét từ khóa trong các nhóm VDD này
    without: tuple = ()         # tên có từ này thì không thuộc nhóm
    dish_words: tuple = ()      # từ trong tên món
    oil_g: float = 0            # món có từ chừng này gam dầu mỡ


GROUPS = (
    Group("đậu nành", ("đậu nành", "đậu tương", "đỗ tương", "đậu nành lên men", "soy"),
          ("đậu tương", "đậu nành", "đậu phụ", "đậu hũ", "xì dầu", "nước tương", "tào phớ", "tương bần", "tương nếp")),
    Group("lạc (đậu phộng)", ("lạc", "đậu phộng", "đậu phụng", "peanut"), ("lạc", "đậu phộng")),
    Group("gluten, lúa mì", ("gluten", "lúa mì", "bột mì", "lúa mạch", "wheat"),
          ("mì", "lúa mì", "lúa mạch", "xì dầu", "nước tương", "bánh quy", "bánh bao"), without=("mì chính",)),
    Group("mì, bánh mì", ("mì",), ("mì",), without=("mì chính",), dish_words=("mì",)),
    Group("sữa", ("sữa", "sữa bò", "bơ sữa", "chế phẩm sữa", "lactose", "milk", "phô mai", "pho mát", "kem"),
          ("sữa", "bơ", "phô mai", "pho mát", "fomat", "kem"), (SUA,), ("sua",),
          without=("vú sữa", "quả bơ", "bơ thực vật", "đậu nành")),
    Group("trứng", ("trứng", "trứng gà", "trứng vịt", "egg"), ("trứng",), (TRUNG,), ("trung",)),
    Group("hải sản, thủy sản", ("hải sản", "thủy sản", "thuỷ sản", "đồ biển", "seafood"),
          ("mắm", "tôm", "cua", "cá", "mực", "ốc"), (THUY_SAN,), ("thuy_san",)),
    Group("cá", ("cá", "fish"), ("cá", "nước mắm", "mắm cá", "ruốc cá", "lươn", "chạch")),
    Group("giáp xác", ("giáp xác", "tôm cua"), ("tôm", "cua", "ghẹ", "tép", "cáy", "rạm")),
    Group("động vật có vỏ", ("động vật có vỏ", "hải sản có vỏ", "đồ có vỏ", "nhuyễn thể", "shellfish"),
          ("tôm", "cua", "ghẹ", "tép", "cáy", "rạm", "mực", "bạch tuộc", "ốc", "sò", "hến", "ngao", "nghêu", "trai",
           "trùng trục", "hàu", "vẹm")),
    Group("nước mắm, mắm", ("mắm", "nước mắm"), ("mắm",)),
    Group("các loại hạt", ("hạt", "quả hạch", "hạnh nhân", "nuts"),
          ("lạc", "đậu phộng", "vừng", "mè", "hạt điều", "điều", "hạnh nhân", "óc chó", "hạt dẻ", "mắc ca", "hạt dưa",
           "hạt bí", "dừa")),
    Group("vừng (mè)", ("vừng", "mè", "sesame"), ("vừng", "mè")),
    Group("thịt", ("thịt", "đồ mặn"), (), (THIT,), ("thit",)),
    Group("thịt đỏ", ("thịt đỏ",), ("giò", "chả lợn", "patê"), (), ("thit_do",)),
    Group("thịt bò", ("bò", "thịt bò", "beef"), ("bò", "bê"), within=(THIT,)),
    Group("thịt lợn", ("lợn", "heo", "thịt lợn", "thịt heo", "pork"),
          ("lợn", "heo", "giò", "chả", "xúc xích", "lạp xường", "patê", "ba tê", "mỡ"), within=(THIT, DAU_MO)),
    Group("thịt gà", ("gà", "thịt gà", "chicken"), ("gà", "patê"), within=(THIT,)),
    Group("gia cầm", ("gia cầm", "thịt gia cầm"), ("gà", "vịt", "ngan", "ngỗng", "chim", "patê"), within=(THIT,)),
    Group("nội tạng", ("nội tạng", "lòng", "phủ tạng", "lòng mề"),
          ("gan", "tim", "lòng", "dạ dày", "bầu dục", "cật", "óc", "phổi", "tiết", "mề", "lưỡi", "patê"), within=(THIT,)),
    Group("đồ cay", ("cay", "ớt"), ("ớt", "tương ớt", "hạt tiêu", "hồ tiêu"), dish_words=("cay", "sa tế")),
    Group("đồ ngọt", ("ngọt", "đường", "bánh kẹo"), ("đường kính", "đường", "mật ong", "sữa đặc", "có đường"),
          ("Đồ ngọt (đường, bánh, mứt, kẹo)",), ("do_ngot",), without=("không đường",)),
    Group("đồ chiên rán", ("chiên", "rán", "chiên rán", "chiên xào", "dầu mỡ", "nhiều dầu mỡ"),
          dish_words=("rán", "chiên", "quay"), oil_g=10),
    Group("đồ chế biến sẵn", ("chế biến sẵn", "đồ hộp", "thực phẩm chế biến sẵn"), food=("che_bien_san",)),
    Group("tinh bột", ("tinh bột",), food=("ngu_coc", "khoai_cu")),
    Group("nấm", ("nấm",), ("nấm", "mộc nhĩ")),
    Group("mì chính", ("mì chính", "bột ngọt", "msg"), ("mì chính", "bột ngọt", "bột nêm", "hạt nêm")),
    Group("rau mùi", ("rau mùi", "ngò", "ngò rí", "mùi ta", "mùi"), ("rau mùi", "mùi tàu", "ngò")),
    Group("quả bơ", ("quả bơ", "trái bơ", "avocado"), ("quả bơ",)),
    Group("bơ", ("bơ", "butter"), ("bơ",)),
)

# từ đệm đứng đầu không mang nghĩa
_LEAD = re.compile(r"^(?:tôi|mình|em|bị|dị ứng|di ung|kiêng|kieng|không|khong|ăn|an|uống|uong|được|duoc|dùng|dung|có|co|với|voi|"
                   r"món|mon|nào|nao|gì|gi|thứ|thu|đồ|do|các|cac|loại|loai|những|nhung|mọi|moi|thực phẩm|thuc pham|con|quả|trái)\s+")


def split_terms(terms):
    """'tôm, cua và lạc' -> ['tôm', 'cua', 'lạc']; bỏ trùng, giữ thứ tự."""
    out = []
    for t in terms or ():
        out += [x.strip() for x in re.split(r"[,;/\n+]|\s(?:và|va|hoặc|hoac|với|lẫn)\s", str(t)) if x.strip(" .")]
    return list(dict.fromkeys(out))


@dataclass(frozen=True)
class Match:
    term: str
    label: str
    codes: frozenset            # mã nguyên liệu bị loại
    dishes: frozenset           # mã món bị loại vì tên món hoặc cách nấu


class ExclusionIndex:
    """Chỉ mục trên một phiên bản danh mục (Catalog tạo khi cần, kết quả từng từ được nhớ lại)."""

    def __init__(self, cat):
        self.cat = cat
        self.ing = {c: _words(i["name"]) for c, i in cat.ing.items()}
        self.dish = {c: _words(d.name) for c, d in cat.dishes.items()}
        self.ing_f = {c: fold(n) for c, n in self.ing.items()}
        self.dish_f = {c: fold(n) for c, n in self.dish.items()}
        self.cache = {}

    def _group(self, g):
        codes = set()
        for c, name in self.ing.items():
            cat = self.cat.ing[c]["category"]
            bare = f" {name} "
            for w in g.without:                       # "mì chính" không phải mì, "quả bơ" không phải sữa
                bare = bare.replace(f" {w} ", "  ")
            if cat in g.cats or (set(g.food) & food_groups(self.cat.ing[c]["name"], cat) and (bare.strip() or not g.without)):
                codes.add(c)
            elif (not g.within or cat in g.within) and any(_has(bare, w) for w in g.words):
                codes.add(c)
        dishes = {c for c, n in self.dish.items() if any(_has(n, w) for w in g.dish_words)}
        if g.oil_g:
            dishes |= {c for c, d in self.cat.dishes.items()
                       if sum(ln.default for ln in d.lines if self.cat.ing[ln.code]["category"] == DAU_MO) >= g.oil_g}
        return codes, dishes

    def _one(self, t):
        """Một cụm đã chuẩn hóa -> (nhãn, nguyên liệu, món) hoặc None."""
        plain = t == fold(t)                          # gõ không dấu: so bỏ dấu, gộp mọi nghĩa
        key = fold if plain else (lambda s: s)
        groups = [g for g in GROUPS if any(key(norm(n)) == t for n in g.names)]
        labels, codes, dishes = [], set(), set()
        for g in groups:
            c, d = self._group(g)
            labels.append(g.label)
            codes |= c
            dishes |= d
        if not groups or plain:
            hit_i = {c for c, n in (self.ing_f if plain else self.ing).items() if _has(n, t)}
            hit_d = {c for c, n in (self.dish_f if plain else self.dish).items() if _has(n, t)}
            if (hit_i or hit_d) and not labels:
                labels.append(t)
            codes |= hit_i
            dishes |= hit_d
        return (" / ".join(labels), codes, dishes) if labels else None

    def resolve(self, term):
        """Trả về Match, hoặc None nếu không hiểu (kể cả chỉ hiểu một phần)."""
        t = norm(term)
        if t in self.cache:
            return self.cache[t]
        got, cur = None, t
        while cur and got is None:
            got = self._one(cur)
            if got is None:
                cut = _LEAD.sub("", cur)
                if cut == cur:
                    break
                cur = cut
        if got is None and cur:                       # "tôm cua", "trứng sữa": ghép từ các cụm hiểu được
            got = self._segments(cur.split())
        m = Match(term, got[0], frozenset(got[1]), frozenset(got[2])) if got else None
        if len(self.cache) >= 2000:                   # từ lạ do người dùng gõ: không nhớ mãi
            self.cache.clear()
        self.cache[t] = m
        return m

    def _segments(self, words):
        if len(words) > 6:
            return None
        labels, codes, dishes, i = [], set(), set(), 0
        while i < len(words):
            for j in range(len(words), i, -1):
                one = self._one(" ".join(words[i:j]))
                if one:
                    labels.append(one[0])
                    codes |= one[1]
                    dishes |= one[2]
                    i = j
                    break
            else:
                return None
        return ", ".join(labels), codes, dishes

    def resolve_all(self, terms):
        """-> ([Match], [từ không hiểu])."""
        ok, unknown = [], []
        for t in split_terms(terms):
            m = self.resolve(t)
            if m is None:
                unknown.append(t)
            else:
                ok.append(m)
        return ok, unknown

    def require(self, terms):
        ok, unknown = self.resolve_all(terms)
        if unknown:
            raise UnknownExclusion(unknown)
        return ok

    @staticmethod
    def hits(match, dish):
        return dish.code in match.dishes or any(ln.code in match.codes for ln in dish.lines)

    def explain(self, terms):
        """Cho giao diện: mỗi từ được hiểu là gì, loại bao nhiêu món, vì nguyên liệu nào."""
        out = []
        active = [d for c, d in self.cat.dishes.items() if c not in self.cat.inactive]
        for t in split_terms(terms):
            m = self.resolve(t)
            if m is None:
                out.append({"term": t, "ok": False})
                continue
            ds = [d for d in active if self.hits(m, d)]
            used = sorted({self.cat.ing[ln.code]["name"].strip() for d in ds for ln in d.lines if ln.code in m.codes})
            out.append({"term": t, "ok": True, "label": m.label, "dishes": len(ds), "total": len(active), "ingredients": used})
        return out


CUE = re.compile(r"dị ứng|di ung|kiêng|kieng|(?:không|khong|ko|k)\s+(?:ăn|an|uống|uong)\s+(?:được|duoc|dc)|"
                  r"(?:không|khong|ko)\s+(?:ăn|an|uống|uong|dùng|dung)|tránh|sốc phản vệ|nổi mẩn", re.I)


def missed_in_text(index, text, found):
    """Câu có nhắc dị ứng/kiêng nhưng M1 trích thiếu -> danh sách đoạn cần người dùng xem lại."""
    have = [m for m in (index.resolve(t) for t in split_terms(found)) if m]
    missed, cues = [], [c for c in CUE.finditer(text) if not re.match(r"\s*(?:gì(?!\s+có)|nữa|sáng|trưa|tối)\b", text[c.end():])]
    for k, cue in enumerate(cues):
        end = cues[k + 1].start() if k + 1 < len(cues) else len(text)
        clause = re.split(r"[.;!?\n]|\b(?:chỉ|nhưng|muốn|nên|và muốn|ngân sách|khoảng)\b", text[cue.end():end])[0]
        for part in split_terms([clause]):
            m = index.resolve(part)
            if m and not any(m.codes <= h.codes and m.dishes <= h.dishes for h in have):
                missed.append(part)
    if cues and not found and not missed:
        missed.append(text[cues[0].start():cues[0].start() + 40].strip())
    return list(dict.fromkeys(missed))
