import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from nlp_metrics import score_entities


def ent(text, surface, label):
    start = text.index(surface)
    return {"start": start, "end": start + len(surface), "label": label, "text": surface}


class EntityMetricTests(unittest.TestCase):
    def test_hand_calculation_micro_and_both_macros(self):
        gold = [
            {"text": "ăn 1 bát phở bò", "entities": [
                ent("ăn 1 bát phở bò", "1", "SO_LUONG"), ent("ăn 1 bát phở bò", "bát", "DON_VI"),
                ent("ăn 1 bát phở bò", "phở bò", "MON")]},
            {"text": "kiêng tôm, ăn chay", "entities": [
                ent("kiêng tôm, ăn chay", "kiêng tôm", "KIENG"), ent("kiêng tôm, ăn chay", "ăn chay", "CHE_DO_AN")]},
            {"text": "muốn giảm cân", "entities": [ent("muốn giảm cân", "giảm cân", "MUC_TIEU")]},
        ]
        predicted = [
            {"text": "ăn 1 bát phở bò", "entities": [
                ent("ăn 1 bát phở bò", "1", "SO_LUONG"), ent("ăn 1 bát phở bò", "bát", "DON_VI"),
                ent("ăn 1 bát phở bò", "phở", "MON")]},
            {"text": "kiêng tôm, ăn chay", "entities": [
                ent("kiêng tôm, ăn chay", "tôm", "KIENG"), ent("kiêng tôm, ăn chay", "ăn chay", "CHE_DO_AN")]},
            {"text": "muốn giảm cân", "entities": [ent("muốn giảm cân", "giảm cân", "MUC_TIEU"),
                                                       ent("muốn giảm cân", "muốn", "BUA")]},
        ]
        result = score_entities(gold, predicted)
        self.assertEqual((result["micro"]["tp"], result["micro"]["fp"], result["micro"]["fn"]), (4, 3, 2))
        self.assertAlmostEqual(result["micro"]["f1"], 8 / 13)
        self.assertAlmostEqual(result["macro_observed"]["f1"], 4 / 7)
        self.assertAlmostEqual(result["macro_fixed"]["f1"], 4 / 13)
        self.assertEqual(result["macro_observed"]["per_label"]["MON"]["support"], 1)
        self.assertEqual(result["macro_observed"]["per_label"]["BUA"]["support"], 0)

    def test_wrong_boundary_is_one_false_positive_and_one_false_negative(self):
        text = "phở bò"
        gold = [{"text": text, "entities": [ent(text, "phở bò", "MON")]}]
        predicted = [{"text": text, "entities": [ent(text, "phở", "MON")]}]
        score = score_entities(gold, predicted)["micro"]
        self.assertEqual((score["tp"], score["fp"], score["fn"]), (0, 1, 1))

    def test_duplicate_prediction_counts_as_extra_false_positive(self):
        text = "phở"
        item = ent(text, text, "MON")
        score = score_entities([{"text": text, "entities": [item]}],
                               [{"text": text, "entities": [item, item]}])["micro"]
        self.assertEqual((score["tp"], score["fp"], score["fn"]), (1, 1, 0))

    def test_same_span_in_different_sentence_does_not_match(self):
        gold = [{"text": "phở", "entities": [ent("phở", "phở", "MON")]}]
        predicted = [{"text": "bò", "entities": [ent("bò", "bò", "MON")]}]
        score = score_entities(gold, predicted)["micro"]
        self.assertEqual((score["tp"], score["fp"], score["fn"]), (0, 1, 1))

    def test_empty_inputs_have_explicit_convention(self):
        result = score_entities([], [])
        self.assertIsNone(result["micro"]["f1"])
        self.assertIsNone(result["macro_observed"]["f1"])
        self.assertEqual(result["macro_fixed"]["f1"], 0)
        score = score_entities([{"text": "Ăn", "entities": []}],
                               [{"text": "Ăn", "entities": []}])
        self.assertIsNone(score["micro"]["precision"])
        self.assertEqual(score["macro_fixed"]["f1"], 0)

    def test_rejects_nfd_and_bad_source_slice(self):
        with self.assertRaisesRegex(ValueError, "NFC"):
            score_entities([{"text": "phở", "entities": []}],
                           [{"text": "pho\u0309", "entities": []}])
        with self.assertRaisesRegex(ValueError, "source slice"):
            score_entities([{"text": "phở", "entities": [{"start": 0, "end": 3, "label": "MON", "text": "bò"}]}],
                           [{"text": "phở", "entities": []}])


if __name__ == "__main__":
    unittest.main()
