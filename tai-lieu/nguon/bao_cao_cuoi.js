// Báo cáo cuối kỳ. Chạy từ thư mục gốc repo:  node tai-lieu/nguon/bao_cao_cuoi.js
// (cần gói npm "docx"; số liệu đọc từ results/*.json nên chạy lại sau mỗi lần chạy thực nghiệm)
const fs = require("fs");
const path = require("path");
const { Document, Packer, Paragraph, TextRun, AlignmentType, Footer, PageNumber, Header } = require("docx");
const H = require("./docx_helpers");
const { P, PC, B, EQ, H1, H1plain, H2, H3, FIG, TABLE, TOC, resetChapterCounters } = H;

const ROOT = path.resolve(__dirname, "..", "..");
const R = (f) => { const p = path.join(ROOT, "results", f); return fs.existsSync(p) ? JSON.parse(fs.readFileSync(p, "utf8")) : null; };
const IMG = (f) => path.join(ROOT, f);
const num = (x, d = 1) => (x === null || x === undefined) ? "–" : Number(x).toFixed(d).replace(".", ",");
const pct = (x, d = 1) => num(100 * x, d) + "%";
const int = (x) => Math.round(x).toLocaleString("en-US").replace(/,/g, ".");

const TK = R("thong_ke.json"), M1 = R("m1_nlu.json"), M1P = R("m1_phobert.json"), M2 = R("m2_foodcom.json"),
  M3 = R("m3_planner.json"), M4 = R("m4_bandit.json");
const OUT = process.env.OUT_DOCX || path.join(ROOT, "tai-lieu", "Bao-cao-cuoi-ky.docx");

function chapter(title, body) {
  resetChapterCounters();
  const head = H1(title);            // tăng số chương trước khi dựng bảng/hình để đánh số đúng
  return [...head, ...(typeof body === "function" ? body() : body).flat()];
}

// ------------------------------------------------------------------ Bìa
const cover = [
  PC("BỘ GIÁO DỤC VÀ ĐÀO TẠO", { run: { bold: false } }),
  PC("TRƯỜNG ĐẠI HỌC XÂY DỰNG HÀ NỘI", { run: { bold: true } }),
  PC("KHOA CÔNG NGHỆ THÔNG TIN", { run: { bold: true }, spacing: { after: 1400 } }),
  PC("BÁO CÁO ĐỒ ÁN", { run: { bold: true, size: 32 } }),
  PC("MÔN HỌC MÁY NÂNG CAO", { run: { bold: true, size: 32 }, spacing: { after: 600 } }),
  new Paragraph({ style: "Title", children: [new TextRun("HỆ THỐNG GỢI Ý THỰC ĐƠN CÁ NHÂN HÓA")] }),
  new Paragraph({ style: "Title", children: [new TextRun("DỰA TRÊN HỌC MÁY VÀ TỐI ƯU HÓA DINH DƯỠNG")] }),
  PC("A Personalized Meal Planning System Based on Machine Learning and Nutrition Optimization",
    { run: { italics: true }, spacing: { after: 1200 } }),
  new Paragraph({ indent: { left: 2800 }, children: H.runs("Giảng viên hướng dẫn: **Nguyễn Đình Quý**") }),
  new Paragraph({ indent: { left: 2800 }, children: H.runs("Nhóm sinh viên thực hiện:") }),
  ...[1, 2, 3, 4].map(i => new Paragraph({ indent: { left: 3200 }, children: H.runs(`${i}. [Họ và tên] – [MSSV] – [Lớp]`) })),
  PC("Hà Nội, tháng 12 năm 2026", { spacing: { before: 1600 } }),
];

// ------------------------------------------------------------------ Lời mở đầu, mục lục
const preface = [
  new Paragraph({ heading: require("docx").HeadingLevel.HEADING_1, children: [new TextRun("LỜI MỞ ĐẦU")] }),   // trang đầu của phần thân: không ngắt trang thêm
  P("Ăn uống đúng nhu cầu là việc ai cũng muốn nhưng ít người làm được, vì từ một mong muốn như “giảm 5 kg” hay “ăn chay mà vẫn đủ đạm” đến một thực đơn cụ thể còn nhiều bước: tính nhu cầu năng lượng, chia đạm, béo, tinh bột, chọn món hợp khẩu vị, cân từng nguyên liệu và đi chợ. Các ứng dụng như Eat This Much hay MyFitnessPal đã tự động hóa phần lớn các bước này, nhưng dữ liệu và món ăn thiên về Âu Mỹ."),
  P("Đồ án xây dựng một hệ thống làm việc đó cho món Việt. Người dùng nói nhu cầu bằng tiếng Việt, hệ thống tính mục tiêu dinh dưỡng theo 1 trong 10 chế độ ăn, lập thực đơn ngày hoặc tuần với số gam từng nguyên liệu, ưu tiên thực phẩm sẵn có trong nhà, xuất danh sách đi chợ, cho ghi nhật ký để tính lại các bữa còn lại và học dần sở thích qua những lần đổi món. Nguyên tắc thiết kế xuyên suốt là: **học máy quyết định ăn món gì cho hợp người dùng, tối ưu hóa quyết định ăn bao nhiêu cho đủ dinh dưỡng.**"),
  P("Báo cáo gồm 7 chương: tổng quan đề tài; cơ sở lý thuyết; dữ liệu; phân tích thiết kế hệ thống; cài đặt các mô-đun; thực nghiệm và đánh giá; kết luận. Mã nguồn, dữ liệu và kết quả thực nghiệm có tại https://github.com/hungnv-2811/goi-y-thuc-don."),
  P("Nhóm xin cảm ơn thầy Nguyễn Đình Quý đã hướng dẫn và góp ý trong suốt quá trình thực hiện đồ án."),
  ...H1plain("MỤC LỤC"),
  TOC(),
];

// ------------------------------------------------------------------ Chương 1
const ch1 = chapter("CHƯƠNG 1. TỔNG QUAN ĐỀ TÀI", () => [
  H2("1.1. Đặt vấn đề"),
  P("Người dùng thường chỉ biết nhu cầu của mình bằng lời: “mình muốn giảm cân”, “mình ăn chay, đang tập gym”, “trưa nay lỡ ăn một bát phở to”. Họ không biết nhu cầu đó tương ứng bao nhiêu calo, hôm nay nên ăn món gì, mỗi món bao nhiêu gam, và ăn lệch kế hoạch thì các bữa sau phải điều chỉnh thế nào."),
  P("Các giải pháp hiện có chưa đáp ứng cho người Việt. Eat This Much và MyFitnessPal (gói Premium+) tự tạo thực đơn theo calo và chế độ ăn nhưng hướng tới thị trường Mỹ, cơ sở dữ liệu chủ yếu là món Âu Mỹ; MyFitnessPal Premium+ chỉ mở ở một số nước nói tiếng Anh. Công cụ tra cứu của Viện Dinh dưỡng cung cấp giá trị dinh dưỡng của thực phẩm và món ăn Việt nhưng không lập thực đơn. Thực đơn mẫu trên mạng thì cố định, không tính đến khẩu vị, món kiêng hay việc ăn lệch trong ngày."),
  P("Bài toán phù hợp với môn Học máy nâng cao vì kết hợp nhiều kỹ thuật trong một sản phẩm: xử lý ngôn ngữ tiếng Việt (nhận diện thực thể), hệ gợi ý, tối ưu có ràng buộc và học tăng cường dạng contextual bandit."),
  H2("1.2. Mục tiêu"),
  P("Xây dựng ứng dụng web nhận yêu cầu ăn uống bằng tiếng Việt và trả về thực đơn kèm định lượng, với tổng calo lệch không quá ±5% so với mục tiêu. Cụ thể:"),
  B("**Hiểu yêu cầu ngôn ngữ tự nhiên:** trích xuất giới tính, tuổi, cân nặng, chiều cao, mức vận động, mục tiêu, chế độ ăn, món kiêng, món đã ăn kèm số lượng và đơn vị."),
  B("**Tính nhu cầu năng lượng:** BMR, TDEE và phân bổ đạm, béo, tinh bột theo mục tiêu và 10 chế độ ăn."),
  B("**Gợi ý món hợp khẩu vị:** chấm điểm mức phù hợp của từng món với người dùng."),
  B("**Lập thực đơn và định lượng:** thực đơn ngày hoặc tuần, 2–6 bữa mỗi ngày, gam từng nguyên liệu, ưu tiên thực phẩm có sẵn, danh sách đi chợ đã trừ phần có sẵn."),
  B("**Điều chỉnh trong ngày:** khi người dùng ghi “trưa ăn 1 bát phở”, hệ thống tính lại các bữa còn lại."),
  B("**Học từ phản hồi:** cập nhật sở thích khi người dùng giữ, đổi, bỏ món hoặc xác nhận đã ăn."),
  B("**Theo dõi và quản trị:** tài khoản người dùng, lịch sử ăn uống theo ngày, giới hạn ngân sách; quản trị viên quản lý nguyên liệu, món, chế độ ăn, kiểm tra dữ liệu và cập nhật mô hình."),
  H2("1.3. Phạm vi"),
  ...TABLE("Phạm vi đề tài", ["Trong phạm vi", "Ngoài phạm vi"], [
    ["Người trưởng thành khỏe mạnh", "Người có bệnh lý (tiểu đường, thận…), phụ nữ mang thai, trẻ em"],
    ["100 món Việt phổ biến, có công thức nguyên liệu", "Kho hàng nghìn công thức quốc tế"],
    ["Thực đơn ngày và tuần; 2–6 bữa/ngày; 10 chế độ ăn", "Theo dõi cân nặng dài hạn"],
    ["Nhập yêu cầu và nhật ký bằng văn bản", "Nhận diện món từ ảnh; nhập bằng giọng nói"],
    ["Ứng dụng web", "Ứng dụng di động gốc"],
  ], [1, 1]),
  P("Nhóm không làm nhận diện ảnh vì ước lượng calo từ ảnh sai số lớn: ảnh không cho biết khối lượng khẩu phần và lượng dầu mỡ trong món. Ghi nhật ký bằng câu chữ cho phép người dùng nêu rõ khẩu phần nên chính xác hơn."),
  H2("1.4. Sản phẩm bàn giao"),
  ...TABLE("Sản phẩm bàn giao và trạng thái", ["Sản phẩm", "Nội dung", "Trạng thái"], [
    ["Ứng dụng web", "FastAPI + SQLite + giao diện HTML; tài khoản, lịch sử, trang quản trị; đủ các chức năng của sơ đồ phân rã (trừ bảng quy đổi khẩu phần, mục 5.7)", "Chạy được trên máy cá nhân; có Dockerfile để triển khai"],
    ["Bộ dữ liệu", `100 món Việt kèm ${TK.recipe_lines} dòng công thức; ${int(TK.nlp.train.n + TK.nlp.val.n + TK.nlp.test.n)} câu tiếng Việt có nhãn`, "Hoàn thành"],
    ["Báo cáo thực nghiệm", "So sánh các phương pháp ở cả 4 mô-đun (chương 6)", M1P ? "Hoàn thành" : "Hoàn thành, trừ PhoBERT chờ chạy"],
    ["Mã nguồn", "GitHub, có README hướng dẫn cài đặt, kiểm thử tự động", "Hoàn thành"],
    ["Slide thuyết trình", "Trình bày khi bảo vệ", "Hoàn thành"],
  ], [1.1, 2.4, 1.6]),
]);

// ------------------------------------------------------------------ Chương 2
const dietRows = TK.diets.map(d => [d.name, d.exclude.length ? d.exclude.join(", ") : "–",
  d.carb_share !== null ? `tinh bột ${Math.round(d.carb_share * 100)}%${d.carb_cap_g ? `, tối đa ${d.carb_cap_g} g` : ""}` : (d.fat_share !== null ? `béo ${Math.round(d.fat_share * 100)}%` : "–"),
  Object.keys(d.weekly_limits).length ? Object.entries(d.weekly_limits).map(([k, v]) => `${k} ≤ ${v} bữa`).join(", ") : "–"]);
const ch2 = chapter("CHƯƠNG 2. CƠ SỞ LÝ THUYẾT", () => [
  H2("2.1. Nhu cầu năng lượng và phân bổ macro"),
  P("Năng lượng chuyển hóa cơ bản (BMR) tính theo công thức Mifflin–St Jeor [1], với m là cân nặng (kg), h là chiều cao (cm), a là tuổi:"),
  EQ("BMR = 10·m + 6,25·h − 5·a + s,   s = +5 (nam), −161 (nữ)"),
  P("Tổng năng lượng tiêu hao mỗi ngày TDEE = BMR × hệ số vận động (1,2 ít vận động; 1,375 nhẹ; 1,55 vừa; 1,725 nhiều; 1,9 rất nhiều). Mục tiêu calo bằng TDEE trừ 400 kcal khi giảm cân, cộng 300 kcal khi tăng cân, và không thấp hơn 1.200 kcal (nữ) hoặc 1.500 kcal (nam). Đạm tính theo cân nặng (1,6 g/kg khi giảm cân; 1,2 g/kg khi giữ cân; 1,8 g/kg khi tăng cân); béo và tinh bột chia phần còn lại theo chế độ ăn, quy đổi 4 kcal/g đạm và tinh bột, 9 kcal/g béo. Calo trong ngày chia cho 2–6 bữa theo tỉ lệ cố định (ví dụ 4 bữa: sáng 25%, trưa 35%, tối 30%, phụ 10%)."),
  P("Mười chế độ ăn được mô tả bằng tập nhóm thực phẩm bị loại, tỉ lệ macro và giới hạn theo tuần (bảng 2.1). Nhóm thực phẩm của mỗi nguyên liệu suy ra từ nhóm của Viện Dinh dưỡng và từ khóa trong tên (ví dụ nước mắm thuộc nhóm thủy sản nên bị loại ở chế độ thuần chay)."),
  ...TABLE("Mười chế độ ăn", ["Chế độ ăn", "Nhóm bị loại", "Tỉ lệ macro riêng", "Giới hạn theo tuần"], dietRows, [1.2, 2.6, 1.4, 1.3], { size: 22 }),
  H2("2.2. Nhận diện thực thể và slot filling"),
  P("Trích thông tin từ câu là bài toán gán nhãn chuỗi theo lược đồ BIO [13]: mỗi âm tiết nhận nhãn B-X (bắt đầu thực thể loại X), I-X (bên trong) hoặc O (ngoài). Ví dụ “ăn [1] [bát] [phở bò]” cho các nhãn B-SO_LUONG, B-DON_VI, B-MON, I-MON. Đề tài dùng 13 loại thực thể: GIOI_TINH, TUOI, CAN_NANG, CHIEU_CAO, VAN_DONG, MUC_TIEU, CHE_DO_AN, KIENG, MON, SO_LUONG, DON_VI, BUA, NGAN_SACH; câu còn được phân loại vào 3 ý định: yêu cầu thực đơn, ghi nhật ký, đổi món."),
  H3("Conditional Random Fields (CRF)"),
  P("CRF chuỗi tuyến tính [6] mô hình hóa trực tiếp xác suất có điều kiện của dãy nhãn y cho dãy quan sát x:"),
  EQ("p(y | x) = (1/Z(x)) · exp( Σₜ Σₖ λₖ fₖ(yₜ₋₁, yₜ, x, t) )"),
  P("trong đó fₖ là các hàm đặc trưng (từ hiện tại, từ lân cận, dạng chữ số, có thuộc từ điển món hay không…), λₖ là trọng số học bằng L-BFGS với chuẩn hóa L1 (c1) và L2 (c2), Z(x) là hằng số chuẩn hóa. Giải mã bằng thuật toán Viterbi. CRF chạy nhanh trên CPU và học tốt khi dữ liệu ít."),
  H3("PhoBERT"),
  P("PhoBERT [3] là mô hình RoBERTa tiền huấn luyện trên 20 GB văn bản tiếng Việt. Fine-tune cho nhận diện thực thể bằng cách thêm một lớp phân loại trên biểu diễn của từng token; với ý định, thêm lớp phân loại trên token đầu câu. PhoBERT là phương pháp so sánh của M1."),
  H2("2.3. Hệ gợi ý"),
  P("**Content-based:** biểu diễn món bằng vector đặc trưng (nguyên liệu, thẻ, dinh dưỡng); hồ sơ người dùng là tổng vector các món đã tương tác; điểm của món là cosine giữa hồ sơ và vector món. Phương pháp này gợi ý được món mới chưa ai tương tác (cold-start phía món)."),
  P("**Matrix Factorization cho phản hồi ngầm (ALS):** dữ liệu chỉ có “đã tương tác” chứ không có “không thích”, nên dùng mô hình của Hu, Koren và Volinsky [7]: mỗi cặp người dùng–món có p_ui ∈ {0, 1} và độ tin cậy c_ui = 1 + α·r_ui. Học vector ẩn x_u, y_i bằng cực tiểu:"),
  EQ("min Σᵤ,ᵢ c_ui (p_ui − x_uᵀ y_i)² + λ (Σᵤ ‖x_u‖² + Σᵢ ‖y_i‖²)"),
  P("Cố định y thì bài toán theo x là bình phương tối thiểu có nghiệm đóng x_u = (YᵀY + α·Y_uᵀY_u + λI)⁻¹(1 + α)Y_uᵀ1, và ngược lại; luân phiên hai bước (alternating least squares). Matrix Factorization là nền tảng của collaborative filtering hiện đại [4]."),
  P("**Hybrid:** chuẩn hóa z-score điểm của từng mô hình theo người dùng rồi trộn tuyến tính với trọng số phụ thuộc số tương tác n_u: s = α_u·z_MF + (1 − α_u)·z_content, α_u = n_u / (n_u + k). Người dùng mới dựa nhiều vào content, người dùng lâu năm dựa vào MF; k chọn trên tập validation."),
  H2("2.4. Quy hoạch nguyên hỗn hợp (MILP)"),
  P("Bài toán lập thực đơn một ngày: biến nhị phân y_mj cho biết món j có trong bữa m; biến liên tục x_mjl ≥ 0 là số gam nguyên liệu dòng l của món j, nằm trong khoảng [lo_l, hi_l] khi món được chọn và bằng 0 khi không chọn:"),
  EQ("lo_l · y_mj ≤ x_mjl ≤ hi_l · y_mj"),
  P("Hàm mục tiêu cực tiểu độ lệch tương đối so với mục tiêu ngày T_k của 4 đại lượng k ∈ {kcal, đạm, béo, tinh bột}, cộng phạt bữa lệch ngoài ±10% mục tiêu bữa, trừ thưởng điểm sở thích s_j từ M2/M4 và thưởng dùng thực phẩm có sẵn u_i:"),
  EQ("min Σₖ wₖ |Σ nₖ·x − Tₖ| / Tₖ + p Σₘ dₘ / Tₘ − λ Σ (s_j − 0,5) y_mj − μ Σᵢ uᵢ / 100"),
  P("Giá trị tuyệt đối tuyến tính hóa bằng cặp biến lệch dương, âm: Σ nₖx − Tₖ = e⁺ − e⁻, e⁺, e⁻ ≥ 0. Ràng buộc gồm: cấu trúc bữa Việt, loại món trái chế độ ăn và món kiêng, mỗi món tối đa 2 lần/tuần, giới hạn nhóm theo tuần, tinh bột tối đa 50 g với keto. Bài toán có vài trăm biến nhị phân và vài nghìn biến liên tục, giải bằng nhánh cận (branch and bound) của bộ giải HiGHS [8]."),
  P("Phương pháp đối chứng là thuật toán di truyền (GA): mỗi cá thể là tổ hợp món của từng bữa kèm hệ số nhân khẩu phần; lai ghép theo bữa, đột biến bằng cách đổi tổ hợp món hoặc nhiễu hệ số; chọn lọc giải đấu và giữ cá thể tốt nhất (elitism)."),
  H2("2.5. Contextual bandit và LinUCB"),
  P("Mỗi lần đưa một món vào thực đơn là một lượt chọn “cánh tay”; người dùng giữ hoặc thích món thì phần thưởng r = 1, đổi món thì r = 0. Mục tiêu là cực tiểu regret tích lũy, tức tổng chênh lệch giữa xác suất giữ của món tốt nhất và của món được chọn qua các lượt. LinUCB [5] giả định phần thưởng kỳ vọng tuyến tính theo vector ngữ cảnh φ của (món, bữa) và chọn món có cận trên tin cậy lớn nhất:"),
  EQ("A = λI + Σ φφᵀ,  b = Σ r·φ,  θ = A⁻¹b,  chọn argmaxₐ  θᵀφₐ + α·√(φₐᵀA⁻¹φₐ)"),
  P("Số hạng thứ hai lớn với món ít được thử, nên thuật toán cân bằng khai thác món đã biết là hợp với khám phá món mới. Vì θ dùng chung cho mọi món, phản hồi về một món giúp ước lượng các món có đặc trưng tương tự, khác với ε-greedy phải học riêng từng món."),
]);

module.exports = { ch1, ch2, cover, preface, TK, M1, M1P, M2, M3, M4, num, pct, int, IMG, chapter, OUT, R };
if (require.main === module) {
  const rest = require("./bao_cao_cuoi_phan2");
  const doc = new Document({
    creator: "Nhóm đồ án", title: "Báo cáo đồ án – Hệ thống gợi ý thực đơn cá nhân hóa",
    styles: H.styles, numbering: H.numbering, features: { updateFields: true },
    sections: [
      { properties: { page: { size: { width: 11906, height: 16838 }, margin: { top: 1134, bottom: 1134, left: H.MARGIN_L, right: H.MARGIN_R } } },
        footers: { default: new Footer({ children: [new Paragraph({ children: [] })] }) },
        children: cover },
      { properties: { page: { size: { width: 11906, height: 16838 }, margin: { top: 1134, bottom: 1134, left: H.MARGIN_L, right: H.MARGIN_R }, pageNumbers: { start: 1 } } },
        footers: { default: new Footer({ children: [new Paragraph({ alignment: AlignmentType.CENTER, children: [new TextRun({ children: [PageNumber.CURRENT] })] })] }) },
        children: [...preface, ...ch1, ...ch2, ...rest.body()] },
    ],
  });
  Packer.toBuffer(doc).then(buf => { fs.writeFileSync(OUT, buf); console.log("->", path.relative(ROOT, OUT)); });
}
