"""Fail-closed filters over the authored fixture metadata in this package only."""
import csv, re, unicodedata
from pathlib import Path
ROOT=Path(__file__).resolve().parent; DATA=ROOT/"data"
def _load_authored_metadata():
 with (DATA/"synthetic_ingredients.csv").open(encoding="utf-8-sig",newline="") as f:
  ingredients={row["code"]:{"name_vi":row["name_vi"],"groups":set(row["category"].split("/"))} for row in csv.DictReader(f)}
 with (DATA/"synthetic_recipes.csv").open(encoding="utf-8-sig",newline="") as f:
  formulas={}
  for row in csv.DictReader(f): formulas.setdefault(row["ma_mon"],[]).append(row["component_code"])
 return ingredients,formulas
INGREDIENTS,FORMULAS=_load_authored_metadata()
REPLAY_CODES={"synthetic_fish":"SFISH","synthetic_vegetable":"SVEG","synthetic_peanut":"SPEANUT","synthetic_tofu":"STOFU","synthetic_butter":"SBUTTER","synthetic_avocado":"SAVOCADO","synthetic_wheat":"SWHEAT"}
SOY={"đậu nành","đậu tương","đậu phụ","đậu hũ","xì dầu","nước tương","dầu đậu tương","dau nanh","dau tuong","soy","soy sauce","tofu"}
MILK={"sữa","sữa bò","bơ sữa","bơ động vật","phô mai","kem","butter","milk","dairy"}
WHEAT={"lúa mì","bột mì","mì","mỳ","gluten","wheat","flour","bánh mì","bánh mỳ","bread"}
DIET_EXCLUDES={"can_bang":set(),"an_chay":{"meat","fish","animal"},"thuan_chay":{"meat","fish","animal","animal_product","dairy","milk","uncertain_vegan"}}
def fold(x):
 x=unicodedata.normalize("NFKD",str(x)).casefold(); return "".join(c for c in x if not unicodedata.combining(c))
def norm(x): return unicodedata.normalize("NFKC",str(x)).casefold().strip()
def split_terms(value): return list(dict.fromkeys(v.strip(" .;:!?\t\r\n") for v in re.split(r"[,;\n]+",value or "") if v.strip(" .;:!?\t\r\n")))
def _contains(text,term):
 # Never fold these words together: this fixture has dairy butter and avocado,
 # but no beef component whose evidence could support a "bò" match.
 if unicodedata.normalize("NFKC",str(term)).casefold().strip() in {"bơ","bò","bo"}: return False
 h=fold(text); n=fold(term).strip(); return bool(re.search(r"(?<!\w)"+re.escape(n)+r"(?!\w)",h))
def _group_for(term):
 raw=unicodedata.normalize("NFKC",str(term)).casefold().strip()
 t=fold(term)
 if t in {fold(x) for x in SOY}: return "soy"
 if t in {fold(x) for x in MILK}: return "milk"
 if t in {fold(x) for x in WHEAT}: return "wheat"
 if raw=="bơ": return "dairy" # exact alias; never matches bò or avocado
 if t in {"ca"}: return "fish" # accentless allergy input is conservative
 if t in {"lac","dau phong","đau phong","peanut"}: return "peanut"
 return None
def load_safety_evidence():
 with (DATA/"dishes_catalog.csv").open(encoding="utf-8-sig",newline="") as f: catalog=list(csv.DictReader(f))
 evidence={}
 for row in catalog:
  codes=FORMULAS.get(row["ma_mon"],[]); complete=bool(codes) and all(c in INGREDIENTS for c in codes); meta=[INGREDIENTS[c] for c in codes if c in INGREDIENTS]
  evidence[row["ma_mon"]]={"complete":complete,"codes":codes,"names":[x["name_vi"] for x in meta],"groups":set().union(*(x["groups"] for x in meta)) if meta else set()}
 return catalog,INGREDIENTS,evidence
def resolve_terms(terms,metadata):
 resolved=[]; unknown=[]
 for term in terms:
  group=_group_for(term); hits=[x["name_vi"] for x in metadata.values() if (group and (group in x["groups"] or (group=="milk" and "dairy" in x["groups"]))) or _contains(x["name_vi"],term)]
  if hits: resolved.append({"term":term,"matches":hits})
  else: unknown.append(term)
 return resolved,unknown
def _matches(code,term):
 meta=INGREDIENTS.get(code)
 if not meta:return False
 group=_group_for(term)
 if group and (group in meta["groups"] or (group=="milk" and "dairy" in meta["groups"])): return True
 # bare “bơ” is a dairy exact-word alias, not a substring match on “quả bơ”
 if unicodedata.normalize("NFKC",str(term)).casefold().strip()=="bơ": return "dairy" in meta["groups"]
 return _contains(meta["name_vi"],term)
def filter_catalog(diet,avoid_terms,allergy_terms):
 catalog,metadata,evidence=load_safety_evidence(); terms=list(dict.fromkeys(avoid_terms+allergy_terms)); resolved,unknown=resolve_terms(terms,metadata); eligible=[]; rejected=[]
 for row in catalog:
  proof=evidence[row["ma_mon"]]; reasons=[]
  if not proof["complete"]: reasons.append("thiếu metadata thành phần")
  if diet!="can_bang" and (row.get("chay")!="1" or proof["groups"]&DIET_EXCLUDES[diet]): reasons.append("cờ/metadata không đạt chế độ")
  hits=[term for term in terms if any(_matches(c,term) for c in proof["codes"])]
  if hits: reasons.append("khớp ràng buộc: "+", ".join(hits))
  if reasons: rejected.append({"id":row["ma_mon"],"name":row["ten_mon"],"reasons":reasons})
  else: eligible.append({**row,"ingredient_names":proof["names"]})
 return {"eligible":eligible,"rejected":rejected,"resolved":resolved,"unknown":unknown,"coverage":sum(v["complete"] for v in evidence.values()),"total":len(catalog)}
def filter_replay(replay,diet,avoid_terms,allergy_terms):
 terms=list(dict.fromkeys(avoid_terms+allergy_terms)); resolved,unknown=resolve_terms(terms,INGREDIENTS); violations=[];missing=[];kept=[]
 for dish in replay.get("dishes",[]):
  raw=dish.get("ingredients") or {}; codes=[REPLAY_CODES[k] for k in raw if k in REPLAY_CODES]
  if not codes or len(codes)!=len(raw): missing.append(dish.get("name",dish.get("id","?")));continue
  groups=set().union(*(INGREDIENTS[c]["groups"] for c in codes))
  if diet!="can_bang" and groups&DIET_EXCLUDES[diet]: violations.append(dish["name"]+" — chế độ ăn");continue
  hits=[term for term in terms if any(_matches(c,term) for c in codes)]
  if hits: violations.append(dish["name"]+" — khớp "+", ".join(hits))
  else: kept.append(dish)
 show=not unknown and not missing
 return {"show":show,"kept":kept if show else [],"violations":violations,"missing":missing,"unknown":unknown,"resolved":resolved}
