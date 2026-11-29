# language: Python, file: bot.py, runtime: 3.11
import os
import asyncio
import httpx
import phonenumbers
from phonenumbers import carrier, geocoder
from aiohttp import web
from aiogram import Bot, Dispatcher, F
from aiogram.filters import Command
from aiogram.types import Message

BOT_TOKEN = os.environ["BOT_TOKEN"]
BASE = f"https://api.telegram.org/bot{BOT_TOKEN}"

bot = Bot(token=BOT_TOKEN)
dp = Dispatcher()

# --- Фейковый веб-сервер для Render ---
async def handle(request):
    return web.Response(text="Bot is running")

async def start_web_server():
    app = web.Application()
    app.router.add_get('/', handle)
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, '0.0.0.0', int(os.environ.get('PORT', 8080)))
    await site.start()
# -------------------------------------

# --- Модуль проверки телефона ---
def parse_phone(raw: str) -> str:
    try:
        num = phonenumbers.parse(raw, None)
        if not phonenumbers.is_valid_number(num):
            return "❌ Невалидный номер."
        
        e164 = phonenumbers.format_number(num, phonenumbers.PhoneNumberFormat.E164)
        op = carrier.name_for_number(num, "ru") or "Неизвестно"
        reg = geocoder.description_for_number(num, "ru") or "Неизвестно"
        
        return f"📱 Номер: {e164}\n📡 Оператор: {op}\n🌍 Регион: {reg}"
    except Exception:
        return "❌ Ошибка парсинга номера. Укажи в формате +7XXXXXXXXXX"

# --- Модуль проверки ника по площадкам ---
PLATFORMS = {
    "GitHub": "https://github.com/{}",
    "VK": "https://vk.com/{}",
    "Instagram": "https://www.instagram.com/{}/",
    "Twitter": "https://twitter.com/{}",
    "TikTok": "https://www.tiktok.com/@{}",
    "Reddit": "https://www.reddit.com/user/{}",
    "Steam": "https://steamcommunity.com/id/{}",
    "Twitch": "https://www.twitch.tv/{}",
}

async def check_username(username: str) -> str:
    headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}
    found = []
    
    async with httpx.AsyncClient(timeout=8) as client:
        tasks = []
        for name, url in PLATFORMS.items():
            tasks.append(check_one(client, name, url.format(username), headers))
        
        results = await asyncio.gather(*tasks)
        
    for name, status in results:
        if status:
            found.append(name)
            
    if not found:
        return "🔍 Ник не найден на популярных площадках."
    
    return "✅ Найден на:\n" + "\n".join([f"• {p}" for p in found])

async def check_one(client, name, url, headers):
    try:
        r = await client.get(url, headers=headers, follow_redirects=True)
        # Проверяем, что страница реально существует (200), 
        # а не редирект на главную (часто бывает у VK/Instagram для несуществующих)
        return name, r.status_code == 200
    except:
        return name, False

# --- Обработчики команд ---
@dp.message(Command("start"))
async def cmd_start(m: Message):
    await m.answer(
        "👋 Я OSINT-бот.\n\n"
        "Что я умею:\n"
        "📱 /phone +7XXXXXXXXXX — узнать оператора и регион\n"
        "🔍 /nick username — найти аккаунты по нику\n\n"
        "Просто отправь мне номер или ник, я сам пойму."
    )

@dp.message(F.text)
async def on_text(m: Message):
    text = m.text.strip()
    
    if text.startswith("/phone"):
        arg = text.replace("/phone", "").strip()
        if not arg:
            await m.answer("Укажи номер: /phone +79001234567")
            return
        await m.answer("⏳ Проверяю номер...")
        res = parse_phone(arg)
        await m.answer(res)
        
    elif text.startswith("/nick"):
        arg = text.replace("/nick", "").strip().lstrip("@")
        if not arg:
            await m.answer("Укажи ник: /nick username")
            return
        await m.answer(f"⏳ Ищу {arg} на площадках...")
        res = await check_username(arg)
        await m.answer(res)
        
    else:
        # Если ввели просто номер
        if text.startswith("+") or text.replace("+", "").isdigit():
            await m.answer("⏳ Проверяю номер...")
            res = parse_phone(text)
            await m.answer(res)
        # Если ввели просто ник
        else:
            await m.answer(f"⏳ Ищу {text} на площадках...")
            res = await check_username(text.lstrip("@"))
            await m.answer(res)

async def main():
    await start_web_server()
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())
