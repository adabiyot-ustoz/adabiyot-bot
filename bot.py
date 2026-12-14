import asyncio, json, os
from pathlib import Path
from aiohttp import web
from aiogram import Bot, Dispatcher, F
from aiogram.filters import CommandStart
from aiogram.types import (CallbackQuery, InlineKeyboardButton,
                           InlineKeyboardMarkup, Message, WebAppInfo)

TOKEN = os.environ["BOT_TOKEN"]
WEB = Path(__file__).parent
# Render manzilni o'zi beradi (RENDER_EXTERNAL_URL). Boshqa joyda WEBAPP_URL ni qo'ying.
URL = (os.environ.get("WEBAPP_URL") or os.environ["RENDER_EXTERNAL_URL"]).rstrip("/")
INDEX = Path(__file__).parent / "topics.json"
NAMES = {"adabiyot": "📘 Adabiyot", "onatili": "📙 Ona tili"}
COLORS = ["🟦", "🟧", "🟪", "🟩"]
PAGE = 8

dp = Dispatcher()


def topics():
    return json.loads(INDEX.read_text(encoding="utf-8"))


def home_kb():
    rows = [[InlineKeyboardButton(text=n, callback_data=f"s:{k}") for k, n in NAMES.items()],
            [InlineKeyboardButton(text="🌐 Ilovani ochish", web_app=WebAppInfo(url=URL + "/"))]]
    return InlineKeyboardMarkup(inline_keyboard=rows)


def list_kb(s, page):
    items = topics().get(s, [])
    chunk = items[page * PAGE:(page + 1) * PAGE]
    rows = []
    for n, t in enumerate(chunk):
        if t.get("ready") is False:
            btn = InlineKeyboardButton(text=f"⏳ {t['title']}", callback_data="soon")
        else:
            btn = InlineKeyboardButton(
                text=f"{COLORS[(page * PAGE + n) % 4]} {t['title']}",
                web_app=WebAppInfo(url=f"{URL}/?s={s}&t={t['id']}"))
        rows.append([btn])
    nav = [InlineKeyboardButton(text="⬅️ Orqaga", callback_data=f"p:{s}:{page - 1}" if page else "home")]
    if (page + 1) * PAGE < len(items):
        nav.append(InlineKeyboardButton(text="Keyingi ➡️", callback_data=f"p:{s}:{page + 1}"))
    return InlineKeyboardMarkup(inline_keyboard=rows + [nav])


@dp.message(CommandStart())
async def start(m: Message):
    await m.answer("Assalomu alaykum! Men 9-sinf adabiyot va ona tili botiman.\n\nQaysi darslik bilan ishlaymiz?",
                   reply_markup=home_kb())


@dp.callback_query(F.data == "home")
async def home(c: CallbackQuery):
    await c.message.edit_text("Qaysi darslik bilan ishlaymiz?", reply_markup=home_kb())


@dp.callback_query(F.data.startswith("s:"))
async def subject(c: CallbackQuery):
    s = c.data.split(":")[1]
    await show(c, s, 0)


@dp.callback_query(F.data.startswith("p:"))
async def paging(c: CallbackQuery):
    _, s, p = c.data.split(":")
    await show(c, s, int(p))


@dp.callback_query(F.data == "soon")
async def soon(c: CallbackQuery):
    await c.answer("Bu mavzu tez orada qo‘shiladi.", show_alert=True)


async def show(c, s, page):
    if not topics().get(s):
        await c.answer("Bu bo‘limga mavzular tez orada qo‘shiladi.", show_alert=True)
        return
    await c.message.edit_text(f"{NAMES[s]} · mavzuni tanlang", reply_markup=list_kb(s, page))
    await c.answer()


async def health(_):
    return web.Response(text="ok")


async def index(_):
    return web.FileResponse(WEB / "index.html")


async def files(request):
    p = WEB / request.match_info["name"]
    if p.suffix == ".json" and p.is_file():
        return web.FileResponse(p)
    raise web.HTTPNotFound()


async def main():
    # Bot bilan bir xil dasturda sayt ham beriladi (webapp papkasi) va /health manzili bor
    app = web.Application()
    app.router.add_get("/health", health)
    app.router.add_get("/", index)
    app.router.add_get("/{name}", files)
    runner = web.AppRunner(app)
    await runner.setup()
    await web.TCPSite(runner, "0.0.0.0", int(os.environ.get("PORT", 8080))).start()
    await dp.start_polling(Bot(TOKEN))


if __name__ == "__main__":
    asyncio.run(main())
