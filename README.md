# Hệ thống gợi ý thực đơn cá nhân hóa dựa trên học máy và tối ưu hóa dinh dưỡng

Đồ án môn Học máy nâng cao – Khoa Công nghệ Thông tin, Trường Đại học Xây dựng Hà Nội.
Giảng viên hướng dẫn: Nguyễn Đình Quý. Thời gian: 02/11 – 06/12/2026 (5 tuần).

| Thành viên | MSSV |
|---|---|
| Nguyễn Việt Hùng | (bổ sung) |
| Hoàng Thị Hoạt | (bổ sung) |
| Đào Ngọc Long | (bổ sung) |
| Trịnh Tuấn Anh | (bổ sung) |

## Giới thiệu

Người dùng nói nhu cầu ăn uống bằng tiếng Việt; hệ thống tính nhu cầu năng lượng theo 1 trong 10 chế độ ăn,
đề xuất thực đơn món Việt theo ngày hoặc tuần (2–6 bữa) kèm gam từng nguyên liệu, ưu tiên thực phẩm có sẵn,
lập danh sách đi chợ có giá trong ngân sách mỗi ngày, cho ghi nhật ký ("trưa ăn 1 bát phở") hoặc bấm "Đã ăn"
để tính lại các bữa còn lại, và học sở thích khi người dùng giữ, đổi hay bỏ món. Có tài khoản, lịch sử ăn uống
30 ngày và trang quản trị (nguyên liệu, món – công thức, chế độ ăn, người dùng, kiểm tra dữ liệu).
Học máy chọn món (M1, M2, M4), tối ưu hóa tính gam (M3).

| Mô-đun | Tệp | Kỹ thuật |
|---|---|---|
| M1. Hiểu câu tiếng Việt | `src/nlu.py` | CRF (nhãn BIO, 13 loại thực thể) + hồi quy logistic (ý định); PhoBERT để so sánh (`scripts/m1_phobert.py`) |
| M2. Gợi ý món | `src/recsys.py`, `src/bandit.py` | Content-based, Matrix Factorization (ALS), hybrid; MF huấn luyện lại trong ứng dụng (`AppCF`) |
| M3. Lập thực đơn | `src/planner.py` | MILP (HiGHS qua SciPy), có ngân sách, món giữ/bỏ, đồ sắp hết hạn; đối chứng GA, ngẫu nhiên + co giãn |
| M4. Học từ phản hồi | `src/bandit.py` | LinUCB; đối chứng ngẫu nhiên, ε-greedy |
| Ứng dụng | `src/service.py`, `src/store.py`, `src/admin.py`, `app/` | FastAPI + SQLite + giao diện HTML; tài khoản, lịch sử, quản trị |

## Giao diện

| Nói bằng một câu | Thực đơn trong ngày |
|---|---|
| ![Câu tiếng Việt được phân tích thành hồ sơ](docs/anh/phan-tich-cau.jpg) | ![Thực đơn một ngày](docs/anh/thuc-don-ngay.jpg) |

| Hỏi đáp | Thực đơn tuần |
|---|---|
| ![Trả lời câu hỏi bằng số liệu thực đơn](docs/anh/hoi-dap.jpg) | ![Thực đơn bảy ngày](docs/anh/thuc-don-tuan.jpg) |

| Đi chợ | Quản trị |
|---|---|
| ![Danh sách đi chợ](docs/anh/di-cho.jpg) | ![Sửa công thức món](docs/anh/quan-tri-cong-thuc.jpg) |

## Kết quả chính

| Mô-đun | Đánh giá trên | Kết quả | Đối chứng |
|---|---|---|---|
| M1 | 245 câu kiểm tra | CRF: F1 micro 0,885 | Luật 0,777; PhoBERT 0,871 |
| M2 | Food.com, 16.043 người dùng | Hybrid: Recall@10 0,0252 | Phổ biến 0,0244 (chênh lệch nhỏ) |
| M3 | 200 hồ sơ ngẫu nhiên | MILP: 90% thực đơn đạt mục tiêu dinh dưỡng | GA 56%; ngẫu nhiên 1% |
| M4 | 500 người dùng mô phỏng | LinUCB: regret 15,1 sau 200 lượt | Ngẫu nhiên 69,7; ε-greedy 38,3 |

Chưa khảo sát với người dùng thật. Chế độ keto chỉ đạt 25% vì danh mục món Việt ít chất béo.

## Cấu trúc

| Thư mục / tệp | Nội dung |
|---|---|
| `src/` | Các mô-đun: `tdee.py`, `diets.py` (10 chế độ ăn), `dish_nutrition.py`, `shopping.py`, `planner.py`, `planner_baselines.py`, `nlu.py`, `recsys.py`, `bandit.py`, `service.py`, `store.py` (SQLite, tài khoản), `admin.py` (quản trị), `data_check.py` (kiểm tra dữ liệu), `allergens.py` (lọc món kiêng, dị ứng), `assistant.py` (trả lời câu hỏi bằng số liệu của người dùng), `nlp_metrics.py` (bộ chấm F1 độc lập) |
| `app/` | API FastAPI (`main.py`), giao diện người dùng (`static/index.html`, `app.js`) và trang quản trị (`static/admin.html`, `admin.js`) |
| `scripts/` | Tải và làm sạch dữ liệu, sinh câu có nhãn, các thực nghiệm `m1_train_eval.py`, `m2_foodcom.py`, `m3_eval.py`, `m4_simulate.py`, vẽ sơ đồ |
| `notebooks/` | `m1_phobert_colab.ipynb`: fine-tune PhoBERT trên Google Colab |
| `tests/` | Kiểm thử đơn vị và tích hợp |
| `data/` | Bảng thành phần thực phẩm Viện Dinh dưỡng (853 thực phẩm), bảng món ăn Viện Dinh dưỡng (1.024 món, theo suất), bổ sung USDA, danh mục 100 món kèm công thức nguyên liệu (`recipes.csv`), giá bán lẻ ước lượng của 113 nguyên liệu (`gia_nguyen_lieu.csv`), suất tham chiếu để đối chiếu calo (`dish_servings.csv`), 1.401 câu có nhãn (`nlp/`) |
| `results/` | Kết quả thực nghiệm (JSON) |
| `docs/` | Sơ đồ phân tích thiết kế, ảnh giao diện, hướng dẫn triển khai |
| `tai-lieu/` | Đề cương, báo cáo tiến độ, sơ đồ phân tích thiết kế, phiếu theo dõi (Word) |

## Cài đặt và chạy

Cần Python 3.11.

```bash
git clone https://github.com/hungnv-2811/goi-y-thuc-don.git
cd goi-y-thuc-don
python -m venv .venv
.venv\Scripts\activate            # Linux/macOS: source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --port 8000  # mở http://localhost:8000
```

Lần chạy đầu, mô hình CRF tự huấn luyện từ `data/nlp/` (khoảng 15 giây) và lưu vào `models/`.

Phải đăng nhập mới dùng được. Ai dùng thử ở bản trước thì tạo tài khoản trên đúng trình duyệt cũ để giữ thực đơn đã có.
Trang quản trị: `http://localhost:8000/admin`, chỉ tài khoản quản trị vào được, kể cả trên máy chạy ứng dụng. Tạo tài
khoản quản trị, hoặc cấp quyền cho tài khoản đã có (thêm `--mat-khau` khi quản trị viên quên mật khẩu). Người dùng quên
mật khẩu thì quản trị viên cấp mật khẩu tạm trong mục Người dùng:

```bash
python scripts/tao_quan_tri.py <ten_dang_nhap>
```

Kiểm thử (147 ca):

```bash
python -m unittest discover -s tests
```

## Thực nghiệm

```bash
python scripts/gen_nlp_data.py     # sinh câu theo mẫu + chia train/val/test
python scripts/m1_train_eval.py    # M1: luật và CRF          -> results/m1_nlu.json
python scripts/m2_foodcom.py       # M2: trên Food.com        -> results/m2_foodcom.json (cần dữ liệu Food.com, xem dưới)
python scripts/m3_eval.py          # M3: MILP, GA, ngẫu nhiên -> results/m3_planner.json
python scripts/m4_simulate.py      # M4: bandit mô phỏng      -> results/m4_bandit.json
python scripts/m1_kiem_tra_cheo.py # chấm lại F1 bằng bộ chấm độc lập -> results/m1_kiem_tra_cheo.json
```

PhoBERT: chạy `scripts/m1_phobert.py` ở môi trường có PyTorch (Windows chặn thư viện thì chạy trong WSL, CPU khoảng 45 phút), hoặc mở `notebooks/m1_phobert_colab.ipynb` trên Google Colab (GPU T4); kết quả ghi vào `results/m1_phobert.json`.

Tạo lại dữ liệu:

```bash
python scripts/fetch_vdd.py              # bảng thành phần thực phẩm của Viện Dinh dưỡng
python scripts/fetch_usda_supplement.py  # ức gà, cơm chín, đậu đỏ, patê gan từ USDA FoodData Central
python scripts/check_ingredients.py      # gắn cờ dòng dữ liệu lỗi
python scripts/fetch_vdd_dishes.py       # bảng giá trị dinh dưỡng món ăn (theo suất) của Viện Dinh dưỡng
python scripts/build_servings.py         # suất tham chiếu để đối chiếu calo công thức của 41 món
```

Dữ liệu Food.com không nằm trong repo vì quá lớn: tải `archive.zip` từ Kaggle
(shuyangli94/food-com-recipes-and-user-interactions), giải nén `RAW_interactions.csv` và `RAW_recipes.csv`
vào `data/foodcom/raw/`, rồi chạy `python scripts/prepare_foodcom.py` và `python scripts/baseline_popularity.py`.

Triển khai lên Hugging Face Spaces hoặc Render: xem `docs/trien-khai.md`.

## Nguồn dữ liệu

- Viện Dinh dưỡng – Tra cứu giá trị dinh dưỡng thực phẩm và món ăn: https://viendinhduong.vn
- USDA FoodData Central: https://fdc.nal.usda.gov
- Majumder và cộng sự (2019), Generating Personalized Recipes from Historical User Preferences, EMNLP-IJCNLP – bộ dữ liệu Food.com

Thực đơn chỉ mang tính tham khảo, không thay thế tư vấn của chuyên gia dinh dưỡng hay bác sĩ.
