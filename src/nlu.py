"""M1. Hiểu yêu cầu tiếng Việt: phân loại ý định + nhận diện thực thể (BIO) + chuẩn hóa thành JSON.

Mô hình chạy trên CPU: CRF (sklearn-crfsuite) cho nhãn BIO, hồi quy logistic trên TF-IDF n-gram ký tự cho ý định.
Đối chứng: RuleNLU (từ điển + biểu thức chính quy). PhoBERT huấn luyện trên Colab (notebooks/m1_phobert_colab.ipynb).
"""
import difflib
import json
import pickle
import re
import unicodedata
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
NLP = ROOT / "data" / "nlp"
MODEL_PATH = ROOT / "models" / "m1_crf.pkl"
MARK = re.compile(r"\[([^\]]+)\]\(([A-Z_]+)\)")
TOKEN = re.compile(r"\w+|[^\w\s]")

LABELS = ["GIOI_TINH", "TUOI", "CAN_NANG", "CHIEU_CAO", "VAN_DONG", "MUC_TIEU", "CHE_DO_AN",
          "KIENG", "MON", "SO_LUONG", "DON_VI", "BUA", "NGAN_SACH"]
INTENTS = ["YEU_CAU_THUC_DON", "GHI_NHAT_KY", "DOI_MON"]


# ---------------------------------------------------------------- dữ liệu

def parse_marked(marked):
    text, spans, pos = "", [], 0
    for m in MARK.finditer(marked):
        text += marked[pos:m.start()]
        start = len(text)
        text += m.group(1)
        spans.append({"start": start, "end": len(text), "label": m.group(2), "text": m.group(1)})
        pos = m.end()
    text += marked[pos:]
    return text, spans


def tokenize(text):
    return [(m.group(), m.start(), m.end()) for m in TOKEN.finditer(text)]


def bio(text, spans):
    tokens, tags = [], []
    for tok, s, _ in tokenize(text):
        tag = "O"
        for sp in spans:
            if sp["start"] <= s < sp["end"]:
                tag = ("B-" if s == sp["start"] else "I-") + sp["label"]
        tokens.append(tok)
        tags.append(tag)
    return tokens, tags


def record(intent, marked, source, template=None):
    text, spans = parse_marked(marked)
    tokens, tags = bio(text, spans)
    r = {"text": text, "intent": intent, "entities": spans, "tokens": tokens, "tags": tags, "source": source}
    if template is not None:
        r["template"] = template
    return r


def load_split(name):
    with open(NLP / f"{name}.jsonl", encoding="utf-8") as f:
        return [json.loads(line) for line in f]


def spans_from_tags(tokens_pos, tags):
    """Nhãn BIO trên token -> [(nhãn, start, end)] theo ký tự."""
    out, cur = [], None
    for (_, s, e), t in zip(tokens_pos, tags):
        if t.startswith("B-") or (t.startswith("I-") and (cur is None or cur[0] != t[2:])):
            if cur:
                out.append(tuple(cur))
            cur = [t[2:], s, e]
        elif t.startswith("I-"):
            cur[2] = e
        else:
            if cur:
                out.append(tuple(cur))
            cur = None
    if cur:
        out.append(tuple(cur))
    return out


# ---------------------------------------------------------------- từ điển dùng chung

def strip_accents(s):
    s = unicodedata.normalize("NFD", s.lower()).replace("đ", "d")
    return "".join(c for c in s if unicodedata.category(c) != "Mn")


UNITS = {"bát", "tô", "đĩa", "suất", "phần", "cái", "chiếc", "quả", "trái", "cốc", "ly", "hộp", "ổ", "gói", "củ",
         "miếng", "lát", "xiên", "cuốn", "chén", "bắp", "lon", "nắm", "g", "gam", "gram", "kg", "ml"}
MEALS = {"sáng": "sang", "trưa": "trua", "tối": "toi", "chiều": "phu", "phụ": "phu", "đêm": "toi", "khuya": "toi"}
NUM_WORDS = {"một": 1, "hai": 2, "ba": 3, "bốn": 4, "năm": 5, "sáu": 6, "bảy": 7, "tám": 8, "chín": 9, "mười": 10,
             "nửa": 0.5, "rưỡi": 0.5}
GOALS = [("giảm", "giam_can"), ("siết", "giam_can"), ("xuống", "giam_can"), ("bớt", "giam_can"),
         ("tăng cơ", "tang_can"), ("tăng", "tang_can"), ("giữ", "giu_can"), ("duy trì", "giu_can"), ("săn chắc", "giu_can")]
DIET_WORDS = [("thuần chay", "thuan_chay"), ("chay có cá", "chay_co_ca"), ("chay linh hoạt", "linh_hoat"),
              ("linh hoạt", "linh_hoat"), ("chay", "an_chay"), ("keto", "keto"), ("low carb", "it_tinh_bot"),
              ("ít tinh bột", "it_tinh_bot"), ("địa trung hải", "dia_trung_hai"), ("paleo", "paleo"),
              ("eat clean", "nguyen_chat"), ("ăn sạch", "nguyen_chat"), ("nguyên chất", "nguyen_chat")]
ACTIVITY_WORDS = [("ít vận động", "it_van_dong"), ("văn phòng", "it_van_dong"), ("ngồi", "it_van_dong"),
                  ("không tập", "it_van_dong"), ("lái xe", "it_van_dong"), ("thợ", "rat_nhieu"),
                  ("công trường", "rat_nhieu"), ("lao động", "rat_nhieu"), ("vận động viên", "rat_nhieu"),
                  ("hằng ngày", "nhieu"), ("mỗi ngày", "nhieu"), ("crossfit", "nhieu"), ("6 buổi", "nhieu"),
                  ("5 buổi", "vua"), ("4 buổi", "vua"), ("3 buổi", "vua"), ("gym", "vua"), ("tạ", "vua"),
                  ("2 buổi", "nhe"), ("đi bộ", "nhe"), ("yoga", "nhe"), ("chạy", "vua"), ("bơi", "vua"), ("đá bóng", "vua")]


def gazetteer():
    """Tên món (danh mục + biến thể thường gặp) để làm đặc trưng CRF và cho luật đối chứng."""
    import csv
    names = set()
    with open(ROOT / "data" / "dishes_catalog.csv", encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            n = re.sub(r"\s*\(.*\)", "", r["ten_mon"]).lower()
            names.add(n)
            names.add(" ".join(n.split()[:2]))
    names |= {"cơm", "phở", "bún", "xôi", "chè", "cháo", "trứng", "sữa", "chuối", "táo", "cam", "khoai lang",
              "bánh mì", "bánh mỳ", "canh", "rau", "gà", "cá", "thịt", "đậu phụ", "mì", "miến"}
    return {tuple(n.split()) for n in names if n}


GAZ = None


def _gaz():
    global GAZ
    if GAZ is None:
        GAZ = gazetteer()
    return GAZ


def gaz_tags(words):
    """Đánh dấu B/I cho các cụm khớp dài nhất với từ điển món."""
    g, low = _gaz(), [w.lower() for w in words]
    out, i = ["O"] * len(words), 0
    maxlen = max(len(x) for x in g)
    while i < len(words):
        for n in range(min(maxlen, len(words) - i), 0, -1):
            if tuple(low[i:i + n]) in g:
                out[i] = "B"
                for k in range(i + 1, i + n):
                    out[k] = "I"
                i += n
                break
        else:
            i += 1
    return out


# ---------------------------------------------------------------- CRF

def _shape(w):
    return re.sub(r"\d+", "0", re.sub(r"[^\W\d_]+", lambda m: "A" if m.group()[0].isupper() else "a", w))


def word_features(words, i, gz):
    w = words[i]
    lw = w.lower()
    f = {"bias": 1.0, "w": lw, "w_noacc": strip_accents(w), "shape": _shape(w), "isdigit": w.isdigit(),
         "hasdigit": any(c.isdigit() for c in w), "istitle": w.istitle(), "ispunct": not w[0].isalnum(),
         "suf2": lw[-2:], "pre2": lw[:2], "gaz": gz[i], "unit": lw in UNITS, "meal": lw in MEALS,
         "num_word": lw in NUM_WORDS}
    for d in (-2, -1, 1, 2):
        j = i + d
        if 0 <= j < len(words):
            lj = words[j].lower()
            f[f"{d}:w"] = lj
            f[f"{d}:gaz"] = gz[j]
            f[f"{d}:digit"] = words[j].isdigit()
            f[f"{d}:unit"] = lj in UNITS
        else:
            f[f"{d}:w"] = "<pad>"
    if i > 0:
        f["-1|0"] = words[i - 1].lower() + "|" + lw
    if i + 1 < len(words):
        f["0|+1"] = lw + "|" + words[i + 1].lower()
    return f


def sent_features(words):
    gz = gaz_tags(words)
    return [word_features(words, i, gz) for i in range(len(words))]


class CrfNLU:
    def __init__(self, c1=0.05, c2=0.05):
        self.c1, self.c2 = c1, c2

    def fit(self, rows):
        import sklearn_crfsuite
        from sklearn.feature_extraction.text import TfidfVectorizer
        from sklearn.linear_model import LogisticRegression
        from sklearn.pipeline import make_pipeline
        self.crf = sklearn_crfsuite.CRF(algorithm="lbfgs", c1=self.c1, c2=self.c2, max_iterations=200,
                                        all_possible_transitions=True)
        self.crf.fit([sent_features(r["tokens"]) for r in rows], [r["tags"] for r in rows])
        self.intent = make_pipeline(TfidfVectorizer(analyzer="char_wb", ngram_range=(2, 5), sublinear_tf=True),
                                    LogisticRegression(C=10, max_iter=2000))
        self.intent.fit([r["text"].lower() for r in rows], [r["intent"] for r in rows])
        return self

    def predict_tags(self, token_lists):
        return self.crf.predict([sent_features(t) for t in token_lists])

    def predict_intent(self, texts):
        return list(self.intent.predict([t.lower() for t in texts]))

    def save(self, path=MODEL_PATH):
        path.parent.mkdir(exist_ok=True)
        with open(path, "wb") as f:
            pickle.dump(self, f)


# ---------------------------------------------------------------- luật (đối chứng)

RULE_PATTERNS = [
    ("TUOI", r"\b\d{1,2}\s?(?:tuổi|tuoi|t)\b"),
    ("CAN_NANG", r"\b\d{2,3}(?:[.,]\d)?\s?(?:kg|cân|ký|kí|ki lô)\b"),
    ("CHIEU_CAO", r"\b1m\d{0,2}\b|\b1 mét \d{1,2}\b|\b1[4-9]\d\s?cm\b"),
    ("NGAN_SACH", r"\b\d{2,3}\s?(?:k|nghìn|ngàn)(?:\s?(?:/|một|mỗi)\s?ngày)?"),
    ("GIOI_TINH", r"\b(?:nam|nữ|con trai|con gái|đàn ông|phụ nữ)\b"),
    ("MUC_TIEU", r"\b(?:giảm|tăng|giữ|siết|duy trì)\s(?:\d+\s?(?:kg|cân|ký)|cân nặng|cân|cơ|mỡ(?: bụng)?|dáng)\b"),
    ("CHE_DO_AN", r"\b(?:ăn\s)?(?:thuần chay|chay có cá|chay linh hoạt|chay|keto|low carb|ít tinh bột|eat clean|"
                  r"địa trung hải|paleo|ít đường|ít muối|ít dầu mỡ|nhiều rau|ăn nhạt)\b"),
    ("KIENG", r"\b(?:dị ứng|kiêng|không ăn được|không ăn|không uống được|không uống)\s[\wàáảãạăằắẳẵặâầấẩẫậèéẻẽẹêềếểễệ"
              r"ìíỉĩịòóỏõọôồốổỗộơờớởỡợùúủũụưừứửữựỳýỷỹỵđ]+(?:\s(?:bò|lợn|cua|biển|sản|đỏ|nành|tôm))?"),
    ("VAN_DONG", r"\b(?:tập (?:gym|yoga|tạ|thể dục)[\w\s]*?(?:tuần|ngày)|chạy bộ[\w\s]*?(?:sáng|ngày|tuần)|"
                 r"ít vận động|ngồi văn phòng(?: cả ngày)?|đi bộ[\w\s]*?(?:ngày|tối|sáng))"),
    ("BUA", r"\b(?:bữa\s)?(?:sáng|trưa|tối|chiều)(?:\snay|\squa)?\b|\bbữa phụ\b"),
]


class RuleNLU:
    """Từ điển món (khớp dài nhất) + biểu thức chính quy; số đứng trước đơn vị là SO_LUONG."""

    def predict_tags(self, token_lists):
        out = []
        for words in token_lists:
            text = " ".join(words)
            pos, p = [], 0
            for w in words:
                pos.append((p, p + len(w)))
                p += len(w) + 1
            tags = ["O"] * len(words)
            for label, pat in RULE_PATTERNS:
                for m in re.finditer(pat, text, flags=re.IGNORECASE):
                    idx = [i for i, (s, e) in enumerate(pos) if s >= m.start() and e <= m.end()]
                    if idx and all(tags[i] == "O" for i in idx):
                        tags[idx[0]] = "B-" + label
                        for i in idx[1:]:
                            tags[i] = "I-" + label
            for i, g in enumerate(gaz_tags(words)):
                if g != "O" and tags[i] == "O":
                    tags[i] = ("B-" if g == "B" or i == 0 or not tags[i - 1].endswith("MON") else "I-") + "MON"
            for i, w in enumerate(words):
                lw = w.lower()
                if lw in UNITS and tags[i] == "O":
                    tags[i] = "B-DON_VI"
                    if i > 0 and tags[i - 1] == "O" and (words[i - 1].isdigit() or words[i - 1].lower() in NUM_WORDS):
                        tags[i - 1] = "B-SO_LUONG"
            out.append(tags)
        return out

    def predict_intent(self, texts):
        res = []
        for t in texts:
            t = t.lower()
            if re.search(r"\b(đổi|thay|bỏ|không thích|chán|không muốn)\b", t):
                res.append("DOI_MON")
            elif re.search(r"\b(ăn|uống|ghi)\b", t) and re.search(r"\b(\d+|một|hai|nửa|vừa|nay|qua|sáng|trưa|tối)\b", t) \
                    and not re.search(r"thực đơn|menu|gợi ý|lên", t):
                res.append("GHI_NHAT_KY")
            else:
                res.append("YEU_CAU_THUC_DON")
        return res


# ---------------------------------------------------------------- chuẩn hóa thành JSON

def _number(s):
    s = s.lower().replace(",", ".")
    if s in NUM_WORDS:
        return NUM_WORDS[s]
    m = re.search(r"\d+(?:\.\d+)?", s)
    return float(m.group()) if m else None


_THOUSANDS = re.compile(r"(?<![\d.,])\d{1,3}(?:[.,]\d{3})+(?![\d.,]*\d)(?!\s*(?:triệu|trieu|tr\b))", re.I)
_KCAL = re.compile(r"(?<![\d.,])(\d{1,3}(?:[.,]\d{3})+|\d{3,4})\s?(?:calo|kcal)", re.I)


def _ungroup(s):
    """Bỏ dấu ngăn cách hàng nghìn: '1.500.000đ' -> '1500000đ'; '1,5 triệu', '1.250 triệu' giữ nguyên."""
    return _THOUSANDS.sub(lambda m: re.sub(r"[.,]", "", m.group()), s)


def _activity(v):
    """Chỉ đi bộ hoặc yoga thì vẫn là vận động nhẹ, dù làm mỗi ngày."""
    level, t = _lookup(v, ACTIVITY_WORDS), strip_accents(v)
    light = re.search(r"\b(?:di bo|yoga)\b", t) and not re.search(r"\b(?:gym|ta|chay|boi|bong|crossfit|buoi)\b", t)
    return "nhe" if level == "nhieu" and light else level


def parse_budget(s):
    """'70k một ngày', 'dưới 80 nghìn/ngày', '1 triệu một tuần', '30k mỗi bữa' -> đồng mỗi ngày."""
    t = strip_accents(_ungroup(s.lower()).replace(",", "."))
    m = re.search(r"(\d+(?:\.\d+)?)\s*(trieu|tr|k|nghin|ngan|dong|d|vnd)?", t)
    if not m:
        return None
    n, unit = float(m.group(1)), m.group(2) or ""
    if unit.startswith("tr"):
        n *= 1_000_000
    elif unit in ("k", "nghin", "ngan") or n < 1000:
        n *= 1000
    if "bua" in t:
        n *= 3                                  # theo bữa: nhân 3 bữa chính
    elif "tuan" in t:
        n /= 7
    elif "thang" in t:
        n /= 30
    return round(n)


def _height(s):
    s = strip_accents(s).replace(" ", "")
    m = re.match(r"1(?:met|m|[.,])(\d{1,2})", s)          # 1m6, 1m60, 1 mét 60, 1.6m, 1,65 m
    if m:
        d = m.group(1)
        return 100 + (int(d) * 10 if len(d) == 1 else int(d))
    v = _number(s)
    return v if v and 120 <= v <= 220 else None


def _lookup(text, table):
    """So theo ranh giới từ; khớp có dấu trước, không có mới so không dấu ("tập" không phải "tạ")."""
    t = unicodedata.normalize("NFC", text.lower())
    for form in (lambda s: s, strip_accents):
        for key, val in table:
            if re.search(rf"(?<!\w){re.escape(form(key))}(?!\w)", form(t)):
                return val
    return None


class DishMatcher:
    """Tên món người dùng gõ -> mã món trong danh mục (khớp gần đúng, không dấu)."""

    ALIAS = {"phở": "M001", "phở bò": "M001", "cơm": "M042", "bún": "M091", "bánh mì": "M092", "bánh mỳ": "M092",
             "trứng": "M085", "sữa chua": "M097", "sữa": "M098", "sữa tươi": "M098", "chuối": "M093", "táo": "M095",
             "khoai lang": "M051", "ức gà": "M043", "canh bí": "M073", "canh cải": "M046", "xôi": "M014",
             "chè": "M038", "bún bò": "M004", "gà áp chảo": "M043", "rau luộc": "M044", "đậu phụ": "M086",
             "bún riêu": "M006", "canh chua": "M072", "lạc": "M099", "ngô": "M089", "dứa": "M096"}

    def __init__(self, catalog):
        self.names = {c: re.sub(r"\s*\(.*\)", "", d.name).lower() for c, d in catalog.dishes.items()}
        self.keys = {strip_accents(n): c for c, n in self.names.items()}
        self.alias = {strip_accents(k): v for k, v in self.ALIAS.items()}

    def match(self, text):
        t = strip_accents(re.sub(r"\s+", " ", text.strip()))
        if t in self.keys:
            return self.keys[t], 1.0
        if t in self.alias:
            return self.alias[t], 0.9
        best = difflib.get_close_matches(t, list(self.keys) + list(self.alias), n=1, cutoff=0.6)
        if best:
            code = self.keys.get(best[0]) or self.alias[best[0]]
            return code, difflib.SequenceMatcher(None, t, best[0]).ratio()
        return None, 0.0


_NUMBERS = {"MUC_TIEU", "VAN_DONG", "CHE_DO_AN", "CHIEU_CAO", "CAN_NANG", "NGAN_SACH", "TUOI"}


def to_request(text, intent, ents, matcher=None):
    """Thực thể -> yêu cầu có cấu trúc cho các mô-đun khác."""
    out = {"intent": intent, "text": text, "entities": [{"label": l, "text": text[s:e]} for l, s, e in ents]}
    prof, excl, items, meal_now, n_meals = {}, [], [], None, None
    pending = {}
    for label, s, e in ents:
        v = text[s:e]
        # số calo có dấu chấm hay bị cắt đôi hoặc gắn nhãn khác ("1" | "800 kcal"): đọc lại trên cả câu
        kcal = next((m for m in _KCAL.finditer(text) if m.start() < e and m.end() > s), None) if label in _NUMBERS else None
        if kcal:
            prof["target_kcal"] = float(_ungroup(kcal.group(1)))
        elif label == "GIOI_TINH":
            prof["sex"] = "nu" if re.search(r"nữ|nu\b|gái|mẹ|bà|phụ nữ|chị", v.lower()) else "nam"
        elif label == "TUOI":
            prof["age"] = _number(v)
        elif label == "CAN_NANG":
            prof["weight_kg"] = _number(v)
        elif label == "CHIEU_CAO":
            prof["height_cm"] = _height(v)
        elif label == "VAN_DONG":
            prof["activity"] = _activity(v)
        elif label == "MUC_TIEU":
            prof["goal"] = _lookup(v, GOALS)
        elif label == "CHE_DO_AN":
            d = _lookup(v, DIET_WORDS)
            if d:
                prof["diet"] = d
        elif label == "KIENG":
            excl.append(re.sub(r"^(?:bị\s)?(?:dị ứng|kiêng|không ăn được|không ăn|không uống được|không uống|"
                               r"không có|có)\s*", "", v.lower()).strip())
        elif label == "NGAN_SACH":
            prof["budget_vnd"] = parse_budget(v)
        elif label == "BUA":
            m = re.search(r"(\d)\s*bữa", v.lower())
            if m:
                n_meals = int(m.group(1))
            else:
                meal_now = next((code for k, code in MEALS.items() if k in v.lower() or strip_accents(k) in strip_accents(v)), meal_now)
        elif label == "SO_LUONG":
            n = _number(v)
            if n is not None:
                pending["qty"] = pending.get("qty", 0) + n if v.lower() == "rưỡi" else n
        elif label == "DON_VI":
            pending["unit"] = v.lower()
        elif label == "MON":
            item = {"text": v, "qty": pending.pop("qty", 1), "unit": pending.pop("unit", None), "meal": meal_now}
            if matcher:
                item["dish"], item["match_score"] = matcher.match(v)
            items.append(item)
    if pending.get("qty") and items and items[-1]["qty"] == 1:     # "phở bò 1 bát": số lượng đứng sau món
        items[-1]["qty"] = pending["qty"]
        items[-1]["unit"] = pending.get("unit") or items[-1]["unit"]
    for it in items:
        it["meal"] = it["meal"] or meal_now
    kcal = _KCAL.search(text)
    if kcal and intent != "GHI_NHAT_KY":                     # mô hình gắn nhãn sai hoặc bỏ sót: số kèm "kcal" vẫn là mục tiêu
        prof.setdefault("target_kcal", float(_ungroup(kcal.group(1))))
    out["profile"] = {k: v for k, v in prof.items() if v is not None}
    out["exclude"] = [x for x in excl if x]
    out["items"] = items
    if n_meals:
        out["meals_per_day"] = n_meals
    return out


def chosen_params():
    """c1, c2 đã chọn khi đánh giá M1, để mô hình tự huấn luyện trên máy mới giống bản đã báo cáo."""
    path = ROOT / "results" / "m1_nlu.json"
    return json.loads(path.read_text(encoding="utf-8"))["crf_chosen"] if path.exists() else {}


class NLU:
    """Dùng trong ứng dụng: CRF nếu đã huấn luyện (models/m1_crf.pkl), nếu chưa thì tự huấn luyện từ data/nlp."""

    def __init__(self, catalog=None, model_path=MODEL_PATH):
        if model_path.exists():
            with open(model_path, "rb") as f:
                self.model = pickle.load(f)
        else:
            self.model = CrfNLU(**chosen_params()).fit(load_split("train") + load_split("val"))
            self.model.save(model_path)
        self.matcher = DishMatcher(catalog) if catalog else None

    def parse(self, text):
        toks = tokenize(text)
        words = [t for t, _, _ in toks]
        if not words:
            return {"intent": "YEU_CAU_THUC_DON", "text": text, "entities": [], "profile": {}, "exclude": [], "items": []}
        tags = self.model.predict_tags([words])[0]
        intent = self.model.predict_intent([text])[0]
        return to_request(text, intent, spans_from_tags(toks, tags), self.matcher)
