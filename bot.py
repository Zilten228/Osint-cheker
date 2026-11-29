# language: Python, file: bot.py, runtime: 3.11
import os
import httpx
from aiogram import Bot, Dispatcher, F
from aiogram.filters import Command
from aiogram.types import Message

BOT_TOKEN = os.environ["BOT_TOKEN"]
BASE = f"https://api.telegram.org/bot{BOT_TOKEN}"

bot = Bot(token=BOT_TOKEN)
dp = Dispatcher()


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


if __name__ == "__main__":
    import asyncio
    asyncio.run(dp.start_polling(bot))
