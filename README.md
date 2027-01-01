# Gợi ý thực đơn cá nhân hóa — bản mã nguồn dự kiến chia sẻ

Đây là bản sao source-only đã bỏ lịch sử Git, catalog gốc, dữ liệu dinh dưỡng/công thức, benchmark log, trọng số, tài liệu cá nhân và các tập M1 validation/test. Gói có một fixture nhỏ do người soạn tự tạo để chạy demo; fixture được gắn nhãn synthetic và không đại diện dữ liệu thực.

## Giấy phép và điều kiện chia sẻ

Repo nguồn được rà soát không có `LICENSE`. Gói này không tự cấp giấy phép cho mã; chủ dự án cần chọn/duyệt license mã và thêm `LICENSE` trước khi public GitHub. Quyền sử dụng/phân phối VDD và công thức trích từ tài liệu Bộ Y tế chưa được xác minh đầy đủ, vì vậy dữ liệu/công thức gốc bị loại. Food.com chưa có căn cứ quyền dùng nghiên cứu và không được kèm. USDA được ghi CC0 trong tài liệu dự án, nhưng các tệp USDA/proxy cũng bị loại.

## Môi trường

- Planner và M2: Python 3.11; planner cần OR-Tools theo `requirements.txt`.
- Demo Streamlit: có thể dùng Python 3.11 hoặc 3.13; `requirements-demo.txt` chứa phụ thuộc UI.
- M1 train-only: gói chỉ có source adapter/batch-preparation, không có trainer standalone, corpus train, JAR hay model weights. Workflow train28 đã kiểm trên Python 3.13, PyTorch, Transformers và Java 17.

Tạo môi trường riêng khi được phép cài packages:

```powershell
py -3.11 -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe -m pip install -r requirements-demo.txt
```

Không cần cài Streamlit nếu chỉ chạy unit tests TDEE và CLI mô phỏng LinUCB.

## Chạy demo và kiểm thử

Demo UI dùng catalog/replay synthetic kèm trong `data/`, nên không cần dữ liệu món Việt gốc:

```powershell
.venv\Scripts\python.exe -X utf8 -m streamlit run app.py
```

Phản hồi lưu cục bộ vào `data/linucb_feedback.json`; tệp này phát sinh sau khi nhập đánh giá và không thuộc gói ban đầu. Xóa riêng tệp đó để đặt lại feedback.

AppTest và test TDEE chạy trong tiến trình, không mở browser:

```powershell
.venv\Scripts\python.exe -X utf8 -m unittest discover -s tests -v
```

Mô phỏng LinUCB command-line, không cần catalog:

```powershell
.venv\Scripts\python.exe -X utf8 src/linucb_demo.py --profile rau --steps 120 --seed 7
```

Planner matrix và evaluator M2 chỉ chạy được sau khi chủ dự án cấp các tệp đầu vào có quyền dùng theo schema của code. Không tải dữ liệu tự động trong gói source này.

## M1–M4: phạm vi và giới hạn

- **M1 PhoBERT:** `nlp_contract.py`, `nlp_subword.py`, `phobert_tokenizer.py` cùng `m1_loader.py`, `m1_batch_prep.py`, `phobert_bio_batch.py` cung cấp contract/tokenizer/batch code cho train-only. Không có corpus train, validation/test, weights, tokenizer cache hoặc runtime. Tái lập train28 cần cache local tại `~/.cache/huggingface/hub/models--vinai--phobert-base-v2/snapshots/e2375d266bdf39c6e8e9a87af16a5da3190b0cc8` với `config.json`, `pytorch_model.bin`, `vocab.txt`, `bpe.codes`; cần Python 3.13, PyTorch, Transformers và Java 17. Thiếu cache thì dừng với lỗi `offline PhoBERT cache incomplete`; không tải/cài. Chỉ dùng file train được phép và driver đã rà soát; không đưa validation/test vào lệnh train. Không có predictor/checkpoint để demo inference.
- **M2:** `recommender.py` kết hợp content và item-item CF; evaluator hỗ trợ offline protocol. Không có RAW Food.com có quyền dùng đã xác nhận, nên không kèm dữ liệu và không trình bày metric fixture là chất lượng thật.
- **M3:** `planner.py` là MILP planner đọc dữ liệu ngoài gói. Cổng thành phần chay chấp nhận đúng các tên `rau muống`, `cà chua`, `muối`, `dầu thực vật`, `đường kính` bằng ngoại lệ rõ ràng; không suy rộng theo danh mục chưa xác nhận. Nhóm mơ hồ/thiếu bằng chứng, nhãn chỉ “chế biến sẵn” hoặc “đồ ngọt” (như bánh sữa, bánh trứng) vẫn bị loại. Planner end-to-end chưa chạy trong gói này vì thiếu OR-Tools và dữ liệu đầu vào. Số đo lịch sử theo cấu hình khác nhau: phiên 29/12 vừa khả thi vừa dưới 2 giây đạt 185/200 (92,5%); 191/200 chỉ là số khả thi, chưa xác minh phiên bản 30/12 và không chứng minh đồng thời dưới 2 giây.
- **M4:** UI có fixture thành phần tự soạn F001–F011 và bộ lọc bảo thủ cho catalog/replay; nếu thiếu mapping, gặp từ lạ, dấu dị ứng mơ hồ hoặc hết món thì dừng/ẩn gợi ý. Mô phỏng LinUCB bị chặn khi có chế độ ăn hay ràng buộc vì arm không có thành phần để lọc. Parser luật không suy luận PhoBERT. Metadata giả lập không phải công thức đầy đủ, không kiểm nhiễm chéo và không bảo đảm an toàn dị ứng.

### Cảnh báo diễn giải M4

Rà độc lập Rev3 xác nhận trong mô phỏng tổng hợp 100 seed × 240 lượt, regret LinUCB là 10,13 ± 3,48; no-update 32,68 ± 18,53 (LinUCB thấp hơn 94/100); epsilon-greedy bảng 14,36 ± 7,38 (69/100); random 30,71 ± 11,79 (100/100). Chỉ kết luận cập nhật giảm regret trong mô phỏng này; không kết luận LinUCB hơn epsilon-greedy nói chung hay có hiệu quả trên người dùng. Môi trường ép theta[1] >= 0 và theta[2] <= 0; LinUCB dùng 7 đặc trưng sinh reward, epsilon-greedy dùng bảng 45 ô, nên so sánh không cô lập riêng lợi ích UCB.

## Fixture demo và lọc ràng buộc

`data/dishes_catalog.csv` cùng `data/synthetic_ingredients.csv`, `data/synthetic_recipes.csv` và `data/planner_replay.json` là dữ liệu tự soạn, không lấy từ VDD/USDA và không phải output planner thật. Nhóm thành phần dẫn xuất lọc lạc/đậu phộng, đậu nành (gồm đậu tương, đậu phụ/đậu hũ, xì dầu), sữa/bơ sữa, lúa mì/bột mì/mì; alias `bơ` chỉ khớp thành phần bơ sữa, giữ riêng `quả bơ`. Thiếu mapping (F011), mục lạ, dị ứng mơ hồ hoặc hết món sẽ chặn gợi ý; đánh giá LinUCB không thể đưa món bị loại trở lại. Replay chỉ loại món vi phạm khi fixture còn metadata đủ, gắn cảnh báo rằng phần còn lại là bản ghi rút gọn chứ không phải thực đơn đầy đủ; thiếu mapping hoặc mục lạ sẽ ẩn toàn bộ replay.

Đây chỉ là fixture nhỏ để kiểm đường UI. Metadata có thể thiếu hoặc sai như mọi bản ghi demo; bộ lọc không xác minh nhãn sản phẩm, công thức đầy đủ, thay đổi chế biến hay nhiễm chéo. Không dùng kết quả để quyết định an toàn dị ứng thực tế.

Nguồn được ghi nhận cho thí nghiệm M2/UCI 911: Ali, Matuszewski & Czupyt (2023), *Recipe Reviews and User Feedback*, DOI [10.24432/C5FG95](https://doi.org/10.24432/C5FG95), giấy phép CC BY 4.0. Dữ liệu UCI không nằm trong ZIP và kết quả tham chiếu không được tuyên bố là tái lập từ fixture này.

## Việc cần hoàn thiện

1. Chủ dự án duyệt license mã và data policy.
2. Tạo fixture/nguồn hợp pháp cho planner thực; chỉ ghi nhận demo thật khi có dữ liệu và test end-to-end được phép.
3. Mở rộng từ điển câu NLP và metadata thành phần bằng dữ liệu có quyền sử dụng rõ ràng; parser hiện tại chỉ nhận một tập mẫu nhỏ và sẽ dừng khi gặp câu chưa hiểu.
4. Bổ sung M1 trainer/inference cùng quyền phân phối model/tokenizer nếu cần; M4 cần đối chứng phù hợp trước khi tuyên bố học từ feedback.
5. Chạy lại clean tests trong môi trường có dependency sẵn.

### Kiểm thử M4

Từ thư mục gói đã giải nén, chạy `py -3.11 -X utf8 -B -m unittest discover -s tests -v`. Bản này đã chạy 34 test thành công bằng Python 3.11; AppTest kiểm UI ở cả chế độ `Catalog + LinUCB feedback` và `Phát lại planner`, gồm hồ sơ thuần chay, đổi hồ sơ, bí danh nguyên liệu, câu NLP đơn giản/ghép/mơ hồ, dữ liệu thiếu, hết món và rating. Chạy UI cục bộ bằng `py -3.11 -X utf8 -B -m streamlit run app.py --server.address 127.0.0.1 --browser.gatherUsageStats false`. Ví dụ: dị ứng `sữa bò` loại F007 (món có bơ sữa), nhưng giữ F005 (sữa thực vật) và F008 (quả bơ); dị ứng `bơ` chỉ loại F007. `Bò`/`bo` không được suy đoán thành bơ sữa hay quả bơ; do fixture không có bằng chứng thành phần phù hợp, hệ thống dừng và yêu cầu nhập lại rõ ràng. Ô mô tả tự nhiên chỉ nhận từng mệnh đề đầy đủ theo dạng `[tôi] [cũng] dị ứng|kiêng|tránh|không ăn|không dùng <mục>`, tách bằng dấu câu; danh sách mục dùng dấu phẩy hoặc “và”. Bất kỳ mệnh đề hay phần dư nào không khớp toàn bộ đều dừng và yêu cầu nhập lại ở hai ô thủ công. Replay tổng hợp chỉ hiển thị món đủ metadata và nêu món bị loại. Đây là kiểm thử trên fixture tự soạn, không chứng minh nhận diện mọi cách viết hay an toàn thực tế.



`safety_filter.py` đọc metadata thành phần tự soạn trong `data/synthetic_ingredients.csv`, `data/synthetic_recipes.csv` và replay giả lập; không đọc CSV VDD/USDA. Catalog hiển thị tối đa 8 kết quả, trong khi dòng “còn sau lọc” đếm đầy đủ fixture đủ bằng chứng. Replay loại riêng món vi phạm nếu mapping đầy đủ, cảnh báo rằng phần còn lại không phải thực đơn đầy đủ; mục lạ hoặc mapping thiếu sẽ ẩn toàn bộ replay. Mã nguồn chưa có LICENSE; README không tự chọn license. `run_demo.cmd` bind localhost.

