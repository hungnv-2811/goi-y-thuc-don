// Chương 3–7, tài liệu tham khảo, phụ lục của báo cáo cuối kỳ (dùng cùng bao_cao_cuoi.js)
const H = require("./docx_helpers");
const { P, B, EQ, H2, H3, FIG, TABLE, H1plain } = H;
const base = require("./bao_cao_cuoi");
const { TK, M1, M1P, M2, M3, M4, num, pct, int, IMG, chapter } = base;
const ch6 = require("./bao_cao_cuoi_ch6");

function ch3() {
  const fc = TK.foodcom, nlp = TK.nlp, rv = TK.recipe_vs_vdd;
  const g = TK.dishes_by_group;
  const groupName = { mon_nuoc: "Món nước (phở, bún, miến)", mon_sang: "Món sáng (xôi, bánh cuốn, cháo, bánh mỳ)", mon_chinh: "Món chính một đĩa (cơm rang, mỳ xào)",
    mon_man: "Món mặn", mon_rau: "Món rau", canh: "Canh", tinh_bot: "Tinh bột ăn kèm (cơm, bún, khoai, ngô)",
    trang_mieng: "Tráng miệng (chè, sữa chua, caramen)", trai_cay: "Trái cây", do_uong: "Đồ uống", mon_phu: "Món ăn vặt" };
  return chapter("CHƯƠNG 3. DỮ LIỆU", () => [
    P("Hệ thống dùng bốn bộ dữ liệu: hai bộ nhóm tự xây (danh mục món Việt kèm công thức, bộ câu tiếng Việt có nhãn) và hai bộ lấy từ nguồn công khai (bảng dinh dưỡng của Viện Dinh dưỡng, tương tác người dùng–món của Food.com). Bộ thứ năm là người dùng mô phỏng cho M4."),
    H2("3.1. Bảng thành phần thực phẩm"),
    P(`Nhóm tải ${int(TK.ingredients_total - 4)} thực phẩm từ công cụ tra cứu công khai của Viện Dinh dưỡng [14] (năng lượng, đạm, béo, tinh bột, chất xơ, nước trên 100 g phần ăn được), đối chiếu với sách Bảng thành phần thực phẩm Việt Nam [2]. Bốn thực phẩm bảng không có được bổ sung từ USDA FoodData Central [15] với mã riêng dạng USDA-<fdcId>: ức gà bỏ da, cơm trắng đã nấu, đậu đỏ (azuki) và patê gan.`),
    P(`Script kiểm tra tự động gắn cờ ${TK.flagged.THIEU_NANG_LUONG + TK.flagged.NANG_LUONG_VO_LY + TK.flagged.LECH_ATWATER} dòng nghi lỗi: ${TK.flagged.THIEU_NANG_LUONG} dòng thiếu năng lượng, ${TK.flagged.NANG_LUONG_VO_LY} dòng năng lượng vô lý (ví dụ ghi 1 kcal/100 g), ${TK.flagged.LECH_ATWATER} dòng lệch quá 25% so với năng lượng tính theo hệ số Atwater (4·đạm + 9·béo + 4·tinh bột). Công thức món không dùng dòng nào bị gắn cờ; điều này được kiểm thử tự động.`),
    H2("3.2. Danh mục 100 món và công thức nguyên liệu"),
    P(`Danh mục gồm 100 món Việt phổ biến, mỗi món ghi nhóm món, bữa phù hợp (sáng, trưa, tối, phụ), cờ chay và thủy sản. Cả 100 món đều có công thức nguyên liệu, tổng ${TK.recipe_lines} dòng dùng ${TK.distinct_ingredients} nguyên liệu khác nhau. Mỗi dòng ghi mã nguyên liệu của Viện Dinh dưỡng, số gam mặc định cho một suất (khối lượng sống, phần ăn được) và khoảng gam tối thiểu – tối đa mà bộ tối ưu được phép điều chỉnh. Nguyên liệu tùy chọn (rau thơm, giá) có gam tối thiểu bằng 0; nguyên liệu chính của món (thịt trong thịt kho, trứng trong thịt kho trứng) có gam tối thiểu dương để món không bị biến dạng.`),
    ...TABLE("Phân bố 100 món theo nhóm", ["Nhóm món", "Số món"], Object.entries(g).map(([k, v]) => [groupName[k] || k, v]), [4, 1], { align: ["l", "r"] }),
    P(`Công thức do nhóm soạn theo cách nấu phổ biến ở miền Bắc nên cần đối chiếu với số liệu độc lập. Nhóm tải thêm bảng giá trị dinh dưỡng món ăn của Viện Dinh dưỡng (${int(TK.vdd_dishes.n)} món, tính theo suất, thuộc 4 vùng). Với 41 món có mã món tương ứng, suất tham chiếu là trung vị kcal/suất của các bản ghi cùng tên; ${rv.sources.vdd_suat_gan} món dùng bản ghi gần nhất (ví dụ bún đậu theo “bún đậu mắm tôm”), ${rv.sources.uoc_luong} món không có bản ghi phù hợp thì dùng suất ước lượng. Kết quả: calo một suất theo công thức lệch trong ±5% ở ${rv.within_5}/41 món, trong ±10% ở ${rv.within_10}/41 món và trong ±15% ở cả 41 món (lệch lớn nhất ${num(rv["max_dev_%"])}%). Một kiểm thử tự động báo lỗi nếu sau này công thức bị sửa làm lệch quá 20%.`),
    H2("3.3. Bộ câu tiếng Việt có nhãn"),
    P(`Bộ câu gồm ${nlp.train.viet_tay + nlp.val.viet_tay + nlp.test.viet_tay} câu viết tay (diễn đạt tự nhiên: viết tắt, không dấu, sai chính tả nhẹ, nhiều thông tin trong một câu) và 1.200 câu sinh từ 75 mẫu câu (25 mẫu cho mỗi ý định) với giá trị điền ngẫu nhiên từ danh sách. Câu viết tay được gán nhãn bằng cú pháp [cụm từ](NHÃN) rồi chuyển tự động sang nhãn BIO theo âm tiết. Quy ước gán nhãn: cân nặng, chiều cao không gồm từ “nặng”, “cao”; số lượng chỉ là con số, đơn vị (kể cả gam) là thực thể riêng.`),
    P("Để tập kiểm tra không trùng khuôn câu với tập huấn luyện, câu sinh được chia theo mẫu: mỗi mẫu chỉ thuộc một tập (70/15/15). Câu viết tay chia 25% train, 25% val, 50% test, nên tập test có nhiều câu tự nhiên nhất."),
    ...TABLE("Kích thước các tập dữ liệu M1", ["Tập", "Số câu", "Câu viết tay", "Yêu cầu thực đơn", "Ghi nhật ký", "Đổi món"],
      ["train", "val", "test"].map(s => [s, nlp[s].n, nlp[s].viet_tay, nlp[s].intents.YEU_CAU_THUC_DON, nlp[s].intents.GHI_NHAT_KY, nlp[s].intents.DOI_MON]),
      [1, 1, 1.2, 1.4, 1.2, 1], { align: ["l", "r", "r", "r", "r", "r"] }),
    P(`Tổng số thực thể: ${Object.entries(TK.nlp_entities).map(([k, v]) => `${k} ${int(v)}`).join(", ")}.`),
    H2("3.4. Dữ liệu tương tác Food.com"),
    P(`Món Việt chưa có dữ liệu tương tác công khai, nên phần collaborative filtering của M2 được huấn luyện và đánh giá trên Food.com Recipes and Interactions [9]: ${int(fc.raw.interactions)} đánh giá của ${int(fc.raw.users)} người dùng cho ${int(fc.raw.recipes)} công thức. Đánh giá từ 4 sao trở lên được coi là tương tác dương; lọc 5-core (mỗi người dùng và mỗi món có ít nhất 5 tương tác) còn ${int(fc["5_core"].interactions)} tương tác, ${int(fc["5_core"].users)} người dùng, ${int(fc["5_core"].recipes)} món, mật độ ${num(fc["5_core"].density * 100, 3)}%. Chia theo thời gian kiểu leave-one-out: tương tác cuối cùng của mỗi người dùng vào test, áp chót vào val, còn lại vào train (${int(fc.split.train)} tương tác).`),
    H2("3.5. Người dùng mô phỏng"),
    P("M4 cần phản hồi lặp lại của cùng một người dùng, không có trong dữ liệu công khai. Nhóm sinh 500 người dùng ảo, mỗi người có vector sở thích ẩn θ* trên đặc trưng món (nhóm món, nguồn đạm, tỉ lệ macro) và độ lệch khẩu vị theo bữa; xác suất giữ món là sigmoid của tổ hợp tuyến tính này. Đây là giả định đơn giản hóa: sở thích thật có thể phi tuyến và thay đổi theo thời gian."),
  ]);
}

function ch4() {
  return chapter("CHƯƠNG 4. PHÂN TÍCH THIẾT KẾ HỆ THỐNG", () => [
    H2("4.1. Kiến trúc tổng thể"),
    P("Hệ thống gồm bốn mô-đun: ba mô-đun học máy (M1, M2, M4) quyết định món nào phù hợp, một mô-đun tối ưu (M3) quyết định ăn bao nhiêu gam. Người dùng nhập hồ sơ qua biểu mẫu hoặc câu tiếng Việt; M1 trích thông tin; khối TDEE tính mục tiêu dinh dưỡng; M2 và M4 cho điểm sở thích từng món; M3 giải MILP ra thực đơn và gam từng nguyên liệu; danh sách đi chợ gộp nguyên liệu và trừ đồ có sẵn."),
    ...FIG(IMG("docs/so-do/0-kien-truc.png"), "Kiến trúc hệ thống. Trong bản demo, M1 chạy CRF; PhoBERT là mô hình so sánh", 15.5),
    H2("4.2. Chức năng"),
    ...FIG(IMG("docs/so-do/1-phan-ra-chuc-nang.png"), "Sơ đồ phân rã chức năng", 15.5),
    ...FIG(IMG("docs/so-do/2-use-case.png"), "Sơ đồ use case", 14),
    H2("4.3. Dữ liệu và lưu trữ"),
    P("Sơ đồ thực thể – liên kết ở mức khái niệm gồm 13 thực thể (hình 4.4). Bản cài đặt giữ dữ liệu gốc (thực phẩm, món, công thức, chế độ ăn, giá nguyên liệu) trong các file CSV và mã nguồn để dễ kiểm soát phiên bản; chỉnh sửa của quản trị viên lưu riêng trong bảng overrides của SQLite, file gốc giữ nguyên và khôi phục được. Dữ liệu người dùng nằm trong SQLite với 7 bảng (bảng 4.1)."),
    ...FIG(IMG("docs/so-do/5-erd.png"), "Sơ đồ thực thể – liên kết", 15.5),
    ...TABLE("Các bảng SQLite và thực thể tương ứng trong sơ đồ", ["Bảng", "Nội dung", "Thực thể"], [
      ["users", "Mã, tên đăng nhập, mật khẩu băm PBKDF2, vai trò, hồ sơ (JSON), đồ có sẵn kèm hạn dùng, món đã bỏ, trạng thái LinUCB (A⁻¹, b)", "NGUOI_DUNG, KIENG, THUC_PHAM_CO_SAN"],
      ["sessions", "Băm SHA-256 của mã phiên đăng nhập", "–"],
      ["plans", "Thực đơn từng ngày (JSON: bữa, món, gam từng nguyên liệu, đã ăn, đã giữ, chi phí, ngân sách)", "THUC_DON, CHI_TIET_THUC_DON, DINH_LUONG"],
      ["diary", "Món đã ăn theo ngày và bữa: khẩu phần, dinh dưỡng, nguồn ghi (xác nhận theo thực đơn hoặc câu nhật ký)", "NHAT_KY"],
      ["feedback", "Giữ, đổi, bỏ, đã ăn, ghi nhật ký kèm phần thưởng; dữ liệu huấn luyện M2 (MF) và M4", "PHAN_HOI"],
      ["events", "Mọi thao tác kèm thời điểm, phục vụ khảo sát", "–"],
      ["overrides", "Chỉnh sửa của quản trị viên: nguyên liệu (dinh dưỡng, giá), món và công thức, chế độ ăn", "NGUYEN_LIEU, MON_AN, CONG_THUC, CHE_DO_AN"],
    ], [0.9, 3.6, 1.8], { size: 21 }),
    P("Thực thể QUY_DOI (quy đổi bát, đĩa, cái ra gam) không cài đặt theo quyết định của nhóm: khẩu phần ghi nhật ký tính theo suất chuẩn của công thức (mục 7.2)."),
    H2("4.4. Luồng xử lý chính"),
    ...FIG(IMG("docs/so-do/6-tuan-tu-lap-thuc-don.png"), "Sơ đồ tuần tự: lập thực đơn", 15.5),
    ...FIG(IMG("docs/so-do/7-hoat-dong-ghi-nhat-ky.png"), "Sơ đồ hoạt động: ghi nhật ký và lập lại các bữa còn lại", 13),
    H2("4.5. Giao diện lập trình (API)"),
    ...TABLE("Các API của ứng dụng", ["Phương thức", "Đường dẫn", "Chức năng"], [
      ["GET", "/api/meta", "Danh sách chế độ ăn, mức vận động, mục tiêu, nguyên liệu, món"],
      ["POST", "/api/auth/guest, register, login, logout", "Phiên khách; đăng ký (giữ dữ liệu đang có), đăng nhập, đăng xuất"],
      ["GET, PUT", "/api/me", "Hồ sơ, đồ có sẵn, món đã bỏ, vai trò"],
      ["POST", "/api/parse", "M1: phân tích câu tiếng Việt, trả thực thể, ý định và hồ sơ đã gộp"],
      ["POST", "/api/plan", "Tính TDEE, lấy điểm sở thích (M2/M4), lập thực đơn ngày hoặc 7 ngày (M3), lưu theo ngày, danh sách đi chợ"],
      ["POST", "/api/plans", "Đọc thực đơn đã lưu của các ngày"],
      ["POST", "/api/act", "Giữ, đổi, bỏ một món; đánh dấu đã ăn hoặc hoàn tác một bữa"],
      ["POST", "/api/log", "Ghi nhật ký bằng câu; món chưa chắc trả về danh sách món gần nhất"],
      ["POST", "/api/choose", "Ghi món người dùng chọn trong danh sách gần nhất"],
      ["POST", "/api/restore", "Khôi phục món đã bỏ"],
      ["POST", "/api/shopping", "Danh sách đi chợ cho một hay nhiều ngày, trừ đồ có sẵn, kèm giá"],
      ["GET", "/api/history", "Tổng kết 30 ngày: năng lượng, macro đã ăn, chi phí, món đã ghi"],
      ["GET, PUT, DELETE", "/api/admin/…", "Quản trị: người dùng, nguyên liệu, món – công thức, chế độ ăn, kiểm tra dữ liệu, mô hình"],
      ["GET", "/api/export.csv", "Dữ liệu khảo sát (quản trị viên)"],
    ], [1, 1.9, 3.5]),
    P("Mỗi trình duyệt nhận một phiên khách ngay lần đầu, nên người dùng thử không phải đăng ký; khi đăng ký, thực đơn và nhật ký đang có được giữ trong tài khoản. Mật khẩu băm bằng PBKDF2-SHA256 (200.000 vòng, muối ngẫu nhiên); sai 5 lần liên tiếp thì khóa 1 phút. Chức năng quản trị dành cho tài khoản có vai trò admin (cấp bằng scripts/tao_quan_tri.py) hoặc truy cập thẳng trên máy chạy ứng dụng; yêu cầu đi qua Cloudflare Tunnel luôn mang header CF-Ray nên không được coi là truy cập cục bộ."),
  ]);
}

function ch5() {
  const sd = TK.sample_day;
  return chapter("CHƯƠNG 5. CÀI ĐẶT CÁC MÔ-ĐUN", () => [
    P("Hệ thống viết bằng Python 3.11. Phần lõi (TDEE, chế độ ăn, dinh dưỡng món, danh sách đi chợ) chỉ dùng thư viện chuẩn; tối ưu dùng SciPy [10]; học máy dùng scikit-learn [11] và CRFsuite [12]; web dùng FastAPI. Toàn bộ chạy trên CPU."),
    H2("5.1. M1 – Hiểu câu tiếng Việt"),
    P("Câu được tách thành âm tiết và dấu câu (“55kg”, “1m60” giữ nguyên một token). Mỗi token có các đặc trưng: chữ thường, chữ bỏ dấu, dạng chữ – số, tiền tố và hậu tố 2 ký tự, có phải đơn vị hay tên bữa, có thuộc cụm khớp dài nhất trong từ điển tên món (B/I/O), và các đặc trưng tương tự của 2 token trước, 2 token sau, cặp từ liền kề. CRF huấn luyện bằng L-BFGS; c1, c2 chọn trên tập val bằng lưới 3 × 3. Ý định phân loại bằng hồi quy logistic trên TF-IDF n-gram ký tự (2–5)."),
    P("Thực thể được chuẩn hóa thành JSON cho các mô-đun khác: giới tính từ các từ “nữ, mẹ, bà, chị…”; chiều cao “1m6”, “1m60”, “160cm” về 160; mục tiêu “giảm 3 kg”, “siết cân” về giảm cân; “1500 calo” thành calo mục tiêu; chế độ ăn và mức vận động ánh xạ theo từ khóa; số lượng chữ (“một”, “nửa”, “rưỡi”) đổi sang số. Tên món khớp với danh mục bằng so khớp gần đúng trên chuỗi bỏ dấu kèm bảng bí danh (“phở” → phở bò chín, “cơm” → cơm trắng). Món ngoài danh mục được ước lượng theo bảng món ăn 1.024 món của Viện Dinh dưỡng; không tìm được thì báo cho người dùng."),
    H2("5.2. M2 – Gợi ý món"),
    P("Trên Food.com, mỗi món biểu diễn bằng TF-IDF của nguyên liệu và thẻ (5.854 đặc trưng). ALS cài đặt bằng NumPy theo công thức nghiệm đóng ở mục 2.3. Đánh giá xếp hạng toàn bộ 37.851 món (không lấy mẫu âm), bỏ món người dùng đã tương tác."),
    P("Với món Việt, mỗi món có vector 25 chiều: nhóm món (11 chiều), nguồn đạm (thịt đỏ, thịt, thủy sản, trứng, sữa, đậu đỗ), cờ đồ chế biến sẵn và đồ ngọt, tỉ lệ năng lượng từ đạm, béo, tinh bột và năng lượng một suất. Điểm content-based của một món là cosine với trung bình các món đã giữ trừ cosine với trung bình các món đã đổi hoặc bỏ. Khi có ít nhất 3 người dùng, mỗi người có từ 2 món đã giữ, đã ăn hoặc ghi nhật ký, ứng dụng huấn luyện ALS (8 nhân tố) trên ma trận người dùng × món của chính ứng dụng và trộn với content-based theo a = n_u/(n_u + 5), cùng cách với mô hình hybrid đánh giá trên Food.com; mô hình tự huấn luyện lại sau mỗi 5 phản hồi mới (vài mili giây với 100 món). Điểm M2 sau đó trộn với LinUCB (M4) theo trọng số n/(n + 10), n là số phản hồi; món vừa bị đổi nhận điểm 0 để không bị gợi ý lại ngay. Điểm đưa vào MILP như hệ số s_j."),
    H2("5.3. M3 – Lập thực đơn"),
    P("Bộ giải là HiGHS qua scipy.optimize.milp; mỗi lần giải giới hạn 2 giây và dừng khi lời giải cách cận dưới không quá 2%. Thử trên 40 hồ sơ, giảm từ 10 giây và 0,1% xuống 2 giây và 2% không làm giảm tỉ lệ thực đơn đạt mục tiêu nhưng rút thời gian giải trung bình khoảng một nửa. Đề cương chọn OR-Tools; khi cài đặt, máy phát triển có chính sách Application Control của Windows chặn thư viện động của OR-Tools, nên nhóm đổi sang HiGHS – một bộ giải MILP mã nguồn mở khác. Mô hình toán giữ nguyên."),
    P("Cấu trúc bữa Việt được mã hóa thành ràng buộc tuyến tính trên các biến y của từng nhóm món (bảng 5.1). Với chế độ ăn loại ngũ cốc và khoai củ (keto, paleo), không còn món nền tinh bột nên bữa chính gồm 1–2 món mặn và 1–2 món rau hoặc canh."),
    ...TABLE("Ràng buộc cấu trúc bữa (T = số món tinh bột ăn kèm được chọn trong bữa, 0 hoặc 1)", ["Bữa", "Ràng buộc"], [
      ["Bữa chính (sáng, trưa, tối)", "Đúng 1 món nền: tinh bột ăn kèm, món nước, món sáng hoặc món chính một đĩa; tối đa 1 đồ uống"],
      ["Trưa, tối", "T ≤ số món mặn ≤ 2T; số món rau ≤ T; số canh ≤ 1; số món rau + canh ≥ T (cơm phải có món mặn và rau/canh; phở ăn riêng)"],
      ["Sáng", "Số món mặn ≤ T (bánh mỳ không có thể kèm trứng)"],
      ["Bữa phụ", "Đúng 1 món: trái cây, tráng miệng, đồ uống hoặc ăn vặt"],
      ["Cả ngày", "Mỗi món tối đa 1 lần (cơm, bún 2 lần); món đã có ở bữa giữ nguyên không chọn lại"],
      ["Cả tuần", "Mỗi món tối đa 2 lần; số bữa có nhóm bị giới hạn (ví dụ thịt đỏ) không vượt hạn mức của chế độ ăn"],
    ], [1.3, 4]),
    P("Nếu bài toán vô nghiệm (ví dụ thuần chay kèm nhiều món kiêng làm hết món), ràng buộc được nới theo thứ tự: tăng hạn mức lặp món trong tuần lên 3 lần, bỏ giới hạn nhóm theo tuần, bỏ cấu trúc bữa; thực đơn trả về kèm cờ “đã nới ràng buộc”. Trọng số trong hàm mục tiêu: kcal 4, mỗi macro 1, phạt bữa 2, sở thích 0,03, đồ có sẵn 0,01 trên 100 g; thêm nhiễu ngẫu nhiên nhỏ vào điểm sở thích để mỗi lần bấm “lập thực đơn” ra kết quả khác nhau. Sau khi giải, gam được làm tròn (1 g với nguyên liệu dưới 20 g, 5 g với nguyên liệu khác) cho dễ cân."),
    P("**Thực đơn tuần** giải lần lượt từng ngày, mang theo số lần đã dùng mỗi món, số bữa đã dùng mỗi nhóm bị giới hạn và lượng đồ có sẵn còn lại. **Ghi nhật ký**: bữa người dùng ghi được thay bằng món đã ăn (khẩu phần theo số lượng và đơn vị), các bữa trước đó giữ nguyên, phần calo và macro còn lại chia cho các bữa sau theo tỉ lệ ban đầu rồi giải lại. Món khớp chắc chắn với danh mục (độ giống từ 0,75) được ghi ngay; món chưa chắc thì hệ thống đưa 3 món gần nhất trong danh mục và 3 món gần nhất trong bảng 1.024 món của Viện Dinh dưỡng để người dùng chọn, đúng sơ đồ hoạt động ở hình 4.6. Câu có “ăn thêm” thì giữ các món của bữa đó và đánh dấu đã ăn. Ăn đúng thực đơn thì bấm “Đã ăn” ở bữa đó; “Hoàn tác” bỏ đánh dấu, món ghi bằng nhật ký bị xóa và bữa được lập lại. **Đổi món** giữ nguyên các bữa khác và giải lại riêng bữa có món bị đổi, cấm chọn lại món đó; với thực đơn tuần, các ngày khác trong tuần được tính vào giới hạn 2 lần mỗi món."),
    P("**Giữ, bỏ món:** món người dùng bấm “Giữ” được cố định (y = 1, gam bằng gam lúc giữ) khi giải lại bữa. Món bị “Bỏ” vào danh sách cấm của người dùng cho mọi lần lập sau, khôi phục được. Lập lại thực đơn cho một ngày đã có bữa ăn rồi thì các bữa đã ăn được giữ cố định."),
    P("**Món kiêng, dị ứng** là ràng buộc cứng, không bao giờ được nới. Mỗi từ người dùng gõ được quy về nhóm nguyên liệu, gồm cả nguyên liệu không mang tên đó: đậu nành gồm đậu phụ, xì dầu, dầu đậu tương; gluten gồm bánh mỳ, bột mì, mỳ sợi, xì dầu; hải sản gồm nước mắm, mắm tôm. Chữ không dấu vẫn nhận; từ không dấu có nhiều nghĩa thì loại mọi nghĩa. Nguyên tắc là thà loại thừa còn hơn bỏ sót: gặp từ không hiểu, hệ thống dừng và yêu cầu sửa chứ không lập thực đơn. Nếu câu có nhắc dị ứng mà M1 trích thiếu, món nhận ra được sẽ tự thêm vào hồ sơ. Giao diện cho thấy mỗi từ được hiểu thế nào và loại bao nhiêu món."),
    P("**Đồ có sẵn có hạn dùng:** đồ sắp hết hạn có hệ số thưởng h_i lớn hơn (×4 nếu còn tối đa 1 ngày, ×2,5 nếu tối đa 3 ngày, ×1,5 nếu tối đa 7 ngày); đồ đã quá hạn bị bỏ qua và người dùng được báo."),
    P("**Ngân sách:** mỗi nguyên liệu có giá bán lẻ ước lượng (đồng/kg, file data/gia_nguyen_lieu.csv, quản trị viên sửa được). Chi phí ngày bằng Σ giá × gam trừ Σ giá × lượng lấy từ đồ có sẵn (dùng lại biến u_i). Ràng buộc: chi phí ≤ ngân sách − phần đã chi cho các bữa cố định + s_B, s_B ≥ 0, phạt 10·s_B/B trong hàm mục tiêu (vượt 10% ngân sách bị phạt bằng lệch 25% calo), nên chỉ vượt ngân sách khi không còn thực đơn đủ chất. Trong một lần thử với hồ sơ nữ 22 tuổi giảm cân, thực đơn không giới hạn tốn khoảng 99.000 đồng/ngày; với ngân sách 50.000 và 30.000 đồng, MILP chuyển sang trứng, đậu phụ, rau rẻ và vẫn đạt mục tiêu dinh dưỡng với chi phí khoảng 49.800 và 29.800 đồng. M1 đọc ngân sách từ câu như “70k một ngày”, “1 triệu một tuần”, “30k mỗi bữa”."),
    P(`Ví dụ, hồ sơ ${sd.profile} có mục tiêu ${int(sd.targets.energy_kcal)} kcal, ${int(sd.targets.protein_g)} g đạm, ${int(sd.targets.fat_g)} g béo, ${int(sd.targets.carb_g)} g tinh bột. Thực đơn MILP lập ra đạt ${int(sd.totals.energy_kcal)} kcal, ${int(sd.totals.protein_g)} g đạm, ${int(sd.totals.fat_g)} g béo, ${int(sd.totals.carb_g)} g tinh bột (bảng 5.2).`),
    ...TABLE("Thực đơn mẫu một ngày do MILP lập", ["Bữa", "Món", "Nguyên liệu và định lượng", "kcal"],
      sd.meals.flatMap(m => m.items.map((it, i) => [i === 0 ? `${m.meal} (${m.target} kcal)` : "", it.name, it.grams, it.kcal])),
      [1.3, 1.5, 4, 0.6], { size: 21, align: ["l", "l", "l", "r"] }),
    H2("5.4. M4 – Học từ phản hồi"),
    P("Vector ngữ cảnh φ(món, bữa) gồm vector 25 chiều của món, tích ngoài giữa loại bữa (4 chiều) và 4 đặc trưng dinh dưỡng của món (cùng món có thể hợp bữa sáng nhưng không hợp bữa tối), và hệ số chặn: tổng cộng 42 chiều. LinUCB lưu A⁻¹ và b, cập nhật A⁻¹ bằng công thức Sherman–Morrison nên mỗi phản hồi chỉ tốn O(d²). Trạng thái được lưu theo từng người dùng trong SQLite. Bấm “Giữ” hoặc “Đã ăn” (với món do hệ thống gợi ý) gửi phần thưởng 1, ghi nhật ký một món trong danh mục cũng tính là 1; bấm “Đổi” hoặc “Bỏ” gửi phần thưởng 0. Mọi phản hồi lưu trong bảng feedback, dùng lại để huấn luyện MF (mục 5.2)."),
    H2("5.5. Ứng dụng web"),
    P("Giao diện người dùng là một trang HTML dùng JavaScript thuần với hai mục Thực đơn và Lịch sử. Mục Thực đơn gồm: ô nhập nhu cầu bằng lời (bấm “Phân tích câu” để điền tự động biểu mẫu và hiện các thực thể nhận ra); biểu mẫu hồ sơ với 10 chế độ ăn, 2–6 bữa, món kiêng, calo mục tiêu và ngân sách mỗi ngày (tùy chọn); thực phẩm có sẵn kèm hạn dùng; danh sách món đã bỏ; thực đơn một ngày hoặc 7 ngày (chọn ngày bằng thẻ) với gam từng nguyên liệu, calo và macro từng món, nút Giữ/Đổi/Bỏ cho từng món và Đã ăn/Hoàn tác cho từng bữa; thẻ tổng kết ngày có hai thanh tiến độ (theo thực đơn và phần đã ăn) và chi phí ước tính; ô ghi nhật ký; danh sách đi chợ có giá và tổng tiền. Mục Lịch sử liệt kê 30 ngày gần nhất: năng lượng và macro đã ăn so với mục tiêu, số bữa đã ăn, chi phí, các món đã ghi. Thực đơn lưu trên máy chủ nên tải lại trang hay đăng nhập ở máy khác vẫn thấy. Ứng dụng luôn hiển thị lưu ý: thực đơn chỉ mang tính tham khảo, không thay thế tư vấn của chuyên gia dinh dưỡng."),
    ...FIG(IMG("docs/anh/giao-dien-thuc-don-ngay.jpg"), "Giao diện: phân tích câu (có ngân sách), hồ sơ, tổng kết ngày và thực đơn; bữa sáng đã bấm “Đã ăn”, món cơm trắng đã bấm “Giữ”", 15.5),
    ...FIG(IMG("docs/anh/giao-dien-ghi-nhat-ky.jpg"), "Ghi “trưa nay ăn 1 bát bún chả và 1 đĩa cơm rang dưa bò”: bún chả được ghi ngay; cơm rang dưa bò chưa chắc nên hệ thống đưa các món gần nhất trong danh mục và bảng của Viện Dinh dưỡng để chọn; bữa tối được lập lại", 15.5),
    ...FIG(IMG("docs/anh/giao-dien-lich-su.jpg"), "Mục Lịch sử: năng lượng đã ăn so với mục tiêu từng ngày, các món đã ghi và nguồn ghi", 15.5),
    P("Trang quản trị (/admin) có sáu mục: tổng quan (số người dùng, số sự kiện, tải CSV khảo sát, cấp quyền quản trị); nguyên liệu (sửa dinh dưỡng và giá, thêm nguyên liệu mới); món và công thức (sửa tên, nhóm, bữa phù hợp, từng dòng nguyên liệu với gam mặc định, min, max; thêm hoặc ẩn món); chế độ ăn (nhóm loại trừ, tỉ lệ năng lượng, trần tinh bột, giới hạn số bữa mỗi tuần); kiểm tra dữ liệu (công thức, khoảng gam, năng lượng khẩu phần, trùng tên, dinh dưỡng âm, lệch hệ số Atwater, thiếu giá, số món của từng chế độ ăn cho từng bữa); mô hình (kết quả đánh giá M1–M4; huấn luyện lại CRF trên data/nlp và chỉ thay mô hình đang chạy khi không kém hơn; huấn luyện lại và đánh giá MF trong ứng dụng). Chỉnh sửa có hiệu lực ngay, không phải khởi động lại máy chủ. Mô hình CRF chạy trong ứng dụng học trên train + val nên đạt F1 thực thể 0,932 trên tập test, cao hơn số liệu ở chương 6 (ở đó CRF chỉ học trên train để so sánh công bằng với PhoBERT)."),
    ...FIG(IMG("docs/anh/quan-tri-cong-thuc.jpg"), "Trang quản trị: sửa công thức món bún chả (nguyên liệu, gam mặc định, min, max)", 15.5),
    ...FIG(IMG("docs/anh/quan-tri-mo-hinh.jpg"), "Trang quản trị: kết quả đánh giá các mô hình, huấn luyện lại CRF và MF", 15.5),
    H2("5.6. Kiểm thử"),
    P("Kiểm thử tự động gồm 6 tệp, 72 ca: test_tdee.py (11 ca: BMR, TDEE, ngưỡng tối thiểu, chế độ ăn keto, chia bữa); test_shopping_diets.py (6 ca: gộp nguyên liệu, trừ đồ có sẵn, nhóm thực phẩm, chế độ ăn); test_data.py (5 ca: mọi món có công thức, mã nguyên liệu hợp lệ và không bị gắn cờ, calo một suất hợp lý, lệch không quá 20% so với Viện Dinh dưỡng, cờ chay/thủy sản khớp nguyên liệu); test_modules.py (9 ca: MILP đạt ±5% calo với 2–6 bữa, tôn trọng chế độ ăn và món kiêng, giữ bữa đã ăn, giới hạn tuần, dùng đồ có sẵn; M1 trích đúng hồ sơ và nhật ký; LinUCB học được món tốt nhất; lưu – nạp trạng thái sở thích); test_nlp_metrics.py (6 ca: bộ chấm F1); test_app.py (35 ca: lọc dị ứng theo nhóm, dừng khi gặp từ lạ; đăng ký, đăng nhập, mật khẩu được băm, nhận lại dữ liệu của mã cũ; thực đơn lưu và nạp lại; món đã giữ còn nguyên sau khi đổi món khác; món đã bỏ không xuất hiện trong thực đơn tuần; đã ăn và hoàn tác; lập lại ngày giữ bữa đã ăn; ghi nhật ký và lập lại bữa sau; món lạ đưa danh sách gần nhất; “ăn thêm”; lịch sử; ngân sách làm giảm chi phí mà vẫn đạt mục tiêu; đọc ngân sách từ câu; đồ quá hạn bị bỏ qua; giá trong danh sách đi chợ; MF huấn luyện khi đủ người dùng; phản hồi đồng thời không bị mất; quản trị sửa giá, thêm nguyên liệu và món, từ chối công thức sai, sửa quy tắc chế độ ăn, dữ liệu gốc không có lỗi, xuất CSV; phân quyền API). Cả 72 ca đều đạt."),
    H2("5.7. Đối chiếu với sơ đồ phân rã chức năng"),
    ...TABLE("Cài đặt của từng chức năng trong sơ đồ phân rã (hình 4.2)", ["Chức năng", "Cài đặt"], [
      ["1.1 Đăng ký, đăng nhập", "Tài khoản tên đăng nhập + mật khẩu; dùng thử không cần đăng ký (phiên khách), đăng ký giữ nguyên dữ liệu"],
      ["1.2 Nhập hồ sơ cá nhân", "Biểu mẫu hoặc câu tiếng Việt (M1); lưu trên máy chủ"],
      ["1.3 Chế độ ăn, món kiêng, ngân sách", "10 chế độ ăn; món kiêng, dị ứng theo nhóm hoặc tên nguyên liệu, dừng khi không hiểu; ngân sách là ràng buộc mềm trong MILP"],
      ["1.4 Số bữa mỗi ngày (2–6)", "Chia calo theo bảng tỉ lệ bữa"],
      ["1.5 BMR, TDEE và macro", "Mifflin–St Jeor, hệ số vận động, macro theo mục tiêu và chế độ ăn"],
      ["2.1 Phân tích yêu cầu (M1)", "CRF trong ứng dụng; PhoBERT để so sánh"],
      ["2.2 Chấm điểm món (M2)", "Content-based trộn MF huấn luyện trên phản hồi trong ứng dụng"],
      ["2.3 Tối ưu chọn món và gam (M3)", "MILP (HiGHS) với ràng buộc cấu trúc bữa, chế độ ăn, ngân sách, món giữ, món bỏ"],
      ["2.4, 2.5 Thực đơn ngày, tuần", "Một ngày hoặc 7 ngày, lưu theo từng ngày"],
      ["3.1 Khai báo thực phẩm có sẵn", "Nguyên liệu, số gam, hạn dùng"],
      ["3.2 Ưu tiên dùng thực phẩm có sẵn", "Thưởng trong hàm mục tiêu, lớn hơn với đồ sắp hết hạn"],
      ["3.3 Danh sách đi chợ theo ngày, tuần", "Trừ đồ có sẵn và món đã ăn; có giá và tổng tiền"],
      ["4.1 Ghi nhật ký bằng câu", "M1 trích món, số lượng, đơn vị, bữa; chọn món gần nhất khi chưa chắc"],
      ["4.2 Quy đổi khẩu phần ra gam", "Suất chuẩn của công thức × số lượng, hoặc theo gam nếu người dùng ghi gam"],
      ["4.3 Tính lại các bữa còn lại", "MILP với các bữa đã ăn cố định"],
      ["4.4 Lịch sử, tổng kết ngày", "Thẻ tổng kết ngày; mục Lịch sử 30 ngày"],
      ["5.1 Giữ, đổi, bỏ món", "Nút Giữ, Đổi, Bỏ cho từng món; Đã ăn, Hoàn tác cho từng bữa"],
      ["5.2 Gợi ý món thay thế", "Giải lại bữa, cấm món bị đổi, giữ nguyên món đã giữ"],
      ["5.3 Cập nhật sở thích (M4)", "LinUCB riêng cho từng người dùng"],
      ["6.1 Nguyên liệu và dinh dưỡng", "Trang quản trị: sửa, thêm, khôi phục; kèm giá"],
      ["6.2 Món và công thức", "Trang quản trị: sửa công thức, thêm, ẩn món"],
      ["6.3 Chế độ ăn và quy tắc", "Trang quản trị: nhóm loại trừ, tỉ lệ năng lượng, giới hạn tuần"],
      ["6.4 Bảng quy đổi khẩu phần", "Không làm (nhóm quyết định); dùng suất chuẩn như 4.2"],
      ["6.5 Kiểm tra chất lượng dữ liệu", "Trang quản trị và test_data.py"],
      ["7.1 Huấn luyện M1, M2", "Script thực nghiệm; nút huấn luyện lại CRF và MF trên trang quản trị"],
      ["7.2 Đánh giá, so sánh baseline", "Chương 6; bảng kết quả trên trang quản trị"],
      ["7.3 Triển khai, cập nhật mô hình", "Dockerfile; mô hình mới thay mô hình đang chạy không cần khởi động lại"],
    ], [2, 4], { size: 21 }),
  ]);
}

function ch7() {
  return chapter("CHƯƠNG 7. KẾT LUẬN", () => [
    H2("7.1. Kết quả đạt được"),
    ...ch6.conclusions(),
    H2("7.2. Hạn chế"),
    M1P ? B(`**PhoBERT chạy chậm trên CPU:** máy phát triển không có GPU và Windows chặn thư viện PyTorch, nên PhoBERT được huấn luyện trong Ubuntu (WSL) bằng CPU, mất ${num(M1P.ner_train_seconds / 60, 0)} phút cho phần thực thể; bản demo dùng CRF vì nhanh và không cần PyTorch. Phương pháp so sánh LLM few-shot trong đề cương chưa thực hiện vì cần khóa API trả phí.`)
      : B("**PhoBERT chưa có kết quả:** máy phát triển chặn thư viện PyTorch, nên PhoBERT chỉ có script và notebook sẵn sàng chạy; bản demo dùng CRF. Phương pháp so sánh LLM few-shot trong đề cương chưa thực hiện vì cần khóa API trả phí."),
    B("**Bộ câu phần lớn sinh theo mẫu:** 1.200/1.401 câu sinh từ mẫu; F1 trên câu viết tay mới phản ánh đúng năng lực với câu thật, và cỡ mẫu 101 câu còn nhỏ. Thực thể VAN_DONG (mô tả vận động dài, đa dạng) và NGAN_SACH (ít mẫu) có F1 thấp."),
    B("**M2 trên món Việt chưa đánh giá được bằng dữ liệu thật:** collaborative filtering chỉ đánh giá trên Food.com. MF trong ứng dụng đã cài đặt nhưng chỉ huấn luyện và đánh giá được khi có đủ người dùng thật (trang quản trị có đánh giá leave-one-out khi đủ dữ liệu); trước đó hệ thống dựa vào content-based và bandit. Two-Tower trong đề cương chưa cài đặt."),
    B("**M4 đánh giá trên người dùng mô phỏng** với mô hình sở thích tuyến tính, đúng với giả định của LinUCB nên kết quả có phần thuận lợi cho LinUCB."),
    B("**Công thức món do nhóm soạn,** mới đối chiếu calo với bảng món ăn của Viện Dinh dưỡng cho 41 món; tỉ lệ đạm/béo/tinh bột của một số món nước khác số liệu của Viện vì công thức không tính nước dùng."),
    B("**Chế độ keto khó đạt với món Việt:** món Việt nhiều đạm nạc, ít món giàu béo, nên thực đơn keto thường thừa đạm, thiếu béo (chương 6)."),
    B("**Giá nguyên liệu là ước lượng:** bảng giá bán lẻ 113 nguyên liệu do nhóm ước lượng theo giá chợ ở Hà Nội, chưa theo mùa và vùng; quản trị viên sửa được trên trang quản trị. Chi phí tính theo phần ăn được, chưa tính phần bỏ đi khi sơ chế."),
    B("**Khẩu phần ghi nhật ký tính theo suất chuẩn:** “1 bát”, “1 đĩa” đều được hiểu là một suất của công thức; nhóm quyết định không làm bảng quy đổi bát, đĩa, cái, miếng ra gam. Người dùng muốn chính xác hơn có thể ghi số gam."),
    B("**Lọc dị ứng dựa trên công thức trong danh mục:** không biết được nhiễm chéo khi chế biến hay thành phần ẩn của đồ mua sẵn (giò, patê, nước chấm). Người dị ứng nặng vẫn phải tự kiểm tra; ứng dụng hiển thị lưu ý này."),
    B("**Tài khoản ở mức cơ bản:** chưa có khôi phục mật khẩu hay xác thực email; mã hóa đường truyền dựa vào HTTPS của Cloudflare Tunnel hoặc nơi triển khai."),
    B("**Chưa khảo sát người dùng và chưa triển khai công khai:** phiếu khảo sát ở phụ lục B; hướng dẫn triển khai lên Hugging Face Spaces hoặc Render ở docs/trien-khai.md."),
    H2("7.3. Hướng phát triển"),
    B("Xuất PhoBERT sang ONNX để chạy nhanh trên CPU, có thể kết hợp với CRF (CRF cho câu khuôn mẫu, PhoBERT cho câu tự nhiên); bổ sung câu thật từ nhật ký người dùng (đã lưu trong bảng events) để huấn luyện lại."),
    B("Cập nhật giá nguyên liệu theo mùa từ nguồn công khai; bổ sung món giàu béo tốt (cá béo, lạc, vừng, bơ) để hỗ trợ keto."),
    B("Khi có đủ dữ liệu tương tác thật, huấn luyện MF/Two-Tower cho món Việt và đánh giá A/B giữa các chiến lược gợi ý."),
    B("Mở rộng danh mục món theo vùng miền dựa trên bảng món ăn 1.024 món của Viện Dinh dưỡng."),
  ]);
}

const REFS = [
  "Mifflin, M. D., St Jeor, S. T., Hill, L. A., Scott, B. J., Daugherty, S. A., & Koh, Y. O. (1990). A new predictive equation for resting energy expenditure in healthy individuals. The American Journal of Clinical Nutrition, 51(2), 241–247. https://doi.org/10.1093/ajcn/51.2.241",
  "Bộ Y tế – Viện Dinh dưỡng (2007). Bảng thành phần thực phẩm Việt Nam. Hà Nội: NXB Y học.",
  "Nguyen, D. Q., & Nguyen, A. T. (2020). PhoBERT: Pre-trained language models for Vietnamese. In Findings of the Association for Computational Linguistics: EMNLP 2020 (pp. 1037–1042). https://doi.org/10.18653/v1/2020.findings-emnlp.92",
  "Koren, Y., Bell, R., & Volinsky, C. (2009). Matrix factorization techniques for recommender systems. Computer, 42(8), 30–37. https://doi.org/10.1109/MC.2009.263",
  "Li, L., Chu, W., Langford, J., & Schapire, R. E. (2010). A contextual-bandit approach to personalized news article recommendation. In Proceedings of the 19th International Conference on World Wide Web (pp. 661–670). https://doi.org/10.1145/1772690.1772758",
  "Lafferty, J., McCallum, A., & Pereira, F. (2001). Conditional random fields: Probabilistic models for segmenting and labeling sequence data. In Proceedings of the 18th International Conference on Machine Learning (pp. 282–289).",
  "Hu, Y., Koren, Y., & Volinsky, C. (2008). Collaborative filtering for implicit feedback datasets. In Proceedings of the 8th IEEE International Conference on Data Mining (pp. 263–272). https://doi.org/10.1109/ICDM.2008.22",
  "Huangfu, Q., & Hall, J. A. J. (2018). Parallelizing the dual revised simplex method. Mathematical Programming Computation, 10(1), 119–142. https://doi.org/10.1007/s12532-017-0130-5",
  "Majumder, B. P., Li, S., Ni, J., & McAuley, J. (2019). Generating personalized recipes from historical user preferences. In Proceedings of EMNLP-IJCNLP 2019 (pp. 5976–5982). https://doi.org/10.18653/v1/D19-1613",
  "Virtanen, P., Gommers, R., Oliphant, T. E., et al. (2020). SciPy 1.0: Fundamental algorithms for scientific computing in Python. Nature Methods, 17, 261–272. https://doi.org/10.1038/s41592-019-0686-2",
  "Pedregosa, F., Varoquaux, G., Gramfort, A., et al. (2011). Scikit-learn: Machine learning in Python. Journal of Machine Learning Research, 12, 2825–2830.",
  "Okazaki, N. (2007). CRFsuite: A fast implementation of Conditional Random Fields (CRFs). http://www.chokkan.org/software/crfsuite/",
  "Ramshaw, L. A., & Marcus, M. P. (1995). Text chunking using transformation-based learning. In Proceedings of the Third Workshop on Very Large Corpora (pp. 82–94).",
  "Viện Dinh dưỡng. Tra cứu giá trị dinh dưỡng thực phẩm; Tra cứu giá trị dinh dưỡng món ăn. https://viendinhduong.vn (truy cập 06/11 và 19/11/2026)",
  "U.S. Department of Agriculture, Agricultural Research Service. FoodData Central. https://fdc.nal.usda.gov (truy cập 30/10/2026)",
  "Eat This Much. https://www.eatthismuch.com (truy cập 06/11/2026)",
  "MyFitnessPal. Premium+. https://www.myfitnesspal.com/premium-plus (truy cập 06/11/2026)",
];

function refs() {
  return [...H1plain("TÀI LIỆU THAM KHẢO"),
    ...REFS.map((r, i) => new (require("docx").Paragraph)({ indent: { left: 567, hanging: 567 }, spacing: { after: 100 },
      children: H.runs(`[${i + 1}] ${r}`) }))];
}

function appendix() {
  const out = [...H1plain("PHỤ LỤC A. HƯỚNG DẪN CÀI ĐẶT VÀ CHẠY")];
  out.push(P("Cần Python 3.11. Tại thư mục gốc của repo:", { noIndent: true }));
  ["python -m venv .venv", ".venv\\Scripts\\activate   (Linux/macOS: source .venv/bin/activate)", "pip install -r requirements.txt",
    "uvicorn app.main:app --port 8000   rồi mở http://localhost:8000",
    "Trang quản trị: http://localhost:8000/admin (trên máy chạy ứng dụng không cần đăng nhập). Cấp quyền quản trị cho tài khoản đã đăng ký: python scripts/tao_quan_tri.py <tên đăng nhập>"].forEach(s => out.push(B(s)));
  out.push(P("Chạy lại thực nghiệm: scripts/gen_nlp_data.py, m1_train_eval.py, m2_foodcom.py (cần tải dữ liệu Food.com từ Kaggle), m3_eval.py, m4_simulate.py; kết quả ghi vào thư mục results/. Vẽ lại biểu đồ: scripts/ve_bieu_do.py. Tạo lại báo cáo này: node tai-lieu/nguon/bao_cao_cuoi.js. PhoBERT: chạy scripts/m1_phobert.py ở môi trường có PyTorch (trên Windows bị chặn thư viện thì chạy trong WSL, CPU mất khoảng 45 phút), hoặc mở notebooks/m1_phobert_colab.ipynb trên Google Colab với GPU T4; kết quả ghi vào results/m1_phobert.json.", { noIndent: true }));
  out.push(...H1plain("PHỤ LỤC B. PHIẾU KHẢO SÁT NGƯỜI DÙNG"));
  out.push(P("Khảo sát 15–20 người dùng thử ở tuần 5. Mỗi người dùng thử ít nhất 3 việc: (1) nhập nhu cầu bằng một câu và lập thực đơn hôm nay; (2) bấm “Đã ăn” một bữa và ghi nhật ký một bữa ăn khác thực đơn; (3) đổi hoặc bỏ một món không thích, lập thực đơn 7 ngày và xem danh sách đi chợ. Sau đó trả lời phiếu (thang 1 = hoàn toàn không đồng ý, 5 = hoàn toàn đồng ý). Ngưỡng mong đợi trong đề cương: điểm trung bình mức hài lòng và độ dễ dùng ≥ 4/5.", { noIndent: true }));
  H.counters.chapter = "B";
  H.counters.tab = 0;
  out.push(...TABLE("Câu hỏi khảo sát", ["#", "Câu hỏi", "Thang"], [
    ["1", "Hệ thống hiểu đúng thông tin tôi nhập bằng câu tiếng Việt", "1–5"],
    ["2", "Các món trong thực đơn là món tôi thực sự muốn ăn", "1–5"],
    ["3", "Định lượng (gam) từng nguyên liệu rõ ràng, dễ làm theo", "1–5"],
    ["4", "Thực đơn phù hợp với chế độ ăn và món kiêng tôi đã chọn", "1–5"],
    ["5", "Ghi nhật ký và điều chỉnh các bữa còn lại hoạt động như tôi mong đợi", "1–5"],
    ["6", "Sau khi đổi vài món, gợi ý mới hợp khẩu vị hơn", "1–5"],
    ["7", "Danh sách đi chợ hữu ích, đã trừ đúng đồ có sẵn", "1–5"],
    ["8", "Giao diện dễ dùng, tôi không cần hướng dẫn", "1–5"],
    ["9", "Tốc độ phản hồi chấp nhận được", "1–5"],
    ["10", "Nhìn chung tôi hài lòng và sẽ giới thiệu cho người khác", "1–5"],
    ["11", "Chức năng nào bạn thấy hữu ích nhất? Chức năng nào cần sửa?", "Tự luận"],
    ["12", "Có câu nào hệ thống hiểu sai không? Ghi lại nguyên văn", "Tự luận"],
  ], [0.4, 5, 0.9]));
  out.push(P("Câu 12 giúp bổ sung câu thật vào bộ dữ liệu M1. Kết quả khảo sát tổng hợp theo trung bình và độ lệch chuẩn từng câu; các câu tự luận được nhóm theo chủ đề.", { noIndent: true }));
  return out;
}

function body() {
  return [...ch3(), ...ch4(), ...ch5(), ...ch6.chapter6(), ...ch7(), ...refs(), ...appendix()];
}

module.exports = { body };
