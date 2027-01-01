"""Ứng dụng web: API FastAPI + giao diện tĩnh (app/static/index.html cho người dùng, app/static/admin.html cho
quản trị viên).

Chạy:  uvicorn app.main:app --port 8000   (từ thư mục gốc của repo)  rồi mở http://localhost:8000

Xác thực: phải đăng nhập mới dùng được. Mọi đường dẫn /api/ trừ PUBLIC_API đều bị chặn ở một chỗ (_guard) nếu không
có phiên của một tài khoản. Mã phiên gửi trong header Authorization: Bearer <mã>. Trang quản trị chỉ dành cho tài khoản
có vai trò admin, tạo bằng scripts/tao_quan_tri.py; không có ngoại lệ cho máy chủ.
"""
import ipaddress
import os
import sys
from pathlib import Path
from typing import Annotated

from fastapi.concurrency import run_in_threadpool
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
from admin import Admin  # noqa: E402
from planner import NoPlan  # noqa: E402
from service import Busy, NotFound, Service, profile_from_parsed  # noqa: E402

# Tắt trang tài liệu API tự sinh: ứng dụng có thể được mở ra Internet qua Cloudflare Tunnel khi cho người khác test
app = FastAPI(title="Gợi ý thực đơn món Việt", version="2.0", docs_url=None, redoc_url=None, openapi_url=None)
svc = Service(os.environ.get("THUC_DON_DB") or ROOT / "data" / "app.db")   # kiểm thử đặt THUC_DON_DB=:memory:
adm = Admin(svc)
STATIC = Path(__file__).resolve().parent / "static"
app.mount("/static", StaticFiles(directory=STATIC), name="static")


MAX_BODY = 256 * 1024                                     # byte; yêu cầu lớn nhất của giao diện chỉ vài chục KB
# Số proxy của nơi triển khai đứng trước ứng dụng (Hugging Face, Render). 0: không tin X-Forwarded-For.
PROXY_HOPS = int(os.environ.get("THUC_DON_PROXY_HOPS") or 0)
PUBLIC_API = {"/api/auth/login", "/api/auth/register", "/api/auth/logout"}
TEMP_OK = "/api/auth/password"                            # đang dùng mật khẩu tạm thì chỉ được đặt mật khẩu mới


@app.middleware("http")
async def _guard(request, call_next):
    path = request.url.path
    size = request.headers.get("content-length", "0")
    if "transfer-encoding" in request.headers or not size.isdigit() or int(size) > MAX_BODY:
        r = JSONResponse({"detail": "Dữ liệu gửi lên quá lớn"}, status_code=413)
    elif path.startswith("/api/") and path not in PUBLIC_API:
        try:
            request.state.uid = await run_in_threadpool(_uid, request)      # đọc CSDL: không để cả máy chủ phải chờ
        except HTTPException as e:
            r = JSONResponse({"detail": e.detail}, status_code=e.status_code, headers=e.headers)
        else:
            r = await call_next(request)
    else:
        r = await call_next(request)
    r.headers["Cache-Control"] = "no-cache" if request.url.path.startswith("/static") or request.url.path in ("/", "/admin") else "no-store"
    r.headers["X-Frame-Options"] = "SAMEORIGIN"
    r.headers["X-Content-Type-Options"] = "nosniff"
    return r


@app.exception_handler(NoPlan)
@app.exception_handler(ValueError)
async def _bad_request(_, e):
    return JSONResponse({"detail": str(e)}, status_code=400)


@app.exception_handler(Busy)
async def _busy(_, e):
    return JSONResponse({"detail": str(e)}, status_code=429)


@app.exception_handler(NotFound)
async def _not_found(_, e):
    return JSONResponse({"detail": str(e)}, status_code=404)


@app.exception_handler(PermissionError)
async def _denied(_, e):
    return JSONResponse({"detail": str(e)}, status_code=401)


# ---------------------------------------------------------------- dữ liệu vào
class ProfileIn(BaseModel):
    sex: str = Field("nu", max_length=20)
    age: int = Field(22, ge=15, le=90)
    weight_kg: float = Field(55, ge=30, le=200)
    height_cm: float = Field(160, ge=120, le=220)
    activity: str = Field("nhe", max_length=20)
    goal: str = Field("giu_can", max_length=20)
    diet: str = Field("can_bang", max_length=40)
    meals: int = Field(4, ge=2, le=6)
    exclude: list[Annotated[str, Field(max_length=80)]] = Field([], max_length=40)
    target_kcal: float | None = Field(None, ge=1000, le=5000)
    budget_vnd: float | None = Field(None, ge=10_000, le=5_000_000)
    macros: dict[str, float] | None = Field(None, max_length=5)


class PantryItem(BaseModel):
    code: str = Field(max_length=20)
    g: float = Field(ge=0, le=100_000)
    exp: str | None = Field(None, max_length=10)


class RegisterIn(BaseModel):
    username: str = Field(max_length=64)
    password: str = Field(max_length=200)
    name: str = Field("", max_length=100)


class LoginIn(BaseModel):
    username: str = Field(max_length=64)
    password: str = Field(max_length=200)


class PasswordIn(BaseModel):
    current: str = Field("", max_length=200)
    new: str = Field(max_length=200)


class MeIn(BaseModel):
    profile: ProfileIn | None = None
    pantry: list[PantryItem] | None = Field(None, max_length=200)
    pantry_base: list[PantryItem] | None = Field(None, max_length=200)   # tủ đang hiện trước khi sửa


class ParseIn(BaseModel):
    text: str = Field(max_length=500)
    profile: dict = {}


class ExcludeIn(BaseModel):
    terms: list[str] = Field(max_length=40)


class PlanIn(BaseModel):
    profile: ProfileIn | None = None                      # chỉ gửi khi người dùng vừa sửa; không gửi: dùng bản đã lưu
    mode: str = "day"
    pantry: list[PantryItem] | None = Field(None, max_length=200)
    start: str | None = None
    seed: int = 0


class DatesIn(BaseModel):
    dates: list[str] = Field(max_length=31)


class MealIn(BaseModel):
    date: str
    meal: str
    dish: str | None = None


class ActIn(MealIn):
    action: str


class ReplaceIn(BaseModel):
    date: str
    meal: str
    dish: str
    new: str


class AddIn(BaseModel):
    date: str
    meal: str
    dish: str
    around: bool = False


class LogIn(BaseModel):
    date: str
    text: str = Field(max_length=500)
    hour: int | None = Field(None, ge=0, le=23)


class ChooseIn(BaseModel):
    date: str
    meal: str
    code: str
    qty: float = Field(1, gt=0, le=10_000)                # mức hợp lý theo đơn vị do service kiểm tra
    unit: str | None = None
    text: str | None = None
    append: bool = False


class DishIn(BaseModel):
    dish: str


Num = float | Annotated[str, Field(max_length=40)] | None   # ô số của trang quản trị; khoảng hợp lệ do admin.py kiểm tra
Word = Annotated[str, Field(max_length=300)]


class IngredientEdit(BaseModel):
    code: Word | None = None
    name: Word = ""
    category: Word = ""
    energy_kcal: Num = None
    protein_g: Num = None
    fat_g: Num = None
    carb_g: Num = None
    price_vnd_kg: Num = None


class LineEdit(BaseModel):
    code: Word
    name: Word | None = None
    default: Num = None
    lo: Num = None
    hi: Num = None


class DishEdit(BaseModel):
    code: Word | None = None
    name: Word = ""
    nhom: Word = ""
    meals: list[Word] = Field([], max_length=10)
    active: bool = True
    lines: list[LineEdit] = Field([], max_length=60)


class DietEdit(BaseModel):
    name: Word | None = None
    description: Word | None = None
    exclude: list[Word] = Field([], max_length=40)
    carb_share: Num = None
    carb_cap_g: Num = None
    fat_share: Num = None
    weekly_limits: dict[Word, Num] = Field({}, max_length=40)


class RoleIn(BaseModel):
    role: str


def _profile(p: ProfileIn):
    return {k: v for k, v in p.model_dump().items() if v is not None}


def _pantry(items):
    return None if items is None else [i.model_dump() for i in items]


# ---------------------------------------------------------------- xác thực
def _token(request: Request):
    h = request.headers.get("authorization", "")
    return h[7:].strip() if h.lower().startswith("bearer ") else ""


def _addr(request: Request):
    """Địa chỉ người gửi. Qua Cloudflare Tunnel thì yêu cầu đến từ chính máy này, kèm header của Cloudflare; yêu cầu từ
    nơi khác tự ghi header đó thì không tin. Sau proxy của nơi triển khai (THUC_DON_PROXY_HOPS) thì đếm từ cuối
    X-Forwarded-For: phần đầu do người gửi tự ghi được. IPv6: cả dải /64 là một người."""
    host = request.client.host if request.client else ""
    hops = [h.strip() for h in ",".join(request.headers.getlist("x-forwarded-for")).split(",") if h.strip()]
    if PROXY_HOPS and len(hops) >= PROXY_HOPS:
        host = hops[-PROXY_HOPS]
    try:
        ip = ipaddress.ip_address(host)
        if ip.is_loopback and request.headers.get("cf-connecting-ip"):
            ip = ipaddress.ip_address(request.headers["cf-connecting-ip"].strip())
    except ValueError:
        return host
    return str(ipaddress.ip_network((ip, 64), strict=False)) if ip.version == 6 else str(ip)


def _uid(request: Request):
    """Kiểm tra phiên; _guard gọi một lần cho mỗi yêu cầu, các hàm xử lý đọc lại ở request.state.uid."""
    uid = svc.user_id(_token(request))
    if not uid:
        raise HTTPException(401, "Hãy đăng nhập để tiếp tục")
    u = svc.store.user(uid)
    if not u["username"]:                                 # phiên dùng thử của bản trước
        raise HTTPException(403, "Hãy tạo tài khoản để tiếp tục. Thực đơn bạn đã lập trên máy này sẽ được giữ lại.",
                            {"X-Reason": "guest"})
    if request.url.path != TEMP_OK and u["pw_temp"]:
        raise HTTPException(403, "Bạn đang dùng mật khẩu tạm, hãy đặt mật khẩu mới", {"X-Reason": "temp"})
    return uid


def _admin(request: Request):
    """Chỉ tài khoản có vai trò admin, kể cả khi truy cập từ chính máy chủ."""
    uid = svc.user_id(_token(request))
    u = svc.store.user(uid) if uid else None
    if not u or not u["username"]:
        raise HTTPException(401, "Hãy đăng nhập bằng tài khoản quản trị")
    if u["role"] != "admin":
        raise HTTPException(403, "Tài khoản này không có quyền quản trị")
    return uid


# ---------------------------------------------------------------- trang
@app.get("/")
def index():
    return FileResponse(STATIC / "index.html")


@app.get("/admin")
def admin_page():
    return FileResponse(STATIC / "admin.html")


@app.get("/api/meta")
def meta():
    return svc.meta()


# ---------------------------------------------------------------- tài khoản
@app.post("/api/auth/register")
def register(body: RegisterIn, request: Request):
    uid, token, kept = svc.sign_up(_token(request), body.username, body.password, body.name, _addr(request))
    return {"token": token, "kept": kept, "me": svc.me(uid)}


@app.post("/api/auth/login")
def login(body: LoginIn, request: Request):
    uid, token = svc.login(body.username, body.password, _addr(request))
    return {"token": token, "me": svc.me(uid)}


@app.post("/api/auth/logout")
def logout(request: Request):
    svc.logout(_token(request))
    return {"ok": True}


@app.post("/api/auth/password")
def change_password(body: PasswordIn, request: Request):
    return {"token": svc.change_password(request.state.uid, body.current, body.new, _addr(request))}


@app.get("/api/me")
def me(request: Request):
    uid = request.state.uid
    return {**svc.me(uid), "is_admin": svc.is_admin(uid)}


@app.put("/api/me")
def save_me(body: MeIn, request: Request):
    changed = svc.update_profile(request.state.uid, _profile(body.profile) if body.profile else None, _pantry(body.pantry),
                                 _pantry(body.pantry_base))
    return {"ok": True, "changed": changed}


# ---------------------------------------------------------------- thực đơn, nhật ký
@app.post("/api/parse")
def parse(body: ParseIn):
    parsed = svc.parse(body.text)
    notes = svc.complete_exclude(parsed)
    return {"parsed": parsed, "profile": profile_from_parsed(parsed, body.profile), "exclude_notes": notes}


@app.post("/api/exclude")
def exclude(body: ExcludeIn):
    return svc.explain_exclude([t[:80] for t in body.terms])


@app.post("/api/plan")
def plan(body: PlanIn, request: Request):
    return svc.plan(request.state.uid, _profile(body.profile) if body.profile else None, body.mode, _pantry(body.pantry), body.start, body.seed)


@app.post("/api/plans")
def plans(body: DatesIn, request: Request):
    return svc.plans(request.state.uid, body.dates)


@app.post("/api/act")
def act(body: ActIn, request: Request):
    return svc.act(request.state.uid, body.date, body.action, body.meal, body.dish)


@app.post("/api/alternatives")
def alternatives(body: MealIn, request: Request):
    return svc.alternatives(request.state.uid, body.date, body.meal, body.dish)


@app.post("/api/replace")
def replace(body: ReplaceIn, request: Request):
    return svc.replace(request.state.uid, body.date, body.meal, body.dish, body.new)


@app.post("/api/pickable")
def pickable(body: MealIn, request: Request):
    return svc.pickable(request.state.uid, body.date, body.meal)


@app.post("/api/add")
def add(body: AddIn, request: Request):
    return svc.add_dish(request.state.uid, body.date, body.meal, body.dish, body.around)


@app.post("/api/frequent")
def frequent(body: MealIn, request: Request):
    return svc.frequent(request.state.uid, body.date, body.meal)


@app.post("/api/ask")
def ask(body: LogIn, request: Request):
    return {"answer": svc.assistant.answer(request.state.uid, body.date, body.text, body.hour)}


@app.post("/api/energy")
def energy(body: ProfileIn):
    return svc.energy(_profile(body))[2]


@app.post("/api/log")
def log(body: LogIn, request: Request):
    return svc.log(request.state.uid, body.date, body.text, body.hour)


@app.post("/api/choose")
def choose(body: ChooseIn, request: Request):
    return svc.choose(request.state.uid, body.date, body.meal, body.code, body.qty, body.unit, body.text, body.append)


@app.post("/api/restore")
def restore(body: DishIn, request: Request):
    return svc.restore(request.state.uid, body.dish)


@app.post("/api/shopping")
def shopping(body: DatesIn, request: Request):
    return svc.shopping(request.state.uid, body.dates)


@app.get("/api/history")
def history(today: str, request: Request, days: int = 30):
    return svc.history(request.state.uid, today, min(max(days, 1), 90))


# ---------------------------------------------------------------- quản trị
def _edit(request, kind, fn):
    """Chạy một chỉnh sửa và ghi lại ai đã sửa gì."""
    who = _admin(request)
    out = fn(who)
    svc.store.event(who, "admin_" + kind, {k: out[k] for k in ("code", "key", "name", "username", "role") if out.get(k)})
    return out


@app.get("/api/admin/overview")
def admin_overview(request: Request):
    _admin(request)
    return adm.overview()


@app.get("/api/admin/users")
def admin_users(request: Request):
    _admin(request)
    return adm.users()


@app.get("/api/export.csv")
def export_csv(request: Request):
    _admin(request)
    return Response(svc.export_csv(), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": 'attachment; filename="du-lieu-khao-sat.csv"'})


@app.post("/api/admin/users/{uid}/role")
def admin_role(uid: str, body: RoleIn, request: Request):
    return _edit(request, "role", lambda who: adm.set_role(who, uid, body.role))


@app.post("/api/admin/users/{uid}/password")
def admin_reset_password(uid: str, request: Request):
    return _edit(request, "password", lambda who: adm.reset_password(who, uid))      # nhật ký không ghi mật khẩu tạm


@app.get("/api/admin/ingredients")
def admin_ingredients(request: Request, q: str = "", scope: str = "used"):
    _admin(request)
    return adm.ingredients(q, scope)


@app.put("/api/admin/ingredients")
def admin_save_ingredient(body: IngredientEdit, request: Request):
    return _edit(request, "ingredient", lambda _: {**adm.save_ingredient(body.code, body.model_dump()), "name": body.name})


@app.delete("/api/admin/ingredients/{code}")
def admin_reset_ingredient(code: str, request: Request):
    return _edit(request, "ingredient_reset", lambda _: adm.reset_ingredient(code))


@app.get("/api/admin/dishes")
def admin_dishes(request: Request):
    _admin(request)
    return adm.dishes()


@app.get("/api/admin/dishes/{code}")
def admin_dish(code: str, request: Request):
    _admin(request)
    return adm.dish(code)


@app.put("/api/admin/dishes")
def admin_save_dish(body: DishEdit, request: Request):
    return _edit(request, "dish", lambda _: adm.save_dish(body.code, body.model_dump()))


@app.delete("/api/admin/dishes/{code}")
def admin_reset_dish(code: str, request: Request):
    return _edit(request, "dish_reset", lambda _: adm.reset_dish(code))


@app.get("/api/admin/diets")
def admin_diets(request: Request):
    _admin(request)
    return adm.diets()


@app.put("/api/admin/diets/{key}")
def admin_save_diet(key: str, body: DietEdit, request: Request):
    return _edit(request, "diet", lambda _: adm.save_diet(key, body.model_dump(exclude_unset=True)))


@app.delete("/api/admin/diets/{key}")
def admin_reset_diet(key: str, request: Request):
    return _edit(request, "diet_reset", lambda _: adm.reset_diet(key))


@app.get("/api/admin/check")
def admin_check(request: Request):
    _admin(request)
    return adm.check()
