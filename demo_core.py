from __future__ import annotations

import csv
import json
import os
import re
import sys
import unicodedata
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "src"))
from nlp_contract import INTENTS, LABELS, _TOKEN_RE, validate_training_record
from linucb_demo import DISHES, Dish, LinUCB, features, run_simulation
from tdee import Profile, plan_energy

DATA_DIR = ROOT / "data"
FEEDBACK_PATH = Path(os.environ.get("DEMO_FEEDBACK_PATH", DATA_DIR / "linucb_feedback.json"))


def load_catalog():
    with (DATA_DIR / "dishes_catalog.csv").open(encoding="utf-8-sig", newline="") as stream:
        rows = list(csv.DictReader(stream))
    return sorted(rows, key=lambda row: row["ma_mon"])


def load_replay():
    return json.loads((DATA_DIR / "planner_replay.json").read_text(encoding="utf-8-sig"))


def parse_request(text: str) -> dict:
    """Small deterministic phrase baseline; validates BIO output with the project contract."""
    text = unicodedata.normalize("NFC", text.strip())
    if not text:
        raise ValueError("Hãy nhập một mô tả ngắn.")
    patterns = [
        ("GIOI_TINH", r"\b(nữ|nam)\b"),
        ("TUOI", r"\b\d{1,2}\s*tuổi\b"),
        ("CAN_NANG", r"\b\d+(?:[.,]\d+)?\s*kg\b"),
        ("CHIEU_CAO", r"\b\d{3}\s*cm\b"),
        ("MUC_TIEU", r"\b(?:giảm cân|giữ cân|tăng cân)\b"),
        ("CHE_DO_AN", r"\b(?:thuần chay|ăn chay|cân bằng)\b"),
        ("VAN_DONG", r"\b(?:ít vận động|vận động nhẹ|vận động vừa|vận động nhiều)\b"),
        ("KIENG", r"\b(?:dị ứng|tránh|kiêng)\s+(?:(?!\s+(?:và|muốn|nên)\b)[\wÀ-ỹ ]){1,24}"),
    ]
    entities = []
    for label, pattern in patterns:
        match = re.search(pattern, text, flags=re.IGNORECASE)
        if match:
            entities.append({"start": match.start(), "end": match.end(), "label": label, "text": match.group()})
    entities.sort(key=lambda row: row["start"])
    tokens = [match.group() for match in _TOKEN_RE.finditer(text)]
    matches = list(_TOKEN_RE.finditer(text))
    tags = ["O"] * len(matches)
    for entity in entities:
        covered = [i for i, token in enumerate(matches) if entity["start"] <= token.start() and token.end() <= entity["end"]]
        if covered:
            for offset, index in enumerate(covered):
                tags[index] = ("B-" if offset == 0 else "I-") + entity["label"]
    record = {"text": text, "intent": "YEU_CAU_THUC_DON", "entities": entities, "tokens": tokens, "tags": tags}
    validate_training_record(record)
    return record


def _plain(value: str) -> str:
    decomposed = unicodedata.normalize("NFKD", value).casefold()
    return "".join(ch for ch in decomposed if not unicodedata.combining(ch))


def nlp_constraint_terms(text: str):
    """Accept only fully matched, bounded constraint clauses; callers fail closed otherwise."""
    # Keep spelling through extraction: folding first merges distinct bơ/bò terms.
    raw = unicodedata.normalize("NFKC", text.strip())
    cue = r"dị ứng|di ung|allergy|allergic|tránh|tranh|kiêng|kieng|không ăn|khong an|không dùng|khong dung|đừng cho|đung cho|dung cho"
    clause_re = re.compile(r"^(?:(?:tôi|toi|i)\s+)?(?:(?:cũng|cung)\s+)?(" + cue + r")\s+(.+)$", re.I)
    # Sentence punctuation separates clauses; commas and conjunctions remain part
    # of the item list, so an unsupported remainder cannot disappear.
    clause_texts = [part for part in re.split(r"\s*[.!?;]+\s*", raw) if part.strip()]
    avoid, allergies = [], []
    complete = bool(clause_texts) and all(clause_texts)
    item_re = re.compile(r"^[\wÀ-ỹ]+(?:[ '\-][\wÀ-ỹ]+){0,3}$", re.UNICODE)
    for clause in clause_texts:
        match = clause_re.fullmatch(clause.strip())
        if not match:
            complete = False
            continue
        items = [x.strip() for x in re.split(r"\s*(?:,|\b(?:và|va|and)\b)\s*", match.group(2), flags=re.I)]
        if not items or any(not item_re.fullmatch(item) for item in items):
            complete = False
            continue
        if _plain(match.group(1)) in ("di ung", "allergy", "allergic"):
            allergies.extend(items)
        else:
            avoid.extend(items)
    def canonical(items):
        # Preserve the two Vietnamese words whose accentless form collides with
        # butter/dairy metadata; other terms retain the older accentless format.
        out = []
        known = {"ca", "tom", "lac", "dau phong", "dau nanh", "dau tuong", "dau phu", "dau hu", "xi dau", "nuoc tuong", "sua", "sua bo", "bo sua", "bo", "bơ", "qua bo", "lua mi", "bot mi", "mi", "my", "gluten", "ga", "thit ga", "rau", "dau", "nam", "thit", "ca hoi", "trung", "sua chua", "pho mai"}
        for item in items:
            exact = unicodedata.normalize("NFKC", item).casefold().strip()
            value = exact if exact in {"bơ", "bò"} else _plain(exact)
            if value.replace("đ", "d") not in known:
                nonlocal_complete[0] = False
            out.append(value)
        return list(dict.fromkeys(out))
    nonlocal_complete = [complete]
    avoid = canonical(avoid)
    allergies = canonical(allergies)
    return avoid, allergies, nonlocal_complete[0]

def _profile_vector(diet: str, goal: str):
    if diet == "thuan_chay" or diet == "an_chay":
        return (0.1, 1.0, 0.2)
    if goal == "giam_can":
        return (0.7, 0.7, 0.2)
    return (0.6, 0.5, 0.2)


def dish_features(row):
    name = row["ten_mon"].casefold()
    chicken = float("gà" in name or "ức gà" in name)
    vegetable = float(row.get("chay") == "1" or any(word in name for word in ("rau", "đậu", "nấm", "bí", "cải")))
    spicy = float("cay" in name or "ớt" in name)
    return Dish(row["ten_mon"], chicken, vegetable, spicy)


def rank_catalog(profile: Profile, limit=8, feedback_path: Path | None = None, allow_ids=None):
    profile.validate()
    rows = load_catalog()
    total = len(rows)
    if profile.diet != "can_bang":
        rows = [r for r in rows if r["chay"] == "1" and (profile.diet == "an_chay" or not "sữa" in r["ten_mon"].casefold())]
    if allow_ids is not None:
        allowed = set(allow_ids)
        rows = [row for row in rows if row["ma_mon"] in allowed]
    if not rows:
        return plan_energy(profile), [], total
    policy = LinUCB(len(rows), 4, alpha=0.8)
    index = {row["ma_mon"]: i for i, row in enumerate(rows)}
    if feedback_path and feedback_path.exists():
        try:
            records = json.loads(feedback_path.read_text(encoding="utf-8-sig"))
        except (ValueError, OSError) as exc:
            raise ValueError("Tệp feedback bị lỗi; dừng xếp hạng để không bỏ qua dữ liệu.") from exc
        if not isinstance(records, list):
            raise ValueError("Tệp feedback không đúng định dạng danh sách; dừng xếp hạng.")
        for record in records:
            if record.get("item_id") in index:
                row = rows[index[record["item_id"]]]
                x = features(tuple(record["profile"]), dish_features(row))
                policy.update(index[record["item_id"]], x, record["reward"])
    context = _profile_vector(profile.diet, profile.goal)
    vectors = [features(context, dish_features(row)) for row in rows]
    scores = policy.scores(vectors)
    ranked = [{**row, "score": scores[i], "updates": policy.counts[i]} for i, row in enumerate(rows)]
    ranked.sort(key=lambda row: (-round(row["score"], 12), -row["updates"], row["ma_mon"]))
    return plan_energy(profile), ranked[:limit], total
def record_feedback(item_id: str, profile: Profile, rating: int, feedback_path: Path | None = None):
    if rating not in range(1, 6):
        raise ValueError("Mức phù hợp phải từ 1 đến 5.")
    rows = load_catalog()
    dish_row = next((row for row in rows if row["ma_mon"] == item_id), None)
    if dish_row is None:
        raise ValueError("Không tìm thấy món trong catalog.")
    path = feedback_path or Path(os.environ.get("DEMO_FEEDBACK_PATH", DATA_DIR / "linucb_feedback.json"))
    try:
        history = json.loads(path.read_text(encoding="utf-8-sig")) if path.exists() else []
    except (ValueError, OSError) as exc:
        raise ValueError("Tệp feedback bị lỗi; không ghi đè dữ liệu.") from exc
    if not isinstance(history, list):
        raise ValueError("Tệp feedback không đúng định dạng danh sách.")
    history.append({"item_id": item_id, "profile": list(_profile_vector(profile.diet, profile.goal)), "rating": rating, "reward": int(rating >= 4)})
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(history, ensure_ascii=False, indent=2), encoding="utf-8")
    return len(history)





