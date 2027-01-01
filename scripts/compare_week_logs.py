"""So hai log của week_matrix.py theo từng cấu hình và ngày.

Cách chạy: python -X utf8 scripts/compare_week_logs.py a.txt b.txt
Dựng lại bản ghi "cấu hình|ngày|trạng thái|thực đơn" mà ket_qua_sha256 băm (không gồm kcal, cờ, thời gian) và
kiểm mã dựng lại khớp mã cuối log, nên dùng được cả với log cũ chưa có dòng DAU.
"""
import hashlib
import re
import sys
from pathlib import Path

DAY = re.compile(r"^(\S+) \| ([1-7]) \| (\w+) \| [^|]* \| ([^|]*) \| (\{.*\})\s*$")


def read(path):
    raw = Path(path).read_bytes()
    # log ghi bằng PowerShell ">" là UTF-16; phần cần băm chỉ có ASCII nên chữ Việt hỏng không ảnh hưởng
    text = raw.decode("utf-16" if raw[:2] in (b"\xff\xfe", b"\xfe\xff") or b"\x00" in raw[:4000] else "utf-8-sig",
                      errors="replace")
    days, digest, footer = {}, hashlib.sha256(), None
    for line in text.splitlines():
        if m := DAY.match(line):
            cfg, day, status, marks, menu = m.groups()
            days[cfg, int(day)] = status, menu, marks
            digest.update(f"{cfg}|{day}|{status}|{menu}\n".encode())
        elif line.startswith("ket_qua_sha256 "):
            footer = line.split()[1]
    if footer != digest.hexdigest():
        raise SystemExit(f"{path}: mã dựng lại {digest.hexdigest()[:8]} khác mã cuối log {str(footer)[:8]}")
    return days, footer


def differences(a, b):
    """[(cấu hình, ngày, khác trạng thái?, cờ a, cờ b)] cho các ngày khác trạng thái hoặc thực đơn."""
    return [(*key, a.get(key, ("",))[0] != b.get(key, ("",))[0], a.get(key, ("", "", ""))[2], b.get(key, ("", "", ""))[2])
            for key in sorted(a.keys() | b.keys()) if a.get(key, ())[:2] != b.get(key, ())[:2]]


if __name__ == "__main__":
    (a, sha_a), (b, sha_b) = map(read, sys.argv[1:3])
    found = differences(a, b)
    print(f"a {sha_a[:8]} ({len(a)} ngày) | b {sha_b[:8]} ({len(b)} ngày) | khác {len(found)} ngày, "
          f"{len({c for c, *_ in found})} cấu hình, khác trạng thái {sum(s for _, _, s, _, _ in found)}")
    for cfg, day, status, x, y in found:
        print(f"  {cfg} ngày {day}{' [TRẠNG THÁI]' if status else ''} | cờ a: {x} | cờ b: {y}")
