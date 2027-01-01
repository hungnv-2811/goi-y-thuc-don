"""Trả lời câu hỏi của người dùng bằng số liệu của chính họ ("tối nay ăn gì để đủ đạm", "phở hay bún chả").

Không sinh chữ tự do: nhận ra loại câu hỏi, tính từ thực đơn, nhật ký và công thức món rồi điền vào câu trả lời, nên
con số luôn khớp với màn hình. Câu không phải câu hỏi trả về None để M1 xử lý (ghi nhật ký, đổi món, đổi hồ sơ).
"""
import re
import unicodedata
from datetime import date as Date

from allergens import CUE
from nlu import strip_accents
from planner import MEAL_KIND, MEAL_NAMES, ONE_DISH, STAPLE, sum_nutrients

MEAL_WORDS = (("sang", r"\bsáng\b"), ("trua", r"\btrưa\b"), ("toi", r"\btối\b|\bchiều nay\b"), ("phu", r"bữa phụ|ăn vặt|xế"))
FOCUS = (("protein_g", r"đạm|protein"), ("fat_g", r"béo|fat"), ("carb_g", r"tinh bột|carb"))
LESS = re.compile(r"\b(ít|giảm|bớt|nhẹ|thấp|không quá)\b")
ASK = re.compile(r"\?|\bgì\b(?! cũng| cả| hết)|bao nhiêu|mấy (?:calo|kcal|gam)|\bnào\b|được không|có nên|nên ăn|\bhay là\b|còn (?:thiếu|lại|dư)|đủ (?:đạm|chất|calo) chưa|chưa\s*\??$")
# "không ăn được món nào có tôm", "kiêng món nào có đậu": "nào", "gì" ở đây nghĩa là "mọi", không phải để hỏi
ANY = re.compile(r"(?:không|khong|ko|k)\s+(?:ăn|an|uống|uong|dùng|dung)\s+(?:(?!(?:ăn|an|thì|thi|nên|nen)\b)\w+\s+){0,4}?(?:nào|nao|gì|gi)\b"
                 r"|(?:kiêng|kieng|tránh|tranh|dị ứng|di ung)\s+(?:với\s+|mọi\s+|tất cả\s+)*(?:món|mon|thứ|thu|loại|loai|đồ|do)\s+(?:nào|nao|gì|gi)\b")
NOT_ASK = re.compile(r"không ăn gì|chưa ăn gì|đừng|đổi|thay bằng|từ nay")


COMMON = {"che", "dua", "sua", "trung", "tao", "ngo", "lac"}    # không dấu thì trùng: chế, đưa, sửa, trung bình, tao…


def _words(s):
    return re.sub(r"[^\w\s]", " ", unicodedata.normalize("NFC", s.lower())).split()


def _tone(w):
    """So có dấu nhưng không kể vị trí đặt dấu thanh (hoà = hòa)."""
    return strip_accents(w), "đ" in w, "".join(sorted(c for c in unicodedata.normalize("NFD", w) if unicodedata.category(c) == "Mn"))


def _n(x):
    return f"{round(x):,}".replace(",", ".")


def _when(day):
    """Gọi đúng ngày của thực đơn đang xem, để số của ngày khác không bị đọc là của hôm nay."""
    d = Date.fromisoformat(day)
    return "hôm nay" if d == Date.today() else f"ngày {d.day}/{d.month}"


class Assistant:
    def __init__(self, svc):
        self.svc = svc

    # ------------------------------------------------------------ nhận dạng
    def _dishes(self, text):
        """Các món trong danh mục được nhắc tới, theo thứ tự; tên dài thắng tên ngắn. Câu có dấu thì so có dấu (tên
        nhiều tiếng được thiếu dấu vài tiếng); câu không dấu thì so không dấu, trừ tên một tiếng trùng từ thường."""
        words, m, out = _words(text), self.svc.nlu.matcher, []
        plain = all(w == strip_accents(w) for w in words)
        names = {tuple(_words(n)): c for n, c in [*m.ALIAS.items(), *((n, c) for c, n in m.names.items())]}
        for name, code in sorted(names.items(), key=lambda kv: (-len(kv[0]), -len(" ".join(kv[0])))):
            k, bare = len(name), [strip_accents(w) for w in name]
            if code in self.svc.cat.inactive or (plain and k == 1 and bare[0] in COMMON):
                continue
            for i in range(len(words) - k + 1):
                if all(w and (_tone(w) == _tone(n) or (w == b and (plain or k > 1))) for w, n, b in zip(words[i:i + k], name, bare)):
                    out.append((i, code))
                    words[i:i + k] = [""] * k
                    break
        return list(dict.fromkeys(c for _, c in sorted(out)))

    def _meal(self, text, plan, hour):
        for key, pat in MEAL_WORDS:
            if re.search(pat, text):
                return self.svc._meal_key(key, plan.meals)
        left = [m for m in plan.meals if not any(p.eaten for p in plan.meals[m])]
        now = self.svc._meal_key(self.svc._meal_by_hour(hour), plan.meals)
        order = list(plan.meals)
        return next((m for m in order[order.index(now):] if m in left), left[-1] if left else now)

    def answer(self, uid, day, text, hour=None):
        t = text.lower().strip()
        if CUE.search(t) and not ASK.search(ANY.sub(" ", t)):   # khai dị ứng, kiêng: để bước đổi hồ sơ ghi lại
            return None
        asks = ASK.search(t)
        if NOT_ASK.search(t) or not (asks or re.search(r"\bhay\b|\bhoặc\b|\bso với\b", t)):
            return None
        found = self._dishes(t)
        if not asks and len(found) < 2:                      # "hay" mà không so hai món thì không phải câu hỏi
            return None
        js = self.svc.store.plans(uid, [day]).get(day)
        if js is None:
            return {"text": "Mình cần có thực đơn của ngày này mới tính được. Bạn lập thực đơn trước nhé.", "options": []}
        _, plan = self.svc._load(uid, day)
        if re.search(r"tiền|tốn|chi phí|hết bao nhiêu", t) and not found:
            return self._money(js, day)
        if len(found) >= 2:
            return self._compare(uid, day, plan, found[:3], self._meal(t, plan, hour))
        if found and not re.search(r"ăn gì|món nào", t):
            return self._about(uid, plan, found[0], self._meal(t, plan, hour))
        if re.search(r"ăn gì|món nào|món gì|gì (?:để|cho|ngon|nhẹ)|nên ăn|gợi ý", t):
            return self._suggest(uid, day, plan, t, self._meal(t, plan, hour))
        if re.search(r"bao nhiêu|còn|đủ|thiếu|thế nào|chưa", t):
            return self._status(plan, day)
        return {"text": "Câu này mình chưa trả lời được. Mình tính được những việc như: tối nay ăn gì để đủ đạm, "
                        "hôm nay còn bao nhiêu calo, phở hay bún chả hợp hơn, hôm nay tốn bao nhiêu tiền.", "options": []}

    # ------------------------------------------------------------ trả lời
    def _room(self, plan, meal):
        """Phần còn lại cho một bữa nếu các bữa khác ăn theo thực đơn."""
        other = sum_nutrients(p for m, ps in plan.meals.items() if m != meal for p in ps)
        return {k: plan.targets[k] - other[k] for k in plan.targets}

    def _status(self, plan, day):
        e, t = plan.eaten_totals, plan.targets
        left = {k: t[k] - e[k] for k in t}
        if left["energy_kcal"] <= 0:
            s = f"{_when(day).capitalize()} bạn đã ăn {_n(e['energy_kcal'])} kcal, quá mục tiêu {_n(-left['energy_kcal'])} kcal."
        elif e["energy_kcal"] == 0:
            s = f"Chưa có món nào được ghi. Cả ngày bạn có {_n(t['energy_kcal'])} kcal và {_n(t['protein_g'])} g đạm."
        else:
            s = f"Bạn đã ăn {_n(e['energy_kcal'])} kcal, còn {_n(left['energy_kcal'])} kcal."
            s += f" Đạm còn thiếu {_n(left['protein_g'])} g." if left["protein_g"] > 3 else " Đạm đã đủ."
        return {"text": s, "options": []}

    def _money(self, js, day):
        b = js.get("budget")
        s = f"Thực đơn {_when(day)} tốn khoảng {_n(round(js['cost'], -2))} đồng tiền nguyên liệu, không tính đồ có sẵn."
        if b:
            s += f" Ngân sách là {_n(b)} đồng, " + (f"còn dư {_n(round(b - js['cost'], -2))} đồng." if js["cost"] <= b else "nên đang vượt một chút.")
        return {"text": s + " Giá là giá ước lượng.", "options": []}

    def _blocked(self, uid, code):
        u = self.svc.store.user(uid)
        d, prof = self.svc.cat.dishes[code], u["profile"]
        for m in self.svc.cat.exclusions.require(prof.get("exclude", [])):
            if self.svc.cat.exclusions.hits(m, d):
                return f"có thành phần bạn kiêng ({m.term})"
        if d not in self.svc.cat.candidates(prof.get("diet", "can_bang")):
            return "không hợp chế độ ăn bạn chọn"
        return ""

    def _option(self, p):
        n = p.nutrients
        return {"dish": p.dish, "name": p.name, "kcal": round(n["energy_kcal"]), "protein": round(n["protein_g"]),
                "fat": round(n["fat_g"]), "carb": round(n["carb_g"]), "cost": round(self.svc.cat.cost(p.grams))}

    def _done(self, plan, meal):
        return any(p.eaten for p in plan.meals[meal])

    def _about(self, uid, plan, code, meal):
        p = self.svc.cat.portion(code)
        n, why = p.nutrients, self._blocked(uid, code)
        s = (f"Một suất {p.name} khoảng {_n(n['energy_kcal'])} kcal, {_n(n['protein_g'])} g đạm, {_n(n['fat_g'])} g béo, "
             f"bằng {_n(100 * n['energy_kcal'] / plan.targets['energy_kcal'])}% năng lượng cả ngày của bạn.")
        if why:
            return {"text": s + f" Món này {why}, nên mình không gợi ý.", "options": []}
        if self._done(plan, meal):
            return {"text": s, "options": []}
        room = self._room(plan, meal)["energy_kcal"]
        name = MEAL_NAMES[meal].lower()
        s += (f" Vừa với {name}, đang có khoảng {_n(room)} kcal." if n["energy_kcal"] <= room * 1.05 else
              f" Nhiều hơn phần của {name} ({_n(max(room, 0))} kcal), nên ăn suất nhỏ hơn hoặc bớt ở bữa khác.")
        return {"text": s, "meal": meal, "options": [self._option(self._fit(code, room))]}

    def _compare(self, uid, day, plan, codes, meal):
        room, ps = self._room(plan, meal), [self.svc.cat.portion(c) for c in codes]
        why = {c: self._blocked(uid, c) for c in codes}
        fine = [p for p in ps if not why[p.dish]]
        facts = "; ".join(f"{p.name} {_n(p.nutrients['energy_kcal'])} kcal, {_n(p.nutrients['protein_g'])} g đạm" for p in ps)
        if not fine:
            return {"text": f"{facts}. Các món này đều không hợp: " + "; ".join(f"{p.name} {why[p.dish]}" for p in ps) + ".", "options": []}
        best = min(fine, key=lambda p: abs(p.nutrients["energy_kcal"] - room["energy_kcal"]) / max(plan.targets["energy_kcal"], 1)
                   + 0.5 * abs(p.nutrients["protein_g"] - room["protein_g"]) / max(plan.targets["protein_g"], 1))
        s = f"{facts}. Với {MEAL_NAMES[meal].lower()} {_when(day)} ({_n(max(room['energy_kcal'], 0))} kcal), {best.name} hợp hơn."
        for p in ps:
            if why[p.dish]:
                s += f" {p.name} {why[p.dish]}."
        done = self._done(plan, meal)
        return {"text": s, "meal": meal, "options": [] if done else [self._option(self._fit(p.dish, room["energy_kcal"])) for p in fine]}

    def _fit(self, code, room):
        """Khẩu phần vừa phần còn lại: món ăn một mình chiếm cả bữa, món ăn với cơm khoảng 40%."""
        d = self.svc.cat.dishes[code]
        full = self.svc.cat.portion(code).nutrients["energy_kcal"]
        return self.svc._sized(d, min(full * 1.3, max(room, 120) * (1.0 if d.nhom in ONE_DISH else 0.4)))

    def _suggest(self, uid, day, plan, t, meal):
        if self._done(plan, meal):
            return self._status(plan, day)
        u, args, _ = self.svc._ctx(uid, day)
        kind, room = MEAL_KIND[meal], self._room(plan, meal)
        kcal, less = room["energy_kcal"], bool(LESS.search(t))
        focus = next((k for k, pat in FOCUS if re.search(pat, t)), None)
        cheap = bool(re.search(r"rẻ|tiết kiệm|ít tiền", t))
        light = kcal < 150 or (less and not focus)
        roles = (("mon_rau", "canh", "trai_cay", "trang_mieng") if kcal < 150 else ("mon_man",) + ONE_DISH)
        here = {p.dish for m, ps in plan.meals.items() if m != meal for p in ps}
        rows = []
        for d in self.svc.cat.candidates(args["diet"], args["exclude"]):
            if d.code in here or d.code in u["bans"] or kind not in d.meals or d.nhom == STAPLE or (kind != "phu" and d.nhom not in roles):
                continue
            p = self._fit(d.code, kcal)
            e = max(p.nutrients["energy_kcal"], 1)
            s = args["scores"][kind].get(d.code, 0.5) * 0.5
            if focus:
                share = p.nutrients[focus] * (9 if focus == "fat_g" else 4) / e
                s += (-share if less else share) * 2
            elif cheap:
                s -= self.svc.cat.cost(p.grams) / 20000
            elif light:
                s -= e / 300
            else:
                s += min(p.nutrients["protein_g"] * 4 / e, 0.4)
            rows.append((s, p))
        rows.sort(key=lambda r: -r[0])
        seen, pick = set(), []
        for _, p in rows:
            k = strip_accents(p.name).lower().split()[0]
            if k not in seen and len(pick) < 3:
                seen.add(k)
                pick.append(p)
        name = MEAL_NAMES[meal]
        if kcal <= 30:
            s = f"Các bữa khác đã đủ năng lượng, {name.lower()} chỉ nên ăn nhẹ."
        else:
            what = {"protein_g": "đạm", "fat_g": "béo", "carb_g": "tinh bột"}.get(focus, "đạm")
            s = f"{name} còn khoảng {_n(kcal)} kcal và {_n(max(room[focus or 'protein_g'], 0))} g {what}."
        now = [p.name for p in plan.meals[meal]]
        s += f" Thực đơn đang có {', '.join(now)}." if now else ""
        s += (" Muốn đổi thì chọn một món dưới đây, mình xếp phần còn lại của bữa cho vừa." if pick else
              " Không còn món nào khác hợp với lựa chọn của bạn.")
        return {"text": s, "meal": meal, "options": [self._option(p) for p in pick]}
