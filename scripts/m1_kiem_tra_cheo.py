"""Kiểm tra chéo F1 thực thể của M1: chấm lại bằng bộ chấm độc lập của Porsona (src/nlp_metrics.py, so đúng vị trí ký tự
và nhãn) bên cạnh seqeval (so theo nhãn BIO). Hai cách phải ra cùng số.   -> results/m1_kiem_tra_cheo.json"""
import json
import sys
from pathlib import Path

from seqeval.metrics import f1_score

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
from nlp_metrics import score_entities  # noqa: E402
from nlu import CrfNLU, RuleNLU, load_split, spans_from_tags, tokenize  # noqa: E402


def records(rows, tags):
    return [{"text": r["text"], "entities": [{"start": s, "end": e, "label": lb, "text": r["text"][s:e]}
                                             for lb, s, e in spans_from_tags(tokenize(r["text"]), t)]}
            for r, t in zip(rows, tags)]


def main():
    saved = json.loads((ROOT / "results" / "m1_nlu.json").read_text(encoding="utf-8"))
    test = load_split("test")
    hand = [r for r in test if r["source"] == "viet_tay"]
    out = {}
    for name, model in (("Luật (từ điển + regex)", RuleNLU()), ("CRF", CrfNLU(**saved["crf_chosen"]).fit(load_split("train")))):
        for part, rows in (("test", test), ("test_viet_tay", hand)):
            tags = model.predict_tags([r["tokens"] for r in rows])
            m = score_entities(records(rows, [r["tags"] for r in rows]), records(rows, tags))["micro"]
            row = {"bo_cham_porsona": round(m["f1"], 4), "seqeval": round(float(f1_score([r["tags"] for r in rows], tags)), 4),
                   "trong_bao_cao": saved["results"][name][part]["ner_f1_micro"], "dung": m["tp"], "thua": m["fp"], "sot": m["fn"]}
            row["khop"] = bool(row["bo_cham_porsona"] == row["seqeval"] == row["trong_bao_cao"])
            out.setdefault(name, {})[part] = row
            print(name, part, row)
    (ROOT / "results" / "m1_kiem_tra_cheo.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
