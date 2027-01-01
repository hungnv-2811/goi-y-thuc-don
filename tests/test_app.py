import json
import os
import tempfile
import unittest
from pathlib import Path
from streamlit.testing.v1 import AppTest
from demo_core import load_catalog, load_replay, nlp_constraint_terms, parse_request, rank_catalog, record_feedback
from safety_filter import filter_catalog, filter_replay, load_safety_evidence
from diets import ingredient_group_metadata_complete

ROOT=Path(__file__).resolve().parents[1]
APP=ROOT/"app.py"

class IntegratedAppTest(unittest.TestCase):
    def apply(self, at, diet="Cân bằng", mode="Catalog + LinUCB feedback"):
        at.selectbox[2].set_value(diet); at.radio[0].set_value(mode); at.button[0].click().run()
        at.checkbox[0].set_value(True); at.button[1].click().run(); self.assertFalse(at.exception)
    def test_chay_profile_filters_catalog_and_replay(self):
        self.assertEqual({r["ma_mon"] for r in filter_catalog("thuan_chay",[],[])['eligible']},{"F002","F003","F006","F008","F009","F010"})
        vegan_replay=filter_replay(load_replay(),"thuan_chay",[],[])
        self.assertTrue(vegan_replay["show"]); self.assertTrue(vegan_replay["kept"])
        self.assertTrue(all(x["id"] not in {"F001","F004","F007"} for x in vegan_replay["kept"]))
        at=AppTest.from_file(str(APP)).run(); self.apply(at,"Thuần chay","Phát lại planner")
        self.assertTrue(any("Replay tổng hợp đã loại" in x.value for x in at.warning)); self.assertFalse(any("Cá mô phỏng" in x.value for x in at.markdown))
    def test_switch_profile_requires_reconfirm_and_filters_new_menu(self):
        at=AppTest.from_file(str(APP)).run(); self.apply(at)
        self.assertTrue(any("còn sau lọc: 10" in x.value for x in at.caption))
        at.selectbox[2].set_value("Thuần chay"); at.button[0].click().run()
        self.assertTrue(any("Chưa xác nhận" in x.value for x in at.info))
        at.checkbox[0].set_value(True); at.button[1].click().run()
        self.assertTrue(any("còn sau lọc: 6" in x.value for x in at.caption))
    def test_multiple_constraints_alias_hidden_ingredient_unknown_and_missing(self):
        ids=lambda q:{x["ma_mon"] for x in filter_catalog("can_bang",[q],[])["eligible"]}
        self.assertEqual(ids("lạc"),ids("đậu phộng")); self.assertEqual(ids("lạc"),ids("la\u0323c")); self.assertNotIn("F002",ids("lạc"))
        combo=filter_catalog("can_bang",["cá"],["sữa"]); self.assertNotIn("F001",{x["ma_mon"] for x in combo["eligible"]}); self.assertNotIn("F005",{x["ma_mon"] for x in combo["eligible"]})
        self.assertEqual(filter_catalog("can_bang",[],["xenon"])["unknown"],["xenon"])
        replay={"dishes":[{"id":"F999","name":"Món thiếu","ingredients":{}}]}; self.assertTrue(filter_replay(replay,"can_bang",[],[])["missing"])
    def test_soy_dairy_and_wheat_alias_regressions_in_catalog_and_replay(self):
        for term in ("đậu nành","đậu tương","đậu phụ","đậu hũ","xì dầu"):
            got={r["ma_mon"] for r in filter_catalog("can_bang",[],[term])["eligible"]}
            self.assertNotIn("F006",got,term)
            self.assertNotIn("F006",{x["id"] for x in filter_replay(load_replay(),"can_bang",[],[term])["kept"]},term)
        for term in ("sữa","sữa bò"):
            got={r["ma_mon"] for r in filter_catalog("can_bang",[],[term])["eligible"]}
            self.assertNotIn("F007",got,term); self.assertIn("F008",got,term)
            self.assertNotIn("F007",{x["id"] for x in filter_replay(load_replay(),"can_bang",[],[term])["kept"]},term)
        butter_only={"dishes":[{"id":"F007","name":"Sốt bơ mô phỏng","ingredients":{"synthetic_butter":1}}]}
        avocado_only={"dishes":[{"id":"F008","name":"Quả bơ mô phỏng","ingredients":{"synthetic_avocado":1}}]}
        self.assertEqual(filter_replay(butter_only,"can_bang",[],["sữa bò"])["kept"],[])
        self.assertTrue(filter_replay(avocado_only,"can_bang",[],["bơ"])["show"])
        for term in ("lúa mì","bột mì","mì","mỳ","gluten"):
            got={r["ma_mon"] for r in filter_catalog("can_bang",[],[term])["eligible"]}
            self.assertNotIn("F009",got,term); self.assertNotIn("F010",got,term)
            self.assertNotIn("F009",{x["id"] for x in filter_replay(load_replay(),"can_bang",[],[term])["kept"]},term)
    def test_all_nlp_clauses_and_ambiguous_cues_fail_closed(self):
        self.assertEqual(nlp_constraint_terms("Tôi dị ứng tôm. Tôi cũng dị ứng lạc.")[1],["tom","lac"])
        self.assertEqual(nlp_constraint_terms("toi di ung ca")[1],["ca"])
        at=AppTest.from_file(str(APP)).run(); self.assertEqual(at.text_input[0].value,"")
        texts=("Tôi dị ứng tôm. Tôi cũng dị ứng lạc.","toi di ung ca","Đừng cho tôm vào","Tôm làm tôi bị nổi mẩn","Tôi không dị ứng gì cả","Tôm thì tôi kiêng","Tom thi toi kieng","Cá thì tôi kiêng, tôi dị ứng lạc","No fish please","Tôi không thích cá","Không bỏ cá vào món","Tôi bị hen khi ăn lạc","Tôi ăn chay")
        for mode in ("Catalog + LinUCB feedback","Phát lại planner"):
            for text in texts:
                at=AppTest.from_file(str(APP)).run(); at.radio[0].set_value(mode); at.button[0].click().run()
                at.text_input[0].set_value(text); at.checkbox[0].set_value(True); at.button[1].click().run()
                self.assertFalse(at.exception,(mode,text))
                if text=="toi di ung ca":
                    self.assertFalse(any("F001" in x.value for x in at.markdown),(mode,text))
                else:
                    self.assertTrue(any(x.value for x in at.error),(mode,text))
    def test_feedback_does_not_override_safety_filter(self):
        from tdee import Profile
        profile=Profile("nu",28,60,165,"nhe","giu_can","can_bang",4)
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"feedback.json"; record_feedback("F006",profile,5,path)
            safe=filter_catalog("can_bang",[],["đậu nành"])
            _,menu,_=rank_catalog(profile,feedback_path=path,allow_ids={x["ma_mon"] for x in safe["eligible"]})
            self.assertNotIn("F006",{x["ma_mon"] for x in menu})
    def test_planner_vegetarian_requires_group_metadata(self):
        self.assertFalse(ingredient_group_metadata_complete("Cháo lòng", "Thức ăn truyền thống"))
        self.assertTrue(ingredient_group_metadata_complete("Thịt gà", "Thịt và sản phẩm chế biến"))
        self.assertFalse(ingredient_group_metadata_complete("Món ăn liền", ""))
        self.assertTrue(ingredient_group_metadata_complete("Xúc xích", "Thịt và sản phẩm chế biến"))
        self.assertFalse(ingredient_group_metadata_complete("Bánh sữa", "Đồ ngọt (đường, bánh, mứt, kẹo)"))
        self.assertFalse(ingredient_group_metadata_complete("Bánh trứng", "Đồ ngọt (đường, bánh, mứt, kẹo)"))
        for ingredient in ("Rau muống", "Cà chua", "Muối", "Dầu thực vật", "Đường kính"):
            self.assertTrue(ingredient_group_metadata_complete(ingredient, ""), ingredient)
        self.assertFalse(ingredient_group_metadata_complete("Bánh sữa", ""))
        self.assertFalse(ingredient_group_metadata_complete("Món chưa rõ", "Đồ hộp"))
    def test_empty_filtered_catalog_shows_no_results(self):
        _,meta,_=load_safety_evidence(); terms=[x["name_vi"] for x in meta.values()]
        self.assertEqual(filter_catalog("can_bang",terms,[])["eligible"],[])
        at=AppTest.from_file(str(APP)).run(); self.apply(at)
        at.session_state["active_safety"]["manual_avoid"]=terms; at.run()
        self.assertTrue(any("Không còn món nào" in x.value for x in at.warning))
    def test_unknown_manual_allergy_stops_ui_suggestions(self):
        at=AppTest.from_file(str(APP)).run(); at.radio[0].set_value("Catalog + LinUCB feedback"); at.button[0].click().run()
        at.text_area[1].set_value("xenon"); at.checkbox[0].set_value(True); at.button[1].click().run()
        self.assertTrue(any("Không nhận diện" in x.value for x in at.error)); self.assertFalse(any("F00" in x.value for x in at.markdown))
    def test_ui_shows_hidden_component_exclusion(self):
        at=AppTest.from_file(str(APP)).run(); at.radio[0].set_value("Catalog + LinUCB feedback"); at.button[0].click().run()
        at.text_area[1].set_value("lạc"); at.checkbox[0].set_value(True); at.button[1].click().run()
        payload=" ".join(json.dumps(json.loads(x.value),ensure_ascii=False) for x in at.json); self.assertIn("Rau mô phỏng A",payload); self.assertIn("F002",payload)
    def test_manual_constraints_work_after_clearing_unparsed_nlp(self):
        at=AppTest.from_file(str(APP)).run(); at.radio[0].set_value("Catalog + LinUCB feedback"); at.button[0].click().run()
        at.text_input[0].set_value("I am allergic to shrimp"); at.text_area[1].set_value("cá"); at.checkbox[0].set_value(True); at.button[1].click().run()
        self.assertTrue(any(x.value for x in at.error)); at.text_input[0].set_value(""); at.button[1].click().run()
        self.assertFalse(any("dừng mọi gợi ý" in x.value for x in at.error))
    def test_repeated_feedback_targets_each_selected_visible_item(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"feedback.json"; old=os.environ.get("DEMO_FEEDBACK_PATH"); os.environ["DEMO_FEEDBACK_PATH"]=str(path)
            try:
                at=AppTest.from_file(str(APP)).run(); self.apply(at)
                for pick,rating in (("F004",1),("F002",3),("F003",5)):
                    at.session_state["catalog_item"]=pick; at.run(); at.slider[-1].set_value(rating); at.button[2].click().run()
                    last=json.loads(path.read_text(encoding="utf-8"))[-1]
                    self.assertEqual(last["item_id"],pick); self.assertEqual(last["rating"],rating)
            finally:
                if old is None: os.environ.pop("DEMO_FEEDBACK_PATH",None)
                else: os.environ["DEMO_FEEDBACK_PATH"]=old
    def test_replay_is_hidden_when_vegetarian_or_allergen_conflict(self):
        replay=load_replay(); chay=filter_replay(replay,"an_chay",[],[])
        self.assertTrue(chay["show"]); self.assertNotIn("F001",{x["id"] for x in chay["kept"]})
        peanut=filter_replay(replay,"can_bang",[],["lạc"])
        self.assertTrue(peanut["show"]); self.assertNotIn("F002",{x["id"] for x in peanut["kept"]})
        at=AppTest.from_file(str(APP)).run(); self.apply(at,"Ăn chay","Phát lại planner")
        self.assertTrue(any("PHÁT LẠI" in x.value for x in at.warning))
        self.assertFalse(any("Cá mô phỏng" in x.value for x in at.markdown))
    def test_vegan_simulation_is_blocked_and_replay_has_no_meat_or_fish(self):
        at=AppTest.from_file(str(APP)).run(); self.apply(at,"Thuần chay","Mô phỏng LinUCB")
        self.assertTrue(any("Không chạy mô phỏng" in x.value for x in at.warning)); self.assertFalse(any("feedback dương giả lập" in x.value for x in at.markdown))
    def test_nlp_allergy_entities_and_unknown_cue_fail_closed(self):
        self.assertFalse(nlp_constraint_terms("Tôi dị ứng lạc và muốn giữ cân")[2])
        at=AppTest.from_file(str(APP)).run(); at.radio[0].set_value("Catalog + LinUCB feedback"); at.button[0].click().run()
        at.text_input[0].set_value("I am allergic to shrimp"); at.checkbox[0].set_value(True); at.button[1].click().run()
        self.assertTrue(any(x.value for x in at.error))
    def test_review_mixed_unsupported_constraints_stop_in_both_ui_modes(self):
        cases=(
            "Tôi ghét cá, tôi dị ứng lạc",
            "Đừng nấu cá, tôi dị ứng lạc",
            "Bỏ cá ra nhé. Tôi dị ứng lạc",
            "Cá thì miễn, tôi dị ứng lạc",
            "Tôi dị ứng lạc. Cá cũng vậy",
            "Tôi không muốn cá, tôi dị ứng lạc",
            "Không cho cá vào, tôi dị ứng lạc",
        )
        for mode in ("Catalog + LinUCB feedback", "Phát lại planner"):
            for text in cases:
                at=AppTest.from_file(str(APP)).run(); at.radio[0].set_value(mode); at.button[0].click().run()
                at.text_input[0].set_value(text); at.checkbox[0].set_value(True); at.button[1].click().run()
                self.assertFalse(at.exception,(mode,text))
                self.assertTrue(any(x.value for x in at.error),(mode,text))
                self.assertFalse(any("F001" in x.value for x in at.markdown),(mode,text))
    def test_bounded_nlp_grammar_accepts_full_clauses_in_both_modes(self):
        for mode in ("Catalog + LinUCB feedback", "Phát lại planner"):
            for text in ("Tôi dị ứng cá", "Tôi dị ứng cá. Tôi cũng dị ứng lạc.", "Kiêng cá, lạc"):
                at=AppTest.from_file(str(APP)).run(); at.radio[0].set_value(mode); at.button[0].click().run()
                at.text_input[0].set_value(text); at.checkbox[0].set_value(True); at.button[1].click().run()
                self.assertFalse(at.exception,(mode,text)); self.assertFalse(at.error,(mode,text))
                active=at.session_state["active_safety"]
                self.assertTrue(active["nlp_allergies"] or active["nlp_avoid"],(mode,text))
                if mode=="Catalog + LinUCB feedback":
                    expected="còn sau lọc: 8" if "lạc" in text else "còn sau lọc: 9"
                    self.assertTrue(any(expected in x.value for x in at.caption),(mode,text))
    def test_six_unrecognized_single_phrases_stop_in_both_modes(self):
        phrases=("Tôi ghét cá", "Đừng nấu cá", "Bỏ cá ra nhé", "Cá thì miễn", "Tôi không muốn cá", "Không cho cá vào")
        for mode in ("Catalog + LinUCB feedback", "Phát lại planner"):
            for text in phrases:
                at=AppTest.from_file(str(APP)).run(); at.radio[0].set_value(mode); at.button[0].click().run()
                at.text_input[0].set_value(text); at.checkbox[0].set_value(True); at.button[1].click().run()
                self.assertFalse(at.exception,(mode,text)); self.assertTrue(at.error,(mode,text))
    def test_four_bean_terms_filter_in_both_modes(self):
        for mode in ("Catalog + LinUCB feedback", "Phát lại planner"):
            for term in ("đậu phụ", "đậu nành", "đậu phộng", "đậu"):
                at=AppTest.from_file(str(APP)).run(); at.radio[0].set_value(mode); at.button[0].click().run()
                at.text_input[0].set_value(f"Tôi dị ứng {term}"); at.checkbox[0].set_value(True); at.button[1].click().run()
                self.assertFalse(at.exception,(mode,term)); self.assertFalse(at.error,(mode,term))
                self.assertTrue(at.session_state["active_safety"]["nlp_allergies"],(mode,term))
    def test_butter_beef_and_avocado_are_distinguished_in_ui(self):
        for mode in ("Catalog + LinUCB feedback", "Phát lại planner"):
            # The accented butter term is parsed before folding, so it excludes dairy only.
            at=AppTest.from_file(str(APP)).run(); at.radio[0].set_value(mode); at.button[0].click().run()
            at.text_input[0].set_value("Tôi dị ứng bơ"); at.checkbox[0].set_value(True); at.button[1].click().run()
            self.assertFalse(at.exception,mode); self.assertFalse(any("F007" in x.value for x in at.markdown),mode)
            self.assertTrue(any("F008" in x.value for x in at.markdown),mode)
            # Bò/bo are not silently interpreted as butter; unknown terms halt output.
            for term in ("bò", "bo"):
                at=AppTest.from_file(str(APP)).run(); at.radio[0].set_value(mode); at.button[0].click().run()
                at.text_input[0].set_value(f"Tôi dị ứng {term}"); at.checkbox[0].set_value(True); at.button[1].click().run()
                self.assertFalse(at.exception,term); self.assertTrue(any(x.value for x in at.error),term)
                self.assertFalse(any("F007" in x.value or "F008" in x.value for x in at.markdown),term)
    def test_linucb_simulation_is_blocked_if_filtered(self):
        at=AppTest.from_file(str(APP)).run(); at.radio[0].set_value("Mô phỏng LinUCB"); at.button[0].click().run()
        at.text_area[1].set_value("cá"); at.checkbox[0].set_value(True); at.button[1].click().run()
        self.assertTrue(any("Không chạy mô phỏng" in x.value for x in at.warning))

if __name__=="__main__": unittest.main()


