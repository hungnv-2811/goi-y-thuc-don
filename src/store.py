"""Lưu trữ SQLite của ứng dụng (data/app.db).

Bảng (tương ứng sơ đồ thực thể – liên kết):
  users     NGUOI_DUNG + KIENG + THUC_PHAM_CO_SAN: hồ sơ, tài khoản, vai trò, đồ có sẵn (kèm hạn dùng), món đã bỏ,
            trạng thái sở thích LinUCB
  sessions  phiên đăng nhập (chỉ lưu băm SHA-256 của mã phiên)
  plans     THUC_DON + CHI_TIET_THUC_DON + DINH_LUONG: thực đơn từng ngày (JSON gồm bữa, món, gam từng nguyên liệu)
  diary     NHAT_KY: món đã ăn (xác nhận theo thực đơn hoặc ghi bằng câu tiếng Việt)
  feedback  PHAN_HOI: giữ, đổi, bỏ, đã ăn — dữ liệu huấn luyện M2 (MF) và M4 (LinUCB)
  events    mọi thao tác, phục vụ khảo sát
  overrides chỉnh sửa danh mục của quản trị viên (nguyên liệu, món và công thức, chế độ ăn); dữ liệu gốc vẫn ở CSV

Một kết nối dùng chung cho mọi luồng của máy chủ; mọi thao tác đi qua self.lock.
"""
import hashlib
import hmac
import json
import re
import secrets
import sqlite3
import threading
import time
from contextlib import contextmanager

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (id TEXT PRIMARY KEY, created REAL, profile TEXT, pref TEXT);
CREATE TABLE IF NOT EXISTS events (id INTEGER PRIMARY KEY AUTOINCREMENT, user_id TEXT, ts REAL, kind TEXT, payload TEXT);
CREATE TABLE IF NOT EXISTS sessions (token TEXT PRIMARY KEY, user_id TEXT, created REAL, seen REAL);
CREATE TABLE IF NOT EXISTS plans (user_id TEXT, date TEXT, data TEXT, batch TEXT, updated REAL,
                                  PRIMARY KEY (user_id, date));
CREATE TABLE IF NOT EXISTS diary (id INTEGER PRIMARY KEY AUTOINCREMENT, user_id TEXT, date TEXT, meal TEXT, dish TEXT,
                                  name TEXT, qty REAL, unit TEXT, energy_kcal REAL, protein_g REAL, fat_g REAL,
                                  carb_g REAL, source TEXT, text TEXT, ts REAL);
CREATE TABLE IF NOT EXISTS feedback (id INTEGER PRIMARY KEY AUTOINCREMENT, user_id TEXT, dish TEXT, meal TEXT,
                                     action TEXT, reward REAL, ts REAL, date TEXT);
CREATE TABLE IF NOT EXISTS overrides (kind TEXT, key TEXT, data TEXT, updated REAL, PRIMARY KEY (kind, key));
CREATE INDEX IF NOT EXISTS diary_user_date ON diary (user_id, date);
CREATE INDEX IF NOT EXISTS feedback_user ON feedback (user_id);
CREATE INDEX IF NOT EXISTS events_user_ts ON events (user_id, ts);
"""
USER_COLUMNS = {"username": "TEXT", "pw": "TEXT", "role": "TEXT DEFAULT 'user'", "name": "TEXT",
                "pantry": "TEXT", "bans": "TEXT",
                "pw_temp": "REAL"}                           # lúc cấp mật khẩu tạm; NULL: mật khẩu do chính chủ đặt
PBKDF2_ROUNDS = 200_000
USER_IDLE_S, ADMIN_IDLE_S = 90 * 86400, 8 * 3600      # không dùng quá lâu thì phải đăng nhập lại


def hash_password(password, salt=None):
    salt = salt or secrets.token_hex(16)
    h = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), bytes.fromhex(salt), PBKDF2_ROUNDS).hex()
    return f"pbkdf2${salt}${h}"


def temp_password():
    """Mật khẩu tạm dễ đọc cho nhau nghe: không có chữ, số dễ nhầm (0/o, 1/l/i)."""
    return "-".join("".join(secrets.choice("abcdefghjkmnpqrstuvwxyz23456789") for _ in range(4)) for _ in range(3))


def check_password(password, stored):
    try:
        _, salt, h = (stored or "").split("$")
    except ValueError:
        return False
    return hmac.compare_digest(hash_password(password, salt).split("$")[2], h)


def valid_username(name):
    return bool(re.fullmatch(r"[a-z0-9._-]{3,32}", name or ""))


def _token_hash(token):
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


class Store:
    def __init__(self, path):
        self.lock = threading.RLock()
        self._depth = 0                                      # đang ở trong transaction() hay không; chỉ đổi khi giữ lock
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        with self.lock:
            self.db.executescript(SCHEMA)
            have = {r["name"] for r in self.db.execute("PRAGMA table_info(users)")}
            for col, typ in USER_COLUMNS.items():            # nâng cấp CSDL cũ (chỉ có id, profile, pref)
                if col not in have:
                    self.db.execute(f"ALTER TABLE users ADD COLUMN {col} {typ}")
            if "date" not in {r["name"] for r in self.db.execute("PRAGMA table_info(feedback)")}:
                self.db.execute("ALTER TABLE feedback ADD COLUMN date TEXT")      # ngày của thực đơn; dòng cũ để trống
            self._drop_idle_sessions()
            self.db.execute("CREATE UNIQUE INDEX IF NOT EXISTS users_username ON users (username)")
            self.db.commit()

    def _commit(self):
        if not self._depth:
            self.db.commit()

    @contextmanager
    def transaction(self):
        """Mọi lệnh ghi bên trong được lưu cùng nhau, lỗi giữa chừng thì hoàn tác hết. Giữ khóa suốt khối này, nên
        phải giải thực đơn xong trước khi vào. Không lồng nhau."""
        with self.lock:
            self._depth = 1
            try:
                yield
                self.db.commit()
            except BaseException:
                self.db.rollback()
                raise
            finally:
                self._depth = 0

    # ------------------------------------------------------------ người dùng
    def create_user(self, uid=None):
        uid = uid or "u" + secrets.token_hex(5)
        with self.lock:
            self.db.execute("INSERT OR IGNORE INTO users (id, created, profile, pref, role) VALUES (?, ?, '{}', '', 'user')",
                            (uid, time.time()))
            self._commit()
        return uid

    def user(self, uid):
        with self.lock:
            r = self.db.execute("SELECT * FROM users WHERE id = ?", (uid,)).fetchone()
        if r is None:
            return None
        return {"id": r["id"], "created": r["created"], "username": r["username"], "name": r["name"],
                "role": r["role"] or "user", "pw": r["pw"], "pw_temp": r["pw_temp"], "pref": r["pref"] or "",
                "profile": json.loads(r["profile"] or "{}"), "pantry": json.loads(r["pantry"] or "[]"),
                "bans": json.loads(r["bans"] or "[]")}

    def update_user(self, uid, **fields):
        cols = {k: (json.dumps(v, ensure_ascii=False) if k in ("profile", "pantry", "bans") else v)
                for k, v in fields.items()}
        with self.lock:
            self.db.execute(f"UPDATE users SET {', '.join(f'{k} = ?' for k in cols)} WHERE id = ?", (*cols.values(), uid))
            self._commit()

    def by_username(self, username):
        with self.lock:
            r = self.db.execute("SELECT id FROM users WHERE username = ?", (username,)).fetchone()
        return r["id"] if r else None

    def users(self):
        with self.lock:
            rows = self.db.execute("""
                SELECT u.id, u.username, u.name, u.role, u.created,
                       (SELECT COUNT(*) FROM plans p WHERE p.user_id = u.id) AS n_plans,
                       (SELECT MAX(ts) FROM events e WHERE e.user_id = u.id) AS last_seen
                FROM users u ORDER BY last_seen DESC""").fetchall()
        return [dict(r) for r in rows]

    # ------------------------------------------------------------ phiên đăng nhập
    def _drop_idle_sessions(self):
        now = time.time()
        self.db.execute("DELETE FROM sessions WHERE seen < ? OR (seen < ? AND user_id IN (SELECT id FROM users WHERE role = 'admin'))",
                        (now - USER_IDLE_S, now - ADMIN_IDLE_S))

    def new_session(self, uid):
        token = secrets.token_urlsafe(32)
        now = time.time()
        with self.lock:
            self._drop_idle_sessions()
            self.db.execute("INSERT INTO sessions VALUES (?, ?, ?, ?)", (_token_hash(token), uid, now, now))
            self._commit()
        return token

    def session_user(self, token):
        if not token:
            return None
        h, now = _token_hash(token), time.time()
        with self.lock:
            r = self.db.execute("SELECT s.user_id, s.seen, u.role FROM sessions s JOIN users u ON u.id = s.user_id "
                                "WHERE s.token = ?", (h,)).fetchone()
            if r is None:
                return None
            if now - r["seen"] > (ADMIN_IDLE_S if r["role"] == "admin" else USER_IDLE_S):
                self.db.execute("DELETE FROM sessions WHERE token = ?", (h,))
                self._commit()
                return None
            if now - r["seen"] > 60:
                self.db.execute("UPDATE sessions SET seen = ? WHERE token = ?", (now, h))
                self._commit()
        return r["user_id"]

    def end_session(self, token):
        with self.lock:
            self.db.execute("DELETE FROM sessions WHERE token = ?", (_token_hash(token),))
            self._commit()

    # ------------------------------------------------------------ thực đơn theo ngày
    def save_plan(self, uid, date, data):
        with self.lock:
            self.db.execute("INSERT OR REPLACE INTO plans VALUES (?, ?, ?, ?, ?)",
                            (uid, date, json.dumps(data, ensure_ascii=False), data.get("batch"), time.time()))
            self._commit()

    def plans(self, uid, dates=None, start=None, end=None):
        with self.lock:
            if dates is not None:
                q = f"SELECT date, data FROM plans WHERE user_id = ? AND date IN ({','.join('?' * len(dates))})"
                rows = self.db.execute(q, (uid, *dates)).fetchall()
            else:
                rows = self.db.execute("SELECT date, data FROM plans WHERE user_id = ? AND date BETWEEN ? AND ?",
                                       (uid, start, end)).fetchall()
        return {r["date"]: json.loads(r["data"]) for r in rows}

    def batch_plans(self, uid, batch):
        with self.lock:
            rows = self.db.execute("SELECT date, data FROM plans WHERE user_id = ? AND batch = ?", (uid, batch)).fetchall()
        return {r["date"]: json.loads(r["data"]) for r in rows}

    # ------------------------------------------------------------ nhật ký, phản hồi, sự kiện
    def add_diary(self, uid, date, meal, portion, qty=None, unit=None, source="xac_nhan", text=None):
        n = portion.nutrients
        with self.lock:
            self.db.execute("""INSERT INTO diary (user_id, date, meal, dish, name, qty, unit, energy_kcal, protein_g,
                               fat_g, carb_g, source, text, ts) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                            (uid, date, meal, portion.dish, portion.name, qty, unit, n["energy_kcal"], n["protein_g"],
                             n["fat_g"], n["carb_g"], source, text, time.time()))
            self._commit()

    def delete_diary(self, uid, date, meal):
        with self.lock:
            self.db.execute("DELETE FROM diary WHERE user_id = ? AND date = ? AND meal = ?", (uid, date, meal))
            self._commit()

    def diary(self, uid, start, end):
        with self.lock:
            rows = self.db.execute("""SELECT date, meal, dish, name, qty, unit, energy_kcal, protein_g, fat_g, carb_g,
                                      source, text, ts FROM diary WHERE user_id = ? AND date BETWEEN ? AND ?
                                      ORDER BY date DESC, ts""", (uid, start, end)).fetchall()
        return [dict(r) for r in rows]

    def add_feedback(self, uid, dish, meal, action, reward, date=None):
        with self.lock:
            self.db.execute("INSERT INTO feedback (user_id, dish, meal, action, reward, ts, date) VALUES (?, ?, ?, ?, ?, ?, ?)",
                            (uid, dish, meal, action, reward, time.time(), date))
            self._commit()

    def has_feedback(self, uid, dish, meal, action, date):
        with self.lock:
            return self.db.execute("SELECT 1 FROM feedback WHERE user_id = ? AND date = ? AND meal = ? AND dish = ? AND action = ?",
                                   (uid, date, meal, dish, action)).fetchone() is not None

    def drop_feedback(self, uid, actions, **where):
        """Xóa phản hồi theo hành động và các cột date, meal, dish cho trước; trả về số dòng đã xóa."""
        cond = "".join(f" AND {k} = ?" for k in where)
        with self.lock:
            n = self.db.execute(f"DELETE FROM feedback WHERE user_id = ? AND action IN ({','.join('?' * len(actions))}){cond}",
                                (uid, *actions, *where.values())).rowcount
            self._commit()
        return n

    def user_feedback(self, uid):
        """[(món, thưởng, bữa)] theo thứ tự thời gian."""
        with self.lock:
            rows = self.db.execute("SELECT dish, reward, meal FROM feedback WHERE user_id = ? ORDER BY id", (uid,)).fetchall()
        return [(r["dish"], r["reward"], r["meal"]) for r in rows]

    def positive_pairs(self):
        """[(người dùng, món)] theo thứ tự thời gian: dữ liệu huấn luyện MF trong ứng dụng."""
        with self.lock:
            rows = self.db.execute("SELECT user_id, dish FROM feedback WHERE reward >= 0.5 ORDER BY id").fetchall()
        return [(r["user_id"], r["dish"]) for r in rows]

    def event(self, uid, kind, payload):
        with self.lock:
            self.db.execute("INSERT INTO events (user_id, ts, kind, payload) VALUES (?, ?, ?, ?)",
                            (uid, time.time(), kind, json.dumps(payload, ensure_ascii=False)))
            self._commit()

    def events(self):
        with self.lock:
            return [tuple(r) for r in self.db.execute("SELECT id, user_id, ts, kind, payload FROM events WHERE kind NOT LIKE 'admin%' ORDER BY id")]

    def counts(self):
        with self.lock:
            kinds = {r[0]: r[1] for r in self.db.execute("SELECT kind, COUNT(*) FROM events GROUP BY kind")}
            n = {t: self.db.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
                 for t in ("users", "plans", "diary", "feedback")}
            n["registered"] = self.db.execute("SELECT COUNT(*) FROM users WHERE username IS NOT NULL").fetchone()[0]
        return {"events": kinds, **n}

    def end_user_sessions(self, uid):
        with self.lock:
            self.db.execute("DELETE FROM sessions WHERE user_id = ?", (uid,))
            self._commit()

    def insights(self, days=30):
        """Số liệu giúp quản trị viên chăm danh mục: món bị chê, món được thích, món người dùng ăn mà danh mục chưa có."""
        since = time.time() - days * 86400
        q = lambda sql, *a: [dict(r) for r in self.db.execute(sql, a)]  # noqa: E731
        with self.lock:
            return {
                "active_users": self.db.execute("SELECT COUNT(DISTINCT user_id) FROM events WHERE ts > ? AND kind NOT LIKE 'admin%'",
                                                (since,)).fetchone()[0],
                "disliked": q("SELECT dish, SUM(action = 'remove') AS removed, SUM(action = 'swap') AS swapped, COUNT(*) AS n "
                              "FROM feedback WHERE reward < 0.5 AND ts > ? GROUP BY dish ORDER BY removed * 2 + swapped DESC LIMIT 8", since),
                "liked": q("SELECT dish, COUNT(*) AS n FROM feedback WHERE reward >= 0.5 AND ts > ? GROUP BY dish ORDER BY n DESC LIMIT 8", since),
                "missing": q("SELECT name, COUNT(*) AS n FROM diary WHERE dish LIKE 'VDD-%' AND ts > ? GROUP BY name ORDER BY n DESC LIMIT 8", since),
                "edits": q("SELECT e.ts, e.kind, e.payload, COALESCE(u.username, e.user_id) AS who FROM events e "
                           "LEFT JOIN users u ON u.id = e.user_id WHERE e.kind LIKE 'admin%' ORDER BY e.id DESC LIMIT 12"),
            }

    # ------------------------------------------------------------ chỉnh sửa danh mục
    def overrides(self, kind):
        with self.lock:
            rows = self.db.execute("SELECT key, data FROM overrides WHERE kind = ?", (kind,)).fetchall()
        return {r["key"]: json.loads(r["data"]) for r in rows}

    def next_number(self, kind, used):
        """Số thứ tự cho mã mới, không bao giờ cấp lại số đã dùng (dữ liệu người dùng còn trỏ tới mã của món đã xóa)."""
        with self.lock:
            n = 1 + max(*used, self.overrides("seq").get(kind, 0), 0)
            self.set_override("seq", kind, n)
        return n

    def set_override(self, kind, key, data):
        with self.lock:
            if data is None:
                self.db.execute("DELETE FROM overrides WHERE kind = ? AND key = ?", (kind, key))
            else:
                self.db.execute("INSERT OR REPLACE INTO overrides VALUES (?, ?, ?, ?)",
                                (kind, key, json.dumps(data, ensure_ascii=False), time.time()))
            self._commit()
