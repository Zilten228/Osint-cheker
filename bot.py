# language: Python, file: bot.py, runtime: 3.11
import os
import csv
import asyncio
import logging
import httpx
import phonenumbers
from phonenumbers import carrier, geocoder
from aiohttp import web
from aiogram import Bot, Dispatcher, F
from aiogram.filters import Command
from aiogram.types import Message

from sqlalchemy import String, Text, select, func
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

logging.basicConfig(level=logging.INFO)
log = logging.getLogger("osint")

BOT_TOKEN = os.environ["BOT_TOKEN"]
BASE = f"https://api.telegram.org/bot{BOT_TOKEN}"

bot = Bot(token=BOT_TOKEN)
dp = Dispatcher()

DB_URL = "sqlite+aiosqlite:///leaks.db"
engine = create_async_engine(DB_URL, echo=False)
SessionLocal = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

# Пробуем найти файл в разных местах (на случай, если Render не видит папку)
POSSIBLE_PATHS = ["data/leaks.csv", "leaks.csv"]

class Base(DeclarativeBase):
    pass

class Leak(Base):
    __tablename__ = "leaks"
    id: Mapped[int] = mapped_column(primary_key=True)
    phone: Mapped[str | None] = mapped_column(String(20), index=True, nullable=True)
    full_name: Mapped[str | None] = mapped_column(String(256), index=True, nullable=True)
    address: Mapped[str | None] = mapped_column(Text, nullable=True)
    email: Mapped[str | None] = mapped_column(String(128), index=True, nullable=True)
    extra: Mapped[str | None] = mapped_column(Text, nullable=True)
    source: Mapped[str | None] = mapped_column(String(64), nullable=True)

def normalize_phone(raw: str) -> str | None:
    if not raw: return None
    raw = raw.strip().replace(" ", "").replace("-", "").replace("(", "").replace(")", "")
    try:
        num = phonenumbers.parse(raw, "RU")
        if phonenumbers.is_valid_number(num):
            return phonenumbers.format_number(num, phonenumbers.PhoneNumberFormat.E164)
    except phonenumbers.NumberParseException:
        pass
    digits = "".join(ch for ch in raw if ch.isdigit())
    if len(digits) == 11 and digits.startswith("8"): return "+7" + digits[1:]
    if len(digits) == 11 and digits.startswith("7"): return "+" + digits
    if len(digits) == 10: return "+7" + digits
    return None

async def import_csv() -> int:
    csv_path = None
    for p in POSSIBLE_PATHS:
        if os.path.exists(p):
            csv_path = p
            break
            
    if not csv_path:
        log.error("Файл leaks.csv НЕ НАЙДЕН! Проверь папку data/ в репозитории.")
        return 0

    log.info(f"Читаю файл: {csv_path}")
    inserted = 0
    async with SessionLocal() as session:
        with open(csv_path, "r", encoding="utf-8-sig", errors="ignore") as f:
            reader = csv.DictReader(f)
            for row in reader:
                norm = {k.strip().lower(): (v.strip() if v else "") for k, v in row.items() if k}
                phone = normalize_phone(norm.get("phone", ""))
                full_name = norm.get("full_name") or norm.get("fio") or norm.get("name")
                address = norm.get("address") or norm.get("adres")
                email = norm.get("email")
                extra = norm.get("extra") or norm.get("passport")
                source = norm.get("source") or "csv"

                if not (phone or full_name or email): continue

                exists = await session.execute(select(Leak).where(Leak.phone == phone, Leak.full_name == full_name))
                if exists.first(): continue

                session.add(Leak(phone=phone, full_name=full_name, address=address, email=email, extra=extra, source=source))
                inserted += 1
                if inserted % 500 == 0: await session.commit()
        await session.commit()
    log.info("Импорт завершен, всего строк: %d", inserted)
    return inserted

async def init_db():
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    await import_csv()
    async with SessionLocal() as s:
        total = (await s.execute(select(func.count()).select_from(Leak))).scalar_one()
    log.info("В базе сейчас: %d записей", total)

async def handle(request):
    return web.Response(text="Bot is running")

async def start_web_server():
    app = web.Application()
    app.router.add_get("/", handle)
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "0.0.0.0", int(os.environ.get("PORT", 8080)))
    await site.start()

async def lookup_phone(raw: str) -> str:
    e164 = normalize_phone(raw)
    if not e164:
        return "❌ Невалидный номер. Укажи в формате +7XXXXXXXXXX"
    try:
        num = phonenumbers.parse(e164, None)
        op = carrier.name_for_number(num, "ru") or "Неизвестно"
        reg = geocoder.description_for_number(num, "ru") or "Неизвестно"
    except Exception:
        op, reg = "Неизвестно", "Неизвестно"

    async with SessionLocal() as session:
        result = await session.execute(select(Leak).where(Leak.phone == e164).limit(10))
        records = result.scalars().all()

    text = "🕵️ <b>ДОСЬЕ ПО НОМЕРУ</b>\n"
    text += f"📱 Номер: <code>{e164}</code>\n📡 Оператор: {op}\n🌍 Регион: {reg}\n\n"
    if not records:
        text += "❌ В базе совпадений нет.\n<i>Залей больше CSV в data/leaks.csv и перезапусти.</i>"
        return text
    text += f"🔥 <b>Найдено записей: {len(records)}</b>\n"
    for r in records:
        text += "—" * 15 + "\n"
        if r.full_name: text += f"👤 ФИО: {r.full_name}\n"
        if r.address:   text += f"🏠 Адрес: {r.address}\n"
        if r.email:     text += f"📧 Email: {r.email}\n"
        if r.extra:     text += f"📄 Доп: {r.extra}\n"
        if r.source:    text += f"🗂 Источник: {r.source}\n"
    return text

async def lookup_name(query: str) -> str:
    async with SessionLocal() as session:
        result = await session.execute(select(Leak).where(Leak.full_name.ilike(f"%{query}%")).limit(15))
        records = result.scalars().all()
    if not records:
        return f"❌ По запросу «{query}» ничего не найдено."
    text = f"🕵️ <b>ПОИСК ПО ФИО: {query}</b>\nНайдено: {len(records)}\n\n"
    for r in records:
        text += "—" * 15 + "\n"
        if r.full_name: text += f"👤 {r.full_name}\n"
        if r.phone:     text += f"📱 {r.phone}\n"
        if r.address:   text += f"🏠 {r.address}\n"
        if r.email:     text += f"📧 {r.email}\n"
    return text

@dp.message(Command("start"))
async def cmd_start(m: Message):
    async with SessionLocal() as s:
        total = (await s.execute(select(func.count()).select_from(Leak))).scalar_one()
    await m.answer(
        "👋 <b>OSINT-бот готов.</b>\n\n"
        f"📊 В базе: <b>{total}</b> записей\n\n"
        "• Отправь <code>+7XXXXXXXXXX</code> — досье по номеру\n"
        "• Отправь ФИО — поиск по имени\n"
        "• /stats — статистика базы",
        parse_mode="HTML"
    )

@dp.message(Command("stats"))
async def cmd_stats(m: Message):
    async with SessionLocal() as s:
        total = (await s.execute(select(func.count()).select_from(Leak))).scalar_one()
    await m.answer(f"📊 Всего записей в базе: {total}", parse_mode="HTML")

@dp.message(F.text)
async def on_text(m: Message):
    text = m.text.strip()
    if not text: return
    if text.startswith("+") or text.replace("+", "").replace(" ", "").isdigit():
        await m.answer("⏳ Пробиваю номер...", parse_mode="HTML")
        await m.answer(await lookup_phone(text), parse_mode="HTML")
        return
    if len(text) >= 3 and any(ch.isalpha() for ch in text):
        await m.answer("⏳ Ищу по ФИО...", parse_mode="HTML")
        await m.answer(await lookup_name(text), parse_mode="HTML")
        return
    await m.answer("Не понял запрос. Отправь номер или ФИО.", parse_mode="HTML")

async def main():
    await init_db()
    await start_web_server()
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())
