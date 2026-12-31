import os
import json
import time
import calendar
import logging
import importlib.util
import base64
import hashlib
import hmac
import uuid
from logging.handlers import RotatingFileHandler
from collections import defaultdict, deque
from datetime import datetime, date, timedelta, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path
from random import choice
import re
from io import BytesIO
from threading import Lock
from urllib.parse import urlparse
import psycopg2
from psycopg2 import OperationalError
from psycopg2 import pool
from psycopg2.extras import RealDictCursor, Json, execute_values
from fastapi import FastAPI, HTTPException, File, UploadFile, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, RedirectResponse, JSONResponse, PlainTextResponse, Response, HTMLResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, model_validator
from typing import Optional, List, Literal, Tuple, Dict
from dotenv import load_dotenv
from passlib.hash import bcrypt

from breakfast_sveta import (
    BreakfastChatRequest,
    BreakfastChatResponse,
    BreakfastLogRequest,
    breakfast_chat,
    breakfast_log_event,
    resolve_breakfast_dir,
)
from dream_interpret import DreamInterpretRequest, DreamInterpretResponse, interpret_dream
from buddy_alerts_core import (
    ensure_buddy_alerts_schema,
    fan_out_steps_success_100,
    fetch_buddy_notifications,
    get_buddy_alert_settings,
    patch_buddy_alert_settings,
    count_unread_buddy_alerts,
    mark_buddy_notification_read,
)
from vk.events import insert_event as vk_insert_event
from feed_core import (
    day_offer,
    decide_day,
    ensure_feed_posts,
    list_visible_posts,
    mark_support_read,
    moscow_today,
    publish_achievement,
    record_day_activity_if_complete,
    reaction_notices,
    set_feed_reaction,
    unread_support_count,
)
import showcase_contacts
from feed_demo import bell_keeps, list_collective_samples, list_day_finale_samples, list_demo, set_demo_reaction
from feed_demo_data import REACTIONS as DEMO_REACTIONS
from support_phrases import FAVORITE_JUBILEE_PHRASES
import fulfillment_core
import resident_profile
import tim_advice_core
from uuid import UUID
from resident_activity import (
    ensure_resident_activity,
    note_resident_activity,
    reaction_kind,
    series_done_kind,
    step_mark_kind,
)
from html import escape as html_escape
from public_media import light_file
from starlette.middleware.gzip import GZipMiddleware

# bcrypt принимает пароль не длиннее 72 байт; длинные обрезаем, чтобы не было 500 при входе/регистрации
def _step_title_series_key(title: Optional[str]) -> str:
    """Базовое имя шага без суффикса вида « (3/12)» — для группировки серий и mass-update без series_id."""
    if not title:
        return ""
    t = str(title).strip()
    return re.sub(r"\s*\(\d+/\d+\)\s*$", "", t).strip()


def _deadline_iso_db(val) -> Optional[str]:
    if val is None:
        return None
    if hasattr(val, "isoformat"):
        if hasattr(val, "date"):
            return val.date().isoformat()
        return str(val.isoformat())[:10]
    s = str(val)
    return s[:10] if len(s) >= 10 else None


def _bcrypt_password(password: str) -> str:
    if not password:
        return password
    b = password.encode("utf-8")
    if len(b) <= 72:
        return password
    return b[:72].decode("utf-8", errors="replace")

# 1. Загружаем секреты из файла .env
load_dotenv()

# Узкая защищённая сессия: закрытые фото, видимость мечт и управление связями бадди.
SESSION_COOKIE_NAME = "island_session"
SESSION_TTL_SECONDS = 30 * 24 * 60 * 60


def _session_cookie_secure() -> bool:
    """По умолчанию cookie только по HTTPS. Для локального стенда: SESSION_COOKIE_SECURE=0."""
    raw = (os.getenv("SESSION_COOKIE_SECURE") or "1").strip().lower()
    return raw not in ("0", "false", "no", "off")


def _session_secret() -> bytes:
    secret = (os.getenv("SESSION_SECRET") or "").strip()
    if len(secret) < 32:
        raise HTTPException(status_code=503, detail="Защищённая сессия не настроена")
    return secret.encode("utf-8")


def _session_token(user_id: int, *, expires_at: Optional[int] = None) -> str:
    expires = int(expires_at or (time.time() + SESSION_TTL_SECONDS))
    payload = f"v1:{int(user_id)}:{expires}".encode("ascii")
    signature = hmac.new(_session_secret(), payload, hashlib.sha256).digest()
    sig = base64.urlsafe_b64encode(signature).decode("ascii").rstrip("=")
    return payload.decode("ascii") + ":" + sig


def _session_user_id(request: Request, *, required: bool = True) -> Optional[int]:
    raw = (request.cookies.get(SESSION_COOKIE_NAME) or "").strip()
    if not raw:
        if required:
            raise HTTPException(status_code=401, detail="Войдите заново для защищённого действия")
        return None
    try:
        version, user_raw, expires_raw, signature = raw.split(":", 3)
        payload = f"{version}:{user_raw}:{expires_raw}".encode("ascii")
        expected = hmac.new(_session_secret(), payload, hashlib.sha256).digest()
        actual = base64.urlsafe_b64decode(signature + "=" * (-len(signature) % 4))
        if version != "v1" or not hmac.compare_digest(actual, expected):
            raise ValueError("bad signature")
        if int(expires_raw) < int(time.time()):
            raise ValueError("expired")
        user_id = int(user_raw)
        if user_id <= 0:
            raise ValueError("bad user")
        return user_id
    except HTTPException:
        raise
    except Exception:
        if required:
            raise HTTPException(status_code=401, detail="Сессия истекла. Войдите заново")
        return None


def _set_session_cookie(response: Response, user_id: int) -> None:
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=_session_token(user_id),
        max_age=SESSION_TTL_SECONDS,
        httponly=True,
        secure=_session_cookie_secure(),
        samesite="lax",
        path="/",
    )


def _require_session_user(request: Request, claimed_user_id: Optional[int] = None) -> int:
    actor_id = int(_session_user_id(request, required=True) or 0)
    if claimed_user_id is not None and actor_id != int(claimed_user_id):
        raise HTTPException(status_code=403, detail="Сессия не соответствует пользователю")
    return actor_id


def _normalize_product_url(value: Optional[str]) -> Optional[str]:
    raw = (value or "").strip()
    if not raw:
        return None
    if len(raw) > 2048:
        raise HTTPException(status_code=400, detail="Ссылка слишком длинная")
    parsed = urlparse(raw)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise HTTPException(status_code=400, detail="Ссылка должна начинаться с http:// или https://")
    return raw


def _measure_decimal(value) -> Optional[Decimal]:
    if value is None or value == "":
        return None
    try:
        result = Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError):
        raise HTTPException(status_code=400, detail="Некорректное числовое значение")
    if not result.is_finite():
        raise HTTPException(status_code=400, detail="Числовое значение должно быть конечным")
    return result


def _measured_progress(initial, current, target) -> float:
    start = _measure_decimal(initial)
    now = _measure_decimal(current)
    goal = _measure_decimal(target)
    if start is None or now is None or goal is None:
        return 0.0
    if goal == start:
        return 100.0 if now == goal else 0.0
    pct = ((now - start) / (goal - start)) * Decimal("100")
    return float(max(Decimal("0"), min(Decimal("100"), pct)))


def _measure_reached(initial, current, target) -> bool:
    """Цель достигнута с учётом направления: рост и снижение считаются отдельно от шагов."""
    start = _measure_decimal(initial)
    now = _measure_decimal(current)
    goal = _measure_decimal(target)
    if start is None or now is None or goal is None:
        return False
    if goal == start:
        return now == goal
    if goal > start:
        return now >= goal
    return now <= goal


def _format_measure(value) -> str:
    number = _measure_decimal(value)
    if number is None:
        return "не указано"
    text = format(number, "f")
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return text or "0"


def _measure_incomplete_detail(unit, current, target) -> str:
    suffix = f" {unit}" if unit else ""
    current_text = "не указан" if _measure_decimal(current) is None else f"{_format_measure(current)}{suffix}"
    target_text = "не указана" if _measure_decimal(target) is None else f"{_format_measure(target)}{suffix}"
    return f"Сейчас {current_text}, цель {target_text}. Числовой результат ещё не достигнут."


def _insert_measure_log(cur, dream_id: int, user_id: int, old_value, new_value, unit):
    cur.execute(
        """INSERT INTO dream_measure_log (dream_id, user_id, old_value, new_value, unit)
           VALUES (%s, %s, %s, %s, %s)
           RETURNING id, created_at""",
        (dream_id, user_id, old_value, new_value, unit),
    )
    return cur.fetchone()


def _step_progress(steps: list[dict]) -> float:
    active = [s for s in (steps or []) if not s.get("deleted")]
    if not active:
        return 0.0
    done = sum(1 for s in active if s.get("completed"))
    return float((Decimal(done) / Decimal(len(active))) * Decimal("100"))


# 2. Создаем Диспетчера
app = FastAPI()
ENABLE_SPECIAL_BOOKS_IN_SCHEDULE = False


@app.middleware("http")
async def island_request_log_middleware(request: Request, call_next):
    started = time.time()
    try:
        response = await call_next(request)
        ms = (time.time() - started) * 1000
        if response.status_code >= 500:
            app_logger.error(
                "HTTP %s %s -> %s (%.0fms)",
                request.method, request.url.path, response.status_code, ms,
            )
        elif ms >= 3000:
            app_logger.warning("SLOW %s %s (%.0fms)", request.method, request.url.path, ms)
        return response
    except Exception:
        app_logger.exception("UNHANDLED %s %s", request.method, request.url.path)
        raise

BASE_DIR = Path(__file__).resolve().parent
LOG_DIR = BASE_DIR / "logs"
LOG_DIR.mkdir(parents=True, exist_ok=True)


def _setup_app_logging() -> logging.Logger:
    """File + console logging for prod debugging (logs/app.log in repo volume)."""
    logger = logging.getLogger("island")
    if logger.handlers:
        return logger
    logger.setLevel(logging.INFO)
    fmt = logging.Formatter("%(asctime)s %(levelname)s %(message)s")
    fh = RotatingFileHandler(LOG_DIR / "app.log", maxBytes=2_000_000, backupCount=5, encoding="utf-8")
    fh.setFormatter(fmt)
    sh = logging.StreamHandler()
    sh.setFormatter(fmt)
    logger.addHandler(fh)
    logger.addHandler(sh)
    return logger


app_logger = _setup_app_logging()
_HTML_NO_CACHE = {"Cache-Control": "no-cache, must-revalidate"}
_SW_NO_CACHE = {
    "Cache-Control": "no-cache, no-store, must-revalidate",
    "Service-Worker-Allowed": "/",
}


def _app_frontend_version() -> str:
    """Номер из `.app-version` в index.html — для версии PWA cache / sw.js."""
    try:
        html = (Path(__file__).parent / "index.html").read_text(encoding="utf-8")
        m = re.search(r'class="app-version"[^>]*>(\d+)<', html)
        return m.group(1) if m else "0"
    except Exception:
        return "0"

@app.get("/landing", include_in_schema=False)
def landing_root_redirect():
    """Без слэша → /landing/ (index.html через StaticFiles)."""
    return RedirectResponse(url="/landing/", status_code=307)

# Каталоги: медиа (аватары) и статика (картинки для фона и т.п.)
MEDIA_DIR = BASE_DIR / "media"
AVATARS_DIR = MEDIA_DIR / "avatars"
AVATARS_DIR.mkdir(parents=True, exist_ok=True)
PRIVATE_MEDIA_DIR = BASE_DIR / "private_media"
DREAM_PHOTOS_DIR = PRIVATE_MEDIA_DIR / "dreams"
DREAM_PHOTOS_DIR.mkdir(parents=True, exist_ok=True)
EXAMPLES_DIR = BASE_DIR / "examples"
app.mount("/media", StaticFiles(directory=str(MEDIA_DIR)), name="media")
if EXAMPLES_DIR.is_dir():
    app.mount("/examples", StaticFiles(directory=str(EXAMPLES_DIR)), name="examples")
ASSETS_UI_DIR = BASE_DIR / "assets" / "ui"

@app.get("/assets/ui/showcase-dream-placeholder.png", include_in_schema=False)
def showcase_placeholder_image():
    """Готовый файл ростка, без перекодирования. Браузер может держать его неделю."""
    return FileResponse(
        ASSETS_UI_DIR / "showcase-dream-placeholder.png",
        media_type="image/png",
        headers={"Cache-Control": "public, max-age=604800"},
    )

if ASSETS_UI_DIR.is_dir():
    app.mount("/assets/ui", StaticFiles(directory=str(ASSETS_UI_DIR)), name="assets_ui")
ASSETS_ICONS_DIR = BASE_DIR / "assets" / "icons"
if ASSETS_ICONS_DIR.is_dir():
    app.mount("/assets/icons", StaticFiles(directory=str(ASSETS_ICONS_DIR)), name="assets_icons")
LANDING_DIR = BASE_DIR / "sites" / "landing"
if LANDING_DIR.is_dir():
    app.mount("/landing", StaticFiles(directory=str(LANDING_DIR), html=True), name="landing")
BREAKFAST_DIR = resolve_breakfast_dir()


@app.get("/breakfast", include_in_schema=False)
def breakfast_root_redirect():
    return RedirectResponse(url="/breakfast/", status_code=307)


if BREAKFAST_DIR.is_dir():
    app.mount("/breakfast", StaticFiles(directory=str(BREAKFAST_DIR), html=True), name="breakfast")

TIM_DIR = BASE_DIR / "sites" / "tim"


@app.get("/tim", include_in_schema=False)
def tim_root_redirect():
    """Без слэша → /tim/ (index.html через StaticFiles)."""
    return RedirectResponse(url="/tim/", status_code=307)


if TIM_DIR.is_dir():
    app.mount("/tim", StaticFiles(directory=str(TIM_DIR), html=True), name="tim")

STAT_DIR = BASE_DIR / "sites" / "stat"
CHAT_DIR = BASE_DIR / "chat"
CHAT_LABELS_FILE = CHAT_DIR / "labels.json"


@app.get("/stat", include_in_schema=False)
def stat_root_redirect():
    return RedirectResponse(url="/stat/", status_code=307)


_stat_snapshot_builder = None


def _get_stat_snapshot_builder():
    global _stat_snapshot_builder
    if _stat_snapshot_builder is not None:
        return _stat_snapshot_builder
    path = BASE_DIR / "scripts" / "build_stat_snapshot.py"
    if not path.is_file():
        raise RuntimeError("build_stat_snapshot.py not found")
    spec = importlib.util.spec_from_file_location("build_stat_snapshot", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    _stat_snapshot_builder = mod
    return mod


@app.get("/stat/api/snapshot.json", include_in_schema=False)
def stat_snapshot_api():
    """Актуальный снимок /stat/ из БД (без cron и статического JSON)."""
    try:
        mod = _get_stat_snapshot_builder()
        conn = mod._connect()
        try:
            with conn.cursor() as cur:
                payload = mod.build_snapshot(cur)
        finally:
            conn.close()
        return JSONResponse(
            payload,
            headers={"Cache-Control": "no-store, max-age=0"},
        )
    except Exception as e:
        app_logger.exception("stat_snapshot_api failed")
        raise HTTPException(status_code=500, detail=str(e))


if STAT_DIR.is_dir():
    app.mount("/stat", StaticFiles(directory=str(STAT_DIR), html=True), name="stat")

if CHAT_DIR.is_dir():
    app.mount("/chat", StaticFiles(directory=str(CHAT_DIR)), name="chat")


@app.get("/result.html", include_in_schema=False)
def chat_result_labeling_page():
    """Разметка чата марафона (Telegram export)."""
    path = CHAT_DIR / "result.html"
    if not path.is_file():
        raise HTTPException(status_code=404, detail="result.html not found")
    return FileResponse(path, headers=_HTML_NO_CACHE)


@app.get("/api/chat-labels", include_in_schema=False)
def get_chat_labels():
    if not CHAT_LABELS_FILE.is_file():
        return {"version": 1, "labels": {}, "comments": {}}
    try:
        return json.loads(CHAT_LABELS_FILE.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        raise HTTPException(status_code=500, detail="labels.json corrupted")


@app.post("/api/chat-labels", include_in_schema=False)
async def save_chat_labels(request: Request):
    try:
        body = await request.json()
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid JSON")
    if not isinstance(body, dict):
        raise HTTPException(status_code=400, detail="Expected object")
    labels = body.get("labels")
    comments = body.get("comments")
    if not isinstance(labels, dict) or not isinstance(comments, dict):
        raise HTTPException(status_code=400, detail="labels and comments must be objects")
    payload = {
        "version": 1,
        "updated_at": datetime.now(timezone.utc).isoformat(),
        "labels": {str(k): v for k, v in labels.items() if v in ("simple", "report", "manifest")},
        "comments": {str(k): str(v)[:2000] for k, v in comments.items() if str(v).strip()},
    }
    CHAT_DIR.mkdir(parents=True, exist_ok=True)
    CHAT_LABELS_FILE.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return {"ok": True, "updated_at": payload["updated_at"], "labels_count": len(payload["labels"])}

# --- БЛОК БЕЗОПАСНОСТИ (CORS) ---
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"], # Разрешить всем
    allow_methods=["*"], # Разрешить любые методы
    allow_headers=["*"], # Разрешить любые заголовки
)
app.add_middleware(GZipMiddleware, minimum_size=500)


@app.middleware("http")
async def public_resource_headers(request: Request, call_next):
    view = request.query_params.get("view")
    if request.method == "GET" and request.url.path.startswith("/media/derived/"):
        return PlainTextResponse("Not Found", status_code=404)
    if request.method == "GET" and view in ("card", "avatar", "feed"):
        prepared = _public_image_file(request, view)
        if prepared is not None:
            return prepared
    response = await call_next(request)
    path = request.url.path
    if (
        response.status_code == 200
        and "cache-control" not in response.headers
        and path.endswith((".css", ".js", ".png", ".jpg", ".jpeg", ".webp", ".svg", ".ico"))
        and path.startswith(("/assets/ui/", "/assets/icons/", "/media/", "/tim/", "/examples/"))
    ):
        response.headers["Cache-Control"] = "public, max-age=86400"
    return response
# -------------------------------

# Пул соединений с БД (Connection Pool) — переиспользуем соединения вместо создания нового на каждый запрос
# Один процесс uvicorn. У PostgreSQL max_connections=25 и 3 места reserved для суперпользователя,
# обычным ролям доступны 22 слота. Их же делят другие базы того же кластера (wallet, bookhub_prod, kikas),
# служебные подключения и короткое пересечение при перезапуске приложения.
# 8 соединений на процесс оставляют запас остальным клиентам и не превышают лимит кластера.
DB_POOL_MAX = 8
db_pool = None

def _db_conn_kwargs():
    """Параметры подключения к БД (host, user, password, ...)."""
    conn_kw = dict(
        host=os.getenv("DB_HOST"),
        user=os.getenv("DB_USER"),
        password=os.getenv("DB_PASS"),
        dbname=os.getenv("DB_NAME"),
        cursor_factory=RealDictCursor,
        connect_timeout=15,
        keepalives=1,
        keepalives_idle=30,
    )
    if os.getenv("DB_PORT"):
        conn_kw["port"] = int(os.getenv("DB_PORT"))
    sslmode = (os.getenv("DB_SSLMODE") or "").strip()
    if sslmode:
        conn_kw["sslmode"] = sslmode
    return conn_kw

def _connect_with_retry(max_attempts=3):
    """Подключение к БД с повтором при SSL/сетевых ошибках."""
    for attempt in range(max_attempts):
        try:
            return psycopg2.connect(**_db_conn_kwargs())
        except OperationalError as e:
            if attempt < max_attempts - 1 and ("SSL" in str(e) or "closed" in str(e).lower()):
                time.sleep(1.5 * (attempt + 1))
                continue
            raise
    return None

@app.on_event("startup")
def startup_event():
    global db_pool
    if not os.getenv("DB_HOST"):
        return  # Локальный запуск без БД (например, только статика)
    for attempt in range(3):
        try:
            conn_kw = _db_conn_kwargs()
            db_pool = psycopg2.pool.ThreadedConnectionPool(
                minconn=1,
                maxconn=DB_POOL_MAX,
                **conn_kw,
            )
            # Политика дневника: успешные отметки шагов не храним в events (только рефлексия/комментарии).
            _purge_success_step_events()
            _ensure_resident_activity_epoch()
            return
        except OperationalError as e:
            if attempt < 2 and ("SSL" in str(e) or "closed" in str(e).lower()):
                time.sleep(1.5 * (attempt + 1))
                continue
            print("⚠ Пул БД не создан:", e)
            break
        except Exception as e:
            print("⚠ Пул БД не создан:", e)
            break

@app.on_event("shutdown")
def shutdown_event():
    global db_pool
    if db_pool:
        try:
            db_pool.closeall()
        except Exception:
            pass
        db_pool = None

def _return_conn(conn, discard=False):
    """Вернуть соединение в пул или закрыть. discard=True — отбросить сломанное (SSL closed и т.п.), не возвращать в пул."""
    if conn is None:
        return
    try:
        if not discard:
            try:
                conn.rollback()
            except Exception:
                pass
        if db_pool is not None:
            db_pool.putconn(conn, close=discard)
        else:
            conn.close()
    except Exception:
        pass

# Модели данных
class UserLogin(BaseModel):
    phone: str
    password: str

class UserRegister(BaseModel):
    name: str
    surname: str
    phone: str
    city: str
    password: str
    telegram: Optional[str] = None
    vk: Optional[str] = None
    contact_max: Optional[str] = None
    contact_whatsapp: Optional[str] = None
    email: Optional[str] = None

class UserCreate(BaseModel):
    full_name: str
    phone: str
    city: str
    password: str

class UserUpdate(BaseModel):
    full_name: Optional[str] = None
    phone: Optional[str] = None
    city: Optional[str] = None
    password: Optional[str] = None


class PwaInstallDeviceBody(BaseModel):
    installation_id: UUID
    source: Literal["automatic", "manual"] = "automatic"
    platform: Optional[str] = None
    browser_context: Optional[str] = None


class TimAdviceActionBody(BaseModel):
    action_id: UUID
    advice_code: str = Field(min_length=1, max_length=120)
    action: str = Field(min_length=1, max_length=40)
    installation_id: Optional[UUID] = None
    payload: dict = Field(default_factory=dict)

class DreamCreate(BaseModel):
    user_id: int
    dream: str
    status_id: Optional[int] = 1  # 1 = planned (справочник dreams_statuses)
    category_id: Optional[int] = None
    deadline: Optional[str] = None  # YYYY-MM-DD
    price: Optional[float] = None  # рубли
    is_public: Optional[bool] = True  # по умолчанию открытая (витрина)
    product_url: Optional[str] = None
    measure_enabled: Optional[bool] = False
    measure_unit: Optional[str] = None
    measure_current: Optional[Decimal] = None
    measure_target: Optional[Decimal] = None

LIBRARY_PILOT_OWNER_ID = 1
LIBRARY_PILOT_DREAM_ID = 269
LIBRARY_PILOT_READING_START = date(2026, 1, 1)
LIBRARY_MAX_READING_TARGET = 9_007_199_254_740_991  # Exact integer in the browser.


class DreamUpdate(BaseModel):
    dream: Optional[str] = None
    status_id: Optional[int] = None
    category_id: Optional[int] = None
    deadline: Optional[str] = None  # YYYY-MM-DD or null to clear
    price: Optional[float] = None  # рубли
    is_public: Optional[bool] = None
    rule_code: Optional[str] = None   # например 'books_reading'
    settings: Optional[dict] = None  # например {"minutes_per_day": 15}
    product_url: Optional[str] = None
    measure_enabled: Optional[bool] = None
    measure_unit: Optional[str] = None
    measure_initial: Optional[Decimal] = None
    measure_current: Optional[Decimal] = None
    measure_target: Optional[Decimal] = None
    confirm_incomplete_measure: Optional[bool] = None
    archived: Optional[bool] = None
    library_reading_target: Optional[int] = Field(default=None, strict=True, gt=0, le=LIBRARY_MAX_READING_TARGET)


class MeasureUpdate(BaseModel):
    value: Decimal

class FeedDayBody(BaseModel):
    publish: bool
    day: Optional[date] = None
    include_diary_comments: bool = False
    photos: Optional[Dict[str, str]] = None

class FeedAchievementBody(BaseModel):
    dream_id: int
    old_value: Optional[float] = None
    new_value: float

class FeedDemoReactionBody(BaseModel):
    post_id: int
    reaction: str

class ReadingStep(BaseModel):
    amount: Decimal = Field(gt=0, max_digits=10, decimal_places=3)
    unit: Literal["minute", "hour", "page", "chapter"]
    period: Literal["day", "week", "month"]


class StepCreate(BaseModel):
    title: str
    reading_step: Optional[ReadingStep] = None
    deadline: Optional[str] = None  # YYYY-MM-DD
    start_time: Optional[str] = None  # HH:MM
    end_time: Optional[str] = None    # HH:MM
    series_id: Optional[str] = None
    series_index: Optional[int] = None
    series_total: Optional[int] = None

class StepBatchItem(BaseModel):
    deadline: str  # YYYY-MM-DD
    series_index: int

class StepBatchCreate(BaseModel):
    """Пакетное создание серии шагов — один HTTP-запрос, одна транзакция."""
    title: str
    reading_step: Optional[ReadingStep] = None
    series_id: str
    steps: List[StepBatchItem]
    start_time: Optional[str] = None
    end_time: Optional[str] = None
    series_total: Optional[int] = None

class FinanceStepsCreate(BaseModel):
    """Тело запроса для создания шагов финцели (анкета «Добавить шаги»)."""
    target_amount: float  # целевая сумма в рублях
    end_date: str  # YYYY-MM-DD — дата окончания периода (определяет год и последний месяц)
    due_day: int = 31  # число каждого месяца для дедлайна шага (1–31)
    distribution: str = "equal"  # equal | custom
    monthly_amounts: Optional[List[float]] = None  # при custom: явный список из 12 сумм по месяцам
    formula: Optional[dict] = None  # при custom: { "first_month_zero": true, "second_month_amount": float, "multiplier": float }

class StepUpdate(BaseModel):
    dream_id: Optional[int] = None  # Изменение связи с мечтой не поддерживается.
    title: Optional[str] = None
    reading_step: Optional[ReadingStep] = None
    completed: Optional[bool] = None
    deadline: Optional[str] = None  # YYYY-MM-DD
    start_time: Optional[str] = None  # HH:MM
    end_time: Optional[str] = None    # HH:MM
    series_id: Optional[str] = None
    series_index: Optional[int] = None
    series_total: Optional[int] = None
    scope: Optional[str] = None  # single | all_series
    deleted: Optional[bool] = None  # мягкое удаление / восстановление
    fact_amount: Optional[float] = None  # для шагов финцели — фактический взнос за период
    waived: Optional[bool] = None  # «не выполнен» (минус); только одиночный шаг, не all_series
    note: Optional[str] = None  # текст в dreams_steps_events (дневник), не колонка шага

class DiaryFreeEntryBody(BaseModel):
    message: str
    linked_dream_ids: Optional[List[int]] = None
    linked_step_ids: Optional[List[int]] = None


class DiaryEventUpdate(BaseModel):
    message: str
    linked_dream_ids: Optional[List[int]] = None
    linked_step_ids: Optional[List[int]] = None


class BuddyRequestCreate(BaseModel):
    to_user_id: int

class BuddyRequestUpdate(BaseModel):
    status: str  # accepted | declined

class BuddyLinkUpdateBody(BaseModel):
    viewer_id: int
    subject_id: int
    can_write: bool

class BuddyAlertSettingsPatch(BaseModel):
    share_steps: Optional[bool] = None
    share_reports: Optional[bool] = None
    receive_steps: Optional[bool] = None
    receive_reports: Optional[bool] = None
    daily_alert_at: Optional[str] = None
    timezone: Optional[str] = None

class DailyReportSentBody(BaseModel):
    user_id: int
    report_date: str
    send_method: str  # copy | share

class DreamBookUpdate(BaseModel):
    title: Optional[str] = None
    author: Optional[str] = None
    status: Optional[str] = None
    started_at: Optional[str] = None  # YYYY-MM-DD
    deadline: Optional[str] = None
    finished_at: Optional[str] = None

    @model_validator(mode="before")
    @classmethod
    def reject_manual_step_link(cls, data):
        if isinstance(data, dict) and "linked_step_id" in data:
            raise ValueError("Шаги библиотеки определяются статусом книги")
        return data


class DreamBookCreate(DreamBookUpdate):
    title: str
    status: Optional[str] = "planned"  # planned | reading | listening | finished


class DreamBookLogCreate(BaseModel):
    date: str  # YYYY-MM-DD
    minutes_spent: Optional[int] = None
    pages_read: Optional[int] = None

class RoadmapItemCreate(BaseModel):
    text: str
    section: Optional[str] = ""
    initiator: Optional[str] = ""

class RoadmapItemUpdate(BaseModel):
    status: Optional[str] = None  # plan | in_progress | done
    text: Optional[str] = None
    section: Optional[str] = None
    initiator: Optional[str] = None

class RoadmapAccept(BaseModel):
    step: int
    max_accepted: bool = True


class BotReportSaveBody(BaseModel):
    telegram_id: int
    user_id: Optional[int] = None
    report_date: str
    source: str
    raw: Optional[dict] = None
    daily: Optional[dict] = None
    manifest_items: Optional[List[dict]] = None
    matches: Optional[List[dict]] = None
    review_items: Optional[List[dict]] = None
    patterns: Optional[List[dict]] = None
    snapshot: Optional[dict] = None

ALLOWED_BOOK_STATUSES = {"planned", "reading", "listening", "finished"}

def _normalize_book_status(value: Optional[str]) -> str:
    st = (value or "planned").strip().lower()
    if st not in ALLOWED_BOOK_STATUSES:
        raise HTTPException(status_code=400, detail="status должен быть planned|reading|listening|finished")
    return st

READING_BOOK_STATUS = {"read": "reading", "listen": "listening"}


def _reading_step_title(settings, books=None):
    action = settings["action"]
    verb = "Слушать" if action == "listen" else "Читать"
    amount = Decimal(settings["amount"])
    number = format(amount.normalize(), "f").replace(".", ",")
    units = {"minute": ("минуте", "минуты", "минут"),
             "hour": ("часу", "часа", "часов"),
             "page": ("странице", "страницы", "страниц"),
             "chapter": ("главе", "главы", "глав")}
    whole = int(amount)
    if amount != whole:
        form = 1
    elif 11 <= whole % 100 <= 14:
        form = 2
    else:
        last = whole % 10
        form = 0 if last == 1 else 1 if 2 <= last <= 4 else 2
    unit = units[settings["unit"]][form]
    period = {"day": "в день", "week": "в неделю", "month": "в месяц"}[settings["period"]]
    target = ""
    if books is not None:
        status = READING_BOOK_STATUS[action]
        titles = [book["title"] for book in books if book["status"] == status]
        if len(titles) == 1:
            target = f' книгу «{titles[0]}»'
        elif titles:
            target = f" одну из {len(titles)} книг"
    return f"{verb}{target} по {number} {unit} {period}"


def _reading_display_title(settings, books, *, marked):
    if marked:
        return settings.get("marked_title") or _reading_step_title(settings)
    return _reading_step_title(settings, books)


def _lock_library_schedule(cur, dream_id):
    """Ровно один писатель на библиотеку для изменения книг и их расписания."""
    cur.execute(
        """SELECT id FROM dreams
           WHERE id = %s AND rule_code = 'books_reading'
             AND settings->'library_mode' = 'true'::jsonb
           FOR NO KEY UPDATE""",
        (dream_id,),
    )
    return cur.fetchone() is not None


def _library_active_books(cur, dream_id):
    cur.execute(
        """SELECT status, title FROM dream_books
           WHERE dream_id = %s AND status IN ('reading', 'listening')""",
        (dream_id,),
    )
    return cur.fetchall()


def _require_library_norm_dates_available(cur, dream_id, title, deadlines, *, except_id=0):
    # Частичный индекс штатных шагов не покрывает скрытые нормы.
    cur.execute(
        """SELECT 1 FROM dreams_steps
           WHERE dream_id = %s AND title = %s AND deadline = ANY(%s::date[]) AND id <> %s
             AND (NOT COALESCE(deleted, false) OR reading_step ? 'inactive')
           LIMIT 1""",
        (dream_id, title, deadlines, except_id),
    )
    if cur.fetchone():
        raise HTTPException(status_code=409, detail="Норма на одну из этих дат уже существует")


def _library_companion_series(series_id, action):
    return f"library:{action}:{series_id}" if series_id else None


def _sync_library_schedule(cur, dream_id):
    """Основная строка хранит календарь нормы. Вторая появляется при активации другого действия."""
    statuses = {book["status"] for book in _library_active_books(cur, dream_id)}
    today = moscow_today()
    cur.execute(
        """SELECT id, reading_step, deleted, completed, waived, sort_order, deadline,
                  start_time, end_time, series_id, series_index, series_total
           FROM dreams_steps
           WHERE dream_id = %s AND reading_step IS NOT NULL
             AND (deadline IS NULL OR deadline >= %s)""",
        (dream_id, today),
    )
    rows = cur.fetchall()
    # Перенесённое или удалённое второе действие остаётся самостоятельной записью.
    cur.execute(
        """SELECT reading_step->>'source_id' AS source_id FROM dreams_steps
           WHERE dream_id = %s AND reading_step ? 'source_id'""",
        (dream_id,),
    )
    companions = {int(row["source_id"]) for row in cur.fetchall()}
    hidden_ids, restored_ids, new_rows = [], [], []
    for row in rows:
        settings = row["reading_step"]
        hidden = settings.get("inactive", False)
        if row["deleted"] and not hidden:
            continue
        active = READING_BOOK_STATUS[settings["action"]] in statuses
        if hidden and active:
            restored_ids.append(row["id"])
        elif not hidden and not active and not (row["completed"] or row["waived"]):
            hidden_ids.append(row["id"])
        if "source_id" in settings or row["id"] in companions:
            continue
        other_action = "listen" if settings["action"] == "read" else "read"
        if READING_BOOK_STATUS[other_action] not in statuses:
            continue
        other_settings = {"action": other_action, "source_id": row["id"]}
        other_settings.update({key: settings[key] for key in ("amount", "unit", "period")})
        new_rows.append((
            dream_id, _reading_step_title(other_settings), row["sort_order"], row["deadline"],
            row["start_time"], row["end_time"], _library_companion_series(row["series_id"], other_action),
            row["series_index"], row["series_total"], Json(other_settings),
        ))
    if hidden_ids:
        cur.execute(
            """UPDATE dreams_steps SET deleted = true, reading_step = reading_step || '{"inactive": true}'
               WHERE id = ANY(%s)""", (hidden_ids,),
        )
    if restored_ids:
        cur.execute(
            """UPDATE dreams_steps SET deleted = false, reading_step = reading_step - 'inactive'
               WHERE id = ANY(%s)""", (restored_ids,),
        )
    if new_rows:
        execute_values(
            cur,
            """INSERT INTO dreams_steps (dream_id, title, sort_order, deadline, start_time, end_time,
                                          series_id, series_index, series_total, reading_step)
               VALUES %s""",
            new_rows,
        )


def _update_library_plan(cur, dream_id, updated_ids, settings, sync_schedule):
    # Отметки и снимки названий завершённых действий не переименовываются.
    cur.execute(
        """SELECT id, reading_step, deadline, start_time, end_time, series_id, series_index, series_total
           FROM dreams_steps WHERE id = ANY(%s) AND NOT completed AND NOT waived""",
        (updated_ids,),
    )
    for changed in cur.fetchall():
        reading = changed["reading_step"]
        source_id = reading.get("source_id", changed["id"])
        cur.execute(
            """SELECT id, reading_step, deadline FROM dreams_steps
               WHERE dream_id = %s AND reading_step IS NOT NULL AND NOT completed AND NOT waived
                 AND (NOT COALESCE(deleted, false) OR reading_step ? 'inactive')
                 AND (id = %s OR reading_step->>'source_id' = %s)""",
            (dream_id, source_id, str(source_id)),
        )
        for step in cur.fetchall():
            config = dict(step["reading_step"], **settings)
            title = _reading_step_title(config)
            deadline = changed["deadline"] if sync_schedule else step["deadline"]
            if deadline:
                _require_library_norm_dates_available(cur, dream_id, title, [deadline], except_id=step["id"])
            values = [Json(config), title]
            schedule_sql = ""
            if sync_schedule and step["id"] != changed["id"]:
                series_id = changed["series_id"]
                if "source_id" in reading and series_id:
                    series_id = series_id.removeprefix(f"library:{reading['action']}:")
                if "source_id" in config:
                    series_id = _library_companion_series(series_id, config["action"])
                schedule_sql = ", deadline = %s, start_time = %s, end_time = %s, series_id = %s, series_index = %s, series_total = %s"
                values.extend([changed["deadline"], changed["start_time"], changed["end_time"],
                               series_id, changed["series_index"], changed["series_total"]])
            cur.execute(
                "UPDATE dreams_steps SET reading_step = %s, title = %s" + schedule_sql + " WHERE id = %s",
                values + [step["id"]],
            )


def _snapshot_library_marks(cur, dream_id, ids, books):
    cur.execute(
        """SELECT id, reading_step, completed, waived FROM dreams_steps
           WHERE dream_id = %s AND id = ANY(%s)""",
        (dream_id, ids),
    )
    for row in cur.fetchall():
        settings = row["reading_step"]
        if row["completed"] or row["waived"]:
            if settings.get("marked_title"):
                continue
            settings["marked_title"] = _reading_step_title(settings, books)
        elif not settings.pop("marked_title", None):
            continue
        cur.execute("UPDATE dreams_steps SET reading_step = %s WHERE id = %s", (Json(settings), row["id"]))


def _step_row_to_dict(s):
    """Одна строка dreams_steps -> dict для API (единообразный набор полей)."""
    dl = s.get("deadline")
    plan = s.get("plan_amount")
    fact = s.get("fact_amount")
    item = {
        "id": s["id"],
        "title": s["title"],
        "completed": bool(s["completed"]),
        "deadline": str(dl) if dl else None,
        "start_time": str(s.get("start_time"))[:5] if s.get("start_time") else None,
        "end_time": str(s.get("end_time"))[:5] if s.get("end_time") else None,
        "series_id": s.get("series_id"),
        "series_index": s.get("series_index"),
        "series_total": s.get("series_total"),
        "deleted": bool(s.get("deleted", False)),
        "plan_amount": float(plan) if plan is not None else None,
        "fact_amount": float(fact) if fact is not None else None,
        "waived": bool(s.get("waived", False)),
    }
    if s.get("reading_step") is not None:
        item["reading_step"] = {key: s["reading_step"][key] for key in ("action", "amount", "unit", "period")}
    return item


def _insert_step_event_safe(cur, step_id: int, dream_id: int, editor_id: int, event_type: str, message: Optional[str] = None) -> bool:
    """Запись в дневник; при отсутствии таблицы не ломает транзакцию. False = дубликат за сегодня."""
    if message and message.strip():
        if _diary_event_duplicate_exists(cur, editor_id, message.strip(), step_id, [], []):
            return False
    cur.execute("SAVEPOINT sp_step_evt")
    try:
        cur.execute(
            """INSERT INTO dreams_steps_events (step_id, dream_id, user_id, event_type, message)
               VALUES (%s, %s, %s, %s, %s)""",
            (step_id, dream_id, editor_id, event_type, message),
        )
        cur.execute("RELEASE SAVEPOINT sp_step_evt")
        return True
    except Exception:
        cur.execute("ROLLBACK TO SAVEPOINT sp_step_evt")
        return False


def _insert_journal_event_safe(
    cur,
    step_id: int,
    dream_id: int,
    editor_id: int,
    message: str,
    linked_dream_ids: Optional[List[int]] = None,
    linked_step_ids: Optional[List[int]] = None,
) -> bool:
    """Свободная запись дневника (event_type=journal) с JSON-привязками. False = дубликат за сегодня."""
    ld = [int(x) for x in (linked_dream_ids or []) if x and int(x) > 0]
    ls = [int(x) for x in (linked_step_ids or []) if x and int(x) > 0]
    if _diary_event_duplicate_exists(cur, editor_id, message, step_id, ld, ls):
        return False
    cur.execute("SAVEPOINT sp_journal_evt")
    try:
        cur.execute(
            """INSERT INTO dreams_steps_events
               (step_id, dream_id, user_id, event_type, message, linked_dream_ids, linked_step_ids)
               VALUES (%s, %s, %s, 'journal', %s, %s, %s)""",
            (step_id, dream_id, editor_id, message, Json(ld), Json(ls)),
        )
        cur.execute("RELEASE SAVEPOINT sp_journal_evt")
        return True
    except psycopg2.ProgrammingError:
        cur.execute("ROLLBACK TO SAVEPOINT sp_journal_evt")
        if _diary_event_duplicate_exists(cur, editor_id, message, step_id, [], []):
            return False
        cur.execute(
            """INSERT INTO dreams_steps_events (step_id, dream_id, user_id, event_type, message)
               VALUES (%s, %s, %s, 'journal', %s)""",
            (step_id, dream_id, editor_id, message),
        )
        return True
    except Exception:
        cur.execute("ROLLBACK TO SAVEPOINT sp_journal_evt")
        raise


def _touch_user_last_seen(cur, user_id: int) -> None:
    """Фиксация последней активности в ЛК (миграция mig_users_last_seen_stat_exclude)."""
    if not user_id:
        return
    try:
        cur.execute("UPDATE users SET last_seen_at = NOW() WHERE id = %s", (int(user_id),))
    except psycopg2.ProgrammingError:
        try:
            cur.connection.rollback()
        except Exception:
            pass


def _diary_event_duplicate_exists(
    cur,
    user_id: int,
    message: str,
    step_id: int,
    linked_dream_ids: Optional[List[int]] = None,
    linked_step_ids: Optional[List[int]] = None,
) -> bool:
    """Одинаковый текст + те же привязки + тот же step_id в один календарный день (UTC)."""
    ld = [int(x) for x in (linked_dream_ids or []) if x and int(x) > 0]
    ls = [int(x) for x in (linked_step_ids or []) if x and int(x) > 0]
    cur.execute("SAVEPOINT diary_duplicate_check")
    try:
        cur.execute(
            """SELECT 1 FROM dreams_steps_events
               WHERE user_id = %s AND message = %s AND step_id = %s
                 AND (created_at AT TIME ZONE 'UTC')::date = (NOW() AT TIME ZONE 'UTC')::date
                 AND COALESCE(linked_dream_ids, '[]'::jsonb) = %s::jsonb
                 AND COALESCE(linked_step_ids, '[]'::jsonb) = %s::jsonb
               LIMIT 1""",
            (user_id, message, step_id, Json(ld), Json(ls)),
        )
    except psycopg2.errors.UndefinedColumn:
        cur.execute("ROLLBACK TO SAVEPOINT diary_duplicate_check")
        cur.execute(
            """SELECT 1 FROM dreams_steps_events
               WHERE user_id = %s AND message = %s AND step_id = %s
                 AND (created_at AT TIME ZONE 'UTC')::date = (NOW() AT TIME ZONE 'UTC')::date
               LIMIT 1""",
            (user_id, message, step_id),
        )
    duplicate = cur.fetchone() is not None
    cur.execute("RELEASE SAVEPOINT diary_duplicate_check")
    return duplicate


def _normalize_id_list(raw: Optional[List[int]]) -> List[int]:
    out: List[int] = []
    seen = set()
    for x in raw or []:
        try:
            n = int(x)
        except (TypeError, ValueError):
            continue
        if n > 0 and n not in seen:
            seen.add(n)
            out.append(n)
    return out


def _validate_diary_links_for_user(cur, user_id: int, dream_ids: List[int], step_ids: List[int]) -> None:
    if dream_ids:
        cur.execute(
            """SELECT id FROM dreams WHERE user_id = %s AND id = ANY(%s)""",
            (user_id, dream_ids),
        )
        found = {int(r["id"]) for r in cur.fetchall()}
        missing = [d for d in dream_ids if d not in found]
        if missing:
            raise HTTPException(status_code=400, detail="Некорректная мечта в привязке")
    if step_ids:
        cur.execute(
            """SELECT s.id FROM dreams_steps s
               JOIN dreams d ON d.id = s.dream_id
               WHERE d.user_id = %s AND s.id = ANY(%s) AND COALESCE(s.deleted, false) = false""",
            (user_id, step_ids),
        )
        found = {int(r["id"]) for r in cur.fetchall()}
        missing = [s for s in step_ids if s not in found]
        if missing:
            raise HTTPException(status_code=400, detail="Некорректный шаг в привязке")


def _enrich_event_link_titles(cur, events: List[dict]) -> List[dict]:
    dream_ids: set = set()
    step_ids: set = set()
    for ev in events:
        for did in ev.get("linked_dream_ids") or []:
            dream_ids.add(int(did))
        for sid in ev.get("linked_step_ids") or []:
            step_ids.add(int(sid))
    dream_titles: dict = {}
    step_titles: dict = {}
    if dream_ids:
        cur.execute(
            "SELECT id, COALESCE(NULLIF(TRIM(dream), ''), NULLIF(TRIM(title), ''), '') AS t FROM dreams WHERE id = ANY(%s)",
            (list(dream_ids),),
        )
        for r in cur.fetchall():
            dream_titles[int(r["id"])] = (r.get("t") or "").strip() or ("Мечта #" + str(r["id"]))
    if step_ids:
        cur.execute(
            "SELECT id, COALESCE(NULLIF(TRIM(title), ''), '') AS t FROM dreams_steps WHERE id = ANY(%s)",
            (list(step_ids),),
        )
        for r in cur.fetchall():
            step_titles[int(r["id"])] = (r.get("t") or "").strip() or ("Шаг #" + str(r["id"]))
    for ev in events:
        ev["linked_dream_titles"] = [
            dream_titles.get(int(d), "Мечта #" + str(d)) for d in (ev.get("linked_dream_ids") or [])
        ]
        ev["linked_step_titles"] = [
            step_titles.get(int(s), "Шаг #" + str(s)) for s in (ev.get("linked_step_ids") or [])
        ]
    return events


def _purge_success_step_events() -> None:
    """Удаляет из dreams_steps_events «удачные» события (completed / series_completed)."""
    conn = None
    try:
        conn = get_db_connection()
        with conn.cursor() as cur:
            cur.execute(
                "DELETE FROM dreams_steps_events WHERE event_type IN ('completed', 'series_completed')"
            )
        conn.commit()
    except Exception:
        if conn:
            try:
                conn.rollback()
            except Exception:
                pass
    finally:
        _return_conn(conn)


def _load_steps(cur, dream_ids, *, include_deleted: bool = False):
    """Загружает шаги по списку dream_id. Возвращает dict dream_id -> list of step dict.

    По умолчанию только deleted=false (лёгкий кабинет). include_deleted=True —
    все шаги, включая soft-deleted (для вкладки «Удал.»).

    Раньше при ProgrammingError на «широком» SELECT (нет plan_amount/fact_amount или др.)
    срабатывал fallback без deadline — в ЛК все шаги без дат. Теперь перебираем запросы
    с меньшим набором колонок, пока один не выполнится.
    """
    out = {}
    if not dream_ids:
        return out
    deleted_sql = "" if include_deleted else " AND COALESCE(deleted, false) = false"
    queries = [
        "SELECT dream_id, id, title, completed, sort_order, deadline, start_time, end_time, series_id, series_index, series_total, deleted, plan_amount, fact_amount, waived, to_jsonb(dreams_steps)->'reading_step' AS reading_step FROM dreams_steps WHERE dream_id = ANY(%s)"
        + deleted_sql
        + " ORDER BY dream_id, sort_order, id",
        "SELECT dream_id, id, title, completed, sort_order, deadline, start_time, end_time, series_id, series_index, series_total, deleted, plan_amount, fact_amount FROM dreams_steps WHERE dream_id = ANY(%s)"
        + deleted_sql
        + " ORDER BY dream_id, sort_order, id",
        "SELECT dream_id, id, title, completed, sort_order, deadline, start_time, end_time, series_id, series_index, series_total, deleted FROM dreams_steps WHERE dream_id = ANY(%s)"
        + deleted_sql
        + " ORDER BY dream_id, sort_order, id",
        "SELECT dream_id, id, title, completed, sort_order, deadline, start_time, end_time, deleted FROM dreams_steps WHERE dream_id = ANY(%s)"
        + deleted_sql
        + " ORDER BY dream_id, sort_order, id",
        "SELECT dream_id, id, title, completed, sort_order, deadline, start_time, end_time FROM dreams_steps WHERE dream_id = ANY(%s)"
        + deleted_sql
        + " ORDER BY dream_id, sort_order, id",
        "SELECT dream_id, id, title, completed, sort_order, deadline FROM dreams_steps WHERE dream_id = ANY(%s)"
        + deleted_sql
        + " ORDER BY dream_id, sort_order, id",
    ]
    for sql in queries:
        try:
            cur.execute(sql, (dream_ids,))
            for s in cur.fetchall():
                reading = s.get("reading_step") or {}
                if reading.get("inactive"):
                    continue
                item = _step_row_to_dict(s)
                if reading.get("marked_title") and (item["completed"] or item["waived"]):
                    item["marked_reading_title"] = reading["marked_title"]
                out.setdefault(s["dream_id"], []).append(item)
            return out
        except psycopg2.ProgrammingError:
            try:
                cur.connection.rollback()
            except Exception:
                pass
            continue
    # Схема без deadline (крайне старая): только названия
    try:
        cur.execute(
            "SELECT dream_id, id, title, completed, sort_order FROM dreams_steps WHERE dream_id = ANY(%s)"
            + deleted_sql
            + " ORDER BY dream_id, sort_order, id",
            (dream_ids,),
        )
        for s in cur.fetchall():
            did = s["dream_id"]
            if did not in out:
                out[did] = []
            out[did].append({
                "id": s["id"], "title": s["title"], "completed": bool(s["completed"]),
                "deadline": None, "start_time": None, "end_time": None, "series_id": None, "series_index": None, "series_total": None, "deleted": False,
                "plan_amount": None, "fact_amount": None, "waived": False,
            })
    except psycopg2.ProgrammingError:
        try:
            cur.connection.rollback()
        except Exception:
            pass
    return out

def _load_books(cur, dream_ids):
    """Загружает книги по dream_id для мечт с rule_code=books_reading."""
    out = {}
    if not dream_ids:
        return out
    try:
        cur.execute(
            """SELECT id, dream_id, title, author, status, started_at, deadline, finished_at
               FROM dream_books WHERE dream_id = ANY(%s)
               ORDER BY dream_id, COALESCE(started_at, deadline, '9999-12-31'), id""",
            (dream_ids,),
        )
    except psycopg2.ProgrammingError:
        cur.connection.rollback()
        return out
    for book in cur.fetchall():
        out.setdefault(book["dream_id"], []).append(_library_book_response(book))
    return out


def _library_book_response(book):
    return {
        "id": book["id"],
        "title": book["title"] or "",
        "author": book["author"],
        "status": book["status"] or "planned",
        "started_at": str(book["started_at"]) if book.get("started_at") else None,
        "deadline": str(book["deadline"]) if book.get("deadline") else None,
        "finished_at": str(book["finished_at"]) if book.get("finished_at") else None,
    }


def _schedule_items_standard(cur, user_id: int, date_from: str, date_to: str, *, show_reading_books=False):
    """Пункты расписания из обычных шагов (dreams_steps): дедлайн в диапазоне [date_from, date_to]."""
    items = []
    sql_with_waived = (
        """SELECT d.id AS dream_id, s.id AS source_id, s.title, s.deadline AS date, s.completed,
                          to_jsonb(s)->'reading_step' AS reading_step,
                          to_jsonb(s)->>'start_time' AS start_time, to_jsonb(s)->>'end_time' AS end_time
               FROM dreams d
               JOIN dreams_steps s ON s.dream_id = d.id
               WHERE d.user_id = %s AND d.deleted_at IS NULL AND s.deadline IS NOT NULL
                 AND s.deadline >= %s AND s.deadline <= %s
                 AND COALESCE(s.deleted, false) = false
                 AND COALESCE(s.waived, false) = false
               ORDER BY s.deadline, s.id"""
    )
    sql_no_waived = (
        """SELECT d.id AS dream_id, s.id AS source_id, s.title, s.deadline AS date, s.completed,
                          to_jsonb(s)->'reading_step' AS reading_step,
                          to_jsonb(s)->>'start_time' AS start_time, to_jsonb(s)->>'end_time' AS end_time
               FROM dreams d
               JOIN dreams_steps s ON s.dream_id = d.id
               WHERE d.user_id = %s AND d.deleted_at IS NULL AND s.deadline IS NOT NULL
                 AND s.deadline >= %s AND s.deadline <= %s
                 AND COALESCE(s.deleted, false) = false
               ORDER BY s.deadline, s.id"""
    )
    params = (user_id, date_from, date_to)
    for sql in (sql_with_waived, sql_no_waived):
        try:
            cur.execute(sql, params)
            rows = cur.fetchall()
            library_ids = {r["dream_id"] for r in rows if r.get("reading_step")}
            books = _load_books(cur, list(library_ids)) if library_ids else {}
            for r in rows:
                item = {
                    "dream_id": r["dream_id"],
                    "source_type": "step",
                    "source_id": r["source_id"],
                    "title": r["title"] or "",
                    "date": str(r["date"]),
                    "completed": bool(r["completed"]),
                }
                if r.get("reading_step"):
                    active = books.get(r["dream_id"], [])
                    status = READING_BOOK_STATUS[r["reading_step"]["action"]]
                    if not r["completed"] and not any(book["status"] == status for book in active):
                        continue
                    item["title"] = _reading_display_title(
                        r["reading_step"], active, marked=bool(r["completed"])
                    ) if show_reading_books else r["title"]
                    item["start_time"] = (r.get("start_time") or "")[:5] or None
                    item["end_time"] = (r.get("end_time") or "")[:5] or None
                items.append(item)
            break
        except psycopg2.ProgrammingError:
            try:
                cur.connection.rollback()
            except Exception:
                pass
    return items

def _schedule_items_books(cur, user_id: int, date_from: str, date_to: str):
    """Виртуальные пункты расписания из активных книг (reading/listening): по одной строке на день в [started_at, deadline]."""
    from datetime import datetime, timedelta
    items = []
    try:
        cur.execute(
            """SELECT d.id AS dream_id, d.settings,
               b.id AS book_id, b.title AS book_title, b.status AS book_status, b.started_at, b.deadline
               FROM dreams d
               JOIN dream_books b ON b.dream_id = d.id
               WHERE d.user_id = %s AND d.rule_code = 'books_reading'
                 AND b.status IN ('reading', 'listening')
                 AND b.started_at IS NOT NULL AND b.deadline IS NOT NULL
                 AND b.deadline >= %s AND b.started_at <= %s""",
            (user_id, date_from, date_to),
        )
        rows = cur.fetchall()
        if not rows:
            return items
        cur.execute(
            """SELECT book_id, date FROM dream_books_log
               WHERE book_id = ANY(%s) AND date >= %s AND date <= %s""",
            (list({r["book_id"] for r in rows}), date_from, date_to),
        )
        log_done = {(r["book_id"], str(r["date"])) for r in cur.fetchall()}
    except psycopg2.ProgrammingError:
        return items
    d_from = datetime.strptime(date_from, "%Y-%m-%d").date()
    d_to = datetime.strptime(date_to, "%Y-%m-%d").date()
    for r in rows:
        dream_id = r["dream_id"]
        book_id = r["book_id"]
        book_title = r["book_title"] or "Книга"
        status = r["book_status"] or "reading"
        started = r["started_at"]
        deadline = r["deadline"]
        if isinstance(started, str):
            started = datetime.strptime(started[:10], "%Y-%m-%d").date()
        if isinstance(deadline, str):
            deadline = datetime.strptime(deadline[:10], "%Y-%m-%d").date()
        settings = r.get("settings") or {}
        if isinstance(settings, str):
            try:
                import json
                settings = json.loads(settings) if settings else {}
            except Exception:
                settings = {}
        mins = settings.get("minutes_per_day", 15)
        prefix = "Слушать" if status == "listening" else "Читать"
        title = f"{prefix} «{book_title}» ({mins} мин)"
        day_start = max(started, d_from)
        day_end = min(deadline, d_to)
        d = day_start
        while d <= day_end:
            date_str = d.strftime("%Y-%m-%d")
            completed = (book_id, date_str) in log_done
            items.append({
                "dream_id": dream_id,
                "source_type": "book",
                "source_id": book_id,
                "title": title,
                "date": date_str,
                "completed": completed,
            })
            d += timedelta(days=1)
    return items

def _ensure_resident_activity_epoch():
    """Фиксирует дату полноценного учёта при первом запуске. Повтор дату не двигает."""
    conn = None
    try:
        conn = get_db_connection()
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            ensure_resident_activity(cur)
        conn.commit()
    except Exception as e:
        print("⚠ Учёт активности не подготовлен:", e)
        if conn:
            try:
                conn.rollback()
            except Exception:
                pass
    finally:
        _return_conn(conn)


def _log_db_failure(action: str, exc: Exception, dream_id: Optional[int] = None, user_id: Optional[int] = None) -> None:
    """Пишет тип и короткое сообщение ошибки. Пароли, cookie и тела запросов не записываются."""
    message = " ".join(str(exc).split())[:240]
    lowered = message.lower()
    if any(token in lowered for token in ("password", "passwd", "secret", "cookie", "token", "authorization")):
        message = type(exc).__name__
    app_logger.error(
        "%s failed dream_id=%s user_id=%s %s: %s",
        action,
        dream_id,
        user_id,
        type(exc).__name__,
        message,
    )


def _get_pooled_connection():
    """Берёт соединение из пула. Если пул занят, ждёт свободное место до 2 секунд."""
    deadline = time.time() + 2.0
    while True:
        try:
            return db_pool.getconn()
        except pool.PoolError:
            if time.time() >= deadline:
                raise
            time.sleep(0.05)


def get_db_connection():
    """Берёт соединение из пула. Валидирует его (SELECT 1); при SSL/connection closed — отбрасывает и повторяет до 3 раз."""
    if db_pool is None:
        return _connect_with_retry()
    for attempt in range(3):
        conn = None
        try:
            conn = _get_pooled_connection()
            with conn.cursor() as cur:
                cur.execute("SELECT 1")
            return conn
        except OperationalError as e:
            if conn is not None:
                try:
                    db_pool.putconn(conn, close=True)
                except Exception:
                    pass
            if attempt < 2 and ("SSL" in str(e) or "closed" in str(e).lower() or "connection" in str(e).lower()):
                time.sleep(0.5 * (attempt + 1))
                continue
            raise
    return None


BOT_RATE_LIMIT_PER_SEC = 5
BOT_RATE_WINDOW_SECONDS = 1.0
_bot_rate_lock = Lock()
_bot_rate_hits = defaultdict(deque)


def _require_bot_api_key(request: Request) -> str:
    expected = (os.getenv("BOT_API_KEY") or "").strip()
    if not expected:
        raise HTTPException(status_code=503, detail="BOT_API_KEY не задан в окружении")
    provided = (request.headers.get("X-Api-Key") or "").strip()
    if not provided or provided != expected:
        raise HTTPException(status_code=401, detail="Unauthorized")
    return provided


def _enforce_bot_rate_limit(request: Request, api_key: str) -> None:
    client_ip = (request.client.host if request.client else "") or "unknown"
    source_key = f"{api_key}:{client_ip}:{request.url.path}"
    now = time.monotonic()
    with _bot_rate_lock:
        bucket = _bot_rate_hits[source_key]
        threshold = now - BOT_RATE_WINDOW_SECONDS
        while bucket and bucket[0] <= threshold:
            bucket.popleft()
        if len(bucket) >= BOT_RATE_LIMIT_PER_SEC:
            raise HTTPException(
                status_code=429,
                detail="Too Many Requests",
                headers={"Retry-After": "1"},
            )
        bucket.append(now)


def _parse_iso_date_or_400(value: str, field_name: str = "report_date") -> str:
    iso = (value or "").strip()
    if not re.match(r"^\d{4}-\d{2}-\d{2}$", iso):
        raise HTTPException(status_code=400, detail=f"Некорректный формат {field_name}: YYYY-MM-DD")
    try:
        datetime.strptime(iso, "%Y-%m-%d")
    except ValueError:
        raise HTTPException(status_code=400, detail=f"Некорректная дата {field_name}")
    return iso


def _parse_marathon_month_or_400(value: str) -> str:
    month = (value or "").strip()
    if not re.match(r"^\d{4}-\d{2}$", month):
        raise HTTPException(status_code=400, detail="marathon_month должен быть в формате YYYY-MM")
    y, m = month.split("-")
    if int(m) < 1 or int(m) > 12:
        raise HTTPException(status_code=400, detail="marathon_month содержит неверный месяц")
    return f"{y}-{m}"


def _resolve_user_by_telegram(cur, telegram_id: int, forced_user_id: Optional[int]) -> int:
    tg = str(int(telegram_id))
    if forced_user_id is not None:
        cur.execute("SELECT id, telegram FROM users WHERE id = %s", (forced_user_id,))
        row = cur.fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Пользователь не найден")
        if (str(row.get("telegram") or "").strip() or "") != tg:
            raise HTTPException(status_code=400, detail="Конфликт user_id и telegram_id")
        return int(row["id"])
    cur.execute("SELECT id FROM users WHERE telegram = %s", (tg,))
    row = cur.fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Пользователь с таким telegram_id не найден")
    return int(row["id"])


def _to_bool_flag(value: Optional[bool], default: bool) -> bool:
    if value is None:
        return default
    return bool(value)

def _share_origin(request: Request) -> str:
    host = request.headers.get("x-forwarded-host") or request.headers.get("host") or "islanddream.ru"
    proto = request.headers.get("x-forwarded-proto") or "https"
    return f"{proto}://{host.split(',')[0].strip()}"


def _share_abs(request: Request, path: str) -> str:
    if path.startswith("http://") or path.startswith("https://"):
        return path
    if not path.startswith("/"):
        path = "/" + path
    return _share_origin(request) + path


def _share_clip(text: str, limit: int = 180) -> str:
    clean = " ".join(str(text or "").split())
    if len(clean) <= limit:
        return clean
    return clean[: limit - 1].rstrip() + "…"


def _share_default(request: Request) -> dict:
    return {
        "title": "Остров исполнения желаний",
        "description": "Социальная сеть, где мечты превращаются в шаги и поддержку жителей Острова.",
        "image": _share_abs(request, "/assets/icons/icon-512.png"),
        "url": _share_abs(request, request.url.path),
        "type": "website",
    }


def _share_post_image(post: dict) -> str:
    payload = post.get("payload") or {}
    for key in ("image", "photo_url", "single_image"):
        value = payload.get(key)
        if isinstance(value, str) and value.startswith("/"):
            return value
    for dream in payload.get("dreams") or []:
        value = dream.get("photo_url") if isinstance(dream, dict) else None
        if isinstance(value, str) and value.startswith("/"):
            return value
    avatar = post.get("avatar_path")
    if avatar:
        return "/media/" + str(avatar).lstrip("/")
    return "/assets/icons/icon-512.png"


def _share_meta(request: Request, kind: str, item_id: Optional[int]) -> dict:
    meta = _share_default(request)
    if kind == "feed":
        meta["title"] = "Лента Острова"
        meta["description"] = "Открытые публикации жителей Острова: мечты, шаги и поддержка."
        return meta
    if kind not in ("post", "resident") or not item_id:
        return meta
    conn = None
    try:
        conn = get_db_connection()
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            if kind == "post":
                posts, _ = list_visible_posts(cur, None, public=True, post_id=item_id)
                if not posts:
                    return meta
                post = posts[0]
                payload = post.get("payload") or {}
                author = post.get("author") or "Житель Острова"
                title = payload.get("title") or payload.get("kind") or payload.get("author")
                if not title and payload.get("dreams"):
                    title = (payload["dreams"][0] or {}).get("title")
                meta["title"] = _share_clip(f"{author}: {title}" if title else str(author), 90)
                if post.get("type") == "fulfillment" and payload.get("title"):
                    meta["description"] = _share_clip("Мечта сбылась. " + str(payload.get("title")))
                elif payload.get("text"):
                    meta["description"] = _share_clip(payload.get("text"))
                else:
                    meta["description"] = _share_clip(f"Публикация {author} на Острове.")
                image = _share_post_image(post)
                if image.startswith("/media/"):
                    image = "/public-media/" + image[len("/media/"):]
                sep = "&" if "?" in image else "?"
                meta["image"] = _share_abs(request, image + sep + "view=card")
                meta["type"] = "article"
            else:
                cur.execute(
                    """
                    SELECT u.name, u.surname, u.avatar_path
                    FROM users u
                    WHERE u.id = %s
                      AND EXISTS (
                        SELECT 1 FROM dreams d
                        WHERE d.user_id = u.id AND d.is_public IS TRUE
                          AND COALESCE(d.archived, false) = false
                          AND d.rule_code IS DISTINCT FROM 'diary_journal'
                      )
                    """,
                    (item_id,),
                )
                author = cur.fetchone()
                if not author:
                    return meta
                name = " ".join(filter(None, (author.get("name"), author.get("surname")))) or "Житель Острова"
                meta["title"] = _share_clip(name, 90)
                meta["description"] = _share_clip(f"Открытые мечты жителя Острова: {name}.")
                if author.get("avatar_path"):
                    meta["image"] = _share_abs(
                        request,
                        "/public-media/" + str(author["avatar_path"]).lstrip("/") + "?view=card",
                    )
                meta["type"] = "profile"
        conn.rollback()
    except Exception:
        if conn is not None:
            conn.rollback()
        return _share_default(request)
    finally:
        if conn is not None:
            _return_conn(conn)
    return meta


def _inject_share_meta(html: str, meta: dict) -> str:
    title = html_escape(meta["title"])
    description = html_escape(meta["description"])
    image = html_escape(meta["image"])
    url = html_escape(meta["url"])
    kind = html_escape(meta.get("type") or "website")
    tags = (
        f"<title>{title}</title>\n"
        f'    <meta name="description" content="{description}">\n'
        f'    <meta property="og:site_name" content="Остров">\n'
        f'    <meta property="og:type" content="{kind}">\n'
        f'    <meta property="og:title" content="{title}">\n'
        f'    <meta property="og:description" content="{description}">\n'
        f'    <meta property="og:image" content="{image}">\n'
        f'    <meta property="og:url" content="{url}">\n'
        f'    <meta name="twitter:card" content="summary_large_image">\n'
        f'    <meta name="twitter:title" content="{title}">\n'
        f'    <meta name="twitter:description" content="{description}">\n'
        f'    <meta name="twitter:image" content="{image}">\n'
    )
    html = html.replace("<title>Личный кабинет ОСТРОВ</title>", tags, 1)
    noscript = (
        f'<noscript><h1>{title}</h1><p>{description}</p>'
        f'<img src="{image}" alt="{title}"></noscript>'
    )
    return html.replace("<body>", "<body>\n    " + noscript, 1)


def _share_html(request: Request, kind: str = "home", item_id: Optional[int] = None) -> HTMLResponse:
    html = (Path(__file__).parent / "index.html").read_text(encoding="utf-8")
    return HTMLResponse(_inject_share_meta(html, _share_meta(request, kind, item_id)), headers=_HTML_NO_CACHE)


def _public_post_light_html(request: Request, post_id: int) -> HTMLResponse:
    """Лёгкая страница одной публикации для гостя. Данные те же, что у публичной ленты."""
    status = 200
    data = {"posts": [], "next_before": None, "next_after": None, "signed_in": False}
    conn = None
    try:
        conn = get_db_connection()
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            selected, _ = list_visible_posts(cur, None, public=True, post_id=post_id)
            if not selected:
                status = 404
            else:
                newer, next_after = list_visible_posts(cur, None, public=True, after=post_id)
                older, next_before = list_visible_posts(cur, None, public=True, before=post_id)
                data = {
                    "posts": newer + selected + older,
                    "next_before": next_before,
                    "next_after": next_after,
                    "signed_in": False,
                }
        conn.rollback()
    except Exception:
        if conn is not None:
            conn.rollback()
        status = 404
        data = {"posts": [], "next_before": None, "next_after": None, "signed_in": False}
    finally:
        if conn is not None:
            _return_conn(conn)
    html = (Path(__file__).parent / "assets" / "ui" / "public-post.html").read_text(encoding="utf-8")
    preload = ""
    if status == 200 and data["posts"]:
        chosen = next((post for post in data["posts"] if post.get("id") == post_id), data["posts"][0])
        image = _share_post_image(chosen)
        if image.startswith("/media/"):
            image = "/public-media/" + image[len("/media/"):]
        sep = "&" if "?" in image else "?"
        preload = '<link rel="preload" as="image" href="' + html_escape(image + sep + "view=feed") + '">'
    payload = json.dumps(data, ensure_ascii=False, default=str).replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")
    html = (
        html.replace("{{POST_ID}}", str(int(post_id)))
        .replace("{{PAGE_STATE}}", "ok" if status == 200 else "unavailable")
        .replace("{{PRELOAD}}", preload)
        .replace("{{POST_JSON}}", payload)
    )
    return HTMLResponse(_inject_share_meta(html, _share_meta(request, "post", post_id)), status_code=status, headers=_HTML_NO_CACHE)


def _public_image_file(request: Request, view: str, path: Optional[str] = None):
    path = path or request.url.path
    source = None
    cache = "private, max-age=300"
    conn = None
    try:
        if path.startswith("/media/avatars/") and "/" not in path[len("/media/avatars/"):]:
            source = (MEDIA_DIR / path[len("/media/"):]).resolve()
            if not source.is_relative_to((MEDIA_DIR / "avatars").resolve()) or not source.is_file():
                return None
            cache = "public, max-age=300"
        elif path.startswith("/media/") and path.count("/") >= 2:
            source = (MEDIA_DIR / path[len("/media/"):]).resolve()
            if not source.is_relative_to(MEDIA_DIR.resolve()) or not source.is_file():
                return None
            cache = "public, max-age=86400"
        elif path.startswith("/assets/ui/") and path.count("/") == 3:
            source = (ASSETS_UI_DIR / path[len("/assets/ui/"):]).resolve()
            if not source.is_relative_to(ASSETS_UI_DIR.resolve()) or not source.is_file():
                return None
            cache = "public, max-age=86400"
        elif path.startswith("/assets/icons/") and path.count("/") == 3:
            source = (ASSETS_ICONS_DIR / path[len("/assets/icons/"):]).resolve()
            if not source.is_relative_to(ASSETS_ICONS_DIR.resolve()) or not source.is_file():
                return None
            cache = "public, max-age=86400"
        elif path.startswith("/dreams/") and path.endswith("/photo"):
            parts = path.strip("/").split("/")
            if len(parts) != 3 or not parts[1].isdigit():
                return None
            dream_id = int(parts[1])
            conn = get_db_connection()
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute(
                    "SELECT user_id, is_public, image_url FROM dreams WHERE id = %s AND deleted_at IS NULL",
                    (dream_id,),
                )
                dream = cur.fetchone()
                if not dream or not dream.get("image_url"):
                    return None
                is_public = dream.get("is_public") is not False
                if not is_public:
                    actor_id = _session_user_id(request, required=False)
                    if not actor_id or not _can_view_lk(cur, int(actor_id), int(dream["user_id"])):
                        return None
                    cache = "private, no-store, max-age=0"
                source = _dream_photo_file(dream.get("image_url"))
                if source is None or not source.is_file():
                    return None
        elif path.startswith("/feed/posts/") and path.endswith("/day-photo"):
            parts = path.strip("/").split("/")
            if len(parts) != 4 or not parts[2].isdigit():
                return None
            post_id = int(parts[2])
            conn = get_db_connection()
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute(
                    """SELECT media_snapshot FROM feed_posts
                       WHERE id = %s AND status = 'published' AND post_type = 'day'""",
                    (post_id,),
                )
                row = cur.fetchone()
                relative = ((row or {}).get("media_snapshot") or {}).get("day_photo", "")
                source = (PRIVATE_MEDIA_DIR / relative).resolve()
                if not relative.startswith("feed/") or not source.is_relative_to(PRIVATE_MEDIA_DIR.resolve()) or not source.is_file():
                    return None
        elif path.startswith("/feed/posts/") and "/photos/" in path:
            parts = path.strip("/").split("/")
            if len(parts) != 5 or not parts[2].isdigit() or not parts[4].isdigit():
                return None
            post_id, dream_id = int(parts[2]), int(parts[4])
            conn = get_db_connection()
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute(
                    """SELECT f.media_snapshot, f.retained_dream_ids, d.is_public
                       FROM feed_posts f JOIN dreams d ON d.id = %s
                       WHERE f.id = %s AND f.status = 'published'""",
                    (dream_id, post_id),
                )
                row = cur.fetchone()
                if not row or not (row["is_public"] is True or dream_id in (row["retained_dream_ids"] or [])):
                    return None
                relative = (row["media_snapshot"] or {}).get(str(dream_id), "")
                source = (PRIVATE_MEDIA_DIR / relative).resolve()
                if not relative.startswith("feed/") or not source.is_relative_to(PRIVATE_MEDIA_DIR.resolve()) or not source.is_file():
                    return None
        else:
            return None
        # Проверка доступа завершена. Не удерживаем слот пула во время PIL/
        # файловой конвертации: при параллельной загрузке это исчерпывало пул.
        if conn is not None:
            _return_conn(conn)
            conn = None
        derived = light_file(PRIVATE_MEDIA_DIR / "derived", Path(source), view)
        media = "image/webp" if derived.suffix == ".webp" else None
        return FileResponse(derived, media_type=media, headers={"Cache-Control": cache})
    except HTTPException:
        return None
    except Exception:
        return None
    finally:
        if conn is not None:
            _return_conn(conn)


@app.get("/public-media/{file_path:path}", include_in_schema=False)
def public_media_light(file_path: str, request: Request):
    """Облегчённая копия файла из /media/. Сам /media/ на проде отдаёт nginx и не видит параметр view."""
    view = request.query_params.get("view")
    if view not in ("card", "avatar", "feed") or ".." in file_path.split("/"):
        raise HTTPException(status_code=404, detail="Изображение не найдено")
    prepared = _public_image_file(request, view, "/media/" + file_path.lstrip("/"))
    if prepared is None:
        raise HTTPException(status_code=404, detail="Изображение не найдено")
    return prepared


@app.get("/", response_class=HTMLResponse)
def root_page(request: Request):
    """Корень — личный кабинет"""
    return _share_html(request, "home")


@app.get("/dreams.html", response_class=FileResponse)
def dreams_page():
    """Публичная витрина мечт — без авторизации. Захотел помочь — регистрация в ЛК."""
    return FileResponse(Path(__file__).parent / "dreams.html", headers=_HTML_NO_CACHE)

@app.get("/admin", response_class=FileResponse)
def admin_page():
    """Админка — веб-интерфейс для управления пользователями"""
    return FileResponse(Path(__file__).parent / "admin.html", headers=_HTML_NO_CACHE)

@app.get("/admin.html", response_class=FileResponse)
def admin_page_html():
    return FileResponse(Path(__file__).parent / "admin.html", headers=_HTML_NO_CACHE)

@app.get("/index.html", response_class=HTMLResponse)
def index_page(request: Request):
    """Личный кабинет (вход и регистрация)"""
    return _share_html(request, "home")


@app.get("/island/feed", include_in_schema=False)
def public_island_feed_page(request: Request):
    return _share_html(request, "feed")


@app.get("/island/post/{post_id}", include_in_schema=False)
def public_island_post_page(post_id: int, request: Request):
    if _session_user_id(request, required=False):
        return _share_html(request, "post", post_id)
    return _public_post_light_html(request, post_id)


def _public_auth_links_html(*, signed_in: bool) -> str:
    """Гостю — Войти/Регистрация; вошедшему жителю эти кнопки не показываем."""
    if signed_in:
        return ""
    return (
        '<a class="public-post-auth" href="/?stay=1&amp;login=1">Войти</a>'
        '<a class="public-post-auth" href="/?stay=1&amp;register=1">Регистрация</a>'
    )


def _render_public_profile_page(request: Request, resident_id: int, *, page_state: str, payload: dict, status: int = 200) -> HTMLResponse:
    html = (Path(__file__).parent / "assets" / "ui" / "public-profile.html").read_text(encoding="utf-8")
    signed_in = bool(payload.get("signed_in"))
    encoded = json.dumps(payload, ensure_ascii=False, default=str).replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")
    html = (
        html.replace("{{RESIDENT_ID}}", str(int(resident_id)))
        .replace("{{PAGE_STATE}}", page_state)
        .replace("{{SIGNED_IN}}", "1" if signed_in else "0")
        .replace("{{AUTH_LINKS}}", _public_auth_links_html(signed_in=signed_in))
        .replace("{{PROFILE_JSON}}", encoded)
    )
    return HTMLResponse(
        _inject_share_meta(html, _share_meta(request, "resident", resident_id)),
        status_code=status,
        headers=_HTML_NO_CACHE,
    )


def _public_profile_invite_html(request: Request, resident_id: int) -> HTMLResponse:
    """Гостю не раскрываем профиль: вежливое приглашение к регистрации."""
    return _render_public_profile_page(
        request,
        resident_id,
        page_state="invite",
        payload={"signed_in": False},
        status=200,
    )


def _public_profile_html(request: Request, resident_id: int) -> HTMLResponse:
    """Лёгкая страница профиля для вошедшего жителя. Кабинет не загружается."""
    status = 200
    payload = {}
    conn = None
    try:
        conn = get_db_connection()
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            payload = resident_profile.profile_header(cur, resident_id) or {}
            if not payload:
                status = 404
            else:
                payload["signed_in"] = True
        conn.rollback()
    except Exception:
        if conn is not None:
            conn.rollback()
        status = 404
        payload = {}
    finally:
        if conn is not None:
            _return_conn(conn)
    return _render_public_profile_page(
        request,
        resident_id,
        page_state="ok" if status == 200 else "unavailable",
        payload=payload,
        status=status,
    )


@app.get("/island/resident/{resident_id}", include_in_schema=False)
def public_island_resident_page(resident_id: int, request: Request):
    if _session_user_id(request, required=False) is None:
        return _public_profile_invite_html(request, resident_id)
    return _public_profile_html(request, resident_id)


@app.get("/manifest.webmanifest", response_class=FileResponse)
def pwa_manifest():
    return FileResponse(
        Path(__file__).parent / "manifest.webmanifest",
        media_type="application/manifest+json",
        headers={"Cache-Control": "no-cache"},
    )


@app.get("/sw.js")
def pwa_service_worker():
    """SW с версией CACHE = island-pwa-v{N} из .app-version — меняется при каждом бампе версии."""
    from fastapi.responses import Response

    ver = _app_frontend_version()
    raw = (Path(__file__).parent / "sw.js").read_text(encoding="utf-8")
    body = raw.replace("__ISLAND_APP_VERSION__", ver)
    return Response(
        content=body,
        media_type="application/javascript; charset=utf-8",
        headers=_SW_NO_CACHE,
    )


@app.get("/roadmap.html", response_class=FileResponse)
def roadmap_page():
    """Roadmap и обратная связь от тестировщиков."""
    return FileResponse(Path(__file__).parent / "roadmap.html")

@app.get("/temp.html", response_class=FileResponse)
def temp_page():
    """Временный визуальный полигон UX (локальный)."""
    return FileResponse(Path(__file__).parent / "temp.html")

def _normalize_account_phone(value):
    raw = (value or "").strip()
    if not re.fullmatch(r"\+?[0-9\s().-]+", raw):
        return None
    digits = re.sub(r"[^0-9]", "", raw)
    # The older country selector can send an extra "7" for Kazakhstan.
    if raw.startswith("+7-7") and len(digits) == 12:
        digits = "7" + digits[2:]
    if raw.startswith("+"):
        return "+" + digits if 7 <= len(digits) <= 15 else None
    if len(digits) == 10:
        return "+7" + digits
    if len(digits) == 11 and digits.startswith(("7", "8")):
        return "+7" + digits[1:]
    return None


def _phone_login_identifiers(value):
    identifiers = [value]
    canonical = _normalize_account_phone(value)
    if canonical:
        identifiers.append(canonical)
        if canonical.startswith("+7") and len(canonical) == 12:
            identifiers.append("8" + canonical[2:])
            if canonical.startswith(("+76", "+77")):
                identifiers.append("+7-7" + canonical[2:])
    return list(dict.fromkeys(identifiers))


def _login_password_matches(password, stored):
    stored = stored or ""
    if stored.startswith(("$2b$", "$2a$")):
        return bcrypt.verify(_bcrypt_password(password), stored)
    return hmac.compare_digest(stored.encode(), password.encode())


def _phone_has_current_owner(cur, canonical, exclude_user_id=None):
    digits = [_contact_digits(number) for number in _phone_login_identifiers(canonical)]
    if canonical.startswith("+7") and len(canonical) == 12:
        digits.append(canonical[2:])
    cur.execute(
        """SELECT phone FROM users WHERE id IS DISTINCT FROM %s
           AND regexp_replace(phone, '[^0-9]', '', 'g') = ANY(%s)""",
        (exclude_user_id, digits),
    )
    return any(_normalize_account_phone(row["phone"]) == canonical for row in cur.fetchall())


def _prior_phone_login(cur, phone, password):
    canonical = _normalize_account_phone(phone)
    if not canonical or not password or _phone_has_current_owner(cur, canonical):
        return
    cur.execute("SELECT to_regclass('public.user_phone_change_history') IS NOT NULL AS available")
    if not cur.fetchone()["available"]:
        return
    cur.execute(
        """SELECT DISTINCT ON (u.id) u.password_hash,
               (h.changed_at AT TIME ZONE 'Europe/Moscow')::date AS change_date
           FROM user_phone_change_history h JOIN users u ON u.id = h.user_id
           WHERE h.previous_phone = %s
           ORDER BY u.id, h.changed_at DESC, h.id DESC""",
        (canonical,),
    )
    matches = [
        row["change_date"] for row in cur.fetchall()
        if row["password_hash"] and _login_password_matches(password, row["password_hash"])
    ]
    if len(matches) == 1:
        changed = matches[0].strftime("%d.%m.%Y")
        raise HTTPException(400, f"Вы изменили номер телефона {changed}. Для входа используйте новый номер телефона")


def _save_account_phone(cur, user_id, value, confirmed):
    if not value:
        raise HTTPException(400, "Укажите номер телефона с кодом страны")
    cur.execute("SELECT phone FROM users WHERE id = %s FOR UPDATE", (user_id,))
    user = cur.fetchone()
    if not user:
        raise HTTPException(404, "Пользователь не найден")
    previous = _normalize_account_phone(user["phone"])
    if previous != value and not confirmed:
        raise HTTPException(409, "Подтвердите смену номера телефона")
    if _phone_has_current_owner(cur, value, user_id):
        raise HTTPException(409, "Телефон уже занят")
    cur.execute("UPDATE users SET phone = %s WHERE id = %s", (value, user_id))
    if previous and previous != value:
        cur.execute(
            "INSERT INTO user_phone_change_history (user_id, previous_phone) VALUES (%s, %s)",
            (user_id, previous),
        )


# --- Эндпоинт 1: АВТОРИЗАЦИЯ ---
@app.post("/login")
def login_user(user_login: UserLogin, response: Response):
    """
    Эндпоинт для авторизации.
    Ищет по телефону, проверяет пароль через bcrypt, отдаёт full_name (name + surname).
    """
    conn = None
    try:
        conn = get_db_connection()
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            identifiers = _phone_login_identifiers(user_login.phone)
            try:
                cur.execute("""
                    SELECT id, name, surname, city, phone, password_hash, avatar_path, buddy_id, buddy_trust, telegram, vk, gender
                    FROM users
                    WHERE phone = ANY(%s) ORDER BY array_position(%s, phone) LIMIT 1
                """, (identifiers, identifiers))
            except psycopg2.ProgrammingError:
                conn.rollback()
                cur.execute("""
                    SELECT id, name, surname, city, phone, password_hash, avatar_path, buddy_id, buddy_trust, telegram, vk
                    FROM users
                    WHERE phone = ANY(%s) ORDER BY array_position(%s, phone) LIMIT 1
                """, (identifiers, identifiers))
            user_data = cur.fetchone()

            if user_data is None:
                _prior_phone_login(cur, user_login.phone, user_login.password)
                raise HTTPException(status_code=400, detail="Пользователь с таким телефоном не найден")
            if not _login_password_matches(user_login.password, user_data["password_hash"]):
                raise HTTPException(status_code=400, detail="Неверный пароль")

            full_name = f"{user_data['name'] or ''} {user_data['surname'] or ''}".strip() or "Пользователь"
            avatar_path = user_data.get("avatar_path")
            buddy_id = user_data.get("buddy_id")
            buddy_trust = bool(user_data.get("buddy_trust"))
            buddy_name = None
            buddy_avatar_path = None
            if buddy_id:
                cur.execute("SELECT name, surname, avatar_path FROM users WHERE id = %s", (buddy_id,))
                buddy_row = cur.fetchone()
                if buddy_row:
                    buddy_name = f"{buddy_row.get('name') or ''} {buddy_row.get('surname') or ''}".strip() or None
                    buddy_avatar_path = buddy_row.get("avatar_path")
            result = {
                "id": user_data["id"],
                "name": (user_data.get("name") or "").strip(),
                "surname": (user_data.get("surname") or "").strip(),
                "full_name": full_name,
                "city": user_data["city"],
                "phone": user_data["phone"],
                "avatar_path": avatar_path,
                "buddy_id": buddy_id,
                "buddy_trust": buddy_trust,
                "buddy_name": buddy_name,
                "buddy_avatar_path": buddy_avatar_path,
                "dream": "Мечта загружается..."
            }
            if user_data.get("gender") is not None:
                result["gender"] = user_data.get("gender")
            if "telegram" in user_data:
                result["telegram"] = user_data.get("telegram")
            if "vk" in user_data:
                result["vk"] = user_data.get("vk")
            _touch_user_last_seen(cur, user_data["id"])
            conn.commit()
            _set_session_cookie(response, user_data["id"])
            return result
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Ошибка сервера: {str(e)}")
    finally:
        _return_conn(conn)


@app.post("/logout")
def logout_user(response: Response):
    response.delete_cookie(
        SESSION_COOKIE_NAME,
        path="/",
        secure=_session_cookie_secure(),
        httponly=True,
        samesite="lax",
    )
    return {"ok": True}


@app.get("/landing_stats")
def landing_stats():
    """Публичная статистика для лендинга: сколько мечт исполнено (из dreams_log), сколько участников (users)."""
    conn = None
    fulfilled_dreams = 0
    users_count = 0
    try:
        conn = get_db_connection()
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            try:
                cur.execute("SELECT COUNT(DISTINCT dream_id) AS n FROM dreams_log")
                row = cur.fetchone()
                if row:
                    fulfilled_dreams = row.get("n") or 0
            except (psycopg2.ProgrammingError, psycopg2.OperationalError):
                pass
            try:
                cur.execute("SELECT COUNT(*) AS n FROM users")
                row = cur.fetchone()
                if row:
                    users_count = row.get("n") or 0
            except (psycopg2.ProgrammingError, psycopg2.OperationalError):
                pass
        return {"fulfilled_dreams": fulfilled_dreams, "users_count": users_count}
    except Exception as e:
        return {"fulfilled_dreams": 0, "users_count": 0}
    finally:
        _return_conn(conn)


# --- Эндпоинт: ЗАГРУЗКА АВАТАРА ---
AVATAR_EXTENSIONS = frozenset((".jpg", ".jpeg", ".png", ".webp", ".gif", ".heic", ".heif"))
AVATAR_MAX_BYTES = 20 * 1024 * 1024  # 20 МБ

@app.post("/avatar")
def upload_avatar(
    user_id: int,
    file: Optional[UploadFile] = File(None, alias="file"),
    avatar: Optional[UploadFile] = File(None, alias="avatar"),
):
    """Загрузить аватар пользователя. Файл: form field «file» или «avatar». Сохраняется в media/avatars/{user_id}.{ext}."""
    upload = file or avatar
    if not upload:
        raise HTTPException(status_code=400, detail="Не отправлен файл. Используйте поле «file» или «avatar» в multipart/form-data.")
    if not upload.filename or not upload.filename.strip():
        raise HTTPException(status_code=400, detail="Файл не выбран")
    ext = Path(upload.filename).suffix.lower()
    if ext not in AVATAR_EXTENSIONS:
        raise HTTPException(
            status_code=400,
            detail=f"Разрешены только jpg, png, webp, gif. Получено расширение: {ext!r}.",
        )
    content = upload.file.read()
    if len(content) > AVATAR_MAX_BYTES:
        size_mb = round(len(content) / (1024 * 1024), 2)
        max_mb = AVATAR_MAX_BYTES // (1024 * 1024)
        raise HTTPException(
            status_code=400,
            detail=f"Файл не более {max_mb} МБ. Получено: {size_mb} МБ.",
        )
    # iPhone may provide HEIC/HEIF. Convert it server-side so the resident
    # does not need to change camera settings or pre-convert the photo.
    if ext in (".heic", ".heif"):
        try:
            from PIL import Image, ImageOps
            from pillow_heif import register_heif_opener
            register_heif_opener()
            with Image.open(BytesIO(content)) as source:
                image = ImageOps.exif_transpose(source).convert("RGB")
                image.thumbnail((512, 512), Image.Resampling.LANCZOS)
                converted = BytesIO()
                image.save(converted, "JPEG", quality=88, optimize=True)
                content = converted.getvalue()
            ext = ".jpg"
        except ImportError:
            raise HTTPException(status_code=415, detail="HEIC пока недоступен на сервере. Выберите JPEG или PNG.")
        except Exception:
            raise HTTPException(status_code=400, detail="Не удалось преобразовать HEIC/HEIF. Выберите другую фотографию.")
    # Сохраняем как avatars/{user_id}.{ext}
    safe_ext = ".jpg" if ext == ".jpeg" else ext
    filename = f"{user_id}{safe_ext}"
    filepath = AVATARS_DIR / filename
    try:
        filepath.write_bytes(content)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Не удалось сохранить файл: {str(e)}")
    avatar_path = f"avatars/{filename}"
    conn = None
    try:
        conn = get_db_connection()
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute("UPDATE users SET avatar_path = %s WHERE id = %s", (avatar_path, user_id))
        conn.commit()
    except Exception as e:
        conn.rollback()
        raise HTTPException(status_code=500, detail=f"Ошибка БД: {str(e)}")
    finally:
        _return_conn(conn)
    return {"ok": True, "avatar_path": avatar_path}


@app.get("/users/me")
def users_me(request: Request, user_id: Optional[int] = None):
    """Актуальные данные текущего пользователя: id, full_name, avatar_path, buddy_id, buddy_name, buddy_avatar_path, telegram, vk. Для сессии и для формы редактирования профиля."""
    user_id = _require_session_user(request, user_id)
    conn = None
    try:
        conn = get_db_connection()
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            try:
                cur.execute(
                    """SELECT id, name, surname, city, phone, avatar_path, buddy_id, buddy_trust,
                              telegram, vk, gender, contact_max, contact_whatsapp, email,
                              to_jsonb(users)->>'preferred_contact_channel' AS preferred_contact_channel
                       FROM users WHERE id = %s""",
                    (user_id,),
                )
            except psycopg2.ProgrammingError:
                conn.rollback()
                cur.execute(
                    """SELECT id, name, surname, city, phone, avatar_path, buddy_id, buddy_trust, telegram, vk, to_jsonb(users)->>'preferred_contact_channel' AS preferred_contact_channel
                       FROM users WHERE id = %s""",
                    (user_id,),
                )
            user_data = cur.fetchone()
            if user_data is None:
                raise HTTPException(status_code=404, detail="Пользователь не найден")
            full_name = f"{user_data.get('name') or ''} {user_data.get('surname') or ''}".strip() or "Пользователь"
            buddy_id = user_data.get("buddy_id")
            buddy_name = None
            buddy_avatar_path = None
            if buddy_id:
                cur.execute("SELECT name, surname, avatar_path FROM users WHERE id = %s", (buddy_id,))
                buddy_row = cur.fetchone()
                if buddy_row:
                    buddy_name = f"{buddy_row.get('name') or ''} {buddy_row.get('surname') or ''}".strip() or None
                    buddy_avatar_path = buddy_row.get("avatar_path")
            out = {
                "id": user_data["id"],
                "name": (user_data.get("name") or "").strip(),
                "surname": (user_data.get("surname") or "").strip(),
                "full_name": full_name,
                "city": user_data.get("city"),
                "phone": user_data.get("phone"),
                "avatar_path": user_data.get("avatar_path"),
                "buddy_id": buddy_id,
                "buddy_trust": bool(user_data.get("buddy_trust")),
                "buddy_name": buddy_name,
                "buddy_avatar_path": buddy_avatar_path,
            }
            if user_data.get("gender") is not None:
                out["gender"] = user_data.get("gender")
            if "telegram" in user_data:
                out["telegram"] = user_data.get("telegram") or ""
            if "vk" in user_data:
                out["vk"] = user_data.get("vk") or ""
            if "contact_max" in user_data:
                out["contact_max"] = user_data.get("contact_max") or ""
            if "contact_whatsapp" in user_data:
                out["contact_whatsapp"] = user_data.get("contact_whatsapp") or ""
            if "email" in user_data:
                out["email"] = user_data.get("email") or ""
            out["preferred_contact_channel"] = user_data.get("preferred_contact_channel")
            out["phone_visible"] = resident_profile.phone_visible_for_residents(cur, user_id)
            out["profile_books_visible"] = resident_profile.books_visible(cur, user_id)
            return out
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        _return_conn(conn)


class ProfileUpdateBody(BaseModel):
    user_id: int
    current_password: Optional[str] = None
    new_password: Optional[str] = None
    telegram: Optional[str] = None
    vk: Optional[str] = None
    phone: Optional[str] = None
    phone_confirmed: bool = False
    contact_max: Optional[str] = None
    contact_whatsapp: Optional[str] = None
    email: Optional[str] = None


_CONTACT_COLUMNS = {
    "phone": "phone",
    "telegram": "telegram",
    "vk": "vk",
    "contact_max": "contact_max",
    "max": "contact_max",
    "contact_whatsapp": "contact_whatsapp",
    "whatsapp": "contact_whatsapp",
    "email": "email",
}


def _contact_digits(value: str) -> str:
    return "".join(ch for ch in str(value or "") if ch.isdigit())


def _contact_is_phone(value: str) -> bool:
    digits = _contact_digits(value)
    return 10 <= len(digits) <= 15


_MAX_LINK_RE = re.compile(r"https://max\.ru/u/([A-Za-z0-9][A-Za-z0-9._~-]*)(/?)", flags=re.I)


def _normalize_max_contact(value: str) -> str:
    """Return only a validated MAX profile URL (or preserve the legacy phone form)."""
    raw = str(value or "").strip()
    if not raw:
        return ""
    if _contact_is_phone(raw):
        return raw
    # Shared MAX messages contain arbitrary text around the HTTPS profile link.
    match = _MAX_LINK_RE.search(raw)
    if not match:
        raise ValueError("Укажите ссылку https://max.ru/u/... или номер MAX")
    # Do not accept a URL-looking token with an invalid domain or path suffix.
    end = match.end()
    if end < len(raw) and raw[end] not in " \t\r\n.,;:!?)]}>\"'»”":
        raise ValueError("Укажите ссылку https://max.ru/u/... или номер MAX")
    return "https://max.ru/u/" + match.group(1) + ("/" if match.group(2) else "")


def contact_format_error(channel: str, value: str) -> str:
    raw = (value or "").strip()
    if not raw:
        return "Заполните поле"
    if channel == "phone":
        return "" if _contact_is_phone(raw) else "Укажите номер телефона"
    if channel == "email":
        if not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", raw):
            return "Укажите корректный email"
        return ""
    if channel in ("contact_whatsapp", "whatsapp"):
        return "" if _contact_is_phone(raw) else "Укажите номер WhatsApp"
    if channel == "telegram":
        if re.fullmatch(r"@?[A-Za-z0-9_]{5,32}", raw):
            return ""
        if re.fullmatch(r"(https?://)?(t\.me|telegram\.me)/[A-Za-z0-9_]{5,32}/?", raw, flags=re.I):
            return ""
        return "" if _contact_is_phone(raw) else "Укажите имя пользователя Telegram, ссылку t.me или номер"
    if channel in ("contact_max", "max"):
        try:
            _normalize_max_contact(raw)
            return ""
        except ValueError:
            return "Укажите ссылку https://max.ru/u/... или номер MAX"
    if channel == "vk":
        if re.fullmatch(r"(https?://)?(m\.)?(vk\.com|vk\.ru)/[A-Za-z0-9_.]+/?", raw, flags=re.I):
            return ""
        if re.fullmatch(r"@?[A-Za-z0-9_.]{2,64}", raw) or re.fullmatch(r"id\d+", raw, flags=re.I):
            return ""
        return "Укажите ссылку на профиль ВКонтакте"
    return "Неизвестный способ связи"


class ContactSaveBody(BaseModel):
    channel: str
    value: str
    confirmed: bool = False


class PhoneVisibleBody(BaseModel):
    visible: bool


@app.patch("/users/me/contact")
def save_my_contact(body: ContactSaveBody, request: Request):
    """Сохранить один подтверждённый способ связи текущего жителя."""
    user_id = _require_session_user(request)
    column = _CONTACT_COLUMNS.get((body.channel or "").strip())
    if not column:
        raise HTTPException(status_code=400, detail="Неизвестный способ связи")
    if column == "phone":
        value = _normalize_account_phone(body.value)
    elif column == "contact_max":
        try:
            value = _normalize_max_contact(body.value)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
    else:
        value = body.value.strip()
    error = contact_format_error(body.channel, value) if value or column == "phone" else ""
    if error:
        raise HTTPException(status_code=400, detail=error)
    conn = None
    try:
        conn = get_db_connection()
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            if column == "phone":
                _save_account_phone(cur, user_id, value, body.confirmed)
            else:
                cur.execute(
                    "UPDATE users SET " + column + " = %s WHERE id = %s",
                    (value or None, user_id),
                )
        conn.commit()
        result = {"ok": True, "channel": body.channel, "value": value}
        return result
    except psycopg2.IntegrityError as exc:
        if conn:
            conn.rollback()
        if column == "phone" and exc.pgcode == "23505":
            raise HTTPException(409, "Телефон уже занят")
        raise
    except HTTPException:
        raise
    except Exception as e:
        if conn:
            conn.rollback()
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        if conn:
            _return_conn(conn)


class PreferredContactBody(BaseModel):
    channel: Literal["phone", "telegram", "vk", "contact_max", "contact_whatsapp", "email"]


@app.patch("/users/me/preferred-contact")
def save_preferred_contact(body: PreferredContactBody, request: Request):
    user_id = _require_session_user(request)
    column = _CONTACT_COLUMNS[body.channel]
    conn = get_db_connection()
    try:
        with conn, conn.cursor() as cur:
            cur.execute(
                f"""UPDATE users SET preferred_contact_channel = %s
                    WHERE id = %s AND COALESCE({column}, '') ~ '[^[:space:]]'""",
                (body.channel, user_id),
            )
            if not cur.rowcount:
                raise HTTPException(409, "Сначала сохраните контакт")
        return {"preferred_contact_channel": body.channel}
    except psycopg2.errors.UndefinedColumn:
        raise HTTPException(409, "Выбор предпочитаемого контакта пока недоступен")
    finally:
        _return_conn(conn)


@app.patch("/users/me/phone-visible")
def save_my_phone_visible(body: PhoneVisibleBody, request: Request):
    """Разрешение показывать телефон другим жителям. По умолчанию выключено."""
    user_id = _require_session_user(request)
    conn = None
    try:
        conn = get_db_connection()
        with conn.cursor() as cur:
            try:
                cur.execute(
                    "UPDATE users SET phone_visible = %s WHERE id = %s",
                    (bool(body.visible), user_id),
                )
            except Exception as exc:
                if getattr(exc, "pgcode", None) != "42703":
                    raise
                conn.rollback()
                raise HTTPException(
                    status_code=409,
                    detail="Разрешение на показ телефона ещё не включено в базе",
                )
        conn.commit()
        return {"ok": True, "phone_visible": bool(body.visible)}
    except HTTPException:
        raise
    except Exception as e:
        if conn:
            conn.rollback()
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        if conn:
            _return_conn(conn)


@app.patch("/users/me")
def update_profile(body: ProfileUpdateBody, request: Request):
    """Обновить профиль: пароль (нужен current_password), telegram, vk, phone. Только свои данные (user_id = текущий)."""
    normalized_max = None
    if body.contact_max is not None:
        try:
            normalized_max = _normalize_max_contact(body.contact_max)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
    if body.phone is not None:
        _require_session_user(request, body.user_id)
    conn = None
    try:
        conn = get_db_connection()
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(
                "SELECT id, password_hash FROM users WHERE id = %s",
                (body.user_id,),
            )
            row = cur.fetchone()
            if not row:
                raise HTTPException(status_code=404, detail="Пользователь не найден")
            updates = []
            params = []
            if body.new_password is not None and body.new_password != "":
                if not body.current_password:
                    raise HTTPException(status_code=400, detail="Для смены пароля укажите текущий пароль")
                stored = (row.get("password_hash") or "") or ""
                if stored.startswith("$2b$") or stored.startswith("$2a$"):
                    if not bcrypt.verify(_bcrypt_password(body.current_password), stored):
                        raise HTTPException(status_code=400, detail="Неверный текущий пароль")
                else:
                    if stored != body.current_password:
                        raise HTTPException(status_code=400, detail="Неверный текущий пароль")
                if len(body.new_password) < 4:
                    raise HTTPException(status_code=400, detail="Новый пароль не менее 4 символов")
                updates.append("password_hash = %s")
                params.append(bcrypt.hash(_bcrypt_password(body.new_password)))
            if body.telegram is not None:
                updates.append("telegram = %s")
                params.append((body.telegram or "").strip() or None)
            if body.vk is not None:
                updates.append("vk = %s")
                params.append((body.vk or "").strip() or None)
            if body.phone is not None:
                _save_account_phone(cur, body.user_id, _normalize_account_phone(body.phone), body.phone_confirmed)
            if body.contact_max is not None:
                updates.append("contact_max = %s")
                params.append(normalized_max or None)
            if body.contact_whatsapp is not None:
                updates.append("contact_whatsapp = %s")
                params.append((body.contact_whatsapp or "").strip() or None)
            if body.email is not None:
                updates.append("email = %s")
                params.append((body.email or "").strip() or None)
            if updates:
                params.append(body.user_id)
                cur.execute("UPDATE users SET " + ", ".join(updates) + " WHERE id = %s", params)
        conn.commit()
        return {"ok": True}
    except psycopg2.errors.UniqueViolation:
        if conn:
            conn.rollback()
        raise HTTPException(409, "Телефон уже занят")
    except HTTPException:
        raise
    except Exception as e:
        if conn:
            conn.rollback()
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        _return_conn(conn)


# --- Коды стран, которые уже есть в БД (для выпадающего списка: показать вверху и жирным) ---
PHONE_PREFIXES_ORDER = [
    "+7-7", "+971", "+998", "+995", "+86", "+81", "+82", "+91", "+61", "+64",
    "+55", "+52", "+90", "+380", "+375", "+49", "+44", "+43", "+41", "+48",
    "+420", "+421", "+371", "+370", "+372", "+33", "+39", "+34", "+1", "+7",
]


@app.get("/users/phone-prefixes")
def users_phone_prefixes():
    """Список кодов стран (префиксов телефонов), которые встречаются в users.phone. Для сортировки выпадающего списка стран."""
    conn = None
    try:
        conn = get_db_connection()
        with conn.cursor() as cur:
            cur.execute("SELECT DISTINCT phone FROM users WHERE phone IS NOT NULL AND phone != ''")
            rows = cur.fetchall()
        phones = [r[0] for r in rows]
        seen = set()
        for p in phones:
            if not p or not isinstance(p, str):
                continue
            p = p.strip()
            for code in PHONE_PREFIXES_ORDER:
                if p.startswith(code):
                    seen.add(code)
                    break
        return {"prefixes": list(seen)}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        _return_conn(conn)


# --- user_buddy_links: directed viewer→subject permissions ---
def _ensure_user_buddy_links_table(cur):
    """Создать таблицу user_buddy_links, если её нет (sandbox без ручной миграции)."""
    cur.execute("""
        CREATE TABLE IF NOT EXISTS user_buddy_links (
            id SERIAL PRIMARY KEY,
            viewer_id INT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            subject_id INT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            can_read BOOLEAN NOT NULL DEFAULT true,
            can_write BOOLEAN NOT NULL DEFAULT false,
            status VARCHAR(20) NOT NULL DEFAULT 'pending',
            created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            revoked_at TIMESTAMPTZ,
            CONSTRAINT user_buddy_links_viewer_subject_uniq UNIQUE (viewer_id, subject_id),
            CONSTRAINT user_buddy_links_no_self CHECK (viewer_id != subject_id),
            CONSTRAINT user_buddy_links_status_chk CHECK (status IN ('pending', 'active', 'revoked'))
        )
    """)
    try:
        cur.execute("CREATE INDEX IF NOT EXISTS idx_user_buddy_links_viewer_active ON user_buddy_links (viewer_id) WHERE status = 'active'")
        cur.execute("CREATE INDEX IF NOT EXISTS idx_user_buddy_links_subject_active ON user_buddy_links (subject_id) WHERE status = 'active'")
    except psycopg2.ProgrammingError:
        pass


def _upsert_buddy_link(cur, viewer_id: int, subject_id: int, can_read: bool = True, can_write: bool = False, status: str = "active"):
    _ensure_user_buddy_links_table(cur)
    cur.execute("""
        INSERT INTO user_buddy_links (viewer_id, subject_id, can_read, can_write, status)
        VALUES (%s, %s, %s, %s, %s)
        ON CONFLICT (viewer_id, subject_id) DO UPDATE SET
            can_read = EXCLUDED.can_read,
            can_write = EXCLUDED.can_write,
            status = EXCLUDED.status,
            revoked_at = NULL
    """, (viewer_id, subject_id, can_read, can_write, status))


def _can_view_lk(cur, viewer_id: int, subject_id: int) -> bool:
    if viewer_id == subject_id:
        return True
    _ensure_user_buddy_links_table(cur)
    cur.execute("""
        SELECT 1 FROM user_buddy_links
        WHERE viewer_id = %s AND subject_id = %s AND status = 'active' AND can_read = true
    """, (viewer_id, subject_id))
    if cur.fetchone():
        return True
    cur.execute("SELECT buddy_id FROM users WHERE id = %s", (viewer_id,))
    row = cur.fetchone()
    return bool(row and row.get("buddy_id") == subject_id)


def _can_edit_lk(cur, editor_id: int, owner_id: int) -> bool:
    if editor_id == owner_id:
        return True
    _ensure_user_buddy_links_table(cur)
    cur.execute("""
        SELECT 1 FROM user_buddy_links
        WHERE viewer_id = %s AND subject_id = %s AND status = 'active' AND can_write = true
    """, (editor_id, owner_id))
    if cur.fetchone():
        return True
    cur.execute("SELECT buddy_id, buddy_trust FROM users WHERE id = %s", (editor_id,))
    row = cur.fetchone()
    return bool(row and row.get("buddy_id") == owner_id and row.get("buddy_trust"))


# --- Список пользователей для модалки «Добавить бадди» ---
@app.get("/users/list")
def users_list(exclude_user_id: Optional[int] = None, for_user_id: Optional[int] = None):
    """Список пользователей для приглашения в бадди. exclude_user_id — не включать; for_user_id — скрыть уже связанных."""
    conn = None
    try:
        conn = get_db_connection()
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            _ensure_user_buddy_links_table(cur)
            _ensure_buddy_requests_table(cur)
            conn.commit()
            sql_base = "SELECT id, name, surname FROM users WHERE 1=1"
            params: list = []
            if exclude_user_id is not None:
                sql_base += " AND id != %s"
                params.append(exclude_user_id)
            if for_user_id is not None:
                sql_base += """
                    AND id NOT IN (
                        SELECT subject_id FROM user_buddy_links
                        WHERE viewer_id = %s AND status = 'active'
                    )
                    AND id NOT IN (
                        SELECT to_user_id FROM buddy_requests
                        WHERE from_user_id = %s AND status = 'pending'
                    )
                    AND id NOT IN (
                        SELECT from_user_id FROM buddy_requests
                        WHERE to_user_id = %s AND status = 'pending'
                    )
                """
                params.extend([for_user_id, for_user_id, for_user_id])
            sql_base += " ORDER BY surname, name"
            cur.execute(sql_base, tuple(params) if params else None)
            rows = cur.fetchall()
            out = [{"id": r["id"], "name": (r.get("name") or "").strip(), "surname": (r.get("surname") or "").strip(), "avatar_path": None, "gender": r.get("gender")} for r in rows]
            try:
                sql_g = "SELECT id, name, surname, gender FROM users WHERE 1=1"
                params_g: list = []
                if exclude_user_id is not None:
                    sql_g += " AND id != %s"
                    params_g.append(exclude_user_id)
                if for_user_id is not None:
                    sql_g += """
                        AND id NOT IN (
                            SELECT subject_id FROM user_buddy_links
                            WHERE viewer_id = %s AND status = 'active'
                        )
                        AND id NOT IN (
                            SELECT to_user_id FROM buddy_requests
                            WHERE from_user_id = %s AND status = 'pending'
                        )
                        AND id NOT IN (
                            SELECT from_user_id FROM buddy_requests
                            WHERE to_user_id = %s AND status = 'pending'
                        )
                    """
                    params_g.extend([for_user_id, for_user_id, for_user_id])
                sql_g += " ORDER BY surname, name"
                cur.execute(sql_g, tuple(params_g) if params_g else None)
                rows = cur.fetchall()
                out = [{"id": r["id"], "name": (r.get("name") or "").strip(), "surname": (r.get("surname") or "").strip(), "avatar_path": None, "gender": r.get("gender")} for r in rows]
            except psycopg2.ProgrammingError:
                pass
            try:
                cur.execute("SELECT id, avatar_path FROM users WHERE avatar_path IS NOT NULL")
                for row in cur.fetchall():
                    for i in out:
                        if i["id"] == row["id"]:
                            i["avatar_path"] = row.get("avatar_path")
                            break
            except psycopg2.ProgrammingError:
                pass
            return out
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        _return_conn(conn)


@app.get("/users/me/viewable")
def get_viewable_subjects(user_id: int):
    """Кабинеты, которые user_id может просматривать: себя + активные связи viewer→subject."""
    conn = None
    try:
        conn = get_db_connection()
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            _ensure_user_buddy_links_table(cur)
            _ensure_buddy_requests_table(cur)
            conn.commit()
            cur.execute("SELECT id, name, surname, avatar_path FROM users WHERE id = %s", (user_id,))
            self_row = cur.fetchone()
            if not self_row:
                raise HTTPException(status_code=404, detail="Пользователь не найден")
            self_name = ((self_row.get("name") or "") + " " + (self_row.get("surname") or "")).strip()
            subjects = [{
                "id": user_id,
                "full_name": self_name or "Я",
                "avatar_path": self_row.get("avatar_path"),
                "is_self": True,
                "can_read": True,
                "can_write": True,
            }]
            cur.execute("""
                SELECT ubl.subject_id, ubl.can_read, ubl.can_write,
                       u.name, u.surname, u.avatar_path
                FROM user_buddy_links ubl
                JOIN users u ON u.id = ubl.subject_id
                WHERE ubl.viewer_id = %s AND ubl.status = 'active' AND ubl.can_read = true
                ORDER BY u.surname NULLS LAST, u.name
            """, (user_id,))
            seen = {user_id}
            for r in cur.fetchall():
                sid = r["subject_id"]
                if sid in seen:
                    continue
                seen.add(sid)
                fn = ((r.get("name") or "") + " " + (r.get("surname") or "")).strip()
                subjects.append({
                    "id": sid,
                    "full_name": fn or f"Участник #{sid}",
                    "avatar_path": r.get("avatar_path"),
                    "is_self": False,
                    "can_read": bool(r.get("can_read")),
                    "can_write": bool(r.get("can_write")),
                })
            cur.execute("SELECT buddy_id, buddy_trust FROM users WHERE id = %s", (user_id,))
            legacy = cur.fetchone()
            bid = legacy.get("buddy_id") if legacy else None
            if bid and bid not in seen:
                cur.execute("SELECT name, surname, avatar_path FROM users WHERE id = %s", (bid,))
                bu = cur.fetchone()
                if bu:
                    fn = ((bu.get("name") or "") + " " + (bu.get("surname") or "")).strip()
                    subjects.append({
                        "id": bid,
                        "full_name": fn or f"Участник #{bid}",
                        "avatar_path": bu.get("avatar_path"),
                        "is_self": False,
                        "can_read": True,
                        "can_write": bool(legacy.get("buddy_trust")),
                    })
            return {"subjects": subjects}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        _return_conn(conn)


@app.get("/users/me/access-grants")
def get_access_grants(user_id: int):
    """Кто имеет доступ к кабинету user_id (subject): список viewer с флагами can_read/can_write."""
    conn = None
    try:
        conn = get_db_connection()
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            _ensure_user_buddy_links_table(cur)
            ensure_buddy_alerts_schema(cur)
            conn.commit()
            cur.execute("""
                SELECT ubl.id AS link_id, ubl.viewer_id, ubl.can_read, ubl.can_write, ubl.status,
                       ubl.alert_steps_enabled, ubl.alert_reports_enabled,
                       u.name, u.surname, u.avatar_path
                FROM user_buddy_links ubl
                JOIN users u ON u.id = ubl.viewer_id
                WHERE ubl.subject_id = %s AND ubl.status = 'active'
                ORDER BY u.surname NULLS LAST, u.name
            """, (user_id,))
            grants = []
            for r in cur.fetchall():
                fn = ((r.get("name") or "") + " " + (r.get("surname") or "")).strip()
                grants.append({
                    "link_id": r["link_id"],
                    "viewer_id": r["viewer_id"],
                    "full_name": fn or f"Участник #{r['viewer_id']}",
                    "avatar_path": r.get("avatar_path"),
                    "can_read": bool(r.get("can_read")),
                    "can_write": bool(r.get("can_write")),
                    "alert_steps_enabled": bool(r.get("alert_steps_enabled")),
                    "alert_reports_enabled": bool(r.get("alert_reports_enabled")),
                })
            return {"grants": grants}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        _return_conn(conn)


@app.patch("/users/me/buddy-links")
def update_buddy_link(body: BuddyLinkUpdateBody, user_id: int, request: Request):
    """Обновить can_write для связи viewer→subject. can_read всегда true у активного бадди."""
    _require_session_user(request, user_id)
    if body.viewer_id == body.subject_id:
        raise HTTPException(status_code=400, detail="Нельзя менять доступ для себя")
    if body.subject_id != user_id:
        raise HTTPException(status_code=403, detail="Только владелец кабинета может менять доступ")
    conn = None
    try:
        conn = get_db_connection()
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            _ensure_user_buddy_links_table(cur)
            cur.execute("""
                SELECT id, status FROM user_buddy_links
                WHERE viewer_id = %s AND subject_id = %s
            """, (body.viewer_id, body.subject_id))
            row = cur.fetchone()
            if not row or row.get("status") != "active":
                raise HTTPException(status_code=404, detail="Связь не найдена")
            cur.execute("""
                UPDATE user_buddy_links
                SET can_read = true, can_write = %s
                WHERE viewer_id = %s AND subject_id = %s
            """, (body.can_write, body.viewer_id, body.subject_id))
            cur.execute("SELECT buddy_id FROM users WHERE id = %s", (body.viewer_id,))
            viewer = cur.fetchone()
            if viewer and viewer.get("buddy_id") == body.subject_id:
                cur.execute(
                    "UPDATE users SET buddy_trust = %s WHERE id = %s",
                    (body.can_write, body.viewer_id),
                )
            conn.commit()
            return {
                "viewer_id": body.viewer_id,
                "subject_id": body.subject_id,
                "can_read": True,
                "can_write": body.can_write,
            }
    except HTTPException:
        raise
    except Exception as e:
        if conn:
            conn.rollback()
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        _return_conn(conn)


@app.delete("/users/me/buddy-links")
def revoke_buddy_link(user_id: int, other_user_id: int, request: Request):
    """Разорвать связь с бадди в обе стороны (status=revoked). Только участник пары."""
    _require_session_user(request, user_id)
    if other_user_id == user_id:
        raise HTTPException(status_code=400, detail="Нельзя удалить себя")
    conn = None
    try:
        conn = get_db_connection()
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            _ensure_user_buddy_links_table(cur)
            cur.execute("""
                SELECT 1 FROM user_buddy_links
                WHERE status = 'active'
                  AND (
                    (viewer_id = %s AND subject_id = %s)
                    OR (viewer_id = %s AND subject_id = %s)
                  )
                LIMIT 1
            """, (user_id, other_user_id, other_user_id, user_id))
            if not cur.fetchone():
                raise HTTPException(status_code=404, detail="Связь не найдена")
            cur.execute("""
                UPDATE user_buddy_links
                SET status = 'revoked', revoked_at = NOW(), can_read = false, can_write = false
                WHERE status = 'active'
                  AND (
                    (viewer_id = %s AND subject_id = %s)
                    OR (viewer_id = %s AND subject_id = %s)
                  )
            """, (user_id, other_user_id, other_user_id, user_id))
            cur.execute(
                "UPDATE users SET buddy_id = NULL, buddy_trust = false WHERE id = %s AND buddy_id = %s",
                (user_id, other_user_id),
            )
            cur.execute(
                "UPDATE users SET buddy_id = NULL, buddy_trust = false WHERE id = %s AND buddy_id = %s",
                (other_user_id, user_id),
            )
            conn.commit()
            return {"ok": True, "other_user_id": other_user_id}
    except HTTPException:
        raise
    except Exception as e:
        if conn:
            conn.rollback()
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        _return_conn(conn)


# --- Buddy alerts (шаги / отчёты для бадди) ---
@app.get("/users/me/buddy-alert-settings")
def get_buddy_alert_settings_route(user_id: int):
    """Настройки уведомлений бадди для кабинета (шаги, отчёты, время digest)."""
    conn = None
    try:
        conn = get_db_connection()
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            _ensure_user_buddy_links_table(cur)
            ensure_buddy_alerts_schema(cur)
            conn.commit()
            return get_buddy_alert_settings(cur, user_id)
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        _return_conn(conn)


@app.patch("/users/me/buddy-alert-settings")
def patch_buddy_alert_settings_route(body: BuddyAlertSettingsPatch, user_id: int):
    """Обновить toggles уведомлений бадди и время ежедневного digest."""
    conn = None
    try:
        conn = get_db_connection()
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            _ensure_user_buddy_links_table(cur)
            ensure_buddy_alerts_schema(cur)
            out = patch_buddy_alert_settings(
                cur,
                user_id,
                share_steps=body.share_steps,
                share_reports=body.share_reports,
                receive_steps=body.receive_steps,
                receive_reports=body.receive_reports,
                daily_alert_at=body.daily_alert_at,
                timezone=body.timezone,
            )
            conn.commit()
            return out
    except Exception as e:
        if conn:
            conn.rollback()
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        _return_conn(conn)


@app.post("/users/me/daily-report-sent")
def post_daily_report_sent(body: DailyReportSentBody):
    """
    Раньше: copy/share → buddy_step_daily_reports (= «сдано»).
    Сейчас: copy/share — только UI-handoff, в SSOT не пишем (created=false).
    Эндпоинт оставлен для совместимости старого клиента.
    """
    method = (body.send_method or "").strip().lower()
    if method not in ("copy", "share"):
        raise HTTPException(status_code=400, detail="send_method должен быть copy или share")
    try:
        report_date = date.fromisoformat(body.report_date[:10])
    except ValueError:
        raise HTTPException(status_code=400, detail="report_date: формат YYYY-MM-DD")
    # Не создаём факт сдачи из clipboard / navigator.share.
    return {
        "ok": True,
        "created": False,
        "ignored": True,
        "reason": "copy_share_not_evidence",
        "report_date": report_date.isoformat(),
    }


@app.get("/users/me/buddy-alerts/unread-count")
def get_buddy_alerts_unread_count(user_id: int):
    """Непрочитанные уведомления бадди для колокольчика."""
    conn = None
    try:
        conn = get_db_connection()
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            ensure_buddy_alerts_schema(cur)
            conn.commit()
            return {"buddy_alerts_unread": count_unread_buddy_alerts(cur, user_id)}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        _return_conn(conn)


@app.patch("/users/me/buddy-alerts/{notification_id}/read")
def patch_buddy_alert_read(notification_id: int, user_id: int):
    """Отметить уведомление бадди прочитанным."""
    conn = None
    try:
        conn = get_db_connection()
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            ensure_buddy_alerts_schema(cur)
            ok = mark_buddy_notification_read(cur, notification_id, user_id)
            if not ok:
                raise HTTPException(status_code=404, detail="Уведомление не найдено")
            conn.commit()
            return {"ok": True}
    except HTTPException:
        raise
    except Exception as e:
        if conn:
            conn.rollback()
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        _return_conn(conn)


# --- Запросы в бадди (buddy_requests) ---
def _ensure_buddy_requests_table(cur):
    """Создать таблицу buddy_requests, если её нет (для совместимости без ручного запуска миграции)."""
    cur.execute("""
        CREATE TABLE IF NOT EXISTS buddy_requests (
            id SERIAL PRIMARY KEY,
            from_user_id INT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            to_user_id INT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            status VARCHAR(20) NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'accepted', 'declined', 'cancelled')),
            created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW()
        )
    """)
    try:
        cur.execute("CREATE INDEX IF NOT EXISTS idx_buddy_requests_to_user ON buddy_requests(to_user_id)")
        cur.execute("CREATE INDEX IF NOT EXISTS idx_buddy_requests_from_user ON buddy_requests(from_user_id)")
    except psycopg2.ProgrammingError:
        pass


@app.get("/buddy_requests")
def list_buddy_requests(user_id: int):
    """Список запросов для текущего пользователя: входящие (pending) и исходящие (pending)."""
    conn = None
    try:
        conn = get_db_connection()
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            _ensure_buddy_requests_table(cur)
            conn.commit()
            cur.execute("""
                SELECT br.id, br.from_user_id, br.to_user_id, br.status, br.created_at,
                       u.name AS from_name, u.surname AS from_surname
                FROM buddy_requests br
                JOIN users u ON u.id = br.from_user_id
                WHERE br.to_user_id = %s AND br.status = 'pending'
                ORDER BY br.created_at DESC
            """, (user_id,))
            incoming = [dict(r) for r in cur.fetchall()]
            cur.execute("""
                SELECT br.id, br.from_user_id, br.to_user_id, br.status, br.created_at,
                       u.name AS to_name, u.surname AS to_surname
                FROM buddy_requests br
                JOIN users u ON u.id = br.to_user_id
                WHERE br.from_user_id = %s AND br.status = 'pending'
                ORDER BY br.created_at DESC
            """, (user_id,))
            outgoing = [dict(r) for r in cur.fetchall()]
            return {"incoming": incoming, "outgoing": outgoing}
    finally:
        _return_conn(conn)


@app.post("/buddy_requests")
def create_buddy_request(body: BuddyRequestCreate, user_id: int, request: Request):
    """Отправить запрос в бадди. user_id — отправитель (from_user_id), body.to_user_id — кому."""
    _require_session_user(request, user_id)
    if body.to_user_id == user_id:
        raise HTTPException(status_code=400, detail="Нельзя отправить запрос себе")
    conn = None
    try:
        conn = get_db_connection()
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            _ensure_buddy_requests_table(cur)
            _ensure_user_buddy_links_table(cur)
            conn.commit()
            cur.execute("SELECT id FROM users WHERE id = %s", (body.to_user_id,))
            if not cur.fetchone():
                raise HTTPException(status_code=404, detail="Пользователь не найден")
            cur.execute("""
                SELECT 1 FROM user_buddy_links
                WHERE viewer_id = %s AND subject_id = %s AND status = 'active'
            """, (user_id, body.to_user_id))
            if cur.fetchone():
                raise HTTPException(status_code=400, detail="С этим пользователем уже есть активная связь")
            cur.execute(
                "SELECT id FROM buddy_requests WHERE from_user_id = %s AND to_user_id = %s AND status = 'pending'",
                (user_id, body.to_user_id),
            )
            if cur.fetchone():
                raise HTTPException(status_code=400, detail="Запрос уже отправлен")
            cur.execute(
                "INSERT INTO buddy_requests (from_user_id, to_user_id, status) VALUES (%s, %s, 'pending') RETURNING id, from_user_id, to_user_id, status, created_at",
                (user_id, body.to_user_id),
            )
            row = cur.fetchone()
            conn.commit()
            return dict(row)
    except HTTPException:
        raise
    except Exception as e:
        conn.rollback()
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        _return_conn(conn)


@app.patch("/buddy_requests/{request_id}")
def update_buddy_request(request_id: int, body: BuddyRequestUpdate, user_id: int, request: Request):
    """Принять или отклонить входящий запрос. Только тот, кому пришёл запрос (to_user_id), может менять статус."""
    _require_session_user(request, user_id)
    if body.status not in ("accepted", "declined"):
        raise HTTPException(status_code=400, detail="status должен быть accepted или declined")
    conn = None
    try:
        conn = get_db_connection()
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute("SELECT id, from_user_id, to_user_id, status FROM buddy_requests WHERE id = %s", (request_id,))
            row = cur.fetchone()
            if not row:
                raise HTTPException(status_code=404, detail="Запрос не найден")
            if row["to_user_id"] != user_id:
                raise HTTPException(status_code=403, detail="Только получатель может принять или отклонить запрос")
            if row["status"] != "pending":
                raise HTTPException(status_code=400, detail="Запрос уже обработан")
            from_id = row["from_user_id"]
            to_id = row["to_user_id"]
            cur.execute("UPDATE buddy_requests SET status = %s WHERE id = %s", (body.status, request_id))
            if body.status == "accepted":
                _ensure_user_buddy_links_table(cur)
                _upsert_buddy_link(cur, from_id, to_id, can_read=True, can_write=False)
                _upsert_buddy_link(cur, to_id, from_id, can_read=True, can_write=False)
                cur.execute("UPDATE users SET buddy_id = %s WHERE id = %s", (to_id, from_id))
                cur.execute("UPDATE users SET buddy_id = %s WHERE id = %s", (from_id, to_id))
                cur.execute("SELECT name, surname, avatar_path FROM users WHERE id = %s", (from_id,))
                buddy_row = cur.fetchone()
                buddy_name = ((buddy_row.get("name") or "") + " " + (buddy_row.get("surname") or "")).strip() if buddy_row else ""
                buddy_avatar_path = buddy_row.get("avatar_path") if buddy_row else None
            else:
                buddy_name = None
                buddy_avatar_path = None
            conn.commit()
            out = {"id": request_id, "status": body.status}
            if body.status == "accepted":
                out["buddy_id"] = from_id
                out["buddy_name"] = buddy_name
                out["buddy_avatar_path"] = buddy_avatar_path
            return out
    except HTTPException:
        raise
    except Exception as e:
        conn.rollback()
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        _return_conn(conn)


@app.delete("/buddy_requests/{request_id}")
def cancel_buddy_request(request_id: int, user_id: int, request: Request):
    """Отменить исходящий запрос. Только отправитель (from_user_id) может отменить."""
    _require_session_user(request, user_id)
    conn = None
    try:
        conn = get_db_connection()
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute("SELECT id, from_user_id, status FROM buddy_requests WHERE id = %s", (request_id,))
            row = cur.fetchone()
            if not row:
                raise HTTPException(status_code=404, detail="Запрос не найден")
            if row["from_user_id"] != user_id:
                raise HTTPException(status_code=403, detail="Только отправитель может отменить запрос")
            if row["status"] != "pending":
                raise HTTPException(status_code=400, detail="Запрос уже обработан")
            cur.execute("UPDATE buddy_requests SET status = 'cancelled' WHERE id = %s", (request_id,))
            conn.commit()
            return {"id": request_id, "status": "cancelled"}
    except HTTPException:
        raise
    except Exception as e:
        conn.rollback()
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        _return_conn(conn)


# --- Эндпоинт: РЕГИСТРАЦИЯ ---
@app.post("/register")
def register_user(user: UserRegister, response: Response):
    """Регистрация: name, surname, phone, city; пароль хешируется bcrypt."""
    if not (user.password or "").strip() or len(user.password) < 4:
        raise HTTPException(status_code=400, detail="Пароль — минимум 4 символа")
    conn = None
    try:
        conn = get_db_connection()
        with conn.cursor() as cur:
            phone_alt = ("+7" + user.phone[1:]) if user.phone.startswith("8") and len(user.phone) >= 11 else user.phone
            cur.execute("SELECT id FROM users WHERE phone = %s OR phone = %s", (user.phone, phone_alt))
            if cur.fetchone():
                raise HTTPException(status_code=400, detail="Пользователь с таким телефоном уже зарегистрирован")
            tel = (user.telegram or "").strip() or None
            vk_val = (user.vk or "").strip() or None
            try:
                contact_max = _normalize_max_contact(user.contact_max) or None
            except ValueError as exc:
                raise HTTPException(status_code=400, detail=str(exc))
            contact_whatsapp = (user.contact_whatsapp or "").strip() or None
            email_val = (user.email or "").strip() or None
            cur.execute("""
                INSERT INTO users (
                    name, surname, phone, city, password_hash,
                    telegram, vk, contact_max, contact_whatsapp, email
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                RETURNING id
            """, (
                user.name.strip(),
                user.surname.strip(),
                user.phone,
                user.city.strip(),
                bcrypt.hash(_bcrypt_password(user.password)),
                tel,
                vk_val,
                contact_max,
                contact_whatsapp,
                email_val,
            ))
            row = cur.fetchone()
            user_id = row[0] if isinstance(row, tuple) else row["id"]
            _touch_user_last_seen(cur, user_id)
        conn.commit()
        _set_session_cookie(response, user_id)
        return {"id": user_id}
    except HTTPException:
        raise
    except Exception as e:
        conn.rollback()
        raise HTTPException(status_code=500, detail=f"Ошибка сервера: {str(e)}")
    finally:
        _return_conn(conn)

# --- Справочники для мечт ---
@app.get("/dreams_statuses")
def list_dream_statuses():
    """Список статусов мечты (id, code, label_ru, icon)."""
    conn = None
    try:
        conn = get_db_connection()
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute("SELECT id, code, label_ru, icon FROM dreams_statuses ORDER BY id")
            return [dict(r) for r in cur.fetchall()]
    finally:
        _return_conn(conn)

@app.get("/dreams_categories")
@app.get("/dream_categories")  # алиас для обратной совместимости
def list_dream_categories():
    """Список категорий мечты (id, code, label_ru, icon)."""
    conn = None
    try:
        conn = get_db_connection()
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute("SELECT id, code, label_ru, icon FROM dreams_categories ORDER BY id")
            return [dict(r) for r in cur.fetchall()]
    finally:
        _return_conn(conn)

def _can_edit_buddy_dream(cur, editor_id: int, dream_owner_id: int) -> bool:
    """Проверяет, может ли editor_id редактировать мечты владельца dream_owner_id."""
    return _can_edit_lk(cur, editor_id, dream_owner_id)

def _resolve_editor_and_check_dream(cur, dream_id: int, user_id: int, viewer_id: Optional[int]) -> int:
    """Возвращает user_id владельца мечты и проверяет, что текущий запросчик (editor) может её редактировать. Иначе 403/404."""
    cur.execute("SELECT id, user_id FROM dreams WHERE id = %s AND deleted_at IS NULL", (dream_id,))
    dream = cur.fetchone()
    if not dream:
        raise HTTPException(status_code=404, detail="Мечта не найдена")
    owner_id = dream["user_id"]
    editor_id = viewer_id if viewer_id is not None else user_id
    if not _can_edit_buddy_dream(cur, editor_id, owner_id):
        raise HTTPException(status_code=403, detail="Нет права редактировать эту мечту")
    return owner_id

def _is_protected_library_dream(dream_id, owner_id):
    return dream_id == LIBRARY_PILOT_DREAM_ID and owner_id == LIBRARY_PILOT_OWNER_ID


def _is_library_reading_pilot(dream_id, owner_id):
    return _is_protected_library_dream(dream_id, owner_id) and os.getenv("ISLAND_LIBRARY_PILOT", "1") == "1"


def _is_service_library(dream):
    settings = dream.get("settings")
    return (
        dream.get("rule_code") == "books_reading"
        and isinstance(settings, dict) and settings.get("library_mode") is True
    )


def _library_blocks_new_steps(dream_id, owner_id, dream):
    return _is_service_library(dream) and not _is_protected_library_dream(dream_id, owner_id)


def _require_step_creation_allowed(cur, dream_id, owner_id, reading_step=None):
    cur.execute("SELECT rule_code, settings FROM dreams WHERE id = %s AND deleted_at IS NULL FOR SHARE", (dream_id,))
    dream = cur.fetchone()
    if not dream:
        raise HTTPException(status_code=404, detail="Мечта не найдена")
    if reading_step is not None:
        if not _is_service_library(dream):
            raise HTTPException(status_code=409, detail="Структурированный шаг чтения доступен только в библиотеке")
    elif _library_blocks_new_steps(dream_id, owner_id, dream):
        raise HTTPException(status_code=409, detail="Создайте структурированный шаг в разделе «Библиотека»")


def _build_dream_item(row, steps_by_dream, books_by_dream=None, *, owner_id=None, is_owner=False):
    """Собирает один элемент для ответа GET /dreams из строки БД."""
    dream_id = row["id"]
    title = (row.get("dream") or "").strip()
    dream_text = row.get("dream") or ""
    dl = row.get("deadline")
    deadline = str(dl) if dl is not None else None
    steps = steps_by_dream.get(dream_id, [])
    books = (books_by_dream or {}).get(dream_id, [])
    if any(step.get("reading_step") for step in steps):
        book_statuses = {book["status"] for book in books}
        visible_steps = []
        for source in steps:
            step = dict(source)
            marked_title = step.pop("marked_reading_title", None)
            reading = step.get("reading_step")
            if reading:
                marked = step["completed"] or step["waived"]
                if not (step["deleted"] or marked or READING_BOOK_STATUS[reading["action"]] in book_statuses):
                    continue
                if is_owner:
                    step["title"] = marked_title or _reading_display_title(reading, books, marked=marked)
            visible_steps.append(step)
        steps = visible_steps
    price = row.get("price")
    if price is not None and hasattr(price, "__float__"):
        try:
            price = float(price)
        except (TypeError, ValueError):
            price = None
    status_obj = None
    if row.get("status_code"):
        status_obj = {"id": row.get("status_id"), "code": row.get("status_code"), "label_ru": row.get("status_label"), "icon": row.get("status_icon")}
    category_obj = None
    if row.get("category_id") and row.get("category_code"):
        category_obj = {"id": row.get("category_id"), "code": row.get("category_code"), "label_ru": row.get("category_label"), "icon": row.get("category_icon")}
    measure_enabled = bool(row.get("measure_enabled"))
    if measure_enabled:
        progress = _measured_progress(
            row.get("measure_initial"),
            row.get("measure_current"),
            row.get("measure_target"),
        )
        progress_source = "measure"
    else:
        progress = _step_progress(steps)
        progress_source = "steps"

    def _number_out(value):
        if value is None:
            return None
        try:
            return float(value)
        except (TypeError, ValueError):
            return None

    has_photo = bool((row.get("image_url") or "").strip())
    photo_url = f"/dreams/{dream_id}/photo" if has_photo else None
    item = {
        "id": dream_id,
        "title": title,
        "dream": dream_text,
        "description": "",
        "image_url": photo_url,
        "photo_url": photo_url,
        "has_photo": has_photo,
        "product_url": row.get("product_url"),
        "status": row.get("status_code") or "planned",
        "status_id": row.get("status_id"),
        "status_obj": status_obj,
        "deadline": deadline,
        "category": row.get("category_code"),
        "category_obj": category_obj,
        "price": price,
        "is_public": row.get("is_public") if row.get("is_public") is not None else True,
        "measure_enabled": measure_enabled,
        "measure_unit": row.get("measure_unit"),
        "measure_initial": _number_out(row.get("measure_initial")),
        "measure_current": _number_out(row.get("measure_current")),
        "measure_target": _number_out(row.get("measure_target")),
        "progress": round(progress, 2),
        "progress_source": progress_source,
        "favorites_count": int(row.get("favorites_count") or 0),
        "likes_count": int(row.get("likes_count") or 0),
        "steps": steps,
        "rule_code": row.get("rule_code"),
        "settings": row.get("settings"),
        "books": books,
        "archived": bool(row.get("archived")),
        "fulfillment_count": int(row.get("fulfillment_count") or 0),
    }
    if _is_protected_library_dream(dream_id, owner_id):
        item["library_protected"] = True
    if _library_blocks_new_steps(dream_id, owner_id, row):
        item["step_creation_blocked"] = True
    if is_owner and _is_service_library(row):
        item["library_step_available"] = True
    settings = row.get("settings")
    if (
        is_owner and _is_library_reading_pilot(dream_id, owner_id)
        and row.get("rule_code") == "books_reading"
        and isinstance(settings, dict) and settings.get("library_mode") is True
    ):
        target = settings.get("reading_target")
        if type(target) is not int or not 0 < target <= LIBRARY_MAX_READING_TARGET:
            target = None
        read = sum(book["status"] == "finished" for book in books)
        item["library_reading"] = {
            "total": len(books), "read": read, "target": target,
            "percent": min(100, round(100 * read / target, 2)) if target else None,
            "days": max(0, (moscow_today() - LIBRARY_PILOT_READING_START).days + 1),
        }
    return item


DREAM_PHOTO_EXTENSIONS = frozenset((".jpg", ".jpeg", ".png", ".webp"))
DREAM_PHOTO_MAX_BYTES = 20 * 1024 * 1024


def _dream_photo_extension(content: bytes, original_name: str) -> str:
    requested = Path(original_name or "").suffix.lower()
    if requested not in DREAM_PHOTO_EXTENSIONS:
        raise HTTPException(status_code=400, detail="Разрешены только jpg, png и webp")
    if content.startswith(b"\xff\xd8\xff"):
        detected = ".jpg"
    elif content.startswith(b"\x89PNG\r\n\x1a\n"):
        detected = ".png"
    elif len(content) >= 12 and content[:4] == b"RIFF" and content[8:12] == b"WEBP":
        detected = ".webp"
    else:
        raise HTTPException(status_code=400, detail="Файл не является поддерживаемым изображением")
    normalized_requested = ".jpg" if requested == ".jpeg" else requested
    if normalized_requested != detected:
        raise HTTPException(status_code=400, detail="Расширение файла не соответствует изображению")
    return detected


def _dream_photo_file(stored_path: Optional[str]) -> Optional[Path]:
    raw = (stored_path or "").strip().replace("\\", "/")
    if not raw.startswith("dreams/"):
        return None
    name = raw.split("/", 1)[1]
    if not name or name != Path(name).name:
        return None
    return DREAM_PHOTOS_DIR / name


@app.get("/dreams/{dream_id}/photo", response_class=FileResponse)
def get_dream_photo(dream_id: int, request: Request):
    """Фото открытой мечты доступно публично; закрытой — владельцу или бадди с can_read."""
    conn = None
    try:
        conn = get_db_connection()
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(
                "SELECT user_id, is_public, image_url FROM dreams WHERE id = %s AND deleted_at IS NULL",
                (dream_id,),
            )
            dream = cur.fetchone()
            if not dream or not dream.get("image_url"):
                raise HTTPException(status_code=404, detail="Фото не найдено")
            is_public = dream.get("is_public") is not False
            if not is_public:
                actor_id = _session_user_id(request, required=True)
                if not _can_view_lk(cur, int(actor_id), int(dream["user_id"])):
                    raise HTTPException(status_code=403, detail="Нет доступа к закрытой мечте")
            path = _dream_photo_file(dream.get("image_url"))
            if path is None or not path.is_file():
                raise HTTPException(status_code=404, detail="Фото не найдено")
            # Один и тот же URL может стать закрытым; не оставляем публичную копию
            # в браузере/прокси после смены видимости.
            headers = {
                "Cache-Control": "private, no-store, max-age=0"
                if not is_public
                else "private, max-age=120"
            }
        # Доступ проверен, поэтому конвертацию изображения выполняем уже
        # после возврата соединения в пул.
        _return_conn(conn)
        conn = None
        if request.query_params.get("view") == "feed":
            derived = light_file(PRIVATE_MEDIA_DIR / "derived", path, "feed")
            media = "image/webp" if derived.suffix == ".webp" else None
            return FileResponse(derived, media_type=media, headers=headers)
        return FileResponse(path, headers=headers)
    finally:
        _return_conn(conn)


@app.post("/dreams/{dream_id}/photo")
def upload_dream_photo(
    dream_id: int,
    request: Request,
    file: UploadFile = File(...),
):
    """Загрузить/заменить фото. Только владелец или бадди с can_write по защищённой сессии."""
    actor_id = _require_session_user(request)
    content = file.file.read(DREAM_PHOTO_MAX_BYTES + 1)
    if not content:
        raise HTTPException(status_code=400, detail="Файл пуст")
    if len(content) > DREAM_PHOTO_MAX_BYTES:
        raise HTTPException(status_code=400, detail="Фото должно быть не больше 20 МБ")
    ext = _dream_photo_extension(content, file.filename or "")
    new_name = f"{dream_id}-{uuid.uuid4().hex}{ext}"
    new_path = DREAM_PHOTOS_DIR / new_name
    temp_path = DREAM_PHOTOS_DIR / (new_name + ".tmp")
    conn = None
    old_path = None
    try:
        conn = get_db_connection()
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute("SELECT user_id, image_url FROM dreams WHERE id = %s AND deleted_at IS NULL", (dream_id,))
            dream = cur.fetchone()
            if not dream:
                raise HTTPException(status_code=404, detail="Мечта не найдена")
            if not _can_edit_lk(cur, actor_id, int(dream["user_id"])):
                raise HTTPException(status_code=403, detail="Нет права менять фото этой мечты")
            if _is_library_reading_pilot(dream_id, dream["user_id"]):
                raise HTTPException(status_code=409, detail="Изображение библиотеки защищено")
            old_path = _dream_photo_file(dream.get("image_url"))
            temp_path.write_bytes(content)
            temp_path.replace(new_path)
            cur.execute(
                "UPDATE dreams SET image_url = %s WHERE id = %s",
                (f"dreams/{new_name}", dream_id),
            )
            conn.commit()
        if old_path and old_path != new_path:
            try:
                old_path.unlink(missing_ok=True)
            except OSError:
                app_logger.warning("Не удалось удалить предыдущий файл фото мечты %s", dream_id)
        return {
            "ok": True,
            "has_photo": True,
            "image_url": f"/dreams/{dream_id}/photo",
            "photo_url": f"/dreams/{dream_id}/photo",
        }
    except HTTPException:
        if conn:
            conn.rollback()
        new_path.unlink(missing_ok=True)
        temp_path.unlink(missing_ok=True)
        raise
    except Exception as e:
        if conn:
            conn.rollback()
        new_path.unlink(missing_ok=True)
        temp_path.unlink(missing_ok=True)
        raise HTTPException(status_code=500, detail=f"Не удалось сохранить фото: {str(e)}")
    finally:
        _return_conn(conn)


@app.delete("/dreams/{dream_id}/photo")
def delete_dream_photo(dream_id: int, request: Request):
    """Удалить фото мечты. Только владелец или бадди с can_write."""
    actor_id = _require_session_user(request)
    conn = None
    photo_path = None
    try:
        conn = get_db_connection()
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute("SELECT user_id, image_url FROM dreams WHERE id = %s AND deleted_at IS NULL", (dream_id,))
            dream = cur.fetchone()
            if not dream:
                raise HTTPException(status_code=404, detail="Мечта не найдена")
            if not _can_edit_lk(cur, actor_id, int(dream["user_id"])):
                raise HTTPException(status_code=403, detail="Нет права удалять фото этой мечты")
            if _is_library_reading_pilot(dream_id, dream["user_id"]):
                raise HTTPException(status_code=409, detail="Изображение библиотеки защищено")
            photo_path = _dream_photo_file(dream.get("image_url"))
            cur.execute("UPDATE dreams SET image_url = NULL WHERE id = %s", (dream_id,))
            conn.commit()
        if photo_path:
            try:
                photo_path.unlink(missing_ok=True)
            except OSError:
                app_logger.warning("Не удалось удалить файл фото мечты %s", dream_id)
        return {"ok": True, "has_photo": False, "image_url": None, "photo_url": None}
    except HTTPException:
        if conn:
            conn.rollback()
        raise
    except Exception as e:
        if conn:
            conn.rollback()
        raise HTTPException(status_code=500, detail=f"Не удалось удалить фото: {str(e)}")
    finally:
        _return_conn(conn)


@app.get("/dreams/showcase/counts")
def get_dreams_showcase_counts(user_id: Optional[int] = None):
    """Счётчики витрины: new, helping, favorites, all. Для отображения при просмотре своих мечт."""
    contact_filter = showcase_contacts.has_contact_sql("u")
    conn = None
    try:
        conn = get_db_connection()
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(
                f"""SELECT COUNT(*) AS n FROM dreams d JOIN users u ON u.id = d.user_id WHERE COALESCE(d.is_public, true) = true AND d.deleted_at IS NULL AND d.status_id <> (SELECT id FROM dreams_statuses WHERE code='failed') AND {contact_filter}"""
            )
            count_all = cur.fetchone()["n"] or 0
            count_new = count_all
            count_favorites = 0
            if user_id:
                cur.execute(
                    f"""SELECT COUNT(*) AS n FROM dreams d JOIN users u ON u.id = d.user_id
                       WHERE COALESCE(d.is_public, true) = true AND d.deleted_at IS NULL AND d.status_id <> (SELECT id FROM dreams_statuses WHERE code='failed') AND {contact_filter}
                       AND NOT EXISTS (SELECT 1 FROM user_dream_views v WHERE v.user_id = %s AND v.dream_id = d.id)""",
                    (user_id,),
                )
                count_new = cur.fetchone()["n"] or 0
                cur.execute(
                    f"""SELECT COUNT(*) AS n FROM user_dream_favorites f
                       JOIN dreams d ON d.id = f.dream_id AND COALESCE(d.is_public, true) = true AND d.deleted_at IS NULL AND d.status_id <> (SELECT id FROM dreams_statuses WHERE code='failed')
                       JOIN users u ON u.id = d.user_id WHERE {contact_filter} AND f.user_id = %s""",
                    (user_id,),
                )
                count_favorites = cur.fetchone()["n"] or 0
                cur.execute(
                    f"""SELECT COUNT(*) AS n FROM user_dream_likes l
                       JOIN dreams d ON d.id = l.dream_id AND COALESCE(d.is_public, true) = true AND d.deleted_at IS NULL AND d.status_id <> (SELECT id FROM dreams_statuses WHERE code='failed')
                       JOIN users u ON u.id = d.user_id WHERE {contact_filter} AND l.user_id = %s""",
                    (user_id,),
                )
                count_likes = cur.fetchone()["n"] or 0
            else:
                count_likes = 0
            buddy_alerts_unread = 0
            if user_id:
                try:
                    ensure_buddy_alerts_schema(cur)
                    buddy_alerts_unread = count_unread_buddy_alerts(cur, user_id)
                except Exception:
                    pass
            return {
                "new": count_new, "helping": 0, "helped": 0,
                "favorites": count_favorites, "likes": count_likes, "all": count_all,
                "in_progress": 0, "pending_completion": 0,
                "buddy_alerts_unread": buddy_alerts_unread,
            }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        _return_conn(conn)


def _showcase_photo_fields(row, dream_id: int) -> dict:
    """Публичный адрес обложки. Сам файл по-прежнему отдаёт GET /dreams/{id}/photo."""
    if not (row.get("image_url") or "").strip():
        return {"has_photo": False, "image_url": None}
    return {"has_photo": True, "image_url": f"/dreams/{dream_id}/photo"}


def _showcase_contact_fields(row, *, include_contacts: bool) -> dict:
    """Контакты Витрины только вошедшему жителю; гостю не отдаём."""
    if not include_contacts:
        return {}
    return {
        "telegram": (row.get("user_telegram") or "").strip() or None,
        "vk": (row.get("user_vk") or "").strip() or None,
        "phone": row.get("user_phone"),
    }


@app.get("/dreams/showcase")
def get_dreams_showcase(request: Request, user_id: Optional[int] = None, showcase_filter: Optional[str] = None):
    """Витрина мечт: публичные мечты. user_id — для флагов. showcase_filter: new, all, favorites, likes, viewed."""
    if showcase_filter in {"helping", "helped", "in_progress"}:
        if showcase_filter == "in_progress" and user_id:
            _require_session_user(request, user_id)
        return {"dreams": [], "counts": {"helping": 0, "helped": 0, "in_progress": 0, "pending_completion": 0}}
    include_contacts = _session_user_id(request, required=False) is not None
    contact_filter = showcase_contacts.has_contact_sql("u")
    conn = None
    try:
        conn = get_db_connection()
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            if showcase_filter == "favorites" and user_id:
                try:
                    cur.execute(
                        "SELECT dream_id FROM user_dream_favorites WHERE user_id = %s",
                        (user_id,),
                    )
                    fav_ids = [r["dream_id"] for r in cur.fetchall()]
                except Exception:
                    fav_ids = []
                if not fav_ids:
                    try:
                        cur.execute(f"""SELECT COUNT(*) AS n FROM dreams d JOIN users u ON u.id = d.user_id WHERE COALESCE(d.is_public, true) = true AND d.deleted_at IS NULL AND d.status_id <> (SELECT id FROM dreams_statuses WHERE code='failed') AND {contact_filter}""")
                        count_all = cur.fetchone()["n"] or 0
                        cur.execute(f"""SELECT COUNT(*) AS n FROM user_dream_favorites f
                            JOIN dreams d ON d.id = f.dream_id JOIN users u ON u.id = d.user_id
                            WHERE f.user_id = %s AND COALESCE(d.is_public, true) = true
                              AND d.deleted_at IS NULL AND d.status_id <> (SELECT id FROM dreams_statuses WHERE code='failed')
                              AND {contact_filter}""", (user_id,))
                        count_favorites = cur.fetchone()["n"] or 0
                    except Exception:
                        count_all = count_favorites = 0
                    counts = {"new": 0, "helping": 0, "helped": 0, "favorites": count_favorites, "all": count_all}
                    return {"dreams": [], "counts": counts}
                try:
                    cur.execute(f"""
                        SELECT d.id, d.dream, d.deadline, d.price, d.date, d.user_id, d.image_url,
                               COALESCE(s.code, 'planned') AS status_code, s.label_ru AS status_label,
                               u.name AS user_name, u.surname AS user_surname, u.city AS user_city,
                               u.avatar_path AS user_avatar_path,
                               u.telegram AS user_telegram, u.vk AS user_vk, CASE WHEN to_jsonb(u)->>'phone_visible' = 'true' THEN u.phone END AS user_phone
                        FROM dreams d
                        JOIN users u ON u.id = d.user_id
                        LEFT JOIN dreams_statuses s ON d.status_id = s.id
                        WHERE d.id = ANY(%s) AND COALESCE(d.is_public, true) = true AND d.deleted_at IS NULL AND d.status_id <> (SELECT id FROM dreams_statuses WHERE code='failed') AND {contact_filter}
                        ORDER BY d.date DESC NULLS LAST, d.id DESC
                    """, (fav_ids,))
                    rows = cur.fetchall()
                except psycopg2.ProgrammingError:
                    conn.rollback()
                    cur.execute(f"""
                        SELECT d.id, d.dream, d.deadline, d.price, d.date, d.user_id, d.image_url,
                               u.name AS user_name, u.surname AS user_surname, u.city AS user_city,
                               u.avatar_path AS user_avatar_path,
                               u.telegram AS user_telegram, u.vk AS user_vk, CASE WHEN to_jsonb(u)->>'phone_visible' = 'true' THEN u.phone END AS user_phone
                        FROM dreams d JOIN users u ON u.id = d.user_id
                        WHERE d.id = ANY(%s) AND COALESCE(d.is_public, true) = true AND d.deleted_at IS NULL AND d.status_id <> (SELECT id FROM dreams_statuses WHERE code='failed') AND {contact_filter}
                        ORDER BY d.date DESC NULLS LAST, d.id DESC
                    """, (fav_ids,))
                    rows = cur.fetchall()
                    for r in rows:
                        r["status_code"] = "planned"
                        r["status_label"] = "Запланировано"
                dream_ids = [r["id"] for r in rows]
                viewed = set()
                try:
                    cur.execute("SELECT dream_id FROM user_dream_views WHERE user_id = %s AND dream_id = ANY(%s)", (user_id, dream_ids))
                    viewed = {r["dream_id"] for r in cur.fetchall()}
                except psycopg2.ProgrammingError:
                    pass
                favorites_count_by_dream = {}
                likes_count_by_dream = {}
                liked = set()
                try:
                    cur.execute("SELECT dream_id, COUNT(*) AS c FROM user_dream_favorites WHERE dream_id = ANY(%s) GROUP BY dream_id", (dream_ids,))
                    for row in cur.fetchall():
                        favorites_count_by_dream[row["dream_id"]] = row["c"] or 0
                    cur.execute("SELECT dream_id, COUNT(*) AS c FROM user_dream_likes WHERE dream_id = ANY(%s) GROUP BY dream_id", (dream_ids,))
                    for row in cur.fetchall():
                        likes_count_by_dream[row["dream_id"]] = row["c"] or 0
                    cur.execute("SELECT dream_id FROM user_dream_likes WHERE user_id = %s AND dream_id = ANY(%s)", (user_id, dream_ids))
                    liked = {row["dream_id"] for row in cur.fetchall()}
                except psycopg2.ProgrammingError:
                    pass
                result = []
                for r in rows:
                    did = r["id"]
                    full_name = f"{r.get('user_name') or ''} {r.get('user_surname') or ''}".strip() or "Участник"
                    price_val = float(r["price"]) if r.get("price") is not None else None
                    item = {
                        "id": did,
                        "dream": r.get("dream") or "",
                        "deadline": str(r["deadline"]) if r.get("deadline") else None,
                        "price": price_val,
                        "date": str(r["date"]) if r.get("date") else None,
                        "user_id": r["user_id"],
                        "user_name": full_name,
                        "user_avatar_path": (r.get("user_avatar_path") or "").strip() or None,
                        "city": (r.get("user_city") or "").strip() or None,
                        "status": r.get("status_code") or "planned",
                        "status_label": r.get("status_label") or "Запланировано",
                        **_showcase_contact_fields(r, include_contacts=include_contacts),
                        **_showcase_photo_fields(r, did),
                        "is_viewed": did in viewed,
                        "is_favorite": True,
                        "is_liked": did in liked,
                        "likes_count": likes_count_by_dream.get(did, 0),
                        "is_helping": False,
                        "is_helped": False,
                        "pending_completion_request": False,
                        "favorites_count": favorites_count_by_dream.get(did, 0),
                    }
                    result.append(item)
                try:
                    cur.execute(f"""SELECT COUNT(*) AS n FROM dreams d JOIN users u ON u.id = d.user_id WHERE COALESCE(d.is_public, true) = true AND d.deleted_at IS NULL AND d.status_id <> (SELECT id FROM dreams_statuses WHERE code='failed') AND {contact_filter}""")
                    count_all = cur.fetchone()["n"] or 0
                    cur.execute(f"""SELECT COUNT(*) AS n FROM user_dream_favorites f
                            JOIN dreams d ON d.id = f.dream_id JOIN users u ON u.id = d.user_id
                            WHERE f.user_id = %s AND COALESCE(d.is_public, true) = true
                              AND d.deleted_at IS NULL AND d.status_id <> (SELECT id FROM dreams_statuses WHERE code='failed')
                              AND {contact_filter}""", (user_id,))
                    count_favorites = cur.fetchone()["n"] or 0
                except Exception:
                    count_all = count_favorites = 0
                counts = {"new": 0, "helping": 0, "helped": 0, "favorites": count_favorites, "all": count_all}
                return {"dreams": result, "counts": counts}
            try:
                cur.execute(f"""
                    SELECT d.id, d.dream, d.deadline, d.price, d.date, d.user_id, d.image_url,
                           COALESCE(s.code, 'planned') AS status_code,
                           s.label_ru AS status_label,
                           u.name AS user_name, u.surname AS user_surname, u.city AS user_city,
                           u.avatar_path AS user_avatar_path,
                           u.telegram AS user_telegram, u.vk AS user_vk, CASE WHEN to_jsonb(u)->>'phone_visible' = 'true' THEN u.phone END AS user_phone
                    FROM dreams d
                    JOIN users u ON u.id = d.user_id
                    LEFT JOIN dreams_statuses s ON d.status_id = s.id
                    WHERE COALESCE(d.is_public, true) = true AND d.deleted_at IS NULL AND d.status_id <> (SELECT id FROM dreams_statuses WHERE code='failed') AND {contact_filter}
                    ORDER BY d.id DESC
                """)
                rows = cur.fetchall()
            except psycopg2.ProgrammingError:
                conn.rollback()
                cur.execute(f"""
                    SELECT d.id, d.dream, d.deadline, d.price, d.date, d.user_id, d.image_url,
                           u.name AS user_name, u.surname AS user_surname, u.city AS user_city,
                           u.avatar_path AS user_avatar_path,
                           u.telegram AS user_telegram, u.vk AS user_vk, CASE WHEN to_jsonb(u)->>'phone_visible' = 'true' THEN u.phone END AS user_phone
                    FROM dreams d
                    JOIN users u ON u.id = d.user_id
                    WHERE COALESCE(d.is_public, true) = true AND d.deleted_at IS NULL AND d.status_id <> (SELECT id FROM dreams_statuses WHERE code='failed') AND {contact_filter}
                    ORDER BY d.id DESC
                """)
                rows = cur.fetchall()
                for r in rows:
                    r["status_code"] = "planned"
                    r["status_label"] = "Запланировано"
            dream_ids = [r["id"] for r in rows]
            viewed = set()
            favorites = set()
            likes = set()
            if user_id and dream_ids:
                try:
                    cur.execute(
                        "SELECT dream_id FROM user_dream_views WHERE user_id = %s AND dream_id = ANY(%s)",
                        (user_id, dream_ids),
                    )
                    viewed = {r["dream_id"] for r in cur.fetchall()}
                    cur.execute(
                        "SELECT dream_id FROM user_dream_favorites WHERE user_id = %s AND dream_id = ANY(%s)",
                        (user_id, dream_ids),
                    )
                    favorites = {r["dream_id"] for r in cur.fetchall()}
                    cur.execute(
                        "SELECT dream_id FROM user_dream_likes WHERE user_id = %s AND dream_id = ANY(%s)",
                        (user_id, dream_ids),
                    )
                    likes = {r["dream_id"] for r in cur.fetchall()}
                except psycopg2.ProgrammingError:
                    pass
            favorites_count_by_dream = {}
            likes_count_by_dream = {}
            if dream_ids:
                try:
                    cur.execute(
                        "SELECT dream_id, COUNT(*) AS c FROM user_dream_favorites WHERE dream_id = ANY(%s) GROUP BY dream_id",
                        (dream_ids,),
                    )
                    for row in cur.fetchall():
                        favorites_count_by_dream[row["dream_id"]] = row["c"] or 0
                    cur.execute(
                        "SELECT dream_id, COUNT(*) AS c FROM user_dream_likes WHERE dream_id = ANY(%s) GROUP BY dream_id",
                        (dream_ids,),
                    )
                    for row in cur.fetchall():
                        likes_count_by_dream[row["dream_id"]] = row["c"] or 0
                except psycopg2.ProgrammingError:
                    pass
            result = []
            for r in rows:
                did = r["id"]
                full_name = f"{r.get('user_name') or ''} {r.get('user_surname') or ''}".strip() or "Участник"
                price_val = r.get("price")
                if price_val is not None:
                    try:
                        price_val = float(price_val)
                    except (TypeError, ValueError):
                        price_val = None
                else:
                    price_val = None
                item = {
                    "id": did,
                    "dream": r.get("dream") or "",
                    "deadline": str(r["deadline"]) if r.get("deadline") else None,
                    "price": price_val,
                    "date": str(r["date"]) if r.get("date") else None,
                    "user_id": r["user_id"],
                    "user_name": full_name,
                    "user_avatar_path": (r.get("user_avatar_path") or "").strip() or None,
                    "city": (r.get("user_city") or "").strip() or None,
                    "status": r.get("status_code") or "planned",
                    "status_label": r.get("status_label") or "Запланировано",
                    **_showcase_contact_fields(r, include_contacts=include_contacts),
                    **_showcase_photo_fields(r, did),
                    "is_viewed": did in viewed,
                    "is_favorite": did in favorites,
                    "is_liked": did in likes,
                    "likes_count": likes_count_by_dream.get(did, 0),
                    "is_helping": False,
                    "is_helped": False,
                    "pending_completion_request": False,
                    "favorites_count": favorites_count_by_dream.get(did, 0),
                }
                result.append(item)
            if showcase_filter and user_id:
                if showcase_filter == "new":
                    result = [x for x in result if not x["is_viewed"]]
                elif showcase_filter == "favorites":
                    result = [x for x in result if x["is_favorite"]]
                elif showcase_filter == "likes":
                    result = [x for x in result if x["is_liked"]]
                elif showcase_filter == "viewed":
                    result = [x for x in result if x["is_viewed"]]
            if user_id:
                result.sort(key=lambda x: x["date"] or "", reverse=True)
                result.sort(key=lambda x: x["is_viewed"])
            else:
                result.sort(key=lambda x: x["date"] or "", reverse=True)
            # Счётчики активных фильтров Витрины
            count_all = len(rows)
            count_new = count_all - len(viewed) if user_id else count_all
            count_favorites = len(favorites)
            counts = {"new": count_new, "helping": 0, "helped": 0, "favorites": count_favorites, "likes": len(likes), "all": count_all}
            return {"dreams": result, "counts": counts}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        _return_conn(conn)


class ShowcaseActionBody(BaseModel):
    user_id: int


class AcceptCompletionBody(BaseModel):
    user_id: int
    move_to_done: Optional[bool] = True  # True = в завершённые (status_id=3), False = вернуть в личные (dreams_log + помог, статус не меняем — для повторяемых мечт)


@app.get("/dreams/{dream_id}/contact")
def get_dream_contact(dream_id: int, request: Request):
    """Актуальные разрешённые контакты автора мечты для модалки «Хочу помочь»."""
    _require_session_user(request)
    conn = None
    try:
        conn = get_db_connection()
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(f"""
                SELECT u.name, u.surname, u.city, u.telegram, u.vk,
                       CASE WHEN {resident_profile.PROFILE_DREAM}
                                 AND {showcase_contacts.has_contact_sql("u")}
                                 AND d.status_id <> (SELECT id FROM dreams_statuses WHERE code = 'failed')
                            THEN d.product_url END AS product_url,
                       u.contact_max, u.contact_whatsapp, u.email,
                       CASE WHEN to_jsonb(u)->>'phone_visible' = 'true' THEN u.phone END AS phone
                FROM dreams d JOIN users u ON u.id = d.user_id
                WHERE d.id = %s AND COALESCE(d.is_public, true) = true
            """, (dream_id,))
            r = cur.fetchone()
            if not r:
                raise HTTPException(status_code=404, detail="Мечта не найдена")
            full_name = f"{r.get('name') or ''} {r.get('surname') or ''}".strip() or "Участник"
            return {
                "user_name": full_name,
                "owner_first_name": (r.get("name") or "").strip() or None,
                "product_url": r.get("product_url"),
                "city": (r.get("user_city") or "").strip() or None,
                "telegram": (r.get("telegram") or "").strip() or None,
                "contact_max": (r.get("contact_max") or "").strip() or None,
                "contact_whatsapp": (r.get("contact_whatsapp") or "").strip() or None,
                "vk": (r.get("vk") or "").strip() or None,
                "email": (r.get("email") or "").strip() or None,
                "phone": r.get("phone"),
            }
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        _return_conn(conn)


@app.get("/users/{resident_id}/contact")
def get_resident_contact(resident_id: int, request: Request):
    """Актуальные разрешённые каналы жителя для общего слайда дня."""
    _require_session_user(request)
    conn = None
    try:
        conn = get_db_connection()
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute("""
                SELECT name, surname, city, telegram, vk,
                       contact_max, contact_whatsapp, email,
                       CASE WHEN to_jsonb(u)->>'phone_visible' = 'true' THEN phone END AS phone
                FROM users u WHERE id = %s
            """, (resident_id,))
            row = cur.fetchone()
            if not row:
                raise HTTPException(status_code=404, detail="Житель не найден")
            full_name = f"{row.get('name') or ''} {row.get('surname') or ''}".strip() or "Участник"
            return {"user_name": full_name, "city": row.get("city"),
                    "telegram": (row.get("telegram") or "").strip() or None,
                    "contact_max": (row.get("contact_max") or "").strip() or None,
                    "contact_whatsapp": (row.get("contact_whatsapp") or "").strip() or None,
                    "vk": (row.get("vk") or "").strip() or None,
                    "email": (row.get("email") or "").strip() or None,
                    "phone": row.get("phone")}
    finally:
        _return_conn(conn)


@app.post("/dreams/{dream_id}/view")
def record_dream_view(dream_id: int, body: ShowcaseActionBody):
    """Записать просмотр мечты (при появлении карточки во вьюпорте)."""
    conn = None
    try:
        conn = get_db_connection()
        with conn.cursor() as cur:
            cur.execute(
                """INSERT INTO user_dream_views (user_id, dream_id) VALUES (%s, %s)
                   ON CONFLICT (user_id, dream_id) DO UPDATE SET viewed_at = NOW()""",
                (body.user_id, dream_id),
            )
        conn.commit()
        return {"ok": True}
    except psycopg2.IntegrityError:
        if conn:
            conn.rollback()
        raise HTTPException(status_code=404, detail="Мечта не найдена")
    except Exception as e:
        if conn:
            conn.rollback()
        _log_db_failure("dream view", e, dream_id=dream_id, user_id=body.user_id)
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        _return_conn(conn)


@app.post("/dreams/{dream_id}/like")
def add_dream_like(dream_id: int, body: ShowcaseActionBody, request: Request):
    """Поставить лайк. Повтор не создаёт вторую запись и не шлёт уведомление."""
    actor_id = _require_session_user(request, body.user_id)
    conn = None
    try:
        conn = get_db_connection()
        with conn.cursor() as cur:
            cur.execute(
                """INSERT INTO user_dream_likes (user_id, dream_id, from_favorite)
                   VALUES (%s, %s, FALSE)
                   ON CONFLICT (user_id, dream_id) DO NOTHING
                   RETURNING id""",
                (actor_id, dream_id),
            )
            inserted = cur.fetchone()
            if inserted:
                cur.execute("SELECT user_id FROM dreams WHERE id = %s AND deleted_at IS NULL", (dream_id,))
                owner = cur.fetchone()
                owner_id = owner.get("user_id") if isinstance(owner, dict) else (owner[0] if owner else None)
                if owner_id and int(owner_id) != int(actor_id):
                    try:
                        cur.execute(
                            "INSERT INTO dream_like_notifications (owner_id, dream_id) VALUES (%s, %s)",
                            (owner_id, dream_id),
                        )
                    except psycopg2.ProgrammingError:
                        conn.rollback()
                        raise
        conn.commit()
        return {"ok": True}
    except psycopg2.IntegrityError:
        if conn:
            conn.rollback()
        raise HTTPException(status_code=404, detail="Мечта не найдена")
    except Exception as e:
        if conn:
            conn.rollback()
        _log_db_failure("dream like add", e, dream_id=dream_id, user_id=actor_id)
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        _return_conn(conn)


@app.delete("/dreams/{dream_id}/like")
def remove_dream_like(dream_id: int, user_id: int, request: Request):
    """Снять свой лайк. Чужой user_id сессия не принимает."""
    actor_id = _require_session_user(request, user_id)
    conn = None
    try:
        conn = get_db_connection()
        with conn.cursor() as cur:
            cur.execute(
                "DELETE FROM user_dream_likes WHERE user_id = %s AND dream_id = %s",
                (actor_id, dream_id),
            )
        conn.commit()
        return {"ok": True}
    except Exception as e:
        if conn:
            conn.rollback()
        _log_db_failure("dream like remove", e, dream_id=dream_id, user_id=actor_id)
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        _return_conn(conn)


@app.post("/dreams/{dream_id}/favorite")
def add_dream_favorite(dream_id: int, body: ShowcaseActionBody, request: Request):
    """Добавить мечту в избранное. Владельцу создаётся запись в dream_favorite_notifications (для колокольчика)."""
    actor_id = _require_session_user(request, body.user_id)
    conn = None
    try:
        conn = get_db_connection()
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            # Serialize additions and removals for this dream before reading the count.
            cur.execute("SELECT user_id FROM dreams WHERE id = %s AND deleted_at IS NULL FOR NO KEY UPDATE", (dream_id,))
            dream = cur.fetchone()
            if dream is None:
                raise HTTPException(status_code=404, detail="Мечта не найдена")
            cur.execute(
                "INSERT INTO user_dream_favorites (user_id, dream_id) VALUES (%s, %s) ON CONFLICT (user_id, dream_id) DO NOTHING RETURNING id",
                (actor_id, dream_id),
            )
            inserted = cur.fetchone()
            if inserted:
                owner_id = dream["user_id"]
                cur.execute("SELECT count(*) AS n FROM user_dream_favorites WHERE dream_id = %s", (dream_id,))
                count = cur.fetchone()["n"]
                jubilee_created = False
                if count > 0 and count % 10 == 0:
                    cur.execute("""
                        INSERT INTO dream_favorite_notifications
                            (owner_id, dream_id, notice_unread, favorite_milestone, milestone_phrase)
                        VALUES (%s, %s, TRUE, %s, %s)
                        ON CONFLICT (dream_id, favorite_milestone) WHERE favorite_milestone IS NOT NULL
                        DO NOTHING RETURNING id
                    """, (owner_id, dream_id, count, choice(FAVORITE_JUBILEE_PHRASES)))
                    jubilee_created = cur.fetchone() is not None
                if not jubilee_created and owner_id != actor_id:
                    cur.execute(
                        "INSERT INTO dream_favorite_notifications (owner_id, dream_id, notice_unread) VALUES (%s, %s, TRUE)",
                        (owner_id, dream_id),
                    )
        conn.commit()
        return {"ok": True}
    except HTTPException:
        if conn:
            conn.rollback()
        raise
    except psycopg2.IntegrityError:
        if conn:
            conn.rollback()
        raise HTTPException(status_code=404, detail="Мечта не найдена")
    except Exception as e:
        if conn:
            conn.rollback()
        _log_db_failure("dream favorite add", e, dream_id=dream_id, user_id=actor_id)
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        _return_conn(conn)


@app.delete("/dreams/{dream_id}/favorite")
def remove_dream_favorite(dream_id: int, user_id: int, request: Request):
    """Убрать мечту из избранного."""
    actor_id = _require_session_user(request, user_id)
    conn = None
    try:
        conn = get_db_connection()
        with conn.cursor() as cur:
            cur.execute("SELECT id FROM dreams WHERE id = %s AND deleted_at IS NULL FOR NO KEY UPDATE", (dream_id,))
            cur.execute("DELETE FROM user_dream_favorites WHERE user_id = %s AND dream_id = %s", (actor_id, dream_id))
        conn.commit()
        return {"ok": True}
    except Exception as e:
        if conn:
            conn.rollback()
        _log_db_failure("dream favorite remove", e, dream_id=dream_id, user_id=actor_id)
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        _return_conn(conn)


@app.post("/dreams/{dream_id}/completion-request")
@app.post("/dreams/{dream_id}/revision")
@app.post("/dreams/{dream_id}/decline-help")
@app.post("/dreams/{dream_id}/help-intent")
def retired_showcase_help(dream_id: int):
    """Old clients must never start or mutate the retired help workflow."""
    raise HTTPException(410, "Ведутся технические работы. Скоро эта функция будет доступна")


class PwaInstallStateBody(BaseModel):
    source: Literal["automatic", "manual"] = "automatic"
    platform: Optional[str] = None


@app.post("/pwa/install-state")
def record_pwa_install_state(body: PwaInstallStateBody, request: Request):
    user_id = _require_session_user(request)
    conn = None
    try:
        conn = get_db_connection()
        with conn, conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO pwa_install_state (user_id, source, platform)
                VALUES (%s, %s, %s)
                ON CONFLICT (user_id) DO UPDATE SET
                    source = CASE WHEN pwa_install_state.source = 'automatic'
                                  AND EXCLUDED.source = 'manual'
                                  THEN 'manual' ELSE pwa_install_state.source END,
                    platform = COALESCE(EXCLUDED.platform, pwa_install_state.platform),
                    updated_at = NOW()
                RETURNING user_id, source
                """,
                (user_id, body.source, (body.platform or "")[:32] or None),
            )
            row = cur.fetchone()
        return {"ok": True, "user_id": row[0], "source": row[1]}
    finally:
        if conn:
            _return_conn(conn)


@app.get("/dreams/notifications")
def get_dreams_notifications(user_id: int, request: Request, pwa: int = 0, installation_id: Optional[UUID] = None):
    """Уведомления владельца мечты для колокольчика."""
    _require_session_user(request, user_id)
    conn = None
    try:
        conn = get_db_connection()
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            favorite_list = []
            try:
                cur.execute("""
                    SELECT n.id, n.dream_id, n.created_at, n.notice_unread, d.dream, d.deadline,
                           n.favorite_milestone, n.milestone_phrase,
                           (SELECT count(DISTINCT f.user_id) FROM user_dream_favorites f
                            WHERE f.dream_id = n.dream_id) AS favorites_count
                    FROM dream_favorite_notifications n
                    JOIN dreams d ON d.id = n.dream_id AND d.user_id = %s
                    WHERE n.owner_id = d.user_id
                      AND n.created_at >= TIMESTAMPTZ '2026-12-01 00:00:00+03'
                    ORDER BY n.created_at DESC
                """, (user_id,))
                fav_rows = cur.fetchall()
            except psycopg2.ProgrammingError:
                fav_rows = []
            for r in fav_rows:
                favorite_list.append({
                    "type": "favorite",
                    "favorite_id": r["id"],
                    "unread": r["notice_unread"],
                    "favorites_count": r["favorites_count"],
                    "favorite_milestone": r["favorite_milestone"],
                    "milestone_phrase": r["milestone_phrase"],
                    "dream_id": r["dream_id"],
                    "dream": r.get("dream") or "",
                    "deadline": str(r["deadline"]) if r.get("deadline") else None,
                    "at": r.get("created_at"),
                })
            out = []
            for o in favorite_list:
                at_val = o.get("at")
                at_str = at_val.isoformat() if at_val and hasattr(at_val, "isoformat") else str(at_val or "")
                out.append({
                    "type": "favorite",
                    "favorite_id": o["favorite_id"],
                    "unread": o["unread"],
                    "favorites_count": o["favorites_count"],
                    "favorite_milestone": o["favorite_milestone"],
                    "milestone_phrase": o["milestone_phrase"],
                    "created_at": at_str,
                    "dream_id": o["dream_id"],
                    "dream": o["dream"],
                    "deadline": o["deadline"],
                    "_at": at_str,
                })
            try:
                ensure_buddy_alerts_schema(cur)
                for bn in fetch_buddy_notifications(cur, user_id):
                    out.append({
                        "type": bn["type"],
                        "id": bn["id"],
                        "subject_id": bn["subject_id"],
                        "subject_name": bn["subject_name"],
                        "report_date": bn["report_date"],
                        "payload": bn["payload"],
                        "_at": bn["_at"],
                    })
            except Exception:
                pass
            try:
                cur.execute(
                    """
                    SELECT n.dream_id, n.created_at, d.dream, d.deadline
                    FROM dream_like_notifications n
                    JOIN dreams d ON d.id = n.dream_id AND d.user_id = %s
                    ORDER BY n.created_at DESC
                    """,
                    (user_id,),
                )
                for r in cur.fetchall():
                    at_val = r.get("created_at")
                    out.append({
                        "type": "like",
                        "dream_id": r["dream_id"],
                        "dream": r.get("dream") or "",
                        "deadline": str(r["deadline"]) if r.get("deadline") else None,
                        "_at": at_val.isoformat() if at_val and hasattr(at_val, "isoformat") else str(at_val or ""),
                    })
            except psycopg2.ProgrammingError:
                conn.rollback()
            try:
                out.extend(reaction_notices(cur, user_id))
            except psycopg2.ProgrammingError:
                conn.rollback()
            # I-46: в браузере показываем мягкое напоминание не чаще раза в
            # сутки и только после трёх новых обычных уведомлений.
            hidden_for_count = {"completion", "steps_success_100", "steps_missed", "report_not_sent"}
            countable = [item for item in out if item.get("type") not in hidden_for_count
                         and item.get("type") != "install_app"
                         and bell_keeps(item.get("type"))]
            iid = str(installation_id) if installation_id else None
            device_installed = False
            if iid:
                try:
                    cur.execute("SELECT installed_at FROM pwa_install_devices WHERE user_id=%s AND installation_id=%s", (user_id, iid))
                    device_row = cur.fetchone()
                    device_installed = bool(device_row and device_row.get("installed_at"))
                except psycopg2.ProgrammingError:
                    conn.rollback()
            latest_sql = "SELECT id, created_at, read_at FROM app_install_notifications WHERE user_id = %s"
            latest_params = [user_id]
            if iid:
                latest_sql += " AND (installation_id IS NULL OR installation_id = %s)"
                latest_params.append(iid)
            latest_sql += " ORDER BY created_at DESC LIMIT 1"
            cur.execute(latest_sql, tuple(latest_params))
            latest_row = cur.fetchone()
            latest_install = latest_row["created_at"] if latest_row else None
            cur.execute("SELECT 1 FROM pwa_install_state WHERE user_id = %s", (user_id,))
            installed_state = cur.fetchone() is not None
            legacy_installed = installed_state and not iid
            newer_count = 0
            for item in countable:
                try:
                    item_at = datetime.fromisoformat(str(item.get("_at") or "").replace("Z", "+00:00"))
                except Exception:
                    item_at = None
                if latest_install is None or (item_at is not None and item_at > latest_install):
                    newer_count += 1
            day_elapsed = latest_install is None or (datetime.now(timezone.utc) - latest_install >= timedelta(days=1))
            if not pwa and not legacy_installed and not device_installed and countable and (latest_install is None or (day_elapsed and newer_count >= 3)):
                cur.execute("INSERT INTO app_install_notifications (user_id, installation_id) VALUES (%s, %s) RETURNING id, created_at", (user_id, iid))
                created = cur.fetchone()
                conn.commit()
            # Служебные уведомления должны быть видимы и в обычном браузере, и в PWA.
            # Режим pwa влияет только на создание нового напоминания выше.
            install_sql = "SELECT id, created_at, read_at FROM app_install_notifications WHERE user_id = %s"
            install_params = [user_id]
            if iid:
                install_sql += " AND (installation_id IS NULL OR installation_id = %s)"
                install_params.append(iid)
            if legacy_installed or device_installed:
                install_rows = []
            else:
                install_sql += " ORDER BY created_at DESC"
                cur.execute(install_sql, tuple(install_params))
                install_rows = cur.fetchall()
            for row in install_rows:
                at_val = row["created_at"]
                out.append({
                    "type": "install_app",
                    "id": row["id"],
                    "subject_name": "Островёнок Тим",
                    "message": "Дорогой друг, если ты до сих пор входишь через браузер, то поставь наше приложение, в нём удобнее.",
                    "unread": row["read_at"] is None,
                    "_at": at_val.isoformat() if at_val and hasattr(at_val, "isoformat") else str(at_val or ""),
                })
            visible = [item for item in out if bell_keeps(item.get("type"))]
            visible.sort(key=lambda x: x.get("_at") or "", reverse=True)
            with conn:
                reminder = showcase_contacts.get_reminder(cur, user_id, visible)
            for item in visible:
                item.pop("_at", None)
            return {"notifications": visible, "contact_reminder": reminder}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        _return_conn(conn)


@app.post("/pwa/install-device")
def register_pwa_install_device(body: PwaInstallDeviceBody, request: Request):
    """Record installation only from an explicit automatic/manual install signal."""
    user_id = _require_session_user(request)
    conn = get_db_connection()
    try:
        with conn, conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(
                """INSERT INTO pwa_install_devices
                   (user_id, installation_id, installed_at, source, platform, browser_context, last_seen_at)
                   VALUES (%s,%s,NOW(),%s,%s,%s,NOW())
                   ON CONFLICT (user_id, installation_id) DO UPDATE SET
                     installed_at=COALESCE(pwa_install_devices.installed_at, NOW()),
                     source=EXCLUDED.source, platform=EXCLUDED.platform,
                     browser_context=EXCLUDED.browser_context, last_seen_at=NOW(), updated_at=NOW()
                   RETURNING user_id, installation_id, installed_at, source""",
                (user_id, str(body.installation_id), body.source, body.platform, body.browser_context),
            )
            return dict(cur.fetchone())
    finally:
        _return_conn(conn)


@app.get("/api/tim/advice/state")
def get_tim_advice_state(request: Request, installation_id: Optional[UUID] = None):
    user_id = _require_session_user(request)
    conn = get_db_connection()
    try:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            return tim_advice_core.read_state(cur, user_id, str(installation_id) if installation_id else None)
    except psycopg2.errors.UndefinedTable:
        raise HTTPException(503, "Система советов ещё не активирована")
    finally:
        _return_conn(conn)


@app.post("/api/tim/advice/action")
def tim_advice_action(body: TimAdviceActionBody, request: Request):
    user_id = _require_session_user(request)
    conn = get_db_connection()
    try:
        with conn, conn.cursor(cursor_factory=RealDictCursor) as cur:
            result = tim_advice_core.apply_event(
                cur, user_id, str(body.installation_id) if body.installation_id else None,
                str(body.action_id), body.advice_code, body.action, body.payload,
            )
            result["state"] = tim_advice_core.read_state(cur, user_id, str(body.installation_id) if body.installation_id else None)
            return result
    except psycopg2.errors.UndefinedTable:
        raise HTTPException(503, "Система советов ещё не активирована")
    finally:
        _return_conn(conn)


@app.post("/api/tim/advice/claim")
def tim_advice_claim(body: TimAdviceActionBody, request: Request):
    user_id = _require_session_user(request)
    conn = get_db_connection()
    try:
        with conn, conn.cursor(cursor_factory=RealDictCursor) as cur:
            return tim_advice_core.claim_auto(cur, user_id, str(body.installation_id) if body.installation_id else None, body.advice_code)
    except psycopg2.errors.UndefinedTable:
        raise HTTPException(503, "Система советов ещё не активирована")
    finally:
        _return_conn(conn)


@app.post("/api/tim/advice/shown")
def tim_advice_shown(body: TimAdviceActionBody, request: Request):
    user_id = _require_session_user(request)
    conn = get_db_connection()
    try:
        with conn, conn.cursor(cursor_factory=RealDictCursor) as cur:
            return tim_advice_core.record_shown(cur, user_id, str(body.installation_id) if body.installation_id else None, body.advice_code)
    except psycopg2.errors.UndefinedTable:
        raise HTTPException(503, "Система советов ещё не активирована")
    finally:
        _return_conn(conn)


@app.post("/api/tim/system-news/{news_id}/read")
def mark_tim_system_news_read(news_id: int, request: Request):
    user_id = _require_session_user(request)
    conn = get_db_connection()
    try:
        with conn, conn.cursor() as cur:
            tim_advice_core.unread_news(cur, user_id, news_id)
            return {"ok": True}
    except psycopg2.errors.UndefinedTable:
        raise HTTPException(503, "Система советов ещё не активирована")
    finally:
        _return_conn(conn)


@app.get("/users/me/showcase-contact")
def get_my_showcase_contact(request: Request):
    user_id = _require_session_user(request)
    conn = get_db_connection()
    try:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            return {"available": showcase_contacts.has_contact(cur, user_id)}
    finally:
        _return_conn(conn)


class ContactReminderBody(BaseModel):
    shown_at: datetime
    action: Literal["go", "later", "dismiss"]


@app.post("/dreams/notifications/contact-reminder")
def acknowledge_contact_reminder(body: ContactReminderBody, request: Request):
    user_id = _require_session_user(request)
    conn = get_db_connection()
    try:
        with conn, conn.cursor() as cur:
            showcase_contacts.complete_reminder(cur, user_id, body.shown_at, body.action == "dismiss")
        return {"ok": True}
    finally:
        _return_conn(conn)


class SupportReadBody(BaseModel):
    ids: list[int] = Field(default_factory=list, max_length=200)
    favorite_ids: list[int] = Field(default_factory=list, max_length=200)
    install_ids: list[int] = Field(default_factory=list, max_length=200)
    installation_id: Optional[UUID] = None


@app.get("/dreams/notifications/unread")
def get_support_unread(request: Request, installation_id: Optional[UUID] = None):
    user_id = _require_session_user(request)
    conn = get_db_connection()
    try:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            return {"count": unread_support_count(cur, user_id, str(installation_id) if installation_id else None)}
    finally:
        _return_conn(conn)


@app.post("/dreams/notifications/read")
def acknowledge_support_notices(body: SupportReadBody, request: Request):
    user_id = _require_session_user(request)
    conn = get_db_connection()
    try:
        with conn, conn.cursor(cursor_factory=RealDictCursor) as cur:
            return {"count": mark_support_read(cur, user_id, body.ids, body.favorite_ids, body.install_ids, str(body.installation_id) if body.installation_id else None)}
    finally:
        _return_conn(conn)


@app.post("/dreams/{dream_id}/accept-completion")
def accept_completion(dream_id: int, body: AcceptCompletionBody, request: Request):
    _require_session_user(request)
    raise HTTPException(409, 'Подтвердите исполнение через форму «Мечта сбылась!»')


@app.post("/dreams/{dream_id}/helped")
def legacy_helped(dream_id: int, request: Request):
    _require_session_user(request)
    raise HTTPException(409,'Помощь подтверждает владелец при исполнении мечты')


@app.delete("/dreams/{dream_id}/helped")
def legacy_helped(dream_id: int, request: Request):
    _require_session_user(request)
    raise HTTPException(409,'Помощь подтверждает владелец при исполнении мечты')


# --- Эндпоинт 2: ПОЛУЧЕНИЕ МЕЧТ ПОЛЬЗОВАТЕЛЯ ---
@app.get("/dreams")
def get_dreams(
    user_id: int,
    request: Request,
    viewer_id: Optional[int] = None,
    include_deleted: bool = False,
):
    """Список мечт пользователя user_id. viewer_id: посторонний зритель — только при can_read по user_buddy_links (или legacy buddy_id).
    include_deleted: по умолчанию False — в payload только шаги deleted=false; True — также soft-deleted (вкладка «Удал.»)."""
    viewer_id = _require_session_user(request)
    conn = None
    try:
        conn = get_db_connection()
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            if viewer_id is not None and viewer_id != user_id:
                if not _can_view_lk(cur, viewer_id, user_id):
                    raise HTTPException(status_code=403, detail="Нет доступа к мечтам этого пользователя")
            dreams_rows = None
            try:
                cur.execute("""
                    SELECT d.id, d.dream, d.deadline, d.price, d.status_id, d.category_id, d.is_public, d.archived,
                           (SELECT count(*) FROM dreams_log dl WHERE dl.dream_id=d.id AND (dl.source='owner_confirmed' OR (dl.source='legacy' AND dl.fulfilled_by_user_id=d.user_id))) AS fulfillment_count,
                           d.rule_code, d.settings, d.image_url, d.product_url,
                           d.measure_enabled, d.measure_unit, d.measure_initial, d.measure_current, d.measure_target,
                           (SELECT COUNT(*) FROM user_dream_favorites f WHERE f.dream_id = d.id) AS favorites_count,
                           (SELECT COUNT(*) FROM user_dream_likes l WHERE l.dream_id = d.id) AS likes_count,
                           s.code AS status_code, s.label_ru AS status_label, s.icon AS status_icon,
                           c.code AS category_code, c.label_ru AS category_label, c.icon AS category_icon
                    FROM dreams d
                    LEFT JOIN dreams_statuses s ON d.status_id = s.id
                    LEFT JOIN dreams_categories c ON d.category_id = c.id
                    WHERE d.user_id = %s AND d.deleted_at IS NULL ORDER BY d.id
                """, (user_id,))
                dreams_rows = cur.fetchall()
            except psycopg2.ProgrammingError:
                conn.rollback()
                try:
                    cur.execute(
                        "SELECT id, dream, deadline, price, status_id, category_id, is_public, archived FROM dreams WHERE user_id = %s ORDER BY id",
                        (user_id,),
                    )
                    dreams_rows = cur.fetchall()
                    for r in dreams_rows:
                        r["status_code"] = "planned"
                        r["status_label"] = r["category_code"] = r["category_label"] = r["status_icon"] = r["category_icon"] = None
                        if r.get("is_public") is None:
                            r["is_public"] = True
                        try:
                            cur.execute("SELECT id, code, label_ru, icon FROM dreams_categories")
                            cat_map = {row["id"]: dict(row) for row in cur.fetchall()}
                            for r in dreams_rows:
                                cid = r.get("category_id")
                                if cid and cid in cat_map:
                                    c = cat_map[cid]
                                    r["category_code"] = c.get("code")
                                    r["category_label"] = c.get("label_ru")
                                    r["category_icon"] = c.get("icon")
                        except psycopg2.ProgrammingError:
                            pass
                except psycopg2.ProgrammingError:
                    conn.rollback()
                    try:
                        cur.execute(
                            "SELECT id, dream, deadline FROM dreams WHERE user_id = %s ORDER BY id",
                            (user_id,),
                        )
                        dreams_rows = [dict(r) for r in cur.fetchall()]
                        for r in dreams_rows:
                            r["price"] = r["status_id"] = r["category_id"] = None
                            r["status_code"] = "planned"
                            r["status_label"] = r["category_code"] = r["category_label"] = r["status_icon"] = r["category_icon"] = None
                            if r.get("is_public") is None:
                                r["is_public"] = True
                    except psycopg2.ProgrammingError:
                        conn.rollback()
                        cur.execute("SELECT id, dream FROM dreams WHERE user_id = %s ORDER BY id", (user_id,))
                        dreams_rows = [dict(r) for r in cur.fetchall()]
                        for r in dreams_rows:
                            r["deadline"] = r["price"] = r["status_id"] = r["category_id"] = None
                            r["status_code"] = "planned"
                            r["status_label"] = r["category_code"] = r["category_label"] = r["status_icon"] = r["category_icon"] = None
                            r["is_public"] = True
            helped_unique = fulfillment_core.help_totals(cur, user_id)['dreams']
            if not dreams_rows:
                return {"dreams": [], "dreams_fulfilled_count": 0, "dreams_fulfilled_times": 0, "dreams_fulfilled_by_me": helped_unique}
            dream_ids = [r["id"] for r in dreams_rows]
            steps_by_dream = _load_steps(cur, dream_ids, include_deleted=bool(include_deleted))
            dream_ids_books = [r["id"] for r in dreams_rows if r.get("rule_code") == "books_reading"]
            books_by_dream = _load_books(cur, dream_ids_books) if dream_ids_books else {}
            result = [
                _build_dream_item(row, steps_by_dream, books_by_dream,
                                  owner_id=user_id, is_owner=viewer_id == user_id)
                for row in dreams_rows
            ]
            dreams_fulfilled_count = 0
            dreams_fulfilled_times = 0
            dreams_fulfilled_by_me = 0
            try:
                cur.execute("""
                    SELECT COUNT(DISTINCT dream_id) AS dreams_count, COUNT(*) AS times_count
                    FROM dreams_log WHERE dream_id = ANY(%s)
                """, (dream_ids,))
                row = cur.fetchone()
                if row:
                    dreams_fulfilled_count = row.get("dreams_count") or 0
                    dreams_fulfilled_times = row.get("times_count") or 0
                dreams_fulfilled_by_me = helped_unique
            except psycopg2.ProgrammingError:
                pass
            return {
                "dreams": result,
                "dreams_fulfilled_count": dreams_fulfilled_count,
                "dreams_fulfilled_times": dreams_fulfilled_times,
                "dreams_fulfilled_by_me": dreams_fulfilled_by_me,
            }
    except HTTPException:
        raise
    except psycopg2.ProgrammingError as e:
        raise HTTPException(
            status_code=500,
            detail=f"БД: таблица dreams отсутствует или другая ошибка. Текст: {e!s}"
        )
    except OperationalError as e:
        _return_conn(conn, discard=True)
        conn = None
        raise HTTPException(status_code=503, detail=f"Ошибка соединения с БД (повторите попытку): {str(e)}")
    except Exception as e:
        import traceback
        raise HTTPException(
            status_code=500,
            detail=f"Ошибка: {str(e)}\n{traceback.format_exc()}"
        )
    finally:
        _return_conn(conn)


@app.get("/dreams/helped")
def get_helped_fulfillments(request: Request):
    """Confirmed fulfilments where the current resident was an explicit helper.

    One row is returned per fulfilment, not per dream: repeated help for the
    same dream is intentionally counted and displayed as separate cases.
    """
    user_id = _require_session_user(request)
    conn = None
    try:
        conn = get_db_connection()
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(f"""
                SELECT l.id AS fulfillment_id, l.dream_id, l.date AS fulfilled_on,
                       l.confirmed_at, d.dream AS title, d.image_url,
                       u.id AS owner_id, u.name AS owner_name, u.surname AS owner_surname
                FROM dream_fulfillment_helpers h
                JOIN dreams_log l ON l.id = h.fulfillment_id
                JOIN dreams d ON d.id = l.dream_id
                JOIN users u ON u.id = d.user_id
                WHERE h.user_id = %s AND {fulfillment_core.CONFIRMED_HELP}
                ORDER BY l.date DESC, l.id DESC
            """, (user_id,))
            rows = []
            for row in cur.fetchall():
                rows.append({
                    "fulfillment_id": row["fulfillment_id"],
                    "dream_id": row["dream_id"],
                    "fulfilled_on": row["fulfilled_on"].isoformat() if row["fulfilled_on"] else None,
                    "confirmed_at": row["confirmed_at"].isoformat() if row["confirmed_at"] else None,
                    "title": row["title"] or "Мечта",
                    "image_url": row["image_url"],
                    "owner_id": row["owner_id"],
                    "owner_name": " ".join(filter(None, [row["owner_name"], row["owner_surname"]])) or "Житель Острова",
                })
            return {"count": len(rows), "items": rows}
    finally:
        _return_conn(conn)


@app.get("/schedule")
def get_schedule(user_id: int, request: Request, date_from: Optional[str] = None, date_to: Optional[str] = None):
    """Агрегатор расписания: обычные шаги + виртуальные строки от мечт типа «книги». Параметры date_from, date_to в формате YYYY-MM-DD; по умолчанию — сегодня."""
    viewer_id = _require_session_user(request)
    from datetime import date
    today = date.today().strftime("%Y-%m-%d")
    date_from = date_from or today
    date_to = date_to or today
    if date_from > date_to:
        date_from, date_to = date_to, date_from
    conn = None
    try:
        conn = get_db_connection()
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            if not _can_view_lk(cur, viewer_id, user_id):
                raise HTTPException(status_code=403, detail="Нет доступа к расписанию")
            items = _schedule_items_standard(cur, user_id, date_from, date_to, show_reading_books=viewer_id == user_id)
            # Спец-режим книг временно отключен: в расписании остаются только обычные шаги.
            if ENABLE_SPECIAL_BOOKS_IN_SCHEDULE:
                items.extend(_schedule_items_books(cur, user_id, date_from, date_to))
            items.sort(key=lambda x: (x["date"], x["title"]))
            return {"items": items, "date_from": date_from, "date_to": date_to}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        _return_conn(conn)


@app.post("/dreams")
def create_dream(body: DreamCreate, request: Request):
    """Добавить мечту. Обязательно: user_id, dream. Опционально: status_id (по умолчанию 1), category_id, deadline (YYYY-MM-DD)."""
    if not (body.dream and body.dream.strip()):
        raise HTTPException(status_code=400, detail="Текст мечты не может быть пустым")
    if len(body.dream.strip()) > 500:
        raise HTTPException(status_code=400, detail="Текст мечты — не более 500 символов")
    status_id = body.status_id if body.status_id is not None else 1
    if status_id not in (1,2):
        raise HTTPException(409,'Сначала создайте мечту, затем подтвердите её исход')
    is_public = body.is_public if body.is_public is not None else True
    if not is_public:
        _require_session_user(request, body.user_id)
    product_url = _normalize_product_url(body.product_url)
    measure_enabled = bool(body.measure_enabled)
    measure_unit = (body.measure_unit or "").strip() or None
    if measure_unit and len(measure_unit) > 50:
        raise HTTPException(status_code=400, detail="Единица измерения — не более 50 символов")
    measure_current = _measure_decimal(body.measure_current)
    measure_target = _measure_decimal(body.measure_target)
    if measure_enabled and (not measure_unit or measure_current is None or measure_target is None):
        raise HTTPException(
            status_code=400,
            detail="Для измеримого результата укажите единицу, «Сейчас» и «Хочу»",
        )
    measure_initial = measure_current if measure_enabled else None
    conn = None
    try:
        conn = get_db_connection()
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            try:
                cur.execute(
                    """INSERT INTO dreams (
                           user_id, dream, status_id, category_id, date, deadline, price, is_public,
                           product_url, measure_enabled, measure_unit, measure_initial, measure_current, measure_target
                       ) VALUES (
                           %s, %s, %s, %s, CURRENT_DATE, %s, %s, %s,
                           %s, %s, %s, %s, %s, %s
                       ) RETURNING id, dream, deadline""",
                    (
                        body.user_id, body.dream.strip(), status_id, body.category_id,
                        body.deadline or None, body.price, is_public,
                        product_url, measure_enabled, measure_unit, measure_initial,
                        measure_current, measure_target,
                    ),
                )
            except psycopg2.ProgrammingError:
                conn.rollback()
                code = _STATUS_ID_TO_CODE.get(status_id, "planned")
                try:
                    if body.deadline:
                        cur.execute(
                            "INSERT INTO dreams (user_id, dream, status, date, deadline) VALUES (%s, %s, %s, CURRENT_DATE, %s) RETURNING id, dream, deadline",
                            (body.user_id, body.dream.strip(), code, body.deadline),
                        )
                    else:
                        cur.execute(
                            "INSERT INTO dreams (user_id, dream, status, date) VALUES (%s, %s, %s, CURRENT_DATE) RETURNING id, dream",
                            (body.user_id, body.dream.strip(), code),
                        )
                except psycopg2.ProgrammingError:
                    conn.rollback()
                    cur.execute(
                        "INSERT INTO dreams (user_id, dream, date) VALUES (%s, %s, CURRENT_DATE) RETURNING id, dream",
                        (body.user_id, body.dream.strip()),
                    )
            row = cur.fetchone()
            note_resident_activity(cur, body.user_id, "dream_created")
            conn.commit()
            deadline = str(row["deadline"]) if row.get("deadline") else None
            return {"id": row["id"], "dream": row.get("dream") or body.dream, "status_id": status_id, "deadline": deadline}
    except HTTPException:
        raise
    except Exception as e:
        conn.rollback()
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        _return_conn(conn)


# Маппинг status_id -> code для старой схемы (колонка status VARCHAR)
_STATUS_ID_TO_CODE = {1: "planned", 2: "in_progress", 3: "done"}

def _measure_log_rows(cur, dream_id: int):
    cur.execute(
        """SELECT L.id, L.user_id, L.old_value, L.new_value, L.unit, L.created_at,
                  U.name, U.surname
           FROM dream_measure_log L
           JOIN users U ON U.id = L.user_id
           WHERE L.dream_id = %s
           ORDER BY L.created_at ASC, L.id ASC""",
        (dream_id,),
    )
    events = []
    for row in cur.fetchall():
        author = " ".join(part for part in ((row.get("name") or "").strip(), (row.get("surname") or "").strip()) if part)
        events.append({
            "id": row["id"],
            "user_id": row["user_id"],
            "author": author or str(row["user_id"]),
            "old_value": float(row["old_value"]) if row.get("old_value") is not None else None,
            "new_value": float(row["new_value"]),
            "unit": row.get("unit"),
            "created_at": row["created_at"].isoformat() if row.get("created_at") else None,
        })
    return events


@app.get("/dreams/{dream_id}/measure-log")
def get_dream_measure_log(dream_id: int, user_id: int, request: Request, viewer_id: Optional[int] = None):
    """История количественного результата. Доступна тому, кто может править мечту."""
    viewer_id = _require_session_user(request)
    conn = None
    try:
        conn = get_db_connection()
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            _resolve_editor_and_check_dream(cur, dream_id, user_id, viewer_id)
            return {"events": _measure_log_rows(cur, dream_id)}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        _return_conn(conn)


@app.post("/dreams/{dream_id}/measure")
def update_dream_measure(dream_id: int, body: MeasureUpdate, user_id: int, viewer_id: Optional[int] = None):
    """Записать новое фактическое значение из карточки и сохранить старое в журнале."""
    conn = None
    try:
        conn = get_db_connection()
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            owner_id = _resolve_editor_and_check_dream(cur, dream_id, user_id, viewer_id)
            if _is_library_reading_pilot(dream_id, owner_id):
                raise HTTPException(status_code=409, detail="Результат этой мечты определяется по книгам библиотеки")
            editor_id = viewer_id if viewer_id is not None else user_id
            cur.execute(
                """SELECT measure_enabled, measure_unit, measure_initial, measure_current, measure_target
                   FROM dreams WHERE id = %s AND deleted_at IS NULL""",
                (dream_id,),
            )
            existing = cur.fetchone()
            if not existing or not existing.get("measure_enabled"):
                raise HTTPException(status_code=400, detail="У этой мечты нет количественного результата")
            new_value = _measure_decimal(body.value)
            if new_value is None:
                raise HTTPException(status_code=400, detail="Введите число")
            old_value = _measure_decimal(existing.get("measure_current"))
            unit = existing.get("measure_unit")
            cur.execute(
                "UPDATE dreams SET measure_current = %s WHERE id = %s",
                (new_value, dream_id),
            )
            logged = _insert_measure_log(cur, dream_id, editor_id, old_value, new_value, unit)
            if logged:
                note_resident_activity(cur, editor_id, "measure_changed")
            conn.commit()
            initial = existing.get("measure_initial")
            target = existing.get("measure_target")
            return {
                "ok": True,
                "measure_current": float(new_value),
                "measure_initial": float(initial) if initial is not None else None,
                "measure_target": float(target) if target is not None else None,
                "measure_unit": unit,
                "progress": round(_measured_progress(initial, new_value, target), 2),
                "progress_source": "measure",
                "log": {
                    "id": logged["id"],
                    "user_id": editor_id,
                    "old_value": float(old_value) if old_value is not None else None,
                    "new_value": float(new_value),
                    "unit": unit,
                    "created_at": logged["created_at"].isoformat() if logged.get("created_at") else None,
                },
            }
    except HTTPException:
        raise
    except Exception as e:
        if conn:
            conn.rollback()
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        _return_conn(conn)


@app.get("/feed")
def list_feed(request: Request, response: Response, before: Optional[int] = None, after: Optional[int] = None):
    """Опубликованные посты для вошедшего. Закрытые мечты не отдаются. Гость не проходит."""
    actor_id = _require_session_user(request)
    with_public_headers(response)
    conn = None
    try:
        conn = get_db_connection()
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            posts, cursor = list_visible_posts(cur, actor_id, before=before, after=after, paginated=True)
            samples = [] if (before is not None or after is not None) else (
                list_day_finale_samples(cur, actor_id) + list_collective_samples(cur, actor_id)
            )
            conn.commit()
            return {
                "posts": samples + posts,
                "next_before": cursor if after is None else None,
                "next_after": cursor if after is not None else None,
            }
    finally:
        _return_conn(conn)


@app.get("/api/public/island/feed")
@app.get("/api/public/island/posts/{post_id}")
def public_feed(request: Request, response: Response, post_id: Optional[int] = None, before: Optional[int] = None, after: Optional[int] = None, around: Optional[int] = None):
    viewer_id = _session_user_id(request, required=False)
    with_public_headers(response)
    conn = get_db_connection()
    try:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            if around is not None and post_id is None:
                selected, _ = list_visible_posts(cur, viewer_id, public=True, post_id=around)
                if not selected:
                    raise HTTPException(status_code=404, detail="Публикация недоступна", headers={"Cache-Control": "no-store"})
                newer, next_after = list_visible_posts(cur, viewer_id, public=True, after=around)
                older, next_before = list_visible_posts(cur, viewer_id, public=True, before=around)
                return {"posts": newer + selected + older, "next_before": next_before, "next_after": next_after, "signed_in": viewer_id is not None}
            posts, cursor = list_visible_posts(cur, viewer_id, public=True, post_id=post_id, before=before, after=after)
            next_before = cursor if after is None else None
            next_after = cursor if after is not None else None
        if post_id is not None and not posts:
            raise HTTPException(status_code=404, detail="Публикация недоступна", headers={"Cache-Control": "no-store"})
        return {"posts": posts, "next_before": next_before, "next_after": next_after, "signed_in": viewer_id is not None}
    finally:
        conn.rollback()
        _return_conn(conn)


def with_public_headers(response: Response):
    response.headers["Cache-Control"] = "private, no-store"


class ProfileBooksVisibleBody(BaseModel):
    visible: bool


@app.patch("/users/me/profile-books")
def patch_profile_books_visible(body: ProfileBooksVisibleBody, request: Request):
    """Сохранить, показывать ли список книг в публичном профиле."""
    user_id = _require_session_user(request)
    conn = None
    try:
        conn = get_db_connection()
        with conn.cursor() as cur:
            cur.execute(
                "UPDATE users SET profile_books_visible = %s WHERE id = %s",
                (bool(body.visible), user_id),
            )
        conn.commit()
        return {"ok": True, "profile_books_visible": bool(body.visible)}
    except HTTPException:
        raise
    except Exception:
        if conn:
            conn.rollback()
        raise HTTPException(status_code=503, detail="Настройка книг пока недоступна")
    finally:
        _return_conn(conn)


@app.get("/api/public/island/residents/{resident_id}/sections/{section}")
def public_island_resident_section(resident_id: int, section: str, request: Request, response: Response):
    with_public_headers(response)
    _require_session_user(request)
    if section not in ("current", "fulfilled", "helped", "books"):
        raise HTTPException(status_code=404, detail="Раздел не найден", headers={"Cache-Control": "no-store"})
    conn = get_db_connection()
    try:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute("SELECT id FROM users WHERE id = %s", (resident_id,))
            if not cur.fetchone():
                raise HTTPException(status_code=404, detail="Профиль недоступен", headers={"Cache-Control": "no-store"})
            payload = resident_profile.profile_section(cur, resident_id, section)
            if payload is None:
                raise HTTPException(status_code=404, detail="Раздел недоступен", headers={"Cache-Control": "no-store"})
            return payload
    finally:
        conn.rollback()
        _return_conn(conn)


@app.get("/api/public/island/residents/{resident_id}")
def public_island_resident(resident_id: int, request: Request, response: Response):
    """Профиль по API — только для вошедшего жителя (как страница /island/resident)."""
    with_public_headers(response)
    _require_session_user(request)
    conn = get_db_connection()
    try:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            payload = resident_profile.profile_header(cur, resident_id)
            if not payload:
                raise HTTPException(status_code=404, detail="Профиль недоступен", headers={"Cache-Control": "no-store"})
            payload["signed_in"] = True
            return payload
    finally:
        conn.rollback()
        _return_conn(conn)


@app.post("/feed/reactions")
def react_feed(body: FeedDemoReactionBody, request: Request):
    """Включает или снимает фирменную реакцию новости. Другие виды сюда не принимаются."""
    actor_id = _require_session_user(request)
    conn = None
    try:
        conn = get_db_connection()
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            result = set_feed_reaction(cur, actor_id, body.post_id, body.reaction)
            if not result.get("ok"):
                conn.rollback()
                if result.get("reason") == "unknown":
                    raise HTTPException(status_code=400, detail="Неизвестная реакция")
                raise HTTPException(status_code=404, detail="Публикация не найдена")
            kind = reaction_kind(
                actor_id,
                result.get("author_id"),
                result.get("post_type"),
                result.get("inserted"),
            )
            if kind:
                note_resident_activity(cur, actor_id, kind)
            conn.commit()
            return result
    finally:
        _return_conn(conn)


@app.get("/feed/demo")
def list_feed_demo(request: Request):
    """Демонстрация для вошедшего. Дату не принимает и с настоящей лентой не смешивает."""
    actor_id = _require_session_user(request)
    conn = None
    try:
        conn = get_db_connection()
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            return list_demo(cur, actor_id)
    finally:
        _return_conn(conn)


@app.post("/feed/demo/reactions")
def react_feed_demo(body: FeedDemoReactionBody, request: Request):
    """Включает или снимает одну реакцию. Остальные реакции этого зрителя не трогает."""
    actor_id = _require_session_user(request)
    if body.reaction not in DEMO_REACTIONS:
        raise HTTPException(status_code=400, detail="Неизвестная реакция")
    conn = None
    try:
        conn = get_db_connection()
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            result = set_demo_reaction(cur, actor_id, body.post_id, body.reaction)
            if not result.get("ok"):
                conn.rollback()
                if result.get("reason") == "unknown":
                    raise HTTPException(status_code=400, detail="Неизвестная реакция")
                raise HTTPException(status_code=404, detail="Публикация не найдена")
            conn.commit()
            return result
    finally:
        _return_conn(conn)


@app.post("/feed/day/offer")
def feed_day_offer(request: Request, day: Optional[date] = None):
    """Спросить «Постим?» после явной отметки всех шагов сегодня или вчера."""
    actor_id = _require_session_user(request)
    today = moscow_today()
    day = day or today
    if day not in (today, today - timedelta(days=1)):
        return {"ask": False, "date": day.isoformat(), "preview": {"dreams": []}}
    conn = None
    try:
        conn = get_db_connection()
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            ensure_feed_posts(cur)
            offer = day_offer(cur, actor_id, day)
            conn.commit()
            return offer
    finally:
        _return_conn(conn)


@app.post("/feed/day")
def feed_day_decide(body: FeedDayBody, request: Request):
    """Сохранить добровольное решение о публикации за указанную дату."""
    actor_id = _require_session_user(request)
    today = moscow_today()
    day = body.day or today
    if day not in (today, today - timedelta(days=1)):
        raise HTTPException(status_code=400, detail="Можно опубликовать итог за сегодня или вчера")
    conn = None
    try:
        conn = get_db_connection()
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            ensure_feed_posts(cur)
            result = decide_day(cur, actor_id, bool(body.publish), day,
                                include_diary_comments=body.include_diary_comments,
                                photos=body.photos if body.publish else None)
            if result.get("reason") == "not_launched":
                conn.rollback()
                raise HTTPException(status_code=403, detail="Публикации ленты ещё не запущены")
            conn.commit()
            return result
    except Exception:
        if conn:
            conn.rollback()
        raise
    finally:
        _return_conn(conn)


@app.post("/feed/achievement")
def feed_achievement(body: FeedAchievementBody, request: Request):
    """Одна публикация «Достижение» в день. Числа берутся из уже сохранённого журнала, не из клиента."""
    actor_id = _require_session_user(request)
    conn = None
    try:
        conn = get_db_connection()
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            ensure_feed_posts(cur)
            result = publish_achievement(cur, actor_id, body.dream_id, body.old_value, body.new_value)
            if result.get("reason") == "not_launched":
                conn.rollback()
                raise HTTPException(status_code=403, detail="Публикации ленты ещё не запущены")
            conn.commit()
            return result
    except Exception:
        if conn:
            conn.rollback()
        raise
    finally:
        _return_conn(conn)


class DreamFulfillmentBody(BaseModel):
    request_key: UUID
    fulfilled_on: date
    helper_ids: List[int] = Field(default_factory=list, max_length=100)
    external_helpers: List[str] = Field(default_factory=list, max_length=20)
    private_thanks: str = Field(default='', max_length=300)
    external_help: bool = False
    publish: bool = True
    # Browser-only data URL. It is consumed during publication and is never
    # stored in dreams_log or retained when no post is created.
    photo_data: Optional[str] = Field(default=None, max_length=12_000_000)
    # Explicit intent distinguishes the approved “Ещё раз” action from a
    # retry/duplicate of the original confirmation. It is not persisted.
    repeat: bool = False


class DreamFailureBody(BaseModel):
    comment: str = Field(default='', max_length=500)
    cancel_future: bool


@app.post('/dreams/{dream_id}/fulfillments')
def confirm_dream_fulfillment(dream_id: int, body: DreamFulfillmentBody, request: Request):
    owner_id = _require_session_user(request)
    if body.photo_data:
        # Validate before inserting the fulfillment so a malformed upload
        # cannot leave an otherwise valid event in the database.
        fulfillment_core.decode_fulfillment_photo(body.photo_data)
    conn = get_db_connection()
    try:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            result = fulfillment_core.confirm(cur, dream_id, owner_id,
                request_key=body.request_key, fulfilled_on=body.fulfilled_on,
                helpers=body.helper_ids, external_helpers=body.external_helpers,
                private_thanks=body.private_thanks, publish=body.publish, external_help=body.external_help,
                repeat=body.repeat)
        conn.commit()
        # Publication failure cannot roll back the already committed event.
        result['publication'] = {'status': 'not_published', 'reason': 'declined'}
        if body.publish:
            try:
                from feed_core import real_publish_enabled
                if real_publish_enabled():
                    with conn.cursor(cursor_factory=RealDictCursor) as cur:
                        result['publication'] = fulfillment_core.publish_fulfillment(
                            cur, result['fulfillment_id'], owner_id, body.photo_data
                        )
                    conn.commit()
                else:
                    result['publication'] = {'status':'not_published','reason':'not_launched'}
            except Exception:
                conn.rollback()
                app_logger.exception('TZ009 publication failed for event %s', result['fulfillment_id'])
                result['publication'] = {'status':'pending','reason':'retry'}
        return result
    except Exception:
        conn.rollback()
        raise
    finally:
        _return_conn(conn)


@app.get('/dreams/{dream_id}/fulfillment-publication-availability')
def fulfillment_publication_availability(dream_id: int, request: Request):
    """Read-only preview of the same publication limits enforced on publish."""
    owner_id = _require_session_user(request)
    conn = get_db_connection()
    try:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute("SELECT id, user_id, is_public, deleted_at FROM dreams WHERE id=%s", (dream_id,))
            dream = cur.fetchone()
            if not dream or dream['user_id'] != owner_id:
                raise HTTPException(status_code=404, detail='Мечта не найдена')
            if dream['deleted_at'] or dream['is_public'] is not True:
                return {'available': False, 'reason': 'private', 'hint': 'Публикация недоступна'}
            cur.execute("SELECT (clock_timestamp() AT TIME ZONE 'Europe/Moscow')::date AS day")
            day = cur.fetchone()['day']
            cur.execute("SELECT 1 FROM feed_posts WHERE fulfillment_dream_id=%s AND post_date=%s AND post_type='fulfillment' AND status='published' LIMIT 1", (dream_id, day))
            if cur.fetchone():
                return {'available': False, 'reason': 'dream_day_limit', 'hint': 'Уже поделился сегодня'}
            cur.execute("SELECT count(*) AS n FROM feed_posts WHERE post_type='fulfillment' AND post_date=%s AND status='published'", (day,))
            if cur.fetchone()['n'] >= 3:
                return {'available': False, 'reason': 'limit', 'hint': 'Следующий пост — завтра'}
            return {'available': True, 'reason': None, 'hint': None}
    finally:
        _return_conn(conn)


@app.post('/dreams/{dream_id}/failure')
def confirm_dream_failure(dream_id: int, body: DreamFailureBody, request: Request):
    owner_id = _require_session_user(request)
    conn = get_db_connection()
    try:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            result = fulfillment_core.fail(cur, dream_id, owner_id,comment=body.comment,cancel_future=body.cancel_future)
        conn.commit()
        return result
    except Exception:
        conn.rollback()
        raise
    finally:
        _return_conn(conn)


@app.get('/feed/posts/{post_id}/photos/{dream_id}', response_class=FileResponse)
def retained_post_photo(post_id: int, dream_id: int):
    conn=get_db_connection()
    try:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute('''SELECT f.media_snapshot,f.retained_dream_ids,d.is_public,d.deleted_at
                           FROM feed_posts f JOIN dreams d ON d.id=%s
                           WHERE f.id=%s AND f.status='published' ''',(dream_id,post_id))
            row=cur.fetchone()
            if not row or not (row['is_public'] is True or dream_id in row['retained_dream_ids']):
                raise HTTPException(404,'Изображение не найдено')
            relative=(row['media_snapshot'] or {}).get(str(dream_id),'')
            path=(PRIVATE_MEDIA_DIR/relative).resolve()
            if not relative.startswith('feed/') or not path.is_relative_to(PRIVATE_MEDIA_DIR.resolve()) or not path.is_file():
                raise HTTPException(404,'Изображение не найдено')
            cache = "private, max-age=120" if row["is_public"] is True else "private, no-store"
            return FileResponse(path, headers={"Cache-Control": cache})
    finally:
        _return_conn(conn)


@app.get('/feed/posts/{post_id}/day-photo', response_class=FileResponse)
def retained_day_photo(post_id: int):
    conn = get_db_connection()
    try:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(
                """SELECT media_snapshot FROM feed_posts
                   WHERE id = %s AND status = 'published' AND post_type = 'day'""",
                (post_id,),
            )
            row = cur.fetchone()
            relative = ((row or {}).get("media_snapshot") or {}).get("day_photo", "")
            path = (PRIVATE_MEDIA_DIR / relative).resolve()
            if not relative.startswith("feed/") or not path.is_relative_to(PRIVATE_MEDIA_DIR.resolve()) or not path.is_file():
                raise HTTPException(404, "Изображение не найдено")
            return FileResponse(path, headers={"Cache-Control": "private, max-age=120"})
    finally:
        _return_conn(conn)


@app.patch("/dreams/{dream_id}")
def update_dream(
    dream_id: int,
    body: DreamUpdate,
    user_id: int,
    request: Request,
    viewer_id: Optional[int] = None,
):
    """Обновить мечту владельцем или бадди с can_write. Видимость требует защищённую сессию."""
    conn = None
    try:
        conn = get_db_connection()
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            owner_id = _resolve_editor_and_check_dream(cur, dream_id, user_id, viewer_id)
            editor_id = viewer_id if viewer_id is not None else user_id
            payload = body.model_dump(exclude_unset=True)
            if "library_reading_target" in payload:
                if not _is_library_reading_pilot(dream_id, owner_id) or _require_session_user(request, editor_id) != owner_id:
                    raise HTTPException(status_code=403, detail="План чтения доступен только владельцу библиотеки")
                if len(payload) != 1:
                    raise HTTPException(status_code=400, detail="План чтения сохраняется отдельно")
                target = payload["library_reading_target"]
                cur.execute(
                    """UPDATE dreams SET settings = CASE
                           WHEN %s::bigint IS NULL THEN settings - 'reading_target'
                           ELSE jsonb_set(settings, '{reading_target}', to_jsonb(%s::bigint))
                       END
                       WHERE id = %s AND user_id = %s AND rule_code = 'books_reading'
                         AND settings @> '{"library_mode": true}'::jsonb""",
                    (target, target, dream_id, owner_id),
                )
                if not cur.rowcount:
                    raise HTTPException(status_code=409, detail="Мечта не связана с библиотекой")
                conn.commit()
                return {"ok": True, "library_reading_target": target}
            if _is_protected_library_dream(dream_id, owner_id) and ("rule_code" in payload or "settings" in payload):
                raise HTTPException(status_code=409, detail="Связь этой мечты с библиотекой защищена")
            if _is_library_reading_pilot(dream_id, owner_id) and {"dream", "price", "deadline", "category_id", "product_url"}.intersection(payload):
                raise HTTPException(status_code=409, detail="Параметры служебной мечты защищены")
            if _is_library_reading_pilot(dream_id, owner_id) and (
                payload.get("measure_enabled") is True or any(payload.get(key) is not None for key in (
                    "measure_unit", "measure_initial", "measure_current", "measure_target",
                ))
            ):
                raise HTTPException(status_code=409, detail="Результат этой мечты определяется по книгам библиотеки")
            confirm_incomplete = bool(payload.pop("confirm_incomplete_measure", False))
            if "archived" in payload:
                payload["archived"] = bool(payload["archived"])
            if set(payload.keys()) == {"archived"}:
                cur.execute("SELECT status_id FROM dreams WHERE id = %s AND deleted_at IS NULL", (dream_id,))
                old = cur.fetchone() or {}
                cur.execute(
                    "UPDATE dreams SET archived = %s WHERE id = %s",
                    (payload["archived"], dream_id),
                )
                conn.commit()
                return {"ok": True, "archived": payload["archived"], "status_id": old.get("status_id")}
            cur.execute(
                """SELECT status_id, measure_enabled, measure_unit, measure_initial,
                          measure_current, measure_target
                   FROM dreams WHERE id = %s AND deleted_at IS NULL FOR UPDATE""",
                (dream_id,),
            )
            existing = cur.fetchone() or {}
            old_status_id = existing.get("status_id")
            if 'status_id' in payload and payload['status_id'] != old_status_id:
                _require_session_user(request, editor_id)
                fulfillment_core.require_writes()
                cur.execute('SELECT code FROM dreams_statuses WHERE id=%s',(payload['status_id'],))
                target_status=cur.fetchone()
                if not target_status:
                    raise HTTPException(422,'Неизвестный статус')
                if target_status['code'] in ('done','failed'):
                    raise HTTPException(409,'Используйте форму подтверждения исхода мечты')
                if target_status['code'] in ('planned','in_progress') and fulfillment_core.confirmed_count(cur, dream_id) > 0:
                    raise HTTPException(409,'Исполненную мечту можно подтвердить только ещё раз')
                cur.execute('INSERT INTO dream_status_events(dream_id,user_id,previous_status,next_status) VALUES(%s,%s,%s,%s)',
                            (dream_id,editor_id,old_status_id,payload['status_id']))

            if "is_public" in payload:
                actor_id = _require_session_user(request, editor_id)
                if not _can_edit_lk(cur, actor_id, owner_id):
                    raise HTTPException(status_code=403, detail="Нет права менять видимость этой мечты")

            if "dream" in payload and payload["dream"] is not None:
                text = payload["dream"].strip()
                if not text:
                    raise HTTPException(status_code=400, detail="Текст мечты не может быть пустым")
                if len(text) > 500:
                    raise HTTPException(status_code=400, detail="Текст мечты — не более 500 символов")
                payload["dream"] = text

            if "product_url" in payload:
                payload["product_url"] = _normalize_product_url(payload.get("product_url"))

            if payload.get("measure_enabled") is False:
                for preserved_field in (
                    "measure_unit",
                    "measure_initial",
                    "measure_current",
                    "measure_target",
                ):
                    payload.pop(preserved_field, None)
            if "measure_unit" in payload:
                unit = (payload.get("measure_unit") or "").strip() or None
                if unit and len(unit) > 50:
                    raise HTTPException(status_code=400, detail="Единица измерения — не более 50 символов")
                payload["measure_unit"] = unit
            for key in ("measure_initial", "measure_current", "measure_target"):
                if key in payload:
                    payload[key] = _measure_decimal(payload.get(key))

            final_enabled = bool(payload.get("measure_enabled", existing.get("measure_enabled")))
            final_unit = payload.get("measure_unit", existing.get("measure_unit"))
            final_current = payload.get("measure_current", existing.get("measure_current"))
            final_target = payload.get("measure_target", existing.get("measure_target"))
            final_initial = payload.get("measure_initial", existing.get("measure_initial"))
            if final_enabled and final_initial is None:
                final_initial = _measure_decimal(final_current)
                payload["measure_initial"] = final_initial
            if final_enabled and (
                not (final_unit or "").strip()
                or _measure_decimal(final_current) is None
                or _measure_decimal(final_target) is None
            ):
                raise HTTPException(
                    status_code=400,
                    detail="Для измеримого результата укажите единицу, «Сейчас» и «Хочу»",
                )
            if (
                payload.get("status_id") == 3
                and old_status_id != 3
                and final_enabled
                and not _measure_reached(final_initial, final_current, final_target)
                and not confirm_incomplete
            ):
                raise HTTPException(
                    status_code=409,
                    detail=_measure_incomplete_detail(final_unit, final_current, final_target),
                )

            updates, vals = [], []
            if "dream" in payload and payload["dream"] is not None:
                updates.append("dream = %s")
                vals.append(payload["dream"])
            if "status_id" in payload:
                updates.append("status_id = %s")
                vals.append(payload["status_id"])
            if "category_id" in payload:
                updates.append("category_id = %s")
                vals.append(payload["category_id"])
            if "deadline" in payload:
                updates.append("deadline = %s")
                vals.append(payload["deadline"] if payload["deadline"] else None)
            if "price" in payload:
                updates.append("price = %s")
                vals.append(payload["price"])
            if "is_public" in payload:
                updates.append("is_public = %s")
                vals.append(payload["is_public"])
            if "rule_code" in payload:
                updates.append("rule_code = %s")
                vals.append(payload["rule_code"] if payload["rule_code"] else None)
            if "settings" in payload:
                updates.append("settings = %s")
                vals.append(Json(payload["settings"]) if payload["settings"] is not None else None)
            if "archived" in payload:
                updates.append("archived = %s")
                vals.append(payload["archived"])
            for field in (
                "product_url",
                "measure_enabled",
                "measure_unit",
                "measure_initial",
                "measure_current",
                "measure_target",
            ):
                if field in payload:
                    updates.append(field + " = %s")
                    vals.append(payload[field])
            if not updates:
                return {"ok": True}
            vals.append(dream_id)
            cur.execute(
                "UPDATE dreams SET " + ", ".join(updates) + " WHERE id = %s",
                vals,
            )
            if "measure_current" in payload:
                new_value = _measure_decimal(payload.get("measure_current"))
                old_value = _measure_decimal(existing.get("measure_current"))
                if new_value is not None and new_value != old_value:
                    logged = _insert_measure_log(cur, dream_id, editor_id, old_value, new_value, final_unit)
                    if logged:
                        note_resident_activity(cur, editor_id, "measure_changed")
            conn.commit()
            # При переходе мечты в статус «выполнено» (3) — одна запись в dreams_log (единый источник для лендинга и кабинета)
            if payload.get("status_id") == 3 and old_status_id != 3:
                try:
                    cur.execute(
                        "INSERT INTO dreams_log (dream_id, date, fulfilled_by_user_id) VALUES (%s, CURRENT_DATE, %s)",
                        (dream_id, user_id),
                    )
                    conn.commit()
                except psycopg2.ProgrammingError:
                    conn.rollback()
            return {"ok": True}
    except HTTPException:
        raise
    except Exception as e:
        conn.rollback()
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        _return_conn(conn)


@app.delete("/dreams/{dream_id}")
def delete_dream(dream_id: int, request: Request, user_id: int, viewer_id: Optional[int] = None):
    """Удалить мечту. Разрешено владельцу или бадди с buddy_trust=true (viewer_id=кто удаляет)."""
    conn = None
    photo_path = None
    try:
        conn = get_db_connection()
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            owner_id = _resolve_editor_and_check_dream(cur, dream_id, user_id, viewer_id)
            if _is_protected_library_dream(dream_id, owner_id):
                raise HTTPException(status_code=409, detail="Библиотеку нельзя удалить: в ней хранятся книги")
            actor_id = _require_session_user(request, viewer_id if viewer_id is not None else user_id)
            cur.execute("SELECT * FROM dreams WHERE id = %s AND deleted_at IS NULL FOR UPDATE", (dream_id,))
            dream = cur.fetchone()
            if not dream:
                raise HTTPException(404,'Мечта не найдена')
            fulfillment_core.retain_and_delete(cur,dream,actor_id)
            conn.commit()
            return {"ok": True}
    except HTTPException:
        raise
    except Exception as e:
        conn.rollback()
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        _return_conn(conn)


@app.post("/dreams/{dream_id}/steps")
def create_step(dream_id: int, body: StepCreate, request: Request, user_id: int, viewer_id: Optional[int] = None):
    """Добавить шаг к мечте. Разрешено владельцу или бадди с buddy_trust=true."""
    conn = None
    try:
        conn = get_db_connection()
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            owner_id = _resolve_editor_and_check_dream(cur, dream_id, user_id, viewer_id)
            reading = dict(body.reading_step.model_dump(mode="json"), action="read") if body.reading_step else None
            if reading is not None:
                _require_session_user(request, owner_id)
                _lock_library_schedule(cur, dream_id)
            _require_step_creation_allowed(cur, dream_id, owner_id, reading)
            title = _reading_step_title(reading) if reading is not None else body.title.strip()
            reading_column = ", reading_step" if reading is not None else ""
            reading_arg = ", %s" if reading is not None else ""
            reading_value = (Json(reading),) if reading is not None else ()
            cur.execute("SELECT COALESCE(MAX(sort_order), -1) + 1 AS next_order FROM dreams_steps WHERE dream_id = %s", (dream_id,))
            next_order = cur.fetchone()["next_order"]
            deadline = body.deadline if body.deadline else None
            if reading is not None and deadline:
                _require_library_norm_dates_available(cur, dream_id, title, [deadline])
            start_time = body.start_time if body.start_time else None
            end_time = body.end_time if body.end_time else None
            series_id = body.series_id.strip() if body.series_id else None
            series_index = body.series_index if body.series_index and body.series_index > 0 else None
            series_total = body.series_total if body.series_total and body.series_total > 0 else None
            try:
                cur.execute(
                    f"INSERT INTO dreams_steps (dream_id, title, completed, sort_order, deadline, start_time, end_time, series_id, series_index, series_total{reading_column}) VALUES (%s, %s, false, %s, %s, %s, %s, %s, %s, %s{reading_arg}) RETURNING id, title, completed, deadline, start_time, end_time, series_id, series_index, series_total",
                    (dream_id, title, next_order, deadline, start_time, end_time, series_id, series_index, series_total) + reading_value,
                )
            except psycopg2.ProgrammingError:
                if reading is not None:
                    raise
                cur.connection.rollback()
                cur.execute(
                    "INSERT INTO dreams_steps (dream_id, title, completed, sort_order) VALUES (%s, %s, false, %s) RETURNING id, title, completed",
                    (dream_id, body.title.strip(), next_order),
                )
            row = cur.fetchone()
            if reading is not None:
                _sync_library_schedule(cur, dream_id)
            note_resident_activity(cur, viewer_id if viewer_id is not None else user_id, "step_created")
            conn.commit()
            dl = row.get("deadline")
            return {
                "id": row["id"],
                "title": row["title"],
                "completed": bool(row["completed"]),
                "deadline": str(dl) if dl else None,
                "start_time": str(row.get("start_time"))[:5] if row.get("start_time") else None,
                "end_time": str(row.get("end_time"))[:5] if row.get("end_time") else None,
                "series_id": row.get("series_id"),
                "series_index": row.get("series_index"),
                "series_total": row.get("series_total"),
            }
    except HTTPException:
        raise
    except psycopg2.IntegrityError as e:
        if conn:
            conn.rollback()
        if getattr(e, "pgcode", None) == "23505":
            raise HTTPException(status_code=409, detail="Такой шаг уже существует (дата и название совпадают)")
        raise HTTPException(status_code=500, detail=str(e))
    except Exception as e:
        if conn:
            conn.rollback()
        app_logger.exception("create_step failed dream_id=%s user_id=%s", dream_id, user_id)
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        _return_conn(conn)


_STEP_BATCH_MAX = 5000


def _validate_step_batch_body(body: StepBatchCreate) -> Tuple[str, str, int, List[Tuple[str, int]]]:
    title = (_reading_step_title(dict(body.reading_step.model_dump(), action="read")) if body.reading_step else (body.title or "").strip())
    if not title:
        raise HTTPException(status_code=400, detail="title обязателен")
    series_id = (body.series_id or "").strip()
    if not series_id:
        raise HTTPException(status_code=400, detail="series_id обязателен")
    if not body.steps:
        raise HTTPException(status_code=400, detail="steps не может быть пустым")
    if len(body.steps) > _STEP_BATCH_MAX:
        raise HTTPException(status_code=400, detail=f"Не более {_STEP_BATCH_MAX} шагов за один запрос")
    series_total = body.series_total if body.series_total and body.series_total > 0 else len(body.steps)
    if series_total != len(body.steps):
        raise HTTPException(status_code=400, detail="series_total должно совпадать с числом элементов steps")
    seen_idx = set()
    normalized: List[Tuple[str, int]] = []
    for item in body.steps:
        if item.series_index < 1 or item.series_index > series_total:
            raise HTTPException(status_code=400, detail="series_index вне диапазона 1..series_total")
        if item.series_index in seen_idx:
            raise HTTPException(status_code=400, detail="series_index должен быть уникальным в серии")
        seen_idx.add(item.series_index)
        try:
            datetime.strptime(item.deadline, "%Y-%m-%d")
        except ValueError:
            raise HTTPException(status_code=400, detail=f"deadline в формате YYYY-MM-DD: {item.deadline!r}")
        normalized.append((item.deadline, item.series_index))
    normalized.sort(key=lambda x: x[1])
    return title, series_id, series_total, normalized


@app.post("/dreams/{dream_id}/steps/batch")
def create_steps_batch(dream_id: int, body: StepBatchCreate, request: Request, user_id: int, viewer_id: Optional[int] = None):
    """Создать серию шагов одним запросом (одна транзакция). Идемпотентно по series_id."""
    title, series_id, series_total, steps_sorted = _validate_step_batch_body(body)
    start_time = body.start_time if body.start_time else None
    end_time = body.end_time if body.end_time else None
    conn = None
    try:
        conn = get_db_connection()
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            owner_id = _resolve_editor_and_check_dream(cur, dream_id, user_id, viewer_id)
            reading = dict(body.reading_step.model_dump(mode="json"), action="read") if body.reading_step else None
            if reading is not None:
                _require_session_user(request, owner_id)
                _lock_library_schedule(cur, dream_id)
            _require_step_creation_allowed(cur, dream_id, owner_id, reading)
            reading_column = ", reading_step" if reading is not None else ""
            reading_arg = ", %s" if reading is not None else ""
            reading_value = (Json(reading),) if reading is not None else ()
            cur.execute(
                """SELECT COUNT(*) AS n FROM dreams_steps
                   WHERE dream_id = %s AND series_id = %s
                     AND (%s OR COALESCE(deleted, false) = false)""",
                (dream_id, series_id, reading is not None),
            )
            existing = int(cur.fetchone()["n"])
            if existing >= series_total:
                return {
                    "created": 0,
                    "series_id": series_id,
                    "series_total": series_total,
                    "already_exists": True,
                }
            if existing > 0:
                raise HTTPException(
                    status_code=409,
                    detail=f"Серия уже частично создана ({existing} из {series_total}). Обновите страницу.",
                )
            if reading is not None:
                _require_library_norm_dates_available(cur, dream_id, title, [deadline for deadline, _ in steps_sorted])
            cur.execute(
                "SELECT COALESCE(MAX(sort_order), -1) AS base_order FROM dreams_steps WHERE dream_id = %s",
                (dream_id,),
            )
            base_order = int(cur.fetchone()["base_order"])
            rows = [
                (
                    dream_id,
                    title,
                    base_order + 1 + i,
                    deadline,
                    start_time,
                    end_time,
                    series_id,
                    series_index,
                    series_total,
                ) + reading_value
                for i, (deadline, series_index) in enumerate(steps_sorted)
            ]
            execute_values(
                cur,
                f"""INSERT INTO dreams_steps
                   (dream_id, title, completed, sort_order, deadline, start_time, end_time, series_id, series_index, series_total{reading_column})
                   VALUES %s""",
                rows,
                template=f"(%s, %s, false, %s, %s, %s, %s, %s, %s, %s{reading_arg})",
            )
            if reading is not None:
                _sync_library_schedule(cur, dream_id)
            note_resident_activity(cur, viewer_id if viewer_id is not None else user_id, "step_created")
            conn.commit()
            return {
                "created": len(rows),
                "series_id": series_id,
                "series_total": series_total,
                "already_exists": False,
            }
    except HTTPException:
        raise
    except psycopg2.IntegrityError as e:
        if conn:
            conn.rollback()
        if getattr(e, "pgcode", None) == "23505":
            raise HTTPException(status_code=409, detail="Один или несколько шагов уже существуют (дубликат даты/названия или слота серии)")
        raise HTTPException(status_code=500, detail=str(e))
    except Exception as e:
        if conn:
            conn.rollback()
        app_logger.exception("create_steps_batch failed dream_id=%s user_id=%s series_id=%s", dream_id, user_id, series_id)
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        _return_conn(conn)


MONTH_NAMES_RU = ("Январь", "Февраль", "Март", "Апрель", "Май", "Июнь", "Июль", "Август", "Сентябрь", "Октябрь", "Ноябрь", "Декабрь")


def _compute_custom_plan_amounts(body: FinanceStepsCreate) -> List[float]:
    """Считает 12 помесячных планов для distribution=custom: из monthly_amounts или по формуле (янв 0, фев A, далее A*N^k)."""
    if body.distribution != "custom":
        return []
    if body.monthly_amounts and len(body.monthly_amounts) >= 12:
        amounts = [float(x) for x in body.monthly_amounts[:12]]
        s = sum(amounts)
        if s > 0:
            k = body.target_amount / s
            return [round(a * k, 2) for a in amounts]
        return amounts
    if body.formula:
        first_zero = body.formula.get("first_month_zero", True)
        a = float(body.formula.get("second_month_amount") or 0)
        n = float(body.formula.get("multiplier") or 1)
        if a <= 0 or n <= 0:
            raise HTTPException(status_code=400, detail="formula: second_month_amount и multiplier должны быть > 0")
        # месяц 1 = 0 или A/N (если не first_zero), месяц 2 = A, месяц k = A * n^(k-2) для k=3..12
        amounts = [0.0] * 12
        if first_zero:
            amounts[0] = 0.0
            amounts[1] = a
            for k in range(2, 12):
                amounts[k] = a * (n ** (k - 1))
        else:
            amounts[0] = a / n
            amounts[1] = a
            for k in range(2, 12):
                amounts[k] = a * (n ** (k - 1))
        s = sum(amounts)
        if s <= 0:
            raise HTTPException(status_code=400, detail="formula: сумма получилась 0 или отрицательная")
        k = body.target_amount / s
        return [round(x * k, 2) for x in amounts]
    raise HTTPException(status_code=400, detail="При distribution=custom укажите monthly_amounts или formula")


@app.post("/dreams/{dream_id}/steps/finance")
def create_finance_steps(dream_id: int, body: FinanceStepsCreate, user_id: int, viewer_id: Optional[int] = None):
    """Создать шаги финцели (помесячно): равные доли или разные (список/формула). Разрешено владельцу или бадди с доверием."""
    try:
        end = datetime.strptime(body.end_date, "%Y-%m-%d")
    except ValueError:
        raise HTTPException(status_code=400, detail="end_date в формате YYYY-MM-DD")
    year = end.year
    due_day = max(1, min(31, body.due_day))
    if body.distribution == "equal":
        plan_per_month = round(body.target_amount / 12 / 1000) * 1000
        if plan_per_month <= 0:
            plan_per_month = round(body.target_amount / 12, 2)
        plans = [plan_per_month] * 12
    elif body.distribution == "custom":
        plans = _compute_custom_plan_amounts(body)
        if len(plans) != 12:
            raise HTTPException(status_code=400, detail="Нужно 12 сумм по месяцам")
    else:
        raise HTTPException(status_code=400, detail="distribution должен быть equal или custom")
    conn = None
    try:
        conn = get_db_connection()
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            owner_id = _resolve_editor_and_check_dream(cur, dream_id, user_id, viewer_id)
            _require_step_creation_allowed(cur, dream_id, owner_id)
            cur.execute("SELECT COUNT(*) AS n FROM dreams_steps WHERE dream_id = %s AND deleted = false", (dream_id,))
            if cur.fetchone()["n"] > 0:
                raise HTTPException(status_code=400, detail="У мечты уже есть шаги. Удалите их перед созданием шагов по анкете.")
            steps_out = []
            for month_1based in range(1, 13):
                _, last_day = calendar.monthrange(year, month_1based)
                day = min(due_day, last_day)
                deadline = f"{year}-{month_1based:02d}-{day:02d}"
                title = MONTH_NAMES_RU[month_1based - 1]
                plan_val = plans[month_1based - 1]
                cur.execute(
                    """INSERT INTO dreams_steps (dream_id, title, completed, sort_order, deadline, plan_amount, fact_amount)
                       VALUES (%s, %s, false, %s, %s, %s, 0)
                       RETURNING id, title, completed, deadline, plan_amount""",
                    (dream_id, title, month_1based - 1, deadline, plan_val),
                )
                row = cur.fetchone()
                steps_out.append({
                    "id": row["id"],
                    "title": row["title"],
                    "completed": False,
                    "deadline": row["deadline"],
                    "plan_amount": float(row["plan_amount"]) if row.get("plan_amount") is not None else None,
                })
            note_resident_activity(cur, viewer_id if viewer_id is not None else user_id, "step_created")
            conn.commit()
            return {"created": len(steps_out), "steps": steps_out}
    except HTTPException:
        raise
    except Exception as e:
        if conn:
            conn.rollback()
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        _return_conn(conn)


@app.patch("/dreams/{dream_id}/steps/{step_id}")
def update_step(dream_id: int, step_id: int, body: StepUpdate, request: Request, user_id: int, viewer_id: Optional[int] = None):
    """Обновить шаг. Разрешено владельцу мечты или бадди с buddy_trust=true."""
    if body.dream_id is not None and body.dream_id != dream_id:
        raise HTTPException(status_code=400, detail="Перенос шага в другую мечту не поддерживается")
    conn = None
    try:
        conn = get_db_connection()
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            owner_id = _resolve_editor_and_check_dream(cur, dream_id, user_id, viewer_id)
            library_schedule = _lock_library_schedule(cur, dream_id)
            editor_id = viewer_id if viewer_id is not None else user_id
            scope = (body.scope or "single").strip().lower()
            if scope not in ("single", "all_series"):
                raise HTTPException(status_code=400, detail="scope должен быть single или all_series")
            if body.waived is not None and scope == "all_series":
                raise HTTPException(status_code=400, detail="waived только для одного шага (scope=single)")
            note_trim = (body.note or "").strip()[:4000] if body.note else None
            if note_trim == "":
                note_trim = None
            patch_fields = set(body.model_dump(exclude_unset=True).keys())

            updates, vals = [], []
            if body.completed is not None and body.waived is not True:
                updates.append("completed = %s")
                vals.append(body.completed)
            if body.deadline is not None and scope != "all_series":
                updates.append("deadline = %s")
                vals.append(body.deadline if body.deadline else None)
            if body.start_time is not None:
                updates.append("start_time = %s")
                vals.append(body.start_time if body.start_time else None)
            if body.end_time is not None:
                updates.append("end_time = %s")
                vals.append(body.end_time if body.end_time else None)
            if body.series_id is not None:
                updates.append("series_id = %s")
                vals.append(body.series_id.strip() if body.series_id else None)
            if body.series_index is not None:
                updates.append("series_index = %s")
                vals.append(body.series_index if body.series_index and body.series_index > 0 else None)
            if body.series_total is not None:
                updates.append("series_total = %s")
                vals.append(body.series_total if body.series_total and body.series_total > 0 else None)
            if body.deleted is not None:
                updates.append("deleted = %s")
                vals.append(body.deleted)
            if body.fact_amount is not None:
                updates.append("fact_amount = %s")
                vals.append(body.fact_amount)
            if body.waived is True:
                updates.append("waived = true")
                updates.append("completed = false")
            elif body.waived is False:
                updates.append("waived = false")

            cur_step = None
            for _sql in (
                """SELECT id, series_id, title, deadline, start_time, end_time, completed, deleted, waived, to_jsonb(dreams_steps)->'reading_step' AS reading_step
                   FROM dreams_steps WHERE id = %s AND dream_id = %s""",
                """SELECT id, series_id, title, deadline, start_time, end_time, completed, deleted, false AS waived
                   FROM dreams_steps WHERE id = %s AND dream_id = %s""",
            ):
                try:
                    cur.execute(_sql, (step_id, dream_id))
                    cur_step = cur.fetchone()
                    break
                except psycopg2.ProgrammingError:
                    try:
                        cur.connection.rollback()
                    except Exception:
                        pass
            if not cur_step:
                raise HTTPException(status_code=404, detail="Шаг не найден")
            current_reading = cur_step.get("reading_step")
            plan = None
            books = None
            if current_reading is not None:
                if current_reading.get("inactive"):
                    raise HTTPException(status_code=409, detail="Для этого действия нет активной книги")
                if body.completed is True or body.waived is True:
                    books = _library_active_books(cur, dream_id)
                    status = READING_BOOK_STATUS[current_reading["action"]]
                    if cur_step["deleted"] or not any(book["status"] == status for book in books):
                        raise HTTPException(status_code=409, detail="Для этого действия нет активной книги")
            if body.reading_step is not None:
                _require_session_user(request, owner_id)
                if not library_schedule or current_reading is None:
                    raise HTTPException(status_code=409, detail="Этот шаг не является структурированным шагом чтения")
                plan = body.reading_step.model_dump(mode="json")
            elif body.title is not None and current_reading is None:
                updates.append("title = %s")
                vals.append(body.title.strip())
            old_deadline = cur_step.get("deadline")
            where_sql = "id = %s AND dream_id = %s"
            where_vals = [step_id, dream_id]
            if scope == "all_series":
                if cur_step.get("series_id"):
                    where_sql = "dream_id = %s AND series_id = %s AND COALESCE(deleted, false) = false"
                    where_vals = [dream_id, cur_step.get("series_id")]
                else:
                    title_key = _step_title_series_key(cur_step.get("title"))
                    if title_key:
                        cur.execute(
                            """SELECT id, title FROM dreams_steps
                               WHERE dream_id = %s AND COALESCE(deleted, false) = false""",
                            (dream_id,),
                        )
                        all_rows = cur.fetchall()
                        match_ids = [
                            r["id"]
                            for r in all_rows
                            if _step_title_series_key(r.get("title")) == title_key
                        ]
                        if len(match_ids) > 1:
                            where_sql = "id = ANY(%s) AND dream_id = %s"
                            where_vals = [match_ids, dream_id]
                        else:
                            where_sql = "id = %s AND dream_id = %s"
                            where_vals = [step_id, dream_id]
                    else:
                        where_sql = "id = %s AND dream_id = %s"
                        where_vals = [step_id, dream_id]


            if not updates and plan is None:
                if note_trim:
                    _insert_step_event_safe(cur, step_id, dream_id, editor_id, "comment", note_trim)
                    conn.commit()
                    try:
                        cur.execute(
                            """SELECT dream_id, id, title, completed, sort_order, deadline, start_time, end_time,
                               series_id, series_index, series_total, deleted, plan_amount, fact_amount, waived
                               FROM dreams_steps WHERE id = %s AND dream_id = %s""",
                            (step_id, dream_id),
                        )
                        one = cur.fetchone()
                        if one:
                            return {"ok": True, "step": _step_row_to_dict(one)}
                    except psycopg2.ProgrammingError:
                        pass
                    return {"ok": True}
                conn.commit()
                return {"ok": True}

            multi_row = "ANY(" in where_sql
            activity_kind = None
            if body.waived is True or (body.completed is True and scope == "single"):
                activity_kind = step_mark_kind(
                    cur_step.get("completed"),
                    cur_step.get("waived"),
                    body.completed,
                    body.waived,
                )
            elif body.completed is True:
                cur.execute(
                    "SELECT COUNT(*) AS n FROM dreams_steps WHERE "
                    + where_sql
                    + " AND COALESCE(completed, false) = false",
                    where_vals,
                )
                unfinished = cur.fetchone()
                unfinished_count = unfinished["n"] if isinstance(unfinished, dict) else unfinished[0]
                activity_kind = series_done_kind(unfinished_count, True)
            updated_rows = 0
            touched_ids = []
            activity_days = set()
            returned_rows = []
            try:
                if updates:
                    returning = " RETURNING id, deadline, completed, waived"
                    if current_reading:
                        returning += ", to_jsonb(dreams_steps)->'reading_step' AS reading_step"
                    cur.execute(
                        "UPDATE dreams_steps SET " + ", ".join(updates) + " WHERE " + where_sql + returning,
                        vals + where_vals,
                    )
                    returned_rows = cur.fetchall()
                    updated_rows = len(returned_rows)
                    activity_days = {row["deadline"] for row in returned_rows if row.get("deadline")}
                    if current_reading:
                        touched_ids = [row["id"] for row in returned_rows if row.get("reading_step")]
                elif plan is not None:
                    cur.execute("SELECT id FROM dreams_steps WHERE " + where_sql, where_vals)
                    touched_ids = [row["id"] for row in cur.fetchall()]
            except psycopg2.ProgrammingError:
                if current_reading is not None:
                    raise
                cur.connection.rollback()
                updates_old, vals_old = [], []
                if body.title is not None and cur_step.get("reading_step") is None:
                    updates_old.append("title = %s")
                    vals_old.append(body.title.strip())
                if body.completed is not None:
                    updates_old.append("completed = %s")
                    vals_old.append(body.completed)
                if body.deleted is not None:
                    updates_old.append("deleted = %s")
                    vals_old.append(body.deleted)
                if updates_old:
                    vals_old.extend([step_id, dream_id])
                    cur.execute(
                        "UPDATE dreams_steps SET " + ", ".join(updates_old) + " WHERE id = %s AND dream_id = %s",
                        vals_old,
                    )
                    updated_rows = cur.rowcount
            if plan is not None:
                sync_schedule = bool(patch_fields & {"deadline", "start_time", "end_time", "series_id"})
                _update_library_plan(cur, dream_id, touched_ids, plan, sync_schedule)
                _sync_library_schedule(cur, dream_id)
            if current_reading and touched_ids and (body.completed is not None or body.waived is not None):
                _snapshot_library_marks(cur, dream_id, touched_ids, books or [])
                if books is None:
                    _sync_library_schedule(cur, dream_id)
            if body.waived is True:
                if note_trim:
                    _insert_step_event_safe(cur, step_id, dream_id, editor_id, "waived", note_trim)
            elif body.waived is False:
                if note_trim:
                    _insert_step_event_safe(cur, step_id, dream_id, editor_id, "waived_cleared", note_trim)

            # Moving the last unmarked step out can complete the source day;
            # moving an already marked step in can complete the destination.
            # Use dates returned by UPDATE, without changing either mark.
            moved_days = set()
            if scope == "single" and "deadline" in patch_fields:
                for updated in returned_rows:
                    if _deadline_iso_db(old_deadline) != _deadline_iso_db(updated.get("deadline")):
                        moved_days.update(day for day in (old_deadline, updated.get("deadline")) if day)
            activity_days.update(moved_days)
            if (body.completed is not None or body.waived is not None or moved_days) and updated_rows:
                ensure_feed_posts(cur)
                for marked_day in activity_days:
                    record_day_activity_if_complete(cur, owner_id, marked_day)

            deadline_touched = any(u.startswith("deadline") for u in updates)
            if deadline_touched and not multi_row and "deadline" in patch_fields:
                try:
                    cur.execute(
                        "SELECT deadline FROM dreams_steps WHERE id = %s AND dream_id = %s",
                        (step_id, dream_id),
                    )
                    dl_row = cur.fetchone()
                    new_dl = dl_row.get("deadline") if dl_row else None
                except Exception:
                    new_dl = None

                def _dl_key(v):
                    if v is None:
                        return None
                    return str(v)[:10]

                if _dl_key(old_deadline) != _dl_key(new_dl) and note_trim:
                    _insert_step_event_safe(
                        cur, step_id, dream_id, editor_id, "deadline_changed", note_trim
                    )

            trigger_success_100 = (
                body.completed is True
                and body.waived is not True
                and not multi_row
            )
            if trigger_success_100:
                try:
                    cur.execute(
                        "SELECT deadline FROM dreams_steps WHERE id = %s AND dream_id = %s",
                        (step_id, dream_id),
                    )
                    dl_row = cur.fetchone()
                    dl_iso = _deadline_iso_db(dl_row.get("deadline")) if dl_row else None
                    if dl_iso:
                        ensure_buddy_alerts_schema(cur)
                        fan_out_steps_success_100(cur, owner_id, date.fromisoformat(dl_iso))
                except Exception:
                    pass

            if body.completed is not None or body.waived is not None:
                _touch_user_last_seen(cur, owner_id)

            if activity_kind and updated_rows:
                note_resident_activity(cur, editor_id, activity_kind)
            conn.commit()
            if not multi_row:
                try:
                    cur.execute(
                        """SELECT dream_id, id, title, completed, sort_order, deadline, start_time, end_time,
                           series_id, series_index, series_total, deleted, plan_amount, fact_amount, waived,
                           to_jsonb(dreams_steps)->'reading_step' AS reading_step
                           FROM dreams_steps WHERE id = %s AND dream_id = %s""",
                        (step_id, dream_id),
                    )
                    one = cur.fetchone()
                    if one:
                        item = _step_row_to_dict(one)
                        if one.get("reading_step") and _session_user_id(request, required=False) == owner_id:
                            active = _library_active_books(cur, dream_id)
                            item["title"] = _reading_display_title(
                                one["reading_step"], active, marked=item["completed"] or item["waived"]
                            )
                        return {"ok": True, "step": item,
                                "report_days": sorted({_deadline_iso_db(day) for day in moved_days})}
                except psycopg2.ProgrammingError:
                    pass
            return {"ok": True}
    except HTTPException:
        raise
    except Exception as e:
        conn.rollback()
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        _return_conn(conn)


DIARY_JOURNAL_RULE_CODE = "diary_journal"
DIARY_JOURNAL_STEP_TITLE = "Свободная запись"


def _ensure_diary_journal_bucket(cur, user_id: int) -> Tuple[int, int]:
    """Служебная мечта и шаг для свободных записей дневника (без выбора шага в UI)."""
    cur.execute(
        "SELECT id FROM dreams WHERE user_id = %s AND rule_code = %s LIMIT 1",
        (user_id, DIARY_JOURNAL_RULE_CODE),
    )
    row = cur.fetchone()
    if row:
        dream_id = int(row["id"])
    else:
        try:
            cur.execute(
                """INSERT INTO dreams (user_id, dream, status_id, date, is_public, rule_code)
                   VALUES (%s, %s, 2, CURRENT_DATE, false, %s) RETURNING id""",
                (user_id, "Дневник", DIARY_JOURNAL_RULE_CODE),
            )
        except psycopg2.ProgrammingError:
            cur.connection.rollback()
            cur.execute(
                "INSERT INTO dreams (user_id, dream, status, date, is_public) VALUES (%s, %s, %s, CURRENT_DATE, false) RETURNING id",
                (user_id, "Дневник", "in_progress"),
            )
            dream_row = cur.fetchone()
            dream_id = int(dream_row["id"])
            try:
                cur.execute(
                    "UPDATE dreams SET rule_code = %s WHERE id = %s",
                    (DIARY_JOURNAL_RULE_CODE, dream_id),
                )
            except psycopg2.ProgrammingError:
                cur.connection.rollback()
        else:
            dream_id = int(cur.fetchone()["id"])
    cur.execute(
        """SELECT id FROM dreams_steps
           WHERE dream_id = %s AND title = %s AND COALESCE(deleted, false) = false
           LIMIT 1""",
        (dream_id, DIARY_JOURNAL_STEP_TITLE),
    )
    step_row = cur.fetchone()
    if step_row:
        return dream_id, int(step_row["id"])
    cur.execute(
        "SELECT COALESCE(MAX(sort_order), -1) + 1 AS next_order FROM dreams_steps WHERE dream_id = %s",
        (dream_id,),
    )
    next_order = cur.fetchone()["next_order"]
    try:
        cur.execute(
            """INSERT INTO dreams_steps (dream_id, title, completed, sort_order, deleted)
               VALUES (%s, %s, false, %s, false) RETURNING id""",
            (dream_id, DIARY_JOURNAL_STEP_TITLE, next_order),
        )
    except psycopg2.ProgrammingError:
        cur.connection.rollback()
        cur.execute(
            "INSERT INTO dreams_steps (dream_id, title, completed, sort_order) VALUES (%s, %s, false, %s) RETURNING id",
            (dream_id, DIARY_JOURNAL_STEP_TITLE, next_order),
        )
    return dream_id, int(cur.fetchone()["id"])


@app.post("/diary/free-entry")
def create_diary_free_entry(body: DiaryFreeEntryBody, user_id: int):
    """Свободная запись в дневник: одна строка, опционально linked_dream_ids / linked_step_ids (JSON)."""
    msg = (body.message or "").strip()
    if not msg:
        raise HTTPException(status_code=400, detail="Введите текст записи")
    linked_dream_ids = _normalize_id_list(body.linked_dream_ids)
    linked_step_ids = _normalize_id_list(body.linked_step_ids)
    conn = None
    try:
        conn = get_db_connection()
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            _validate_diary_links_for_user(cur, user_id, linked_dream_ids, linked_step_ids)
            dream_id, step_id = _ensure_diary_journal_bucket(cur, user_id)
            inserted = _insert_journal_event_safe(
                cur, step_id, dream_id, user_id, msg, linked_dream_ids, linked_step_ids
            )
            conn.commit()
            return {
                "ok": True,
                "already_exists": not inserted,
                "dream_id": dream_id,
                "step_id": step_id,
                "linked_dream_ids": linked_dream_ids,
                "linked_step_ids": linked_step_ids,
            }
    except HTTPException:
        raise
    except Exception as e:
        if conn:
            conn.rollback()
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        _return_conn(conn)


@app.get("/steps/events")
def list_step_events(user_id: int, request: Request, limit: int = 100, viewer_id: Optional[int] = None):
    """Дневник событий по шагам (мечты владельца user_id). viewer_id: кто смотрит, если это бадди (как GET /dreams)."""
    viewer_id = _require_session_user(request)
    lim = max(1, min(int(limit or 100), 500))
    conn = None
    try:
        conn = get_db_connection()
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            if viewer_id is not None and viewer_id != user_id:
                if not _can_view_lk(cur, viewer_id, user_id):
                    raise HTTPException(status_code=403, detail="Нет доступа к дневнику этого пользователя")
            try:
                cur.execute(
                    """SELECT e.id, e.step_id, e.dream_id, e.event_type, e.message, e.created_at,
                              s.title AS step_title, e.linked_dream_ids, e.linked_step_ids
                       FROM dreams_steps_events e
                       JOIN dreams d ON d.id = e.dream_id
                       JOIN dreams_steps s ON s.id = e.step_id
                       WHERE d.user_id = %s
                        AND e.event_type NOT IN ('completed', 'series_completed')
                       ORDER BY e.created_at DESC
                       LIMIT %s""",
                    (user_id, lim),
                )
                rows = cur.fetchall()
            except psycopg2.ProgrammingError:
                try:
                    cur.connection.rollback()
                    cur.execute(
                        """SELECT e.id, e.step_id, e.dream_id, e.event_type, e.message, e.created_at, s.title AS step_title
                           FROM dreams_steps_events e
                           JOIN dreams d ON d.id = e.dream_id
                           JOIN dreams_steps s ON s.id = e.step_id
                           WHERE d.user_id = %s
                            AND e.event_type NOT IN ('completed', 'series_completed')
                           ORDER BY e.created_at DESC
                           LIMIT %s""",
                        (user_id, lim),
                    )
                    rows = cur.fetchall()
                except psycopg2.ProgrammingError:
                    raise
            # Fulfillments and failed outcomes are authoritative history in their
            # own tables. Expose them in the same diary feed without duplicating
            # rows or creating synthetic step records.
            cur.execute(
                """SELECT (-l.id) AS id, NULL::bigint AS step_id, l.dream_id,
                          'dream_fulfilled' AS event_type, 'Мечта сбылась' AS message,
                          l.confirmed_at AS created_at, l.date AS event_date,
                          l.external_helpers, l.private_thanks
                   FROM dreams_log l JOIN dreams d ON d.id = l.dream_id
                   WHERE l.owner_id = %s AND l.source = 'owner_confirmed'
                UNION ALL
                SELECT (-1000000000000 - e.id) AS id, NULL::bigint AS step_id, e.dream_id,
                          'dream_failed' AS event_type,
                          COALESCE(NULLIF(TRIM(e.comment), ''), 'Мечта не сбылась') AS message,
                          e.created_at, (e.created_at AT TIME ZONE 'Europe/Moscow')::date AS event_date,
                          NULL::text[] AS external_helpers, NULL::text AS private_thanks
                   FROM dream_status_events e
                   JOIN dreams_statuses s ON s.id = e.next_status
                   WHERE e.user_id = %s AND s.code = 'failed'
                   ORDER BY created_at DESC
                   LIMIT %s""",
                (user_id, user_id, lim),
            )
            rows.extend(cur.fetchall())
            rows.sort(key=lambda r: r.get("created_at") or datetime.min.replace(tzinfo=timezone.utc), reverse=True)
            rows = rows[:lim]
            out = []
            for r in rows:
                ld = r.get("linked_dream_ids")
                ls = r.get("linked_step_ids")
                if isinstance(ld, str):
                    try:
                        import json as _json

                        ld = _json.loads(ld)
                    except Exception:
                        ld = []
                if isinstance(ls, str):
                    try:
                        import json as _json

                        ls = _json.loads(ls)
                    except Exception:
                        ls = []
                out.append(
                    {
                        "id": r["id"],
                        "step_id": r["step_id"],
                        "dream_id": r["dream_id"],
                        "event_type": r["event_type"],
                        "message": r["message"],
                        "created_at": r["created_at"].isoformat() if r.get("created_at") else None,
                        "event_date": str(r["event_date"]) if r.get("event_date") else None,
                        "step_title": (r.get("step_title") or "").strip(),
                        "readonly": r["event_type"] in ("dream_fulfilled", "dream_failed"),
                        "linked_dream_ids": ([int(r["dream_id"])] if r["event_type"] in ("dream_fulfilled", "dream_failed") and r.get("dream_id") else [int(x) for x in (ld or []) if x]),
                        "linked_step_ids": [int(x) for x in (ls or []) if x],
                    }
                )
                # Private helper names and gratitude are only visible in the
                # owner's diary. Buddy/public views receive neither field.
                if r["event_type"] == "dream_fulfilled" and viewer_id == user_id:
                    out[-1]["fulfillment_manual_helpers"] = [str(x) for x in (r.get("external_helpers") or []) if str(x).strip()]
                    out[-1]["fulfillment_thanks"] = str(r.get("private_thanks") or "")
            out = _enrich_event_link_titles(cur, out)
            return {"events": out}
    except HTTPException:
        raise
    except Exception:
        if conn:
            conn.rollback()
        app_logger.exception("Diary load failed for user %s", user_id)
        raise HTTPException(status_code=503, detail="Дневник временно недоступен. Записи сохранены.")
    finally:
        _return_conn(conn)


def _fetch_step_event_row(cur, event_id: int, user_id: int):
    cur.execute(
        """SELECT e.id, e.user_id, e.message, e.step_id, e.dream_id, e.event_type,
                  e.linked_dream_ids, e.linked_step_ids
           FROM dreams_steps_events e
           WHERE e.id = %s AND e.user_id = %s""",
        (event_id, user_id),
    )
    return cur.fetchone()


@app.patch("/steps/events/{event_id}")
def update_step_event(event_id: int, body: DiaryEventUpdate, user_id: int):
    """Редактировать запись дневника (только владелец)."""
    msg = (body.message or "").strip()
    if not msg:
        raise HTTPException(status_code=400, detail="Введите текст записи")
    linked_dream_ids = _normalize_id_list(body.linked_dream_ids)
    linked_step_ids = _normalize_id_list(body.linked_step_ids)
    conn = None
    try:
        conn = get_db_connection()
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            row = _fetch_step_event_row(cur, event_id, user_id)
            if not row:
                raise HTTPException(status_code=404, detail="Запись не найдена")
            if row.get("event_type") in ("completed", "series_completed"):
                raise HTTPException(status_code=400, detail="Эту запись нельзя редактировать")
            _validate_diary_links_for_user(cur, user_id, linked_dream_ids, linked_step_ids)
            try:
                cur.execute(
                    """UPDATE dreams_steps_events
                       SET message = %s, linked_dream_ids = %s, linked_step_ids = %s
                       WHERE id = %s AND user_id = %s""",
                    (msg, Json(linked_dream_ids), Json(linked_step_ids), event_id, user_id),
                )
            except psycopg2.ProgrammingError:
                cur.connection.rollback()
                cur.execute(
                    "UPDATE dreams_steps_events SET message = %s WHERE id = %s AND user_id = %s",
                    (msg, event_id, user_id),
                )
            conn.commit()
            return {"ok": True, "id": event_id}
    except HTTPException:
        raise
    except Exception as e:
        if conn:
            conn.rollback()
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        _return_conn(conn)


@app.delete("/steps/events/{event_id}")
def delete_step_event(event_id: int, user_id: int):
    """Удалить запись дневника (только владелец)."""
    conn = None
    try:
        conn = get_db_connection()
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            row = _fetch_step_event_row(cur, event_id, user_id)
            if not row:
                raise HTTPException(status_code=404, detail="Запись не найдена")
            cur.execute("DELETE FROM dreams_steps_events WHERE id = %s AND user_id = %s", (event_id, user_id))
            conn.commit()
            return {"ok": True}
    except HTTPException:
        raise
    except Exception as e:
        if conn:
            conn.rollback()
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        _return_conn(conn)


# --- Книги (модуль books_reading) ---
@app.post("/dreams/{dream_id}/books")
def create_dream_book(dream_id: int, body: DreamBookCreate, user_id: int, viewer_id: Optional[int] = None):
    """Добавить книгу к мечте с rule_code=books_reading. Владелец или бадди с доверием."""
    conn = None
    try:
        conn = get_db_connection()
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            owner_id = _resolve_editor_and_check_dream(cur, dream_id, user_id, viewer_id)
            library_schedule = _lock_library_schedule(cur, dream_id)
            status = _normalize_book_status(body.status)
            finished_at = body.finished_at or None
            if _is_library_reading_pilot(dream_id, owner_id):
                finished_at = moscow_today() if status == "finished" else None
            cur.execute(
                """INSERT INTO dream_books (dream_id, title, author, status, started_at, deadline, finished_at)
                   VALUES (%s, %s, %s, %s, %s, %s, %s)
                   RETURNING id, title, author, status, started_at, deadline, finished_at""",
                (
                    dream_id,
                    body.title.strip(),
                    body.author.strip() if body.author else None,
                    status,
                    body.started_at or None,
                    body.deadline or None,
                    finished_at,
                ),
            )
            row = cur.fetchone()
            if library_schedule:
                _sync_library_schedule(cur, dream_id)
            conn.commit()
            return _library_book_response(row)
    except psycopg2.ProgrammingError as e:
        if conn:
            conn.rollback()
        raise HTTPException(status_code=500, detail=str(e))
    except HTTPException:
        raise
    finally:
        _return_conn(conn)


@app.patch("/dreams/{dream_id}/books/{book_id}")
def update_dream_book(dream_id: int, book_id: int, body: DreamBookUpdate, user_id: int, viewer_id: Optional[int] = None):
    """Обновить книгу. Владелец мечты или бадди с доверием."""
    conn = None
    try:
        conn = get_db_connection()
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            owner_id = _resolve_editor_and_check_dream(cur, dream_id, user_id, viewer_id)
            library_schedule = _lock_library_schedule(cur, dream_id)
            library_pilot = _is_library_reading_pilot(dream_id, owner_id)
            updates, vals = [], []
            status_to_set = None
            if body.title is not None:
                updates.append("title = %s")
                vals.append(body.title.strip())
            if body.author is not None:
                updates.append("author = %s")
                vals.append(body.author.strip() if body.author else None)
            if body.status is not None:
                status_to_set = _normalize_book_status(body.status)
                updates.append("status = %s")
                vals.append(status_to_set)
            if body.started_at is not None:
                updates.append("started_at = %s")
                vals.append(body.started_at if body.started_at else None)
            if body.deadline is not None:
                updates.append("deadline = %s")
                vals.append(body.deadline if body.deadline else None)
            if library_pilot and status_to_set == "finished":
                updates.append("finished_at = CASE WHEN status IS DISTINCT FROM 'finished' THEN %s ELSE finished_at END")
                vals.append(moscow_today())
            elif not library_pilot and body.finished_at is not None:
                updates.append("finished_at = %s")
                vals.append(body.finished_at if body.finished_at else None)
            if not updates:
                return {"ok": True}
            vals.extend([book_id, dream_id])
            cur.execute(
                "UPDATE dream_books SET " + ", ".join(updates) + """
                WHERE id = %s AND dream_id = %s
                RETURNING id, dream_id, title, author, status, started_at, deadline, finished_at
                """,
                vals,
            )
            row = cur.fetchone()
            if not row:
                raise HTTPException(status_code=404, detail="Книга не найдена")
            if library_schedule and status_to_set is not None:
                _sync_library_schedule(cur, dream_id)
            conn.commit()
            book = _library_book_response(row)
            book["title"] = book["title"].strip()
            return {"ok": True, "book": dict(book, dream_id=row["dream_id"])}
    except psycopg2.ProgrammingError as e:
        if conn:
            conn.rollback()
        raise HTTPException(status_code=500, detail=str(e))
    except HTTPException:
        raise
    finally:
        _return_conn(conn)


@app.delete("/dreams/{dream_id}/books/{book_id}")
def delete_dream_book(dream_id: int, book_id: int, user_id: int, viewer_id: Optional[int] = None):
    """Удалить книгу из мечты books_reading. Владелец мечты или бадди с доверием."""
    conn = None
    try:
        conn = get_db_connection()
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            _resolve_editor_and_check_dream(cur, dream_id, user_id, viewer_id)
            library_schedule = _lock_library_schedule(cur, dream_id)
            cur.execute("DELETE FROM dream_books WHERE id = %s AND dream_id = %s", (book_id, dream_id))
            if cur.rowcount == 0:
                raise HTTPException(status_code=404, detail="Книга не найдена")
            if library_schedule:
                _sync_library_schedule(cur, dream_id)
            conn.commit()
            return {"ok": True}
    except HTTPException:
        raise
    except psycopg2.ProgrammingError as e:
        if conn:
            conn.rollback()
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        _return_conn(conn)


@app.post("/dreams/{dream_id}/books/{book_id}/log")
def upsert_dream_book_log(dream_id: int, book_id: int, body: DreamBookLogCreate, user_id: int, viewer_id: Optional[int] = None):
    """Отметить факт чтения за дату (или обновить). Владелец мечты или бадди с доверием."""
    conn = None
    try:
        conn = get_db_connection()
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            _resolve_editor_and_check_dream(cur, dream_id, user_id, viewer_id)
            cur.execute("SELECT id FROM dream_books WHERE id = %s AND dream_id = %s", (book_id, dream_id))
            if not cur.fetchone():
                raise HTTPException(status_code=404, detail="Книга не найдена")
            cur.execute(
                """INSERT INTO dream_books_log (book_id, date, minutes_spent, pages_read)
                   VALUES (%s, %s, %s, %s)
                   ON CONFLICT (book_id, date) DO UPDATE SET minutes_spent = COALESCE(EXCLUDED.minutes_spent, dream_books_log.minutes_spent),
                                                             pages_read = COALESCE(EXCLUDED.pages_read, dream_books_log.pages_read)""",
                (book_id, body.date, body.minutes_spent, body.pages_read),
            )
            conn.commit()
            return {"ok": True}
    except psycopg2.ProgrammingError as e:
        if conn:
            conn.rollback()
        raise HTTPException(status_code=500, detail=str(e))
    except HTTPException:
        raise
    finally:
        _return_conn(conn)


@app.delete("/dreams/{dream_id}/books/{book_id}/log")
def delete_dream_book_log(dream_id: int, book_id: int, date: str, user_id: int, viewer_id: Optional[int] = None):
    """Убрать отметку о чтении за дату."""
    conn = None
    try:
        conn = get_db_connection()
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            _resolve_editor_and_check_dream(cur, dream_id, user_id, viewer_id)
            cur.execute("SELECT 1 FROM dream_books WHERE id = %s AND dream_id = %s", (book_id, dream_id))
            if not cur.fetchone():
                raise HTTPException(status_code=404, detail="Книга не найдена")
            cur.execute("DELETE FROM dream_books_log WHERE book_id = %s AND date = %s", (book_id, date))
            conn.commit()
            return {"ok": True}
    except psycopg2.ProgrammingError as e:
        if conn:
            conn.rollback()
        raise HTTPException(status_code=500, detail=str(e))
    except HTTPException:
        raise
    finally:
        _return_conn(conn)


@app.post("/api/v1/bot/reports/save")
def bot_reports_save(body: BotReportSaveBody, request: Request):
    api_key = _require_bot_api_key(request)
    _enforce_bot_rate_limit(request, api_key)
    report_date = _parse_iso_date_or_400(body.report_date)
    if (body.source or "").strip().lower() != "telegram":
        raise HTTPException(status_code=400, detail="source должен быть telegram")
    if not any([
        body.raw,
        body.daily,
        body.manifest_items,
        body.matches,
        body.review_items,
        body.patterns,
        body.snapshot,
    ]):
        raise HTTPException(status_code=400, detail="Пустой body: нечего сохранять")

    conn = None
    try:
        conn = get_db_connection()
        conn.autocommit = False
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            user_id = _resolve_user_by_telegram(cur, body.telegram_id, body.user_id)
            saved = {}
            manifest_key_to_id = {}

            if body.raw is not None:
                cur.execute(
                    """
                    INSERT INTO _educ_reports_raw (user_id, report_date, source, payload)
                    VALUES (%s, %s, %s, %s)
                    RETURNING id
                    """,
                    (user_id, report_date, "telegram", Json(dict(body.raw))),
                )
                raw_row = cur.fetchone()
                if raw_row:
                    saved["raw_id"] = raw_row["id"]

            if body.daily is not None:
                daily = dict(body.daily)
                cur.execute(
                    """
                    INSERT INTO _educ_reports_daily (user_id, report_date, status, submitted_at, source_detail)
                    VALUES (%s, %s, %s, %s, %s)
                    ON CONFLICT (user_id, report_date)
                    DO UPDATE SET
                        status = COALESCE(EXCLUDED.status, _educ_reports_daily.status),
                        submitted_at = COALESCE(EXCLUDED.submitted_at, _educ_reports_daily.submitted_at),
                        source_detail = COALESCE(EXCLUDED.source_detail, _educ_reports_daily.source_detail)
                    RETURNING id
                    """,
                    (user_id, report_date, daily.get("status"), daily.get("submitted_at"), daily.get("source_detail")),
                )
                daily_row = cur.fetchone()
                if daily_row:
                    saved["daily_id"] = daily_row["id"]

            if body.manifest_items:
                upserted = 0
                for item in body.manifest_items:
                    item = item or {}
                    month = _parse_marathon_month_or_400(item.get("marathon_month") or report_date[:7])
                    item_key = str(item.get("item_key") or "").strip()
                    title = str(item.get("title") or "").strip()
                    if not item_key or not title:
                        continue
                    cur.execute(
                        """
                        INSERT INTO _educ_manifest_items (user_id, marathon_month, item_key, title, sort_order, meta)
                        VALUES (%s, %s, %s, %s, %s, %s)
                        ON CONFLICT (user_id, marathon_month, item_key)
                        DO UPDATE SET
                            title = EXCLUDED.title,
                            sort_order = COALESCE(EXCLUDED.sort_order, _educ_manifest_items.sort_order),
                            meta = COALESCE(EXCLUDED.meta, _educ_manifest_items.meta)
                        RETURNING id
                        """,
                        (user_id, month, item_key, title, item.get("sort_order"), Json(item.get("meta") or {})),
                    )
                    m_row = cur.fetchone()
                    if m_row:
                        manifest_key_to_id[item_key] = int(m_row["id"])
                        upserted += 1
                saved["manifest_items_upserted"] = upserted

            if body.matches:
                inserted = 0
                for mt in body.matches:
                    mt = mt or {}
                    manifest_item_id = mt.get("manifest_item_id")
                    if not manifest_item_id and mt.get("manifest_item_key"):
                        manifest_item_id = manifest_key_to_id.get(str(mt.get("manifest_item_key")).strip())
                    cur.execute(
                        """
                        INSERT INTO _educ_report_matches (
                            user_id, report_date, fragment_text, manifest_item_id, match_type, confidence, needs_review
                        )
                        VALUES (%s, %s, %s, %s, %s, %s, %s)
                        """,
                        (
                            user_id,
                            report_date,
                            mt.get("fragment_text"),
                            manifest_item_id,
                            mt.get("match_type"),
                            mt.get("confidence"),
                            bool(mt.get("needs_review", False)),
                        ),
                    )
                    inserted += 1
                saved["matches_inserted"] = inserted

            if body.review_items:
                queued = 0
                for rv in body.review_items:
                    rv = rv or {}
                    cur.execute(
                        """
                        INSERT INTO _educ_review_queue (user_id, report_date, payload, status)
                        VALUES (%s, %s, %s, COALESCE(%s, 'pending'))
                        """,
                        (user_id, report_date, Json(rv), rv.get("status")),
                    )
                    queued += 1
                saved["review_queued"] = queued

            if body.patterns:
                for p in body.patterns:
                    p = p or {}
                    pattern_type = str(p.get("pattern_type") or "").strip()
                    pattern_value = str(p.get("pattern_value") or "").strip()
                    if not pattern_type or not pattern_value:
                        continue
                    cur.execute(
                        """
                        INSERT INTO _educ_user_patterns (user_id, pattern_type, pattern_value, maps_to, meta)
                        VALUES (%s, %s, %s, %s, %s)
                        ON CONFLICT (user_id, pattern_type, pattern_value)
                        DO UPDATE SET
                            maps_to = COALESCE(EXCLUDED.maps_to, _educ_user_patterns.maps_to),
                            meta = COALESCE(EXCLUDED.meta, _educ_user_patterns.meta)
                        """,
                        (user_id, pattern_type, pattern_value, p.get("maps_to"), Json(p.get("meta") or {})),
                    )

            if body.snapshot is not None:
                cur.execute(
                    """
                    INSERT INTO _educ_daily_snapshots (user_id, report_date, payload)
                    VALUES (%s, %s, %s)
                    ON CONFLICT (user_id, report_date)
                    DO UPDATE SET payload = EXCLUDED.payload
                    """,
                    (user_id, report_date, Json(dict(body.snapshot))),
                )

        conn.commit()
        return {"ok": True, "user_id": user_id, "report_date": report_date, "saved": saved}
    except HTTPException:
        if conn:
            conn.rollback()
        raise
    except Exception as e:
        if conn:
            conn.rollback()
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        _return_conn(conn)


@app.get("/api/v1/bot/users/by-telegram/{telegram_id}")
def bot_user_by_telegram(
    telegram_id: int,
    request: Request,
    marathon_month: Optional[str] = None,
    include_patterns: Optional[bool] = True,
    include_recent_reports: Optional[bool] = False,
):
    api_key = _require_bot_api_key(request)
    _enforce_bot_rate_limit(request, api_key)
    conn = None
    try:
        conn = get_db_connection()
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            tg = str(int(telegram_id))
            cur.execute("SELECT id, telegram, name, surname, gender FROM users WHERE telegram = %s", (tg,))
            user_row = cur.fetchone()
            if not user_row:
                raise HTTPException(status_code=404, detail="Пользователь с таким telegram_id не найден")
            user_id = int(user_row["id"])

            selected_month = (marathon_month or "").strip() or None
            if selected_month:
                selected_month = _parse_marathon_month_or_400(selected_month)
            else:
                cur.execute(
                    """
                    SELECT COALESCE(
                        MAX(marathon_month),
                        TO_CHAR(MAX(report_date), 'YYYY-MM'),
                        TO_CHAR(CURRENT_DATE, 'YYYY-MM')
                    ) AS mm
                    FROM (
                        SELECT marathon_month, NULL::date AS report_date
                        FROM _educ_manifest_items
                        WHERE user_id = %s
                        UNION ALL
                        SELECT NULL::text AS marathon_month, report_date
                        FROM _educ_reports_daily
                        WHERE user_id = %s
                    ) t
                    """,
                    (user_id, user_id),
                )
                month_row = cur.fetchone() or {}
                selected_month = month_row.get("mm") or datetime.now().strftime("%Y-%m")

            cur.execute(
                """
                SELECT item_key, title, sort_order
                FROM _educ_manifest_items
                WHERE user_id = %s AND marathon_month = %s
                ORDER BY sort_order NULLS LAST, id
                """,
                (user_id, selected_month),
            )
            manifest_items = [
                {"item_key": r.get("item_key"), "title": r.get("title"), "sort_order": r.get("sort_order")}
                for r in (cur.fetchall() or [])
            ]

            patterns = []
            if _to_bool_flag(include_patterns, True):
                cur.execute(
                    """
                    SELECT pattern_type, pattern_value, maps_to
                    FROM _educ_user_patterns
                    WHERE user_id = %s
                    ORDER BY id DESC
                    """,
                    (user_id,),
                )
                patterns = [
                    {"pattern_type": p.get("pattern_type"), "pattern_value": p.get("pattern_value"), "maps_to": p.get("maps_to")}
                    for p in (cur.fetchall() or [])
                ]

            recent_daily = []
            if _to_bool_flag(include_recent_reports, False):
                cur.execute(
                    """
                    SELECT report_date, status, submitted_at, source_detail
                    FROM _educ_reports_daily
                    WHERE user_id = %s
                    ORDER BY report_date DESC
                    LIMIT 7
                    """,
                    (user_id,),
                )
                for d in (cur.fetchall() or []):
                    recent_daily.append(
                        {
                            "report_date": str(d.get("report_date")) if d.get("report_date") else None,
                            "status": d.get("status"),
                            "submitted_at": d.get("submitted_at"),
                            "source_detail": d.get("source_detail"),
                        }
                    )

            return {
                "ok": True,
                "user": {
                    "id": user_id,
                    "telegram_id": int(tg),
                    "display_name": _full_name(user_row),
                    "gender": user_row.get("gender"),
                },
                "marathon_month": selected_month,
                "manifest_items": manifest_items,
                "patterns": patterns,
                "recent_daily": recent_daily,
            }
    except HTTPException:
        raise
    except Exception as e:
        if conn:
            conn.rollback()
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        _return_conn(conn)


def _full_name(row: dict) -> str:
    """Склейка name + surname для ответа админки (схема БД: name, surname)."""
    n = (row.get("name") or "").strip()
    s = (row.get("surname") or "").strip()
    return f"{n} {s}".strip() or "—"

def _split_full_name(full_name: str) -> tuple:
    """Разбивка «ФИО» на name и surname (первое слово — имя, остальное — фамилия)."""
    parts = (full_name or "").strip().split(maxsplit=1)
    return (parts[0], parts[1] if len(parts) > 1 else "") if parts else ("", "")

# Текущая серия roadmap. Новые задачи попадают сюда, пока Макс не назовёт следующую (0127, 0227, …).
CURRENT_ROADMAP_SERIES = "1226"
ROADMAP_SERIES_TITLES = {
    "1226": "Подготовка Острова к декабрьскому марафону",
}

def _roadmap_public(r: dict) -> dict:
    forge_done = bool(r.get("forge_done"))
    max_accepted = bool(r.get("max_accepted"))
    return {
        "id": r["id"],
        "step": r["step"],
        "text": r["text"],
        "section": r["section"] or "",
        "status": r["status"],
        "initiator": r["initiator"] or "",
        "count": r["count"] or 1,
        "dateAdded": str(r["date_added"]) if r["date_added"] else "",
        "dateDone": str(r["date_done"]) if r["date_done"] else "",
        "priority": r["priority"] or "",
        "comment": r["comment"] or "",
        "series": r.get("series") or "",
        "forgeDone": forge_done,
        "maxAccepted": max_accepted,
        "closed": forge_done and max_accepted,
    }

ROADMAP_COLUMNS = "id, step, text, section, status, initiator, count, date_added, date_done, priority, comment, series, forge_done, max_accepted"

# --- Roadmap API (публичный: просмотр и добавление идей) ---
@app.get("/roadmap")
def roadmap_list(status: Optional[str] = None, section: Optional[str] = None, series: Optional[str] = None):
    """Список пунктов roadmap. Фильтры: status, section, series (код серии, например 1226)."""
    conn = None
    try:
        conn = get_db_connection()
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            where = []
            params = []
            if status and status != "all":
                where.append("status = %s")
                params.append(status)
            if section:
                where.append("section = %s")
                params.append(section)
            if series:
                where.append("series = %s")
                params.append(series)
            sql = f"SELECT {ROADMAP_COLUMNS} FROM roadmap"
            if where:
                sql += " WHERE " + " AND ".join(where)
            sql += " ORDER BY step"
            cur.execute(sql, params)
            return [_roadmap_public(r) for r in cur.fetchall()]
    finally:
        _return_conn(conn)

@app.post("/roadmap/accept")
def roadmap_accept(body: RoadmapAccept):
    """Макс принимает задачу по постоянному номеру (step). Статус, текст и отметку Форжа не меняет."""
    conn = None
    try:
        conn = get_db_connection()
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(
                f"UPDATE roadmap SET max_accepted = %s WHERE step = %s RETURNING {ROADMAP_COLUMNS}",
                (bool(body.max_accepted), body.step),
            )
            row = cur.fetchone()
            if not row:
                raise HTTPException(status_code=404, detail="Задача с таким номером не найдена")
            conn.commit()
            return _roadmap_public(row)
    except HTTPException:
        if conn:
            conn.rollback()
        raise
    except Exception as e:
        if conn:
            conn.rollback()
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        _return_conn(conn)

@app.post("/roadmap")
def roadmap_create(item: RoadmapItemCreate):
    """Добавить идею в roadmap. step назначается автоматически."""
    conn = None
    try:
        conn = get_db_connection()
        conn.autocommit = False
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute("SELECT COALESCE(MAX(step), 0) + 1 AS next_step FROM roadmap")
            next_step = cur.fetchone()["next_step"]
            today = datetime.now().strftime("%Y-%m-%d")
            cur.execute(f"""
                INSERT INTO roadmap (step, text, section, status, initiator, count, date_added, series)
                VALUES (%s, %s, %s, 'plan', %s, 1, %s, %s)
                RETURNING {ROADMAP_COLUMNS}
            """, (next_step, (item.text or "").strip(), (item.section or "").strip(), (item.initiator or "").strip(), today, CURRENT_ROADMAP_SERIES))
            row = cur.fetchone()
            conn.commit()
            return _roadmap_public(row)
    except Exception as e:
        if conn:
            conn.rollback()
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        _return_conn(conn)

@app.patch("/roadmap/{item_id}")
def roadmap_update(item_id: int, body: RoadmapItemUpdate):
    """Обновить пункт roadmap (статус, текст, раздел, инициатор)."""
    conn = None
    try:
        conn = get_db_connection()
        conn.autocommit = False
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute("SELECT id, status, text, section, initiator FROM roadmap WHERE id = %s", (item_id,))
            row = cur.fetchone()
            if not row:
                raise HTTPException(status_code=404, detail="Пункт не найден")
            updates = []
            params = []
            if body.status is not None:
                if body.status not in ("plan", "in_progress", "done"):
                    raise HTTPException(status_code=400, detail="status должен быть plan, in_progress или done")
                updates.append("status = %s")
                params.append(body.status)
                if body.status == "done":
                    updates.append("date_done = %s")
                    params.append(datetime.now().strftime("%Y-%m-%d"))
                else:
                    updates.append("date_done = NULL")
            if body.text is not None:
                updates.append("text = %s")
                params.append((body.text or "").strip())
            if body.section is not None:
                updates.append("section = %s")
                params.append((body.section or "").strip())
            if body.initiator is not None:
                updates.append("initiator = %s")
                params.append((body.initiator or "").strip())
            if not updates:
                raise HTTPException(status_code=400, detail="Укажите хотя бы одно поле для обновления")
            params.append(item_id)
            cur.execute(
                "UPDATE roadmap SET " + ", ".join(updates) + f" WHERE id = %s RETURNING {ROADMAP_COLUMNS}",
                params,
            )
            updated = cur.fetchone()
            conn.commit()
            return _roadmap_public(updated)
    except HTTPException:
        raise
    except Exception as e:
        if conn:
            conn.rollback()
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        _return_conn(conn)

@app.delete("/roadmap/{item_id}")
def roadmap_delete(item_id: int):
    """Удалить пункт roadmap."""
    conn = None
    try:
        conn = get_db_connection()
        with conn.cursor() as cur:
            cur.execute("DELETE FROM roadmap WHERE id = %s RETURNING id", (item_id,))
            if cur.fetchone() is None:
                raise HTTPException(status_code=404, detail="Пункт не найден")
        conn.commit()
        return {"message": "Удалено"}
    except HTTPException:
        raise
    except Exception as e:
        if conn:
            conn.rollback()
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        _return_conn(conn)

# --- Админ API (схема БД: name, surname) ---
def _resident_visible_phone(row, signed_in):
    return row["phone"] if signed_in and row["phone_visible"] == "true" else None


@app.get("/admin/users")
def admin_list_users(request: Request):
    signed_in = _session_user_id(request, required=False) is not None
    conn = None
    try:
        conn = get_db_connection()
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute("SELECT id, name, surname, phone, city, created_at, to_jsonb(users)->>'phone_visible' AS phone_visible FROM users ORDER BY id")
            rows = cur.fetchall()
            return [{
                "id": r["id"],
                "full_name": _full_name(r),
                "phone": _resident_visible_phone(r, signed_in),
                "city": r["city"],
                "created_at": r["created_at"].isoformat() if r.get("created_at") else None,
            } for r in rows]
    finally:
        _return_conn(conn)

@app.get("/admin/users/{user_id}")
def admin_get_user(user_id: int, request: Request):
    signed_in = _session_user_id(request, required=False) is not None
    conn = None
    try:
        conn = get_db_connection()
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute("SELECT id, name, surname, phone, city, created_at, to_jsonb(users)->>'phone_visible' AS phone_visible FROM users WHERE id = %s", (user_id,))
            row = cur.fetchone()
            if row is None:
                raise HTTPException(status_code=404, detail="Пользователь не найден")
            return {
                "id": row["id"],
                "full_name": _full_name(row),
                "phone": _resident_visible_phone(row, signed_in),
                "city": row["city"],
                "created_at": row["created_at"].isoformat() if row.get("created_at") else None,
            }
    finally:
        _return_conn(conn)

@app.post("/admin/users")
def admin_create_user(user: UserCreate):
    conn = None
    try:
        conn = get_db_connection()
        conn.autocommit = False
        name, surname = _split_full_name(user.full_name)
        with conn.cursor() as cur:
            cur.execute("""
                INSERT INTO users (name, surname, phone, city, password_hash)
                VALUES (%s, %s, %s, %s, %s)
                RETURNING id, name, surname, phone, city
            """, (name, surname, user.phone, user.city, bcrypt.hash(_bcrypt_password(user.password))))
            row = cur.fetchone()
            conn.commit()
            return {"id": row["id"], "full_name": _full_name(row), "phone": row["phone"], "city": row["city"]}
    except psycopg2.IntegrityError:
        conn.rollback()
        raise HTTPException(status_code=400, detail="Телефон уже занят")
    finally:
        _return_conn(conn)

@app.put("/admin/users/{user_id}")
def admin_update_user(user_id: int, user: UserUpdate, request: Request):
    signed_in = _session_user_id(request, required=False) is not None
    conn = None
    try:
        conn = get_db_connection()
        conn.autocommit = False
        with conn.cursor() as cur:
            cur.execute("SELECT id, name, surname, phone, city, password_hash FROM users WHERE id = %s", (user_id,))
            row = cur.fetchone()
            if row is None:
                raise HTTPException(status_code=404, detail="Пользователь не найден")
            name, surname = _split_full_name(user.full_name) if user.full_name is not None else (row["name"], row["surname"])
            phone = user.phone if user.phone is not None else row["phone"]
            city = user.city if user.city is not None else row["city"]
            password_hash = bcrypt.hash(_bcrypt_password(user.password)) if user.password else row["password_hash"]
            cur.execute("""
                UPDATE users SET name = %s, surname = %s, phone = %s, city = %s, password_hash = %s
                WHERE id = %s RETURNING id, name, surname, phone, city,
                    to_jsonb(users)->>'phone_visible' AS phone_visible
            """, (name, surname, phone, city, password_hash, user_id))
            updated = cur.fetchone()
            conn.commit()
            return {"id": updated["id"], "full_name": _full_name(updated), "phone": _resident_visible_phone(updated, signed_in), "city": updated["city"]}
    except psycopg2.IntegrityError:
        conn.rollback()
        raise HTTPException(status_code=400, detail="Телефон уже занят")
    finally:
        _return_conn(conn)

@app.post("/api/v1/funnel/breakfast/chat", response_model=BreakfastChatResponse)
def funnel_breakfast_chat(body: BreakfastChatRequest, request: Request):
    """Диалог со Светой (Gemini). Сессии в памяти, без БД — этап 3."""
    return breakfast_chat(body, request)


@app.post("/api/v1/funnel/breakfast/log")
def funnel_breakfast_log(body: BreakfastLogRequest, request: Request):
    """JSONL-лог событий чата (кнопки, state, сообщения с фронта)."""
    breakfast_log_event(body, request)
    return {"ok": True}


@app.post("/api/v1/dream-interpret", response_model=DreamInterpretResponse)
def api_dream_interpret(body: DreamInterpretRequest):
    """Tim AI-hook: понять текст мечты. В dreams не пишет — только JSON для confirm."""
    return interpret_dream(body)


@app.post("/api/v1/vk/callback")
async def vk_callback(request: Request):
    """
    VK Callback API для сообщества.
    confirmation → plaintext строка; события → журнал vk_community_events, ответ «ok».
    Без AI и без автоответов.
    """
    try:
        payload = await request.json()
    except Exception:
        raise HTTPException(status_code=400, detail="invalid json")
    if not isinstance(payload, dict):
        raise HTTPException(status_code=400, detail="invalid payload")

    event_type = str(payload.get("type") or "").strip()
    confirmation = (os.getenv("VK_CALLBACK_CONFIRMATION") or "").strip()
    secret_expected = (os.getenv("VK_CALLBACK_SECRET") or "").strip()
    group_expected = (os.getenv("VK_GROUP_ID") or "").strip()

    if event_type == "confirmation":
        if not confirmation:
            raise HTTPException(status_code=503, detail="VK_CALLBACK_CONFIRMATION не задан")
        if group_expected:
            try:
                if int(payload.get("group_id") or 0) != int(group_expected):
                    raise HTTPException(status_code=403, detail="group_id mismatch")
            except ValueError:
                raise HTTPException(status_code=503, detail="VK_GROUP_ID некорректен")
        return PlainTextResponse(confirmation)

    if secret_expected:
        if str(payload.get("secret") or "") != secret_expected:
            raise HTTPException(status_code=403, detail="bad secret")
    if group_expected:
        try:
            if int(payload.get("group_id") or 0) != int(group_expected):
                raise HTTPException(status_code=403, detail="group_id mismatch")
        except ValueError:
            raise HTTPException(status_code=503, detail="VK_GROUP_ID некорректен")

    if event_type in ("message_new", "wall_reply_new", "wall_post_new"):
        conn = None
        try:
            conn = get_db_connection()
            with conn.cursor() as cur:
                vk_insert_event(cur, payload)
            conn.commit()
        except Exception:
            if conn is not None:
                try:
                    conn.rollback()
                except Exception:
                    pass
            app_logger.exception("vk callback ingest failed type=%s", event_type)
            # VK ретраит при не-ok; лучше ok после лога, чтобы не зациклить — но тогда потеряем событие.
            # Для этапа 1: 500 → VK повторит.
            raise HTTPException(status_code=500, detail="ingest failed")
        finally:
            _return_conn(conn)

    return PlainTextResponse("ok")


@app.delete("/admin/users/{user_id}")
def admin_delete_user(user_id: int):
    conn = None
    try:
        conn = get_db_connection()
        with conn.cursor() as cur:
            if user_id == LIBRARY_PILOT_OWNER_ID:
                cur.execute(
                    "SELECT 1 FROM dreams WHERE id = %s AND deleted_at IS NULL AND user_id = %s",
                    (LIBRARY_PILOT_DREAM_ID, user_id),
                )
                if cur.fetchone():
                    raise HTTPException(status_code=409, detail="Удаление аккаунта затронет защищённую библиотеку")
            cur.execute("DELETE FROM users WHERE id = %s RETURNING id", (user_id,))
            if cur.fetchone() is None:
                raise HTTPException(status_code=404, detail="Пользователь не найден")
        conn.commit()
        return {"message": "Пользователь удалён"}
    finally:
        _return_conn(conn)
