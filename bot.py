# language: Python, file: bot.py, runtime: 3.11
import os
import asyncio
import httpx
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

async def check(username: str) -> str:
    async with httpx.AsyncClient(timeout=10) as c:
        r = await c.get(f"{BASE}/getChat", params={"chat_id": f"@{username}"})
        d = r.json()
    if d.get("ok"):
        return f"✅ @{username} жив: {d['result'].get('title')}"
    return f"❌ @{username}: {d.get('description')}"

@dp.message(Command("start"))
async def start(m: Message):
    await m.answer("Пришли юзернейм бота — проверю живость.")

@dp.message(F.text)
async def on_text(m: Message):
    u = m.text.strip().lstrip("@")
    await m.answer(await check(u))

async def main():
    # Запускаем фейковый сервер
    await start_web_server()
    # Запускаем бота
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())
