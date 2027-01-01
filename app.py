import os
import re
from pathlib import Path
import streamlit as st

ROOT = Path(__file__).resolve().parent
from demo_core import _plain, load_replay, nlp_constraint_terms, parse_request, rank_catalog, record_feedback, run_simulation
from safety_filter import filter_catalog, filter_replay, split_terms
from tdee import Profile

st.set_page_config(page_title="Demo thực đơn có phản hồi", page_icon=":material/restaurant:")
st.title("Demo tích hợp gợi ý thực đơn")
st.caption("Nguồn offline · catalog, ràng buộc kiêng/dị ứng, replay planner, LinUCB feedback")


def save_catalog_feedback(profile):
    try:
        item_id = st.session_state.catalog_item
        st.session_state.saved_count = record_feedback(item_id, profile, st.session_state.catalog_rating)
        st.session_state.saved_item = item_id
        st.session_state.feedback_error = ""
    except (ValueError, OSError) as exc:
        st.session_state.feedback_error = str(exc)


with st.form("profile"):
    st.subheader("1. Nhập hồ sơ")
    c1, c2 = st.columns(2)
    sex = c1.selectbox("Giới tính dùng cho công thức năng lượng", ["nu", "nam"], format_func=lambda x: "Nữ" if x == "nu" else "Nam")
    age = c2.number_input("Tuổi", 18, 80, 28)
    weight = c1.number_input("Cân nặng (kg)", 30.0, 250.0, 60.0)
    height = c2.number_input("Chiều cao (cm)", 120.0, 230.0, 165.0)
    goal = st.selectbox("Mục tiêu", ["giu_can", "giam_can", "tang_can"], format_func=lambda x: {"giu_can":"Giữ cân", "giam_can":"Giảm cân", "tang_can":"Tăng cân"}[x])
    diet = {"Cân bằng":"can_bang", "Ăn chay":"an_chay", "Thuần chay":"thuan_chay"}[st.selectbox("Chế độ", ["Cân bằng", "Ăn chay", "Thuần chay"])]
    mode = st.radio("Chế độ demo", ["Phát lại planner", "Catalog + LinUCB feedback", "Mô phỏng LinUCB"])
    submitted = st.form_submit_button("Áp dụng hồ sơ", type="primary")

if submitted:
    st.session_state.user_profile = {"sex": sex, "age": int(age), "weight_kg": float(weight), "height_cm": float(height), "activity": "nhe", "goal": goal, "diet": diet, "meals": 4}
    st.session_state.mode = mode
    st.session_state.safety_confirmed = False
    st.session_state.pop("catalog_item", None)
    st.session_state.pop("saved_count", None)

with st.form("safety_filters"):
    st.subheader("2. Kiêng và dị ứng")
    nlp_text = st.text_input("Mô tả tự nhiên (NLP baseline luật)", "", placeholder="Ví dụ: Tôi dị ứng lạc; kiêng cá")
    avoid_text = st.text_area("Món/nguyên liệu cần kiêng (ngăn cách bằng dấu phẩy hoặc dòng mới)")
    allergy_text = st.text_area("Dị ứng (ngăn cách bằng dấu phẩy hoặc dòng mới)")
    confirm_terms = st.checkbox("Tôi đã kiểm tra và xác nhận mọi ràng buộc hiển thị/nhập tay")
    safety_submit = st.form_submit_button("Xác nhận và áp dụng ràng buộc")

if safety_submit:
    if nlp_text.strip():
        parse_request(nlp_text)
        nlp_avoid, nlp_allergies, recognized_constraint = nlp_constraint_terms(nlp_text)
    else:
        nlp_avoid, nlp_allergies, recognized_constraint = [], [], False
    plain_nlp = _plain(nlp_text)
    allergy_cue = bool(re.search(r"di ung|allerg|soc phan ve|noi man|man do|bi hen khi an", plain_nlp, flags=re.IGNORECASE))
    constraint_cue = bool(re.search(r"di ung|allerg|soc phan ve|noi man|man do|bi hen khi an|kieng|tranh|khong an|khong bo|khong dung|khong thich|han che|dung cho|đung cho|no fish|dont like|do not like|an chay|thuan chay", plain_nlp, flags=re.IGNORECASE))
    st.session_state.active_safety = {
        "nlp_avoid": list(dict.fromkeys(nlp_avoid)),
        "nlp_allergies": list(dict.fromkeys(nlp_allergies)),
        "manual_avoid": split_terms(avoid_text),
        "manual_allergies": split_terms(allergy_text),
        "unrecognized_allergy": allergy_cue and not nlp_allergies,
        "unrecognized_constraint": bool(nlp_text.strip()) and not recognized_constraint,
    }
    st.session_state.safety_confirmed = bool(confirm_terms)
    st.session_state.pop("catalog_item", None)
    st.session_state.pop("saved_count", None)

if "user_profile" in st.session_state:
    p = Profile(**st.session_state.user_profile)
    selected_mode = st.session_state.get("mode", "Phát lại planner")
    st.subheader("3. Ràng buộc đã nhận")
    active = st.session_state.get("active_safety")
    if not st.session_state.get("safety_confirmed") or active is None:
        st.info("Nhập/kiểm tra các ràng buộc ở trên rồi bấm **Xác nhận và áp dụng ràng buộc**. Chưa xác nhận thì không hiển thị gợi ý.")
    else:
        avoid_terms = list(dict.fromkeys(active["nlp_avoid"] + active["manual_avoid"]))
        allergy_terms = list(dict.fromkeys(active["nlp_allergies"] + active["manual_allergies"]))
        st.write({"NLP · kiêng": active["nlp_avoid"], "NLP · dị ứng": active["nlp_allergies"], "Nhập tay · kiêng": active["manual_avoid"], "Nhập tay · dị ứng": active["manual_allergies"]})
        st.warning("Lọc này dựa trên tên món, cờ catalog và thành phần đã có. Không kiểm soát nhiễm chéo; không dùng làm bảo đảm an toàn dị ứng.")
        safety = filter_catalog(p.diet, avoid_terms, allergy_terms)
        if active["unrecognized_allergy"] or active["unrecognized_constraint"]:
            st.error("Câu NLP có dấu hiệu ràng buộc nhưng parser chưa nhận diện được nội dung; dừng mọi gợi ý. Sửa câu về cách diễn đạt nhận diện được hoặc xóa câu NLP và nhập thủ công toàn bộ mục cần tránh.")
        elif safety["unknown"]:
            st.error("Không nhận diện được các mục sau; chưa bỏ qua chúng và dừng gợi ý: " + ", ".join(safety["unknown"]))
        else:
            st.caption(f"Catalog có thành phần đầy đủ cho {safety['coverage']}/{safety['total']} món; {safety['total']-safety['coverage']} món thiếu thành phần bị loại. Ràng buộc đã chuẩn hóa/nhận diện: " + (", ".join(x["term"] for x in safety["resolved"]) if safety["resolved"] else "không có"))
            with st.expander("Lý do loại món", expanded=bool(avoid_terms or allergy_terms)):
                matched = [row for row in safety["rejected"] if any("khớp ràng buộc" in reason for reason in row["reasons"])]
                examples = matched[:8] if matched else safety["rejected"][:8]
                st.write({"Số bị loại": len(safety["rejected"]), "Ví dụ ràng buộc khớp hoặc thiếu thành phần": examples})
            if selected_mode == "Phát lại planner":
                replay = load_replay()
                checked = filter_replay(replay, p.diet, avoid_terms, allergy_terms)
                st.warning("PHÁT LẠI KẾT QUẢ ĐÃ LƯU — không phải đề xuất cho hồ sơ hiện tại và không chạy solver.")
                if checked["unknown"] or checked["missing"]:
                    st.error("Bản replay bị ẩn vì mục chưa nhận diện hoặc thiếu bằng chứng thành phần; không đoán thành phần còn thiếu.")
                    if checked["violations"]:
                        st.write({"Món bị loại": checked["violations"]})
                    if checked["missing"]:
                        st.write({"Thiếu thành phần để kiểm": checked["missing"]})
                    if checked["unknown"]:
                        st.write({"Mục lạ": checked["unknown"]})
                else:
                    if checked["violations"]:
                        st.warning("Replay tổng hợp đã loại riêng món vi phạm; phần còn lại không phải thực đơn đầy đủ hoặc đã cân bằng.")
                        st.write({"Món bị loại": checked["violations"]})
                    estimated = sum(bool(dish.get("estimated")) for dish in checked["kept"])
                    st.caption(f"Nguồn fixture planner: {replay['source']} · hồ sơ lưu: {replay['profile']} · trạng thái gốc: {replay['status']} · dòng ước tính/proxy: {estimated}.")
                    st.info("Replay không được tính lại theo hồ sơ hiện tại và không chứng minh mức dinh dưỡng đầy đủ.")
                    for meal in ("sang", "trua", "toi", "phu"):
                        dishes = [dish for dish in checked["kept"] if dish["meal"] == meal]
                        if dishes:
                            st.markdown(f"**{meal.title()}**")
                            for dish in dishes:
                                st.write(f"• {dish['name']} ({dish['id']}) — {sum(dish['ingredients'].values())} g theo bản ghi")
            elif selected_mode == "Catalog + LinUCB feedback":
                if not safety["eligible"]:
                    st.warning("Không còn món nào có đủ bằng chứng thành phần sau khi áp dụng ràng buộc; không tạo gợi ý.")
                else:
                    allow_ids = {row["ma_mon"] for row in safety["eligible"]}
                    try:
                        energy, menu, catalog_count = rank_catalog(p, feedback_path=Path(os.environ.get("DEMO_FEEDBACK_PATH", ROOT / "data" / "linucb_feedback.json")), allow_ids=allow_ids)
                        st.caption(f"Catalog gốc: {catalog_count} món · đủ bằng chứng: {safety['coverage']} · còn sau lọc: {len(safety['eligible'])} · năng lượng tham khảo: {energy.target_kcal:.0f} kcal/ngày")
                        st.info("LinUCB xếp hạng sau bộ lọc. Thiếu thành phần bị loại; thuộc tính model là heuristic, không phải bảo đảm dị ứng.")
                        if menu:
                            with st.form("catalog_feedback"):
                                item = st.selectbox("Mã món đang hiển thị để đánh giá", [row["ma_mon"] for row in menu], key="catalog_item")
                                st.slider("Mức phù hợp", 1, 5, 4, key="catalog_rating")
                                st.form_submit_button("Lưu phản hồi", on_click=save_catalog_feedback, args=(p,))
                            if "saved_count" in st.session_state:
                                st.success(f"Đã lưu rating đúng món {st.session_state.pop('saved_item')} đang chọn; tổng lượt: {st.session_state.pop('saved_count')}.")
                            if st.session_state.get("feedback_error"):
                                st.error(st.session_state.pop("feedback_error"))
                            for row in menu:
                                st.write(f"{row['ma_mon']} · {row['ten_mon']} · score {row['score']:.3f} · cập nhật {row['updates']}")
                        else:
                            st.warning("Không còn kết quả LinUCB sau lọc.")
                    except (ValueError, OSError) as exc:
                        st.error(f"Dừng xếp hạng: {exc}")
            else:
                if avoid_terms or allergy_terms or p.diet != "can_bang":
                    st.warning("Không chạy mô phỏng: các arm giả lập không có thành phần/metadata để kiểm tra ràng buộc hiện tại.")
                else:
                    result = run_simulation("cay", steps=120, seed=7)
                    st.warning("MÔ PHỎNG — reward sinh ngẫu nhiên, không phải phản hồi người dùng hay thực đơn đã lọc.")
                    st.write(f"Profile mô phỏng · lượt: {result['steps']} · feedback dương giả lập: {result['reward_sum']} ({result['reward_rate']:.1%})")
                    st.json(result["arm_counts"])

st.divider()
st.subheader("NLP baseline")
st.caption("Parser luật dùng BIO contract dự án để kiểm đầu ra; chưa có predictor/checkpoint. Câu NLP có dấu hiệu dị ứng nhưng không trích được nguyên liệu sẽ dừng gợi ý.")

