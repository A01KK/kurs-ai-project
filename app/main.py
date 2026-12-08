"""Помічник по документах магазину «Сузірʼя».

Потік запиту: межі входу → пошук у базі знань (baseline без моделі) →
шаблон промпту з версією → виклик моделі (за наявності ключа) → перевірка
відповіді кодом → відповідь або контрольована помилка в єдиному форматі.

Без ключа працює режим `mock`: показує знайдений фрагмент, модель не викликається.
"""

import json
import logging
import os
import re
import sys
import time
import uuid
from contextvars import ContextVar
from datetime import date
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, Field, ValidationError, field_validator
from starlette.exceptions import HTTPException as StarletteHTTPException

ROOT = Path(__file__).resolve().parent.parent
KNOWLEDGE_DIR = ROOT / "knowledge"  # база знань магазину
PROMPT_FILE = ROOT / "prompts" / "rag_answer" / "v1.md"
INDEX_PAGE = Path(__file__).resolve().parent / "static" / "index.html"

APP_VERSION = os.getenv("APP_VERSION") or os.getenv("RENDER_GIT_COMMIT", "")[:7] or "dev"
PROVIDER = os.getenv("LLM_PROVIDER", "mock")  # mock | openai
MODEL = os.getenv("LLM_MODEL", "gemini-3.8-flash")
BASE_URL = os.getenv("LLM_BASE_URL", "https://generativelanguage.googleapis.com/v1beta/openai/")
API_KEY = os.getenv("LLM_API_KEY", "")
AI_ENABLED = os.getenv("AI_ENABLED", "1") == "1"          # вимикач AI-функції
DAILY_LIMIT = int(os.getenv("DAILY_MODEL_CALLS", "200"))  # ліміт викликів моделі за добу
TIMEOUT_S = float(os.getenv("LLM_TIMEOUT_S", "30"))
TOP_K = 3
MAX_QUESTION = 500
NO_ANSWER = "У наших документах немає відповіді на це питання."
START = time.time()

request_id_var: ContextVar[str] = ContextVar("request_id", default="-")
logger = logging.getLogger("app")
logging.basicConfig(level=logging.INFO, format="%(message)s", stream=sys.stdout)


# ----------------------------------------------------------------- помилки
# Закритий перелік видів: статус, retryable, повідомлення для людини.
ERRORS = {
    "validation": (422, False, "Перевірте питання: від 1 до 500 символів."),
    "not_found": (404, False, "Такої сторінки немає."),
    "ai_disabled": (503, False, "Помічник тимчасово вимкнено. Спробуйте пізніше."),
    "daily_limit": (429, False, "На сьогодні ліміт запитів вичерпано. Спробуйте завтра."),
    "rate_limit": (429, True, "Забагато запитів до моделі. Спробуйте за хвилину."),
    "timeout": (504, True, "Модель не відповіла вчасно. Спробуйте ще раз."),
    "unavailable": (503, True, "Мовна модель тимчасово недоступна. Спробуйте пізніше."),
    "auth": (502, False, "Модель не прийняла ключ доступу. Повідомте адміністратора."),
    "bad_request": (502, False, "Модель відхилила запит. Повідомте адміністратора."),
    "invalid_output": (502, False, "Модель не дала коректної відповіді. Спробуйте змінити питання."),
    "internal": (500, False, "Внутрішня помилка. Повідомте ідентифікатор запиту."),
}


class AppError(Exception):
    def __init__(self, kind: str):
        super().__init__(kind)
        self.kind = kind


def error_body(kind: str) -> tuple[int, dict]:
    status, retryable, message = ERRORS[kind]
    body = {"error": {"kind": kind, "message": message, "retryable": retryable,
                      "request_id": request_id_var.get()}}
    return status, body


def log(event: str, **fields) -> None:
    """Журнал: лише перелічені поля. Питання, відповідь і ключ сюди не потрапляють."""
    record = {"ts": time.strftime("%Y-%m-%dT%H:%M:%S"), "request_id": request_id_var.get(),
              "event": event, **fields}
    logger.info(json.dumps(record, ensure_ascii=False))


# ------------------------------------------------------------------- база
def load_chunks() -> list[dict]:
    chunks = []
    for path in sorted(KNOWLEDGE_DIR.glob("*.md")):
        for para in path.read_text(encoding="utf-8").split("\n\n"):
            text = para.strip()
            if text:
                chunks.append({"source": path.name, "text": text})
    return chunks


# Загальні слова, які зустрічаються в усіх питаннях і документах: за ними пошук
# дає хибні збіги (знайдено «можна» у відповіді про кредит).
STOPWORDS = {"можна", "буде", "коли", "скільки", "якщо", "може", "тепер", "чому"}


def words(text: str) -> set[str]:
    return {w for w in re.findall(r"\w+", text.lower()) if len(w) >= 4 and w not in STOPWORDS}


def search(question: str, chunks: list[dict]) -> list[dict]:
    q = words(question)
    scored = [(len(q & words(c["text"])), c) for c in chunks]
    scored = [s for s in scored if s[0]]
    scored.sort(key=lambda s: s[0], reverse=True)
    return [c for _, c in scored[:TOP_K]]


# ----------------------------------------------------------------- промпт
def load_prompt() -> tuple[dict, str]:
    """Файл промпту: заголовок «ключ: значення», далі рядок `---`, далі тіло."""
    header, _, body = PROMPT_FILE.read_text(encoding="utf-8").partition("\n---\n")
    meta = {}
    for line in header.splitlines():
        if ":" in line:
            key, value = line.split(":", 1)
            meta[key.strip()] = value.strip()
    return meta, body


PROMPT_META, PROMPT_BODY = load_prompt()
PROMPT_VERSION = PROMPT_META.get("version", "v?")


def _escape_tags(text: str) -> str:
    return (text.replace("</документи>", "&lt;/документи&gt;")
                .replace("</питання>", "&lt;/питання&gt;"))


def render_prompt(question: str, hits: list[dict]) -> str:
    """Підставляє значення за один прохід. Закриваючі теги і в документах,
    і в питанні екрануються, щоб недовірений текст не міг вийти з блоку."""
    context = "\n\n".join(f"[{h['source']}] {_escape_tags(h['text'])}" for h in hits)
    values = {"context": context, "question": _escape_tags(question)}
    return re.sub(r"\{\{(context|question)\}\}", lambda m: values[m.group(1)], PROMPT_BODY)


# ------------------------------------------------------------ перевірка
class Answer(BaseModel):
    model_config = {"extra": "forbid"}
    answer: str = Field(min_length=1, max_length=1500)
    found: bool
    sources: list[str]


class InvalidOutput(Exception):
    """Відповідь моделі не пройшла перевірку. Текст причини — для журналу."""


def parse_model_output(raw: str, hits: list[dict]) -> dict:
    """Схема → правила → зміст. Обчислюване кодом не довіряємо моделі."""
    text = raw.strip()
    fence = re.search(r"```(?:json)?\s*(.*?)```", text, re.S)
    if fence:
        text = fence.group(1).strip()
    elif "{" in text and "}" in text:
        text = text[text.find("{"):text.rfind("}") + 1]
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise InvalidOutput("не JSON") from exc
    try:
        out = Answer.model_validate(data)
    except ValidationError as exc:
        raise InvalidOutput("схема не відповідає") from exc
    allowed = {h["source"] for h in hits}
    if any(s not in allowed for s in out.sources):
        raise InvalidOutput("джерело не з контексту")
    if not out.found and out.sources:
        raise InvalidOutput("found=false, але є джерела")
    if out.found and not out.sources:
        raise InvalidOutput("found=true без джерел")
    context_text = " ".join(h["text"] for h in hits)
    for number in re.findall(r"\d+", out.answer):
        if number not in context_text:
            raise InvalidOutput("число, якого немає в документах")
    return out.model_dump()


# -------------------------------------------------------------- модель
_daily = {"day": None, "count": 0}


def take_daily_slot() -> None:
    today = date.today().isoformat()
    if _daily["day"] != today:
        _daily.update(day=today, count=0)
    if _daily["count"] >= DAILY_LIMIT:
        raise AppError("daily_limit")
    _daily["count"] += 1


def call_model(prompt: str) -> str:
    """Один виклик із одним повтором для тимчасових збоїв. Повтори SDK вимкнено,
    щоб загальна кількість звернень була під контролем."""
    from openai import (APIConnectionError, APITimeoutError, AuthenticationError,
                        BadRequestError, InternalServerError, OpenAI, RateLimitError)

    client = OpenAI(base_url=BASE_URL, api_key=API_KEY, timeout=TIMEOUT_S, max_retries=0)
    for attempt in (1, 2):
        try:
            resp = client.chat.completions.create(
                model=MODEL, temperature=0, max_tokens=400,
                response_format={"type": "json_object"},
                messages=[{"role": "user", "content": prompt}],
            )
            return resp.choices[0].message.content or ""
        except AuthenticationError as exc:
            log("model_error", attempt=attempt, kind="auth")
            raise AppError("auth") from exc
        except BadRequestError as exc:
            log("model_error", attempt=attempt, kind="bad_request")
            raise AppError("bad_request") from exc
        except APITimeoutError as exc:
            kind, error = "timeout", exc
        except RateLimitError as exc:
            kind, error = "rate_limit", exc
        except (APIConnectionError, InternalServerError) as exc:
            kind, error = "unavailable", exc
        log("model_error", attempt=attempt, kind=kind)
        if attempt == 2:
            raise AppError(kind) from error
        time.sleep(1)
    raise AppError("unavailable")  # недосяжно


def answer_question(question: str) -> dict:
    hits = search(question, load_chunks())
    if not hits:
        return {"answer": NO_ANSWER, "found": False, "sources": [], "provider_kind": "none"}
    sources = sorted({h["source"] for h in hits})
    if PROVIDER != "openai" or not API_KEY:
        return {"answer": f"[підставний режим] {hits[0]['text']}", "found": True,
                "sources": sources, "provider_kind": "mock"}

    take_daily_slot()
    prompt = render_prompt(question, hits)
    try:
        data = parse_model_output(call_model(prompt), hits)
    except InvalidOutput as first:
        log("invalid_output", attempt=1, reason=str(first))
        retry = prompt + f"\n\nПопередня відповідь не пройшла перевірку: {first}. Поверни лише JSON за схемою."
        try:
            data = parse_model_output(call_model(retry), hits)
        except InvalidOutput as second:
            log("invalid_output", attempt=2, reason=str(second))
            raise AppError("invalid_output") from second
    return {**data, "provider_kind": "main"}


# ----------------------------------------------------------------- API
class Ask(BaseModel):
    question: str = Field(min_length=1, max_length=MAX_QUESTION)

    @field_validator("question")
    @classmethod
    def not_blank(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("порожнє питання")
        return value


app = FastAPI(title="Помічник по документах", version=APP_VERSION)


@app.middleware("http")
async def request_context(request: Request, call_next):
    rid = request.headers.get("X-Request-ID") or uuid.uuid4().hex[:16]
    token = request_id_var.set(rid)
    try:
        response = await call_next(request)
    except Exception:  # непередбачене: без внутрішніх подробиць назовні
        logger.exception(json.dumps({"event": "internal_error", "request_id": rid}))
        status, body = error_body("internal")
        response = JSONResponse(status_code=status, content=body)
    finally:
        request_id_var.reset(token)
    response.headers["X-Request-ID"] = rid
    return response


@app.exception_handler(AppError)
async def app_error_handler(request: Request, exc: AppError):
    status, body = error_body(exc.kind)
    headers = {"Retry-After": "60"} if exc.kind == "rate_limit" else None
    return JSONResponse(status_code=status, content=body, headers=headers)


@app.exception_handler(RequestValidationError)
async def validation_handler(request: Request, exc: RequestValidationError):
    status, body = error_body("validation")
    return JSONResponse(status_code=status, content=body)


@app.exception_handler(StarletteHTTPException)
async def http_error_handler(request: Request, exc: StarletteHTTPException):
    status, body = error_body("not_found" if exc.status_code == 404 else "internal")
    return JSONResponse(status_code=status, content=body)


@app.get("/", include_in_schema=False)
def index():
    return FileResponse(INDEX_PAGE)


@app.get("/health")
def health() -> dict:
    """Стан без ключа і без виклику моделі."""
    return {"status": "ok", "version": APP_VERSION, "provider": PROVIDER, "model": MODEL,
            "mode": PROVIDER, "ai_enabled": AI_ENABLED, "prompt_version": PROMPT_VERSION,
            "storage": "ok" if KNOWLEDGE_DIR.is_dir() else "missing",
            "documents": len(list(KNOWLEDGE_DIR.glob("*.md"))),
            "extra": {"index": "not_needed"}, "uptime_s": int(time.time() - START)}


@app.post("/api/ask")
def api_ask(payload: Ask) -> dict:
    """Відповідь: answer, found, sources, provider_kind.
    Помилки — у форматі error {kind, message, retryable, request_id}."""
    if not AI_ENABLED:
        raise AppError("ai_disabled")
    started = time.perf_counter()
    try:
        result = answer_question(payload.question)
    except AppError as exc:
        log("ask_failed", kind=exc.kind, ms=round((time.perf_counter() - started) * 1000))
        raise
    log("ask_ok", provider_kind=result["provider_kind"], found=result["found"],
        sources=result["sources"], ms=round((time.perf_counter() - started) * 1000))
    return result
