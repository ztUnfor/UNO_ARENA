import asyncio
from aiogram import Bot, Dispatcher
from aiogram.filters import CommandStart, Command
from aiogram.types import Message, InlineKeyboardMarkup, InlineKeyboardButton, WebAppInfo
from config import BOT_TOKEN, WEBAPP_URL, BOT_USERNAME

dp = Dispatcher()

@dp.message(CommandStart())
async def start(message: Message):
    name = message.from_user.first_name or "Player"
    rows = []
    if WEBAPP_URL.startswith("https://"):
        rows.append([InlineKeyboardButton(text="🎴 UNO ARENA'ni ochish",
                                          web_app=WebAppInfo(url=WEBAPP_URL))])
    else:
        rows.append([InlineKeyboardButton(text="🌐 Loyiha manzili sozlanmagan", callback_data="not_ready")])
    keyboard = InlineKeyboardMarkup(inline_keyboard=rows)
    await message.answer(
        f"🎴 UNO ARENA\\n\\nSalom, {name}!\\nDo‘stlaring bilan 2–6 kishilik UNO o‘yiniga qo‘shil.",
        reply_markup=keyboard
    )

@dp.message(Command("help"))
async def help_cmd(message: Message):
    await message.answer("UNO ARENA — Mini App orqali o‘ynaladigan karta o‘yini. /start buyrug‘i bilan menyuni oching.")

async def main():
    if not BOT_TOKEN:
        raise RuntimeError("BOT_TOKEN .env faylida kiritilmagan.")
    bot = Bot(BOT_TOKEN)
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())
