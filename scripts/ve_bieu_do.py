"""Vẽ biểu đồ kết quả thực nghiệm (results/*.json) ra docs/bieu-do/*.svg và *.png cho báo cáo.

Màu: bảng phân loại đã kiểm tra mù màu (xanh dương, cam, xanh ngọc); chữ dùng màu chữ, không dùng màu chuỗi.
Mỗi biểu đồ trong báo cáo đi kèm bảng số liệu. Chuyển SVG -> PNG cần pymupdf.
"""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RES, OUT = ROOT / "results", ROOT / "docs" / "bieu-do"
SERIES = ["#2a78d6", "#eb6834", "#1baf7a"]
INK, INK2, GRID, BASE, SURF = "#0b0b0b", "#52514e", "#e6e5e0", "#9b9a94", "#ffffff"
FONT = "Arial, Helvetica, sans-serif"


def esc(s):
    return str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def text(x, y, s, size=13, color=INK2, anchor="start", weight="normal"):
    return (f'<text x="{x:.1f}" y="{y:.1f}" font-family="{FONT}" font-size="{size}" fill="{color}" '
            f'text-anchor="{anchor}" font-weight="{weight}">{esc(s)}</text>')


def svg(w, h, body, title):
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}">'
            f'<rect width="{w}" height="{h}" fill="{SURF}"/>{text(24, 30, title, 16, INK, weight="bold")}{body}</svg>')


def bar_h(x0, y, length, thick, color):
    """Thanh ngang, đầu dữ liệu bo 4px, gốc vuông (neo vào trục)."""
    r = min(4, length / 2, thick / 2)
    if length <= 0:
        return ""
    return (f'<path d="M{x0},{y} h{length - r} a{r},{r} 0 0 1 {r},{r} v{thick - 2 * r} a{r},{r} 0 0 1 -{r},{r} '
            f'h-{length - r} z" fill="{color}"/>')


def bar_v(x, y0, height, thick, color):
    r = min(4, height / 2, thick / 2)
    if height <= 0:
        return ""
    return (f'<path d="M{x},{y0} v-{height - r} a{r},{r} 0 0 1 {r},-{r} h{thick - 2 * r} a{r},{r} 0 0 1 {r},{r} '
            f'v{height - r} z" fill="{color}"/>')


def legend(x, y, names):
    out, cx = [], x
    for i, n in enumerate(names):
        out.append(f'<rect x="{cx}" y="{y - 10}" width="12" height="12" rx="2" fill="{SERIES[i]}"/>')
        out.append(text(cx + 18, y, n, 13, INK2))
        cx += 30 + 7.2 * len(n)
    return "".join(out)


def chart_m4():
    r = json.loads((RES / "m4_bandit.json").read_text(encoding="utf-8"))
    names = ["Ngẫu nhiên", "ε-greedy (ε=0,1)", "LinUCB α=0,1"]
    w, h, l, rgt, t, b = 760, 420, 64, 150, 92, 52
    curves = [r["policies"][n]["duong_regret"] for n in names]
    n = len(curves[0])
    xmax, ymax = r["rounds"], max(max(c) for c in curves) * 1.08
    X = lambda i: l + (i * 5) / xmax * (w - l - rgt)  # noqa: E731
    Y = lambda v: h - b - v / ymax * (h - t - b)  # noqa: E731
    body = [legend(24, 54, names)]
    for k in range(0, int(ymax) + 1, 10):
        body.append(f'<line x1="{l}" x2="{w - rgt}" y1="{Y(k):.1f}" y2="{Y(k):.1f}" stroke="{GRID}"/>')
        body.append(text(l - 8, Y(k) + 4, k, 12, INK2, "end"))
    for k in range(0, xmax + 1, 50):
        body.append(text(X(k / 5), h - b + 18, k, 12, INK2, "middle"))
    body.append(f'<line x1="{l}" x2="{w - rgt}" y1="{h - b}" y2="{h - b}" stroke="{BASE}"/>')
    body.append(text((l + w - rgt) / 2, h - 12, "Lượt gợi ý", 12, INK2, "middle"))
    body.append(text(14, t - 14, "Regret tích lũy (trung bình 500 người dùng)", 12, INK2))
    for i, c in enumerate(curves):
        pts = " ".join(f"{X(j):.1f},{Y(v):.1f}" for j, v in enumerate(c))
        body.append(f'<polyline points="{pts}" fill="none" stroke="{SERIES[i]}" stroke-width="2" stroke-linejoin="round"/>')
        ex, ey = X(n - 1), Y(c[-1])
        body.append(f'<circle cx="{ex:.1f}" cy="{ey:.1f}" r="4" fill="{SERIES[i]}" stroke="{SURF}" stroke-width="2"/>')
        short = names[i].split(" (")[0].replace(" α=0,1", "")
        body.append(text(ex + 10, ey + 4, f"{short} {c[-1]:.0f}", 12, INK))
    return svg(w, h, "".join(body), "M4 – Regret tích lũy theo số lượt gợi ý")


def chart_m3():
    r = json.loads((RES / "m3_planner.json").read_text(encoding="utf-8"))["so_sanh_phuong_phap"]
    names = list(r)
    vals = [r[n]["dat_ca_kcal_va_macro_%"] for n in names]
    kcal = [r[n]["kcal_trong_5%_%"] for n in names]
    w, h, l, t = 760, 70 + 72 * len(names), 190, 70
    span = w - l - 90
    body = [legend(24, 54, ["Đạt cả kcal ±5% và mỗi macro ±10%", "Chỉ xét kcal ±5%"])]
    for k in range(0, 101, 25):
        x = l + k / 100 * span
        body.append(f'<line x1="{x:.1f}" x2="{x:.1f}" y1="{t}" y2="{h - 22}" stroke="{GRID}"/>')
        body.append(text(x, h - 6, f"{k}%", 12, INK2, "middle"))
    for i, nme in enumerate(names):
        y = t + 10 + i * 72
        body.append(text(l - 10, y + 24, nme, 13, INK, "end"))
        body.append(bar_h(l, y, vals[i] / 100 * span, 18, SERIES[0]))
        body.append(text(l + vals[i] / 100 * span + 6, y + 14, f"{vals[i]:.1f}%".replace(".", ","), 12, INK))
        body.append(bar_h(l, y + 20, kcal[i] / 100 * span, 18, SERIES[1]))
        body.append(text(l + kcal[i] / 100 * span + 6, y + 34, f"{kcal[i]:.1f}%".replace(".", ","), 12, INK))
    body.append(f'<line x1="{l}" x2="{l}" y1="{t}" y2="{h - 22}" stroke="{BASE}"/>')
    return svg(w, h, "".join(body), "M3 – Tỉ lệ thực đơn đạt mục tiêu dinh dưỡng (200 hồ sơ)")


def chart_m2():
    full = json.loads((RES / "m2_foodcom.json").read_text(encoding="utf-8"))
    r, t = full["test_by_activity"], full["test"]
    mf = next(n for n in r if n.startswith("MF"))
    hy = max((n for n in r if n.startswith("Hybrid")), key=lambda n: t[n]["ndcg@10"])
    names = ["Popularity", mf, hy]
    buckets = list(r[names[0]])
    vals = [[r[n][bk]["recall@10"] for bk in buckets] for n in names]
    w, h, l, t, b = 760, 400, 64, 80, 60
    ymax = max(max(v) for v in vals) * 1.15
    Y = lambda v: h - b - v / ymax * (h - t - b)  # noqa: E731
    gw = (w - l - 30) / len(buckets)
    bw = 34
    body = [legend(24, 54, names)]
    step = 0.01 if ymax > 0.03 else 0.005
    k = 0.0
    while k <= ymax:
        body.append(f'<line x1="{l}" x2="{w - 30}" y1="{Y(k):.1f}" y2="{Y(k):.1f}" stroke="{GRID}"/>')
        body.append(text(l - 8, Y(k) + 4, f"{k:.3f}".replace(".", ","), 12, INK2, "end"))
        k += step
    for j, bk in enumerate(buckets):
        cx = l + gw * j + gw / 2
        x0 = cx - (len(names) * bw + (len(names) - 1) * 2) / 2
        for i in range(len(names)):
            body.append(bar_v(x0 + i * (bw + 2), h - b, Y(0) - Y(vals[i][j]), bw, SERIES[i]))
        users = r[names[0]][bk]["users"]
        body.append(text(cx, h - b + 18, f"{bk} tương tác", 12, INK, "middle"))
        body.append(text(cx, h - b + 34, f"{users:,} người dùng".replace(",", "."), 11, INK2, "middle"))
    body.append(f'<line x1="{l}" x2="{w - 30}" y1="{h - b}" y2="{h - b}" stroke="{BASE}"/>')
    body.append(text(14, t - 8, "Recall@10 trên tập test", 12, INK2))
    return svg(w, h, "".join(body), "M2 – Recall@10 theo số tương tác của người dùng (Food.com)")


def chart_m1():
    r = json.loads((RES / "m1_nlu.json").read_text(encoding="utf-8"))["results"]
    if (RES / "m1_phobert.json").exists():          # thêm PhoBERT khi đã chạy (scripts/m1_phobert.py hoặc Colab)
        r["PhoBERT"] = json.loads((RES / "m1_phobert.json").read_text(encoding="utf-8"))["results"]
    names = list(r)
    labels = sorted(r[names[1]]["test"]["per_label_f1"], key=lambda k: -r[names[1]]["test"]["per_label_f1"][k])
    w, t, l = 760, 70, 130
    row = 30 if len(names) == 2 else 40
    bar = 10 if len(names) == 2 else 9
    h = t + row * len(labels) + 30
    span = w - l - 70
    body = [legend(24, 54, names)]
    for k in (0, 0.25, 0.5, 0.75, 1.0):
        x = l + k * span
        body.append(f'<line x1="{x:.1f}" x2="{x:.1f}" y1="{t}" y2="{h - 22}" stroke="{GRID}"/>')
        body.append(text(x, h - 6, f"{k:.2f}".replace(".", ","), 12, INK2, "middle"))
    for i, lab in enumerate(labels):
        y = t + 4 + i * row
        body.append(text(l - 10, y + 14, lab, 12, INK, "end"))
        for s, nme in enumerate(names):
            v = r[nme]["test"]["per_label_f1"].get(lab, 0)
            body.append(bar_h(l, y + s * (bar + 2), v * span, bar, SERIES[s]))
        for s, nme in enumerate(names[1:], start=1):        # nhãn số cho CRF và PhoBERT
            v = r[nme]["test"]["per_label_f1"].get(lab, 0)
            body.append(text(l + v * span + 6, y + s * (bar + 2) + bar - 1, f"{v:.2f}".replace(".", ","), 10, INK))
    body.append(f'<line x1="{l}" x2="{l}" y1="{t}" y2="{h - 22}" stroke="{BASE}"/>')
    return svg(w, h, "".join(body), "M1 – F1 theo loại thực thể trên tập test")


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    charts = {"m1-f1-theo-nhan": chart_m1, "m2-recall-theo-nhom": chart_m2, "m3-ti-le-dat": chart_m3,
              "m4-regret": chart_m4}
    try:
        import pymupdf as fitz
    except ImportError:
        fitz = None
    for name, f in charts.items():
        try:
            s = f()
        except FileNotFoundError as e:
            print("bỏ qua", name, e)
            continue
        (OUT / f"{name}.svg").write_text(s, encoding="utf-8")
        if fitz:
            doc = fitz.open(stream=s.encode("utf-8"), filetype="svg")
            doc[0].get_pixmap(dpi=200).save(OUT / f"{name}.png")
        print("->", name)


if __name__ == "__main__":
    main()
