"""Tạo hoặc thu hồi quản trị viên. Chạy trên máy chủ, từ thư mục gốc của repo.

    python scripts/tao_quan_tri.py <ten_dang_nhap>          cấp quyền; chưa có tài khoản thì hỏi mật khẩu để tạo
    python scripts/tao_quan_tri.py <ten_dang_nhap> --bo     thu hồi quyền
    python scripts/tao_quan_tri.py <ten_dang_nhap> --mat-khau   quản trị viên quên mật khẩu: đặt mật khẩu mới
Sau đó đăng nhập tại /admin. Không có cách nào khác để có quản trị viên đầu tiên.
"""
import getpass
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
from store import Store, hash_password, valid_username  # noqa: E402


def ask_password():
    pw = getpass.getpass("Mật khẩu mới (ít nhất 8 ký tự, không hiện khi gõ): ")
    if len(pw) < 8 or pw != getpass.getpass("Gõ lại mật khẩu: "):
        sys.exit("Mật khẩu quá ngắn hoặc hai lần gõ không khớp.")
    return hash_password(pw)


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(1)
    name, role = sys.argv[1].strip().lower(), "user" if "--bo" in sys.argv else "admin"
    store = Store(os.environ.get("THUC_DON_DB") or ROOT / "data" / "app.db")
    uid = store.by_username(name)
    if "--mat-khau" in sys.argv:
        if not uid or store.user(uid)["role"] != "admin":
            sys.exit("Không có quản trị viên nào tên này.")
        store.update_user(uid, pw=ask_password(), pw_temp=None)
        store.end_user_sessions(uid)
        print(f"Xong: đã đặt mật khẩu mới cho {name}.")
        return
    if not uid:
        if role == "user" or not valid_username(name):
            sys.exit("Không có tài khoản này, hoặc tên không hợp lệ (3–32 ký tự: chữ thường không dấu, số, . _ -).")
        pw = ask_password()
        uid = store.create_user()
        store.update_user(uid, username=name, name=name, pw=pw)
    store.update_user(uid, role=role)
    store.end_user_sessions(uid)
    print(f"Xong: {name} là {'quản trị viên' if role == 'admin' else 'người dùng thường'}. Đăng nhập tại /admin.")


if __name__ == "__main__":
    main()
