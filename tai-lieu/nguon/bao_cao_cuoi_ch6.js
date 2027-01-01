// Chương 6 – Thực nghiệm và đánh giá; số liệu đọc từ results/*.json
const H = require("./docx_helpers");
const { P, B, H2, H3, FIG, TABLE } = H;
const { TK, M1, M1P, M2, M3, M4, num, pct, int, IMG, chapter } = require("./bao_cao_cuoi");

const f3 = (x) => num(x, 3);

function m1() {
  const r = M1.results, rule = r["Luật (từ điển + regex)"], crf = r["CRF"];
  const row = (name, s) => [name, f3(s.test.ner_f1_micro), f3(s.test.ner_f1_macro), f3(s.test_viet_tay.ner_f1_micro),
    f3(s.test_sinh_mau.ner_f1_micro), pct(s.test.intent_acc), pct(s.test_viet_tay.intent_acc)];
  const rows = [row("Luật (từ điển + regex)", rule), row(`CRF (c1=${M1.crf_chosen.c1}, c2=${M1.crf_chosen.c2})`, crf)];
  if (M1P) {
    const q = M1P.results;
    rows.push(["PhoBERT-base-v2", f3(q.test.ner_f1_micro), f3(q.test.ner_f1_macro), f3(q.test_viet_tay.ner_f1_micro),
      f3(q.test_sinh_mau.ner_f1_micro), pct(q.test.intent_acc), pct(q.test_viet_tay.intent_acc)]);
  } else rows.push(["PhoBERT-base-v2", "chờ chạy Colab", "", "", "", "", ""]);
  const pl = crf.test.per_label_f1, plr = rule.test.per_label_f1;
  const weak = Object.entries(pl).sort((a, b) => a[1] - b[1]).slice(0, 3);
  return [
    H2("6.1. M1 – Hiểu câu tiếng Việt"),
    P(`Tập test có ${M1.sizes.test} câu, trong đó ${crf.test_viet_tay.n} câu viết tay và ${crf.test_sinh_mau.n} câu sinh từ các mẫu không xuất hiện trong tập huấn luyện. F1 tính theo thực thể (seqeval): một thực thể chỉ đúng khi trùng cả biên lẫn nhãn. Micro-F1 gộp mọi thực thể; macro-F1 lấy trung bình 13 loại nên nhạy với các loại hiếm.`),
    ...TABLE("Kết quả M1 trên tập test", ["Phương pháp", "F1 micro", "F1 macro", "F1 câu viết tay", "F1 câu sinh mẫu", "Ý định (acc)", "Ý định, câu viết tay"],
      rows, [2.2, 0.9, 0.9, 1, 1, 0.9, 1], { size: 21, align: ["l", "r", "r", "r", "r", "r", "r"] }),
    ...FIG(IMG("docs/bieu-do/m1-f1-theo-nhan.png"), M1P ? "F1 theo loại thực thể của luật, CRF và PhoBERT trên tập test" : "F1 theo loại thực thể của luật và CRF trên tập test", 15),
    P(`CRF đạt micro-F1 ${f3(crf.test.ner_f1_micro)} trên toàn tập test và ${f3(crf.test_viet_tay.ner_f1_micro)} trên câu viết tay, vượt ngưỡng 0,85 của đề cương và cao hơn phương pháp luật (${f3(rule.test.ner_f1_micro)} và ${f3(rule.test_viet_tay.ner_f1_micro)}). CRF hơn luật rõ nhất ở MON (${num(pl.MON, 2)} so với ${num(plr.MON, 2)}), KIENG (${num(pl.KIENG, 2)} so với ${num(plr.KIENG, 2)}) và BUA: đây là các thực thể có nhiều cách diễn đạt mà từ điển và biểu thức chính quy không liệt kê hết, còn CRF học được từ ngữ cảnh (“ăn … xong”, “không ăn được …”).`),
    P("Để kiểm tra chéo, nhóm chấm lại luật và CRF bằng một bộ chấm viết độc lập (so đúng vị trí ký tự và nhãn, src/nlp_metrics.py). Trên cả tập test và phần câu viết tay, kết quả trùng với seqeval đến 4 chữ số thập phân."),
    P(`Ba loại yếu nhất của CRF là ${weak.map(([k, v]) => `${k} (${num(v, 2)})`).join(", ")}. VAN_DONG là cụm dài, đa dạng (“chạy xe ôm cả ngày”, “đang ôn thi”) nên biên thực thể hay lệch; NGAN_SACH chỉ có ${TK.nlp_entities.NGAN_SACH} mẫu trong toàn bộ dữ liệu, và ở đây luật (biểu thức số + “nghìn/k”) lại tốt hơn CRF. Kết quả gợi ý kết hợp hai cách: dùng luật cho các thực thể có khuôn dạng rõ (tiền, chiều cao) và CRF cho phần còn lại. Ý định được phân loại gần như tuyệt đối với câu viết tay (${pct(crf.test_viet_tay.intent_acc)}); 9/10 lỗi ý định trên tập test rơi vào một mẫu câu chỉ có ở tập test, “Không muốn ăn … nữa” (đổi món), bị nhầm với câu yêu cầu thực đơn có món kiêng kiểu “không ăn được …”.`),
    ...m1PhoBERT(crf),
    P(`CRF huấn luyện trong ${num(M1.crf_train_seconds, 1)} giây và gán nhãn mất ${num(M1.crf_ms_per_sentence, 2)} ms/câu trên CPU, đủ nhanh để chạy trực tiếp trong ứng dụng. ${M1P ? `PhoBERT huấn luyện phần thực thể trong ${num(M1P.ner_train_seconds / 60, 0)} phút trên ${M1P.device || M1P.gpu} và gán nhãn mất ${num(M1P.ms_per_sentence || M1P.ms_per_sentence_gpu, 1)} ms/câu.` : "PhoBERT được chuẩn bị sẵn trong notebook chạy trên Colab với cùng tập chia; khi có file kết quả, bảng 6.1 tự cập nhật khi tạo lại báo cáo."}`),
  ];
}

function m1PhoBERT(crf) {
  if (!M1P) return [];
  const q = M1P.results, pl = q.test.per_label_f1, pc = crf.test.per_label_f1;
  const diff = Object.keys(pc).map(k => [k, (pl[k] || 0) - pc[k]]).sort((a, b) => b[1] - a[1]);
  const up = diff.filter(([, d]) => d > 0.02).slice(0, 3), down = diff.filter(([, d]) => d < -0.02).slice(-3).reverse();
  const fmt = (arr) => arr.map(([k]) => `${k} (${num(pl[k], 2)} so với ${num(pc[k], 2)})`).join(", ");
  return [P(`PhoBERT (fine-tune ${M1P.ner_epochs} epoch, giữ checkpoint tốt nhất trên tập val) đạt micro-F1 ${f3(q.test.ner_f1_micro)} trên toàn tập test, thấp hơn CRF (${f3(crf.test.ner_f1_micro)}), nhưng cao hơn trên câu viết tay (${f3(q.test_viet_tay.ner_f1_micro)} so với ${f3(crf.test_viet_tay.ner_f1_micro)}) và về macro-F1 (${f3(q.test.ner_f1_macro)} so với ${f3(crf.test.ner_f1_macro)}). CRF dựa nhiều vào từ điển tên món và khuôn câu nên mạnh ở câu sinh mẫu (${f3(crf.test_sinh_mau.ner_f1_micro)} so với ${f3(q.test_sinh_mau.ner_f1_micro)}); PhoBERT dùng biểu diễn ngữ cảnh học từ 20 GB văn bản nên tổng quát hơn với câu tự nhiên và các loại thực thể ít mẫu.${up.length ? ` PhoBERT tốt hơn rõ ở ${fmt(up)}` : ""}${down.length ? `; kém hơn ở ${fmt(down)}` : ""}. Tập câu viết tay chỉ có ${q.test_viet_tay.n} câu nên chênh lệch khoảng một điểm F1 chưa đủ để khẳng định mô hình nào tốt hơn với người dùng thật.`)];
}

function m2() {
  if (!M2) return [H2("6.2. M2 – Gợi ý món"), P("Chưa có kết quả (chạy scripts/m2_foodcom.py).")];
  const t = M2.test, names = Object.keys(t);
  const pop = t["Popularity"];
  const best = names.reduce((a, b) => (t[b]["ndcg@10"] > t[a]["ndcg@10"] ? b : a));
  const rows = names.map(n => [n, f3(t[n]["recall@10"]), `${f3(t[n]["recall@10_ci95"][0])}–${f3(t[n]["recall@10_ci95"][1])}`,
    f3(t[n]["ndcg@10"]), f3(t[n]["recall@20"]), f3(t[n]["ndcg@20"])]);
  const bk = M2.test_by_activity, buckets = Object.keys(bk[names[0]]);
  const rowsB = names.map(n => [n, ...buckets.map(b => f3(bk[n][b]["recall@10"]))]);
  const ch = M2.chosen;
  return [
    H2("6.2. M2 – Gợi ý món (Food.com)"),
    P(`Siêu tham số chọn trên tập val (huấn luyện trên train): ALS ${ch.factors} nhân tố, λ = ${ch.reg}, α = ${ch.alpha}; hybrid k = ${ch.hybrid_k}${ch.hybrid_beta !== undefined ? `, trọng số độ phổ biến β = ${ch.hybrid_beta}` : ""}. Kết quả test dưới đây huấn luyện lại trên train + val. Mỗi người dùng có đúng một món đích, nên Recall@10 bằng tỉ lệ người dùng có món đích trong 10 món đầu; khoảng tin cậy 95% tính theo xấp xỉ chuẩn trên ${int(M2.setup.test)} người dùng.`),
    ...TABLE("Kết quả M2 trên tập test Food.com (xếp hạng toàn bộ 37.851 món)", ["Phương pháp", "Recall@10", "KTC 95%", "NDCG@10", "Recall@20", "NDCG@20"],
      rows, [2.6, 0.9, 1.3, 0.9, 0.9, 0.9], { size: 21, align: ["l", "r", "c", "r", "r", "r"] }),
    ...TABLE("Recall@10 theo số tương tác của người dùng trong train + val", ["Phương pháp", ...buckets.map(b => `${b} tương tác (${int(bk[names[0]][b].users)} người)`)],
      rowsB, [2.6, 1.3, 1.3, 1.3], { size: 21, align: ["l", "r", "r", "r"] }),
    ...FIG(IMG("docs/bieu-do/m2-recall-theo-nhom.png"), "Recall@10 theo nhóm người dùng", 15),
    ...m2Analysis(t, bk, buckets, pop, best),
  ];
}

function m2Analysis(t, bk, buckets, pop, best) {
  const mf = Object.keys(t).find(n => n.startsWith("MF"));
  const hy = Object.keys(t).find(n => n.startsWith("Hybrid MF"));
  const cb = t["Content-based"];
  const [b0, , b2] = buckets;
  const gain = (n, k) => pct(t[n][k] / pop[k] - 1, 0);
  const gainB = (n, b) => pct(bk[n][b]["recall@10"] / bk["Popularity"][b]["recall@10"] - 1, 0);
  return [
    P(`Phương pháp tốt nhất theo NDCG@10 là **${best}**: Recall@10 ${f3(t[best]["recall@10"])}, NDCG@10 ${f3(t[best]["ndcg@10"])}, so với ${f3(pop["recall@10"])} và ${f3(pop["ndcg@10"])} của baseline phổ biến (NDCG@10 tăng ${gain(best, "ndcg@10")}, Recall@10 tăng ${gain(best, "recall@10")}). Hybrid MF + content theo đúng công thức của đề cương cho kết quả gần như bằng (NDCG@10 tăng ${gain(hy, "ndcg@10")}). MF (ALS) đơn lẻ có NDCG@10 cao hơn baseline (${f3(t[mf]["ndcg@10"])}) nhưng Recall@10 thấp hơn (${f3(t[mf]["recall@10"])}). Mức chênh nhỏ: khoảng tin cậy 95% của Recall@10 các phương pháp chồng lên nhau, nên chỉ có thể kết luận hybrid **ngang hoặc nhỉnh hơn** baseline phổ biến trên Food.com, chưa phải vượt trội.`),
    P(`Phân tích theo nhóm người dùng (bảng 6.3) cho thấy rõ hơn tác dụng của hybrid. Với ${int(bk["Popularity"][b0].users)} người dùng có ${b0} tương tác, hybrid hơn baseline ${gainB(hy, b0)} về Recall@10 (${f3(bk[hy][b0]["recall@10"])} so với ${f3(bk["Popularity"][b0]["recall@10"])}): người dùng mới được trọng số k/(n + k) lớn cho phần content, đúng mục đích thiết kế. Ngược lại, với người dùng có ${b2} tương tác, baseline phổ biến lại tốt nhất (${f3(bk["Popularity"][b2]["recall@10"])} so với ${f3(bk[hy][b2]["recall@10"])}): món mới nhất của người dùng lâu năm thường là món đang thịnh hành tại thời điểm đó, trong khi MF học từ lịch sử dài của họ. Hướng cải thiện là thêm yếu tố thời gian (món mới, xu hướng gần đây) vào mô hình.`),
    P(`Mức tuyệt đối thấp là đặc điểm của Food.com: món rất nhiều (${int(M2.setup.items)}) so với số tương tác mỗi người (trung vị 8 trong train), và món đích là món mới nhất theo thời gian. Content-based một mình rất yếu (Recall@10 ${f3(cb["recall@10"])}) vì độ tương đồng nguyên liệu, thẻ không phân biệt món phổ biến với món ít ai nấu; nó chỉ có ích khi trộn với MF cho người dùng ít tương tác. Với món Việt, content-based vẫn cần thiết vì giải quyết cold-start phía món, và ở ứng dụng được trộn với LinUCB (mục 5.2).`),
  ];
}

function m3() {
  if (!M3) return [H2("6.3. M3 – Lập thực đơn"), P("Chưa có kết quả (chạy scripts/m3_eval.py).")];
  const s = M3.so_sanh_phuong_phap, names = Object.keys(s);
  const rows = names.map(n => [n, `${num(s[n]["dat_ca_kcal_va_macro_%"])}%`, `${num(s[n]["kcal_trong_5%_%"])}%`, `${num(s[n]["bua_trong_10%_%"])}%`,
    `${num(s[n]["lech_tb_kcal_%"], 2)}%`, `${num(s[n]["lech_tb_protein_%"], 1)} / ${num(s[n]["lech_tb_fat_%"], 1)} / ${num(s[n]["lech_tb_carb_%"], 1)}`,
    `${num(s[n]["thoi_gian_tb_s"], 2)} / ${num(s[n]["thoi_gian_max_s"], 2)}`]);
  const d = M3.milp_theo_che_do_an;
  const rowsD = Object.keys(d).map(k => [k, `${num(d[k]["dat_ca_kcal_va_macro_%"], 0)}%`, `${num(d[k]["kcal_trong_5%_%"], 0)}%`,
    `${num(d[k]["lech_tb_protein_%"], 1)} / ${num(d[k]["lech_tb_fat_%"], 1)} / ${num(d[k]["lech_tb_carb_%"], 1)}`, num(d[k]["thoi_gian_tb_s"], 2)]);
  const pan = M3.ablation_do_co_san, pref = M3.ablation_so_thich, wk = M3.thuc_don_tuan;
  return [
    H2("6.3. M3 – Lập thực đơn"),
    P(`Thực nghiệm dùng ${M3.profiles} hồ sơ ngẫu nhiên: giới tính, tuổi 18–60, BMI 18,5–30, mức vận động và mục tiêu ngẫu nhiên, số bữa 2–6, mỗi chế độ ăn 20 hồ sơ. Một thực đơn **đạt** khi tổng calo lệch không quá ±5% và mỗi macro lệch không quá ±10% so với mục tiêu. Ba phương pháp dùng chung tập món, cấu trúc bữa và hàm mục tiêu; GA dùng quần thể 60, 150 thế hệ.`),
    ...TABLE("So sánh phương pháp lập thực đơn (200 hồ sơ)", ["Phương pháp", "Đạt", "Calo ±5%", "Bữa ±10%", "Lệch calo TB", "Lệch đạm / béo / tinh bột TB (%)", "Thời gian TB / max (s)"],
      rows, [1.7, 0.8, 0.9, 0.9, 1, 1.6, 1.3], { size: 21, align: ["l", "r", "r", "r", "r", "c", "c"] }),
    ...FIG(IMG("docs/bieu-do/m3-ti-le-dat.png"), "Tỉ lệ thực đơn đạt mục tiêu theo phương pháp", 15),
    ...m3Analysis(s, d),
    ...TABLE("Kết quả MILP theo chế độ ăn (20 hồ sơ mỗi chế độ)", ["Chế độ ăn", "Đạt", "Calo ±5%", "Lệch đạm / béo / tinh bột TB (%)", "Thời gian TB (s)"],
      rowsD, [1.6, 0.8, 0.9, 2, 1.1], { size: 21, align: ["l", "r", "r", "c", "r"] }),
    H3("Ablation"),
    ...TABLE("Ảnh hưởng của thưởng dùng đồ có sẵn (100 hồ sơ, mỗi hồ sơ có 5 loại thực phẩm sẵn)", ["Thưởng đồ có sẵn", "Khối lượng lấy từ đồ có sẵn", "Đạt"],
      pan.map(r => [r.thuong_do_co_san ? "Bật (μ = 0,01)" : "Tắt (μ = 0)", `${num(r["ti_le_khoi_luong_lay_tu_do_co_san_%"])}%`, `${num(r["dat_%"])}%`]), [2, 2, 1], { align: ["l", "r", "r"] }),
    ...TABLE("Ảnh hưởng của trọng số sở thích λ (100 hồ sơ, điểm sở thích ngẫu nhiên trong [0, 1])", ["λ", "Điểm sở thích TB của món được chọn", "Đạt"],
      pref.map(r => [num(r.trong_so_so_thich, 2), num(r.diem_so_thich_tb_mon_duoc_chon, 3), `${num(r["dat_%"])}%`]), [1, 2.5, 1], { align: ["r", "r", "r"] }),
    ...m3Ablation(pan, pref),
    H3("Thực đơn tuần"),
    P(`Với ${wk.so_ho_so} hồ sơ, mỗi tuần dùng trung bình ${num(wk.so_mon_khac_nhau_tb)} món khác nhau (không tính cơm, bún ăn kèm); ${num(wk["lap_toi_da_2_lan_%"], 0)}% số tuần không có món nào lặp quá 2 lần và ${num(wk["dung_gioi_han_nhom_%"], 0)}% tuần đúng giới hạn nhóm (ví dụ thịt đỏ tối đa 2 bữa với chế độ Địa Trung Hải); ${num(wk["ngay_dat_%"])}% số ngày đạt mục tiêu dinh dưỡng; ${wk.ngay_phai_noi_rang_buoc}/${7 * wk.so_ho_so} ngày phải nới ràng buộc; lập một tuần mất trung bình ${num(wk.thoi_gian_tb_moi_tuan_s, 1)} giây. Toàn bộ các ngày phải nới (cho phép lặp món 3 lần/tuần) thuộc ba chế độ có ít món phù hợp: ăn chay (12/21 ngày), thuần chay (14/21) và keto (9/21); bảy chế độ còn lại không phải nới ngày nào. Với các chế độ này, sau vài ngày không còn đủ món chưa dùng 2 lần cho mọi bữa. Mở rộng danh mục món là cách khắc phục trực tiếp.`),
  ];
}

function m3Analysis(s, d) {
  const milp = s["MILP (HiGHS)"], ga = s["GA"], rnd = s["Ngẫu nhiên + co giãn"];
  const worst = Object.entries(d).sort((a, b) => a[1]["dat_ca_kcal_va_macro_%"] - b[1]["dat_ca_kcal_va_macro_%"]).slice(0, 2);
  return [
    P(`MILP đạt mục tiêu ở ${num(milp["dat_ca_kcal_va_macro_%"])}% hồ sơ và giữ calo trong ±5% ở ${num(milp["kcal_trong_5%_%"])}% hồ sơ, so với ${num(ga["dat_ca_kcal_va_macro_%"])}% và ${num(ga["kcal_trong_5%_%"])}% của GA, ${num(rnd["dat_ca_kcal_va_macro_%"])}% và ${num(rnd["kcal_trong_5%_%"])}% của chọn ngẫu nhiên rồi co giãn. Chọn món ngẫu nhiên rồi nhân khẩu phần chỉ chỉnh được tổng calo từng bữa, không chỉnh được tỉ lệ macro, và hệ số nhân bị chặn trong [0,5; 1,5] nên hay thiếu calo ở hồ sơ năng lượng cao. MILP điều chỉnh độc lập từng nguyên liệu trong khoảng cho phép, nên vừa khớp calo vừa khớp macro. Thời gian giải trung bình ${num(milp.thoi_gian_tb_s, 2)} giây; khoảng 5% số lần giải chạm giới hạn 2 giây và trả về lời giải tốt nhất tìm được đến lúc đó. GA chậm hơn nhưng giữ calo từng bữa tốt hơn (${num(ga["bua_trong_10%_%"])}% số bữa trong ±10%, MILP ${num(milp["bua_trong_10%_%"])}%): MILP chỉ phạt mềm độ lệch bữa và ưu tiên khớp tổng ngày; nhiều bữa sáng hoặc bữa phụ chỉ có một món nên không đủ calo khi chạm gam tối đa của công thức.`),
    P(`Tỉ lệ đạt thấp nhất ở ${worst.map(([k, v]) => `${k} (${num(v["dat_ca_kcal_va_macro_%"], 0)}%)`).join(" và ")}. Nguyên nhân là giới hạn của dữ liệu chứ không phải của bộ giải: calo vẫn khớp, nhưng tỉ lệ macro mục tiêu không đạt được với tập món còn lại. Ví dụ keto yêu cầu khoảng 70% năng lượng từ chất béo trong khi món Việt phần lớn là đạm nạc, rau và tinh bột; khi bỏ cơm, bún, khoai, thực đơn thừa đạm, thiếu béo. Không tính keto, tỉ lệ đạt trung bình của 9 chế độ ăn còn lại là ${num(Object.entries(d).filter(([k]) => k !== "Keto").reduce((a, [, v]) => a + v["dat_ca_kcal_va_macro_%"], 0) / (Object.keys(d).length - 1))}%.`),
  ];
}

function m3Ablation(pan, pref) {
  const on = pan.find(r => r.thuong_do_co_san), off = pan.find(r => !r.thuong_do_co_san);
  return [P(`Thưởng dùng đồ có sẵn nâng tỉ lệ khối lượng nguyên liệu lấy từ đồ có sẵn từ ${num(off["ti_le_khoi_luong_lay_tu_do_co_san_%"])}% lên ${num(on["ti_le_khoi_luong_lay_tu_do_co_san_%"])}% mà tỉ lệ đạt gần như không đổi (${num(off["dat_%"])}% và ${num(on["dat_%"])}%), vì trọng số μ nhỏ hơn nhiều so với phạt lệch dinh dưỡng: bộ giải chỉ ưu tiên đồ có sẵn giữa các thực đơn tương đương về dinh dưỡng. Tương tự, tăng λ làm điểm sở thích trung bình của món được chọn tăng từ ${num(pref[0].diem_so_thich_tb_mon_duoc_chon, 3)} (λ = 0) lên ${num(pref[pref.length - 1].diem_so_thich_tb_mon_duoc_chon, 3)} (λ = ${num(pref[pref.length - 1].trong_so_so_thich, 2)}), đổi lại tỉ lệ đạt thay đổi từ ${num(pref[0]["dat_%"])}% thành ${num(pref[pref.length - 1]["dat_%"])}%. Ứng dụng dùng λ = 0,03 để ưu tiên dinh dưỡng.`)];
}

function m4() {
  const p = M4.policies, names = Object.keys(p);
  const rows = names.map(n => [n, `${num(p[n].regret_tich_luy_tb, 1)} ± ${num(p[n].regret_tich_luy_sd, 1)}`, `${num(p[n]["ti_le_giu_mon_%"])}%`, `${num(p[n]["ti_le_giu_mon_50_luot_cuoi_%"])}%`]);
  const lin = names.filter(n => n.startsWith("LinUCB")).reduce((a, b) => (p[b].regret_tich_luy_tb < p[a].regret_tich_luy_tb ? b : a));
  const eps = names.find(n => n.startsWith("ε")), rnd = "Ngẫu nhiên";
  return [
    H2("6.4. M4 – Học từ phản hồi"),
    P(`Mô phỏng ${M4.users} người dùng, mỗi người ${M4.rounds} lượt; mỗi lượt chọn ngẫu nhiên một loại bữa và ${M4.candidates} món ứng viên hợp bữa đó, chính sách chọn 1 món và nhận phản hồi giữ (1) hoặc đổi (0). Mọi chính sách thấy cùng dãy ngữ cảnh, ứng viên và nhiễu ngẫu nhiên (so sánh ghép cặp). Vector ngữ cảnh của LinUCB có ${M4.feature_dim} chiều.`),
    ...TABLE("Kết quả M4 trên 500 người dùng mô phỏng", ["Chính sách", "Regret tích lũy (TB ± ĐLC)", "Tỉ lệ giữ món", "Tỉ lệ giữ, 50 lượt cuối"],
      rows, [2, 1.8, 1.2, 1.5], { align: ["l", "r", "r", "r"] }),
    ...FIG(IMG("docs/bieu-do/m4-regret.png"), "Regret tích lũy trung bình theo số lượt", 15),
    P(`${lin} có regret tích lũy thấp nhất (${num(p[lin].regret_tich_luy_tb, 1)}), giảm ${pct(1 - p[lin].regret_tich_luy_tb / p[rnd].regret_tich_luy_tb, 0)} so với chọn ngẫu nhiên (${num(p[rnd].regret_tich_luy_tb, 1)}) và ${pct(1 - p[lin].regret_tich_luy_tb / p[eps].regret_tich_luy_tb, 0)} so với ε-greedy (${num(p[eps].regret_tich_luy_tb, 1)}); tỉ lệ giữ món ở 50 lượt cuối đạt ${num(p[lin]["ti_le_giu_mon_50_luot_cuoi_%"])}%. Đường regret của LinUCB cong xuống sau khoảng 30–50 lượt, tức đã học được sở thích, trong khi ε-greedy gần như tuyến tính: với 100 món và 200 lượt, mỗi món chỉ được thử vài lần nên ước lượng riêng từng món không kịp hội tụ. LinUCB tổng quát hóa qua đặc trưng chung nên phản hồi về “phở bò” cũng cập nhật ước lượng cho “phở gà”, “bún bò”.`),
    P(`Hệ số khám phá α lớn hơn làm regret trong 200 lượt tăng nhẹ (${names.filter(n => n.startsWith("LinUCB")).map(n => `${n.replace("LinUCB ", "")}: ${num(p[n].regret_tich_luy_tb, 1)}`).join("; ")}) vì khám phá nhiều hơn mức cần; tuy vậy độ lệch chuẩn giảm, tức kết quả đồng đều hơn giữa các người dùng. Lưu ý mô phỏng giả định sở thích tuyến tính theo đúng đặc trưng mà LinUCB dùng, nên đây là điều kiện thuận lợi; với người dùng thật mức cải thiện có thể thấp hơn.`),
  ];
}

function targetsTable() {
  const crf = M1.results.CRF.test;
  const pho = M1P ? `; PhoBERT: ${f3(M1P.results.test.ner_f1_micro)} (câu viết tay ${f3(M1P.results.test_viet_tay.ner_f1_micro)})` : "";
  const rows = [["M1. Hiểu câu", "F1 ≥ 0,85", `CRF: F1 micro ${f3(crf.ner_f1_micro)} (câu viết tay ${f3(M1.results.CRF.test_viet_tay.ner_f1_micro)})${pho}`, crf.ner_f1_micro >= 0.85 ? "Đạt" : "Chưa đạt"]];
  if (M2) {
    const t = M2.test, best = Object.keys(t).reduce((a, b) => (t[b]["ndcg@10"] > t[a]["ndcg@10"] ? b : a));
    const ok = t[best]["recall@10"] > t.Popularity["recall@10"] && t[best]["ndcg@10"] > t.Popularity["ndcg@10"];
    rows.push(["M2. Gợi ý món", "Vượt baseline phổ biến (Recall@10, NDCG@10)", `${best}: ${f3(t[best]["recall@10"])} / ${f3(t[best]["ndcg@10"])}; phổ biến: ${f3(t.Popularity["recall@10"])} / ${f3(t.Popularity["ndcg@10"])}`, ok ? "Đạt, chênh lệch nhỏ" : "Chưa đạt"]);
  }
  if (M3) {
    const m = M3.so_sanh_phuong_phap["MILP (HiGHS)"];
    rows.push(["M3. Lập thực đơn", "≥ 95% hồ sơ đạt; < 2 giây/lần", `${num(m["dat_ca_kcal_va_macro_%"])}% đạt (calo ±5%: ${num(m["kcal_trong_5%_%"])}%); ${num(m.thoi_gian_tb_s, 2)} s TB, p95 ${num(m.thoi_gian_p95_s, 2)} s`,
      m["dat_ca_kcal_va_macro_%"] >= 95 && m.thoi_gian_p95_s < 2 ? "Đạt" : "Đạt một phần"]);
  }
  const p = M4.policies, lin = Object.keys(p).filter(n => n.startsWith("LinUCB")).reduce((a, b) => (p[b].regret_tich_luy_tb < p[a].regret_tich_luy_tb ? b : a));
  rows.push(["M4. Học từ phản hồi", "Regret thấp hơn ngẫu nhiên và ε-greedy", `${num(p[lin].regret_tich_luy_tb, 1)} so với ${num(p["Ngẫu nhiên"].regret_tich_luy_tb, 1)} và ${num(p["ε-greedy (ε=0,1)"].regret_tich_luy_tb, 1)}`, "Đạt"]);
  rows.push(["Toàn hệ thống", "Khảo sát 15–20 người, điểm TB ≥ 4/5", "Chưa thực hiện (phiếu ở phụ lục B)", "Chưa"]);
  return rows;
}

function chapter6() {
  return chapter("CHƯƠNG 6. THỰC NGHIỆM VÀ ĐÁNH GIÁ", () => [
    P("Mỗi mô-đun được so với ít nhất một phương pháp cơ sở trên tập kiểm tra riêng. Mọi thực nghiệm chạy trên máy tính cá nhân không có GPU; script và kết quả gốc (JSON) nằm trong thư mục scripts/ và results/ của repo."),
    ...m1(), ...m2(), ...m3(), ...m4(),
    H2("6.5. Đối chiếu với mục tiêu đề cương"),
    ...TABLE("Kết quả so với ngưỡng mong đợi trong đề cương", ["Mô-đun", "Ngưỡng", "Kết quả", "Đánh giá"], targetsTable(), [1.3, 1.8, 3, 0.9], { size: 21 }),
  ]);
}

function conclusions() {
  return targetsTable().filter(r => r[0] !== "Toàn hệ thống").map(r => B(`**${r[0]}:** ${r[2]}. Ngưỡng đề cương “${r[1]}”: ${r[3].toLowerCase()}.`)).concat([
    B("**Ứng dụng web** có đủ các chức năng như Eat This Much / MyFitnessPal mà đề cương đặt ra cho món Việt: 10 chế độ ăn, theo số calo, 2–6 bữa, thực đơn ngày và tuần, ưu tiên thực phẩm có sẵn, danh sách đi chợ; thêm hai chức năng các ứng dụng đó không có bằng tiếng Việt: nhập yêu cầu và nhật ký bằng câu tự nhiên, tự lập lại các bữa còn lại. Ứng dụng còn có tài khoản, lịch sử ăn uống, giới hạn ngân sách theo giá nguyên liệu, giữ/đổi/bỏ món, và trang quản trị dữ liệu và mô hình; mọi chức năng trong sơ đồ phân rã đã được cài đặt, trừ bảng quy đổi khẩu phần."),
    B(`**Dữ liệu:** 100 món Việt có công thức nguyên liệu (${TK.recipe_lines} dòng), đối chiếu calo với bảng món ăn của Viện Dinh dưỡng; ${int(TK.nlp.train.n + TK.nlp.val.n + TK.nlp.test.n)} câu tiếng Việt có nhãn BIO và ý định.`),
  ]);
}

module.exports = { chapter6, conclusions };
