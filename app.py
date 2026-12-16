"""Telegram webhook and database-backed catalog conversations."""

import os
from decimal import Decimal
from hmac import compare_digest
from typing import Annotated

from fastapi import FastAPI, Header, HTTPException
from psycopg import connect, errors
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from pydantic import BaseModel, Field

app = FastAPI(title="CloudGPU Telegram Bot", docs_url=None, redoc_url=None, openapi_url=None)

ADD_MODEL = "➕ ثبت مدل GPU"
ADD_PLAN = "📦 ثبت پلن"
MODELS = "🎮 مدل‌های GPU"
PLANS = "📋 همهٔ پلن‌ها"
FILTER = "🔎 پلن‌های یک مدل"
CANCEL = "❌ لغو"
MENU = "☁️ مدیریت GPU و پلن‌ها\n\nاز دکمه‌های پایین یکی را انتخاب کن."
MENU_KEYS = [[ADD_MODEL, ADD_PLAN], [MODELS, PLANS], [FILTER]]


class TelegramUser(BaseModel):
    id: int


class TelegramChat(BaseModel):
    id: int
    type: str


class TelegramMessage(BaseModel):
    chat: TelegramChat
    sender: TelegramUser | None = Field(default=None, alias="from")
    text: str | None = None


class TelegramUpdate(BaseModel):
    update_id: int = Field(ge=0, lt=2**63)
    message: TelegramMessage | None = None


def fields(arguments, count):
    parts = [part.strip() for part in arguments.split("|")]
    if len(parts) != count or not all(parts):
        raise ValueError("برای ثبت مرحله‌به‌مرحله، دستور را بدون ورودی بفرست.")
    return parts


def name(value):
    if not value or len(value) > 60 or not value.isprintable():
        raise ValueError("نام باید حداکثر ۶۰ نویسهٔ قابل نمایش داشته باشد.")
    return value


def positive_int(value, maximum):
    if not value.isdecimal() or len(value) > 19 or not 1 <= int(value) <= maximum:
        raise ValueError("شناسهٔ مدل و تعداد vCPU باید عدد صحیح مثبت باشند.")
    return int(value)


def amount(value, integer_digits, decimal_digits, *, allow_zero=False):
    value = value.replace("٫", ".")
    whole, dot, fraction = value.partition(".")
    if not (whole.isdecimal() and len(whole) <= integer_digits
            and (not dot or fraction.isdecimal() and len(fraction) <= decimal_digits)):
        raise ValueError(f"عدد را با حداکثر {integer_digits} رقم صحیح و {decimal_digits} رقم اعشار وارد کن.")
    result = Decimal(value)
    if result == 0 and not allow_zero:
        raise ValueError("ظرفیت باید بیشتر از صفر باشد.")
    return result


def add_model(conn, vendor, model, vram):
    row = conn.execute(
        """INSERT INTO gpu_model (vendor, model_name, vram_gb)
           VALUES (%s, %s, %s) RETURNING model_id""",
        (name(vendor), name(model), amount(vram, 9, 3)),
    ).fetchone()
    return f"مدل {vendor} {model} ثبت شد. شناسهٔ مدل: {row['model_id']}"


def add_plan(conn, model, plan_name, cpu, ram, storage, rate):
    model_id = positive_int(model, 2**63 - 1)
    values = (model_id, name(plan_name), positive_int(cpu, 2**31 - 1),
              amount(ram, 9, 3), amount(storage, 9, 3), amount(rate, 14, 6, allow_zero=True))
    try:
        with conn.transaction():
            row = conn.execute(
                """INSERT INTO plan (model_id, plan_name, vcpu_count, ram_gb, storage_gb, hourly_rate)
                   VALUES (%s, %s, %s, %s, %s, %s) RETURNING plan_id""",
                values,
            ).fetchone()
    except errors.ForeignKeyViolation:
        return "این شناسهٔ مدل وجود ندارد. فهرست را با /models ببین."
    return f"پلن {plan_name} برای مدل {model_id} ثبت شد. شناسهٔ پلن: {row['plan_id']}"


def recent_models(conn):
    return conn.execute(
        """SELECT model_id, vendor, model_name, vram_gb FROM gpu_model
           ORDER BY model_id DESC LIMIT 10"""
    ).fetchall()


def display_number(value):
    return f"{value.normalize():,f}"


def list_models(conn):
    rows = recent_models(conn)
    if not rows:
        return "🎮 هنوز مدلی ثبت نشده است."
    entries = [
        f"🎮 {row['vendor'][:60]} {row['model_name'][:60]}\n"
        f"💾 {display_number(row['vram_gb'])} GB  ·  شناسه {row['model_id']}"
        for row in rows
    ]
    return "🎮 مدل‌های GPU\n\n" + "\n\n".join(entries)


def list_plans(conn, model_id=None):
    query = """SELECT p.plan_id, p.plan_name, p.hourly_rate, m.vendor, m.model_name, m.vram_gb
               FROM plan p JOIN gpu_model m USING (model_id)"""
    if model_id is not None:
        query += " WHERE p.model_id = %s"
    rows = conn.execute(
        query + " ORDER BY p.hourly_rate, p.plan_id LIMIT 10",
        () if model_id is None else (model_id,),
    ).fetchall()
    if not rows:
        return "📋 پلنی پیدا نشد."
    entries = [
        f"📦 {row['plan_name'][:60]}  ·  شناسه {row['plan_id']}\n"
        f"🎮 {row['vendor'][:60]} {row['model_name'][:60]}  ·  {display_number(row['vram_gb'])} GB\n"
        f"💰 {display_number(row['hourly_rate'])} ریال در ساعت"
        for row in rows
    ]
    return "📋 پلن‌ها به ترتیب نرخ ساعتی\n\n" + "\n\n".join(entries)


def catalog_reply(conn, update_id, command, arguments):
    try:
        if command in {"/add_model", "/add_plan"}:
            with conn.transaction():
                # Telegram can resend an update after a slow or interrupted response.
                conn.execute("SELECT pg_advisory_xact_lock(%s)", (update_id,))
                saved = conn.execute(
                    "SELECT reply FROM cloudgpu_meta.telegram_receipt WHERE update_id = %s", (update_id,)
                ).fetchone()
                if saved:
                    return saved["reply"]
                write = add_model if command == "/add_model" else add_plan
                reply = write(conn, *fields(arguments, 3 if command == "/add_model" else 6))
                conn.execute(
                    "INSERT INTO cloudgpu_meta.telegram_receipt (update_id, reply) VALUES (%s, %s)",
                    (update_id, reply),
                )
                return reply
        if command == "/models":
            return list_models(conn)
        if command == "/plans":
            return list_plans(conn)
        return list_plans(conn, positive_int(arguments, 2**63 - 1))
    except ValueError as exc:
        return str(exc)


MODEL_STEPS = (
    ("🏷️ نام سازنده را بفرست. مثلاً NVIDIA", name),
    ("🎮 نام مدل را بفرست. مثلاً RTX 4090", name),
    ("💾 حافظهٔ GPU را به گیگابایت بفرست. مثلاً 24", lambda value: amount(value, 9, 3)),
)
PLAN_STEPS = (
    ("🎮 یک مدل GPU انتخاب کن یا شناسه‌اش را بفرست.", None),
    ("🏷️ نام پلن را بفرست. مثلاً Starter", name),
    ("⚙️ تعداد vCPU را بفرست. مثلاً 4", lambda value: positive_int(value, 2**31 - 1)),
    ("🧠 رم را به گیگابایت بفرست. مثلاً 16", lambda value: amount(value, 9, 3)),
    ("💽 فضای دیسک را به گیگابایت بفرست. مثلاً 80", lambda value: amount(value, 9, 3)),
    ("💰 نرخ هر ساعت را به ریال بفرست. مثلاً 120000", lambda value: amount(value, 14, 6, allow_zero=True)),
)
STEPS = {"model": MODEL_STEPS, "plan": PLAN_STEPS, "filter": PLAN_STEPS[:1]}
FLOW_LABELS = {"model": ADD_MODEL, "plan": ADD_PLAN, "filter": FILTER}
FLOW_INPUTS = {ADD_MODEL: "model", ADD_PLAN: "plan", FILTER: "filter",
               "/add_model": "model", "/add_plan": "plan", "/plans_by_model": "filter"}


def keyboard(rows):
    return {"keyboard": [[{"text": text} for text in row] for row in rows],
            "resize_keyboard": True, "is_persistent": True}


def prompt(conn, flow, index):
    steps = STEPS[flow]
    instructions = f"{FLOW_LABELS[flow]}  ·  {index + 1}/{len(steps)}\n\n{steps[index][0]}"
    choices = []
    if steps[index][1] is None:
        choices = [
            [f"🎮 {row['model_id']} · {row['vendor'][:30]} {row['model_name'][:35]}"]
            for row in recent_models(conn)
        ]
    return instructions, keyboard([*choices, [CANCEL]])


def save_draft(conn, user_id, flow, answers):
    conn.execute(
        """INSERT INTO cloudgpu_meta.telegram_draft (user_id, flow, answers) VALUES (%s, %s, %s)
           ON CONFLICT (user_id) DO UPDATE SET flow = EXCLUDED.flow, answers = EXCLUDED.answers""",
        (user_id, flow, Jsonb(answers)),
    )


def clear_draft(conn, user_id):
    conn.execute("DELETE FROM cloudgpu_meta.telegram_draft WHERE user_id = %s", (user_id,))


def next_reply(conn, user_id, text):
    menu = keyboard(MENU_KEYS)
    if text in {"/start", "/help", "/cancel", CANCEL, MODELS, PLANS, "/models", "/plans"}:
        clear_draft(conn, user_id)
        if text in {MODELS, "/models"}:
            return list_models(conn), menu
        if text in {PLANS, "/plans"}:
            return list_plans(conn), menu
        if text in {"/cancel", CANCEL}:
            return "↩️ عملیات لغو شد. از منو دوباره انتخاب کن.", menu
        return MENU, menu

    flow = FLOW_INPUTS.get(text)
    if flow:
        if flow != "model" and not recent_models(conn):
            clear_draft(conn, user_id)
            return "🎮 اول یک مدل GPU ثبت کن.", menu
        save_draft(conn, user_id, flow, [])
        return prompt(conn, flow, 0)

    draft = conn.execute(
        "SELECT flow, answers FROM cloudgpu_meta.telegram_draft WHERE user_id = %s", (user_id,)
    ).fetchone()
    if not draft:
        return MENU, menu
    flow, answers = draft["flow"], draft["answers"]
    validate = STEPS[flow][len(answers)][1]
    try:
        if validate is None:
            model_text = text.removeprefix("🎮 ").split(" · ", 1)[0].strip()
            model_id = positive_int(model_text, 2**63 - 1)
            if not conn.execute("SELECT 1 FROM gpu_model WHERE model_id = %s", (model_id,)).fetchone():
                raise ValueError("این مدل پیدا نشد. یک مدل از فهرست انتخاب کن.")
            text = str(model_id)
        else:
            validate(text)
    except ValueError as exc:
        message, markup = prompt(conn, flow, len(answers))
        return f"⚠️ {exc}\n\n{message}", markup

    answers.append(text)
    if len(answers) < len(STEPS[flow]):
        save_draft(conn, user_id, flow, answers)
        return prompt(conn, flow, len(answers))

    clear_draft(conn, user_id)
    if flow == "filter":
        return list_plans(conn, model_id), menu
    if flow == "model":
        return "✅ " + add_model(conn, *answers), menu
    reply = add_plan(conn, *answers)
    return ("✅ " if "ثبت شد" in reply else "⚠️ ") + reply, menu


def guided_reply(conn, update_id, user_id, text):
    with conn.transaction():
        # Persistent keyboards and drafts must advance only once per Telegram update.
        conn.execute("SELECT pg_advisory_xact_lock(hashtextextended('telegram-user:' || %s::text, 0))", (user_id,))
        saved = conn.execute(
            "SELECT reply, reply_markup FROM cloudgpu_meta.telegram_receipt WHERE update_id = %s",
            (update_id,),
        ).fetchone()
        if saved:
            return saved["reply"], saved["reply_markup"]
        reply, markup = next_reply(conn, user_id, text)
        conn.execute(
            "INSERT INTO cloudgpu_meta.telegram_receipt (update_id, reply, reply_markup) VALUES (%s, %s, %s)",
            (update_id, reply, Jsonb(markup)),
        )
        return reply, markup


@app.get("/")
def health():
    return {"service": "cloudgpu-telegram", "status": "ok"}


@app.post("/telegram/webhook")
def webhook(
    update: TelegramUpdate,
    secret_header: Annotated[str | None, Header(alias="X-Telegram-Bot-Api-Secret-Token")] = None,
):
    secret = os.environ.get("TELEGRAM_WEBHOOK_SECRET")
    if not secret or not compare_digest((secret_header or "").encode(), secret.encode()):
        raise HTTPException(status_code=403, detail="Invalid webhook secret")
    message = update.message
    if not message or not message.text or not message.sender or message.chat.type != "private":
        return {"ok": True}
    allowed = os.environ.get("TELEGRAM_ALLOWED_USER_IDS", "").split(",")
    if str(message.sender.id) not in {user_id.strip() for user_id in allowed}:
        return {"ok": True}

    text = message.text.strip()
    parts = text.split(maxsplit=1)
    command = parts[0].split("@", 1)[0].lower() if parts else ""
    arguments = parts[1] if len(parts) == 2 else ""
    database_url = os.environ.get("DATABASE_URL")
    if not database_url:
        if command in {"/start", "/help"}:
            return {"method": "sendMessage", "chat_id": message.chat.id,
                    "text": MENU, "reply_markup": keyboard(MENU_KEYS)}
        raise HTTPException(status_code=503, detail="Database connection is missing")
    with connect(database_url, autocommit=True, row_factory=dict_row, connect_timeout=10) as conn:
        if arguments and command in FLOW_INPUTS:
            reply = catalog_reply(conn, update.update_id, command, arguments)
            markup = keyboard(MENU_KEYS)
        else:
            reply, markup = guided_reply(
                conn, update.update_id, message.sender.id, command if command.startswith("/") else text
            )
    return {"method": "sendMessage", "chat_id": message.chat.id, "text": reply, "reply_markup": markup}
