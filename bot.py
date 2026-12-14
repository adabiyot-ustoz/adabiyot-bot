import asyncio
import base64
import io
import json
import logging
import os
import re
from pathlib import Path

import aiohttp
from aiohttp import web
from aiogram import Bot, Dispatcher, F
from aiogram.filters import Command, CommandStart
from aiogram.types import (CallbackQuery, InlineKeyboardButton,
                           InlineKeyboardMarkup, Message, WebAppInfo)

TOKEN = os.environ["BOT_TOKEN"]
WEB = Path(__file__).parent
# Render manzilni o'zi beradi (RENDER_EXTERNAL_URL). Boshqa joyda WEBAPP_URL ni qo'ying.
URL = (os.environ.get("WEBAPP_URL") or os.environ["RENDER_EXTERNAL_URL"]).rstrip("/")
INDEX = WEB / "topics.json"

# --- Admin sozlamalari (Render > Environment) ---
ADMIN_IDS = {int(x) for x in re.findall(r"\d+", os.environ.get("ADMIN_IDS", ""))}
GH_TOKEN = os.environ.get("GITHUB_TOKEN", "")
GH_REPO = os.environ.get("GITHUB_REPO", "adabiyot-ustoz/adabiyot-bot")
GH_BRANCH = os.environ.get("GITHUB_BRANCH", "main")

NAMES = {"adabiyot": "📘 Adabiyot", "onatili": "📙 Ona tili"}
COLORS = ["🟦", "🟧", "🟪", "🟩"]
PAGE = 8
SOON = "Bu mavzu tez orada qo‘shiladi."

dp = Dispatcher()


def topics():
    return json.loads(INDEX.read_text(encoding="utf-8"))


# ---------------------------------------------------------------- foydalanuvchi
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


@dp.message(Command("id"))
async def my_id(m: Message):
    await m.answer(f"Sizning Telegram ID raqamingiz: {m.from_user.id}")


@dp.callback_query(F.data == "home")
async def home(c: CallbackQuery):
    await c.message.edit_text("Qaysi darslik bilan ishlaymiz?", reply_markup=home_kb())


@dp.callback_query(F.data.startswith("s:"))
async def subject(c: CallbackQuery):
    await show(c, c.data.split(":")[1], 0)


@dp.callback_query(F.data.startswith("p:"))
async def paging(c: CallbackQuery):
    _, s, p = c.data.split(":")
    await show(c, s, int(p))


@dp.callback_query(F.data == "soon")
async def soon(c: CallbackQuery):
    await c.answer(SOON, show_alert=True)


async def show(c, s, page):
    if not topics().get(s):
        await c.answer(SOON, show_alert=True)
        return
    await c.message.edit_text(f"{NAMES[s]} · mavzuni tanlang", reply_markup=list_kb(s, page))
    await c.answer()


# ---------------------------------------------------------------- admin
def is_admin(m: Message) -> bool:
    return bool(m.from_user) and m.from_user.id in ADMIN_IDS


ADMIN_HELP = (
    "🛠 Admin buyruqlari\n\n"
    "/topics — mavzular ro‘yxati va ularning nomlari (id)\n"
    "/hide adabiyot-oybek — mavzuni yashirish (⏳ holatiga qaytarish)\n\n"
    "Mavzu qo‘shish: tayyor .json faylni shu yerga yuboring.\n"
    "Fayl nomi: adabiyot-<id>.json yoki onatili-<id>.json\n"
    "Masalan: adabiyot-oybek.json\n"
    "<id> — /topics dagi nom. Yangi mavzu bo‘lsa, fayl izohiga (caption) bo‘lim nomini yozing.\n"
    "Bot faylni tekshiradi va GitHub’ga saqlaydi. Render 1–2 daqiqada yangilaydi."
)
NAME_HELP = ("Fayl nomi noto‘g‘ri. Shunday bo‘lishi kerak: adabiyot-<id>.json yoki onatili-<id>.json "
             "(id — kichik lotin harflar va raqamlar, masalan adabiyot-oybek.json). "
             "Nomlarni /topics dan ko‘ring.")


def _is_str_pair(x):
    return isinstance(x, list) and len(x) == 2 and all(isinstance(y, str) and y.strip() for y in x)


def validate(d):
    e = []
    if not isinstance(d, dict):
        return ["Fayl { ... } ko‘rinishidagi ob’ekt bo‘lishi kerak."]
    for k in ("title", "subtitle"):
        if not isinstance(d.get(k), str) or not d[k].strip():
            e.append(f"“{k}” matn bo‘lishi kerak.")
    f = d.get("facts")
    if not (isinstance(f, list) and f and all(_is_str_pair(x) for x in f)):
        e.append("“facts” — [[nom, qiymat], ...] ro‘yxati bo‘lishi kerak.")
    sec = d.get("sections")
    if not (isinstance(sec, list) and sec and all(
            isinstance(x, dict) and isinstance(x.get("h"), str)
            and (isinstance(x.get("p"), str) or isinstance(x.get("ul"), list)) for x in sec)):
        e.append("“sections” — {\"h\":..., \"p\":... yoki \"ul\":[...]} ro‘yxati bo‘lishi kerak.")
    elif not isinstance(sec[0].get("p"), str):
        e.append("Birinchi bo‘limda “p” (matn) bo‘lishi kerak.")
    disc = d.get("disc")
    if not (isinstance(disc, list) and disc and all(_is_str_pair(x) for x in disc)):
        e.append("“disc” — [[savol, yo‘nalish], ...] ro‘yxati bo‘lishi kerak.")
    quiz = d.get("quiz")
    if not (isinstance(quiz, list) and quiz):
        e.append("“quiz” — test savollari ro‘yxati bo‘lishi kerak.")
    else:
        for i, q in enumerate(quiz, 1):
            ok = (isinstance(q, list) and len(q) == 4 and isinstance(q[0], str)
                  and isinstance(q[1], list) and 2 <= len(q[1]) <= 4
                  and all(isinstance(o, str) for o in q[1])
                  and isinstance(q[2], int) and not isinstance(q[2], bool)
                  and 0 <= q[2] < len(q[1]) and isinstance(q[3], str))
            if not ok:
                e.append(f"Test {i}: [savol, [variantlar], to‘g‘ri_indeks, izoh] shaklida bo‘lishi kerak.")
    return e


def update_index(idx, subject, tid, title, section):
    items = idx.setdefault(subject, [])
    for it in items:
        if it["id"] == tid:
            it.pop("ready", None)
            return "yangilandi"
    sec = section or "Qo‘shimcha mavzular"
    new = {"id": tid, "title": title, "section": sec}
    pos = max((i for i, it in enumerate(items) if it.get("section") == sec), default=None)
    if pos is None:
        items.append(new)
    else:
        items.insert(pos + 1, new)
    return "qo‘shildi"


GH_API = "https://api.github.com"


def _gh_headers():
    return {"Authorization": f"Bearer {GH_TOKEN}", "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28"}


async def gh_get(session, path):
    async with session.get(f"{GH_API}/repos/{GH_REPO}/contents/{path}",
                           params={"ref": GH_BRANCH}, headers=_gh_headers()) as r:
        if r.status == 404:
            return None, None
        r.raise_for_status()
        j = await r.json()
        return base64.b64decode(j["content"]).decode("utf-8"), j["sha"]


async def gh_put(session, path, text, sha, message):
    body = {"message": message, "branch": GH_BRANCH,
            "content": base64.b64encode(text.encode("utf-8")).decode()}
    if sha:
        body["sha"] = sha
    async with session.put(f"{GH_API}/repos/{GH_REPO}/contents/{path}",
                           json=body, headers=_gh_headers()) as r:
        if r.status >= 300:
            raise RuntimeError(f"GitHub {r.status}")


def dumps(o):
    return json.dumps(o, ensure_ascii=False, indent=1)


async def save_topic(subject, tid, data, section):
    fname = f"{subject}-{tid}.json"
    async with aiohttp.ClientSession() as s:
        _, sha = await gh_get(s, fname)
        await gh_put(s, fname, dumps(data), sha, f"Admin: {fname}")
        txt, isha = await gh_get(s, "topics.json")
        idx = json.loads(txt)
        res = update_index(idx, subject, tid, data["title"].strip(), section)
        await gh_put(s, "topics.json", dumps(idx), isha, f"Admin: topics.json ({fname})")
    return res


async def hide_topic(subject, tid):
    async with aiohttp.ClientSession() as s:
        txt, sha = await gh_get(s, "topics.json")
        idx = json.loads(txt)
        for it in idx.get(subject, []):
            if it["id"] == tid:
                it["ready"] = False
                await gh_put(s, "topics.json", dumps(idx), sha, f"Admin: hide {subject}-{tid}")
                return True
    return False


@dp.message(Command("admin"))
async def admin_help(m: Message):
    if not is_admin(m):
        return
    await m.answer(ADMIN_HELP)


@dp.message(Command("topics"))
async def admin_topics(m: Message):
    if not is_admin(m):
        return
    lines = []
    for s, items in topics().items():
        if not items:
            continue
        lines.append(f"\n{NAMES.get(s, s)}")
        for it in items:
            mark = "⏳" if it.get("ready") is False else "✅"
            lines.append(f"{mark} {s}-{it['id']} — {it['title']}")
    await m.answer("\n".join(lines).strip() or "Mavzular yo‘q.")


@dp.message(Command("hide"))
async def admin_hide(m: Message):
    if not is_admin(m):
        return
    arg = (m.text or "").split(maxsplit=1)[1:] and (m.text or "").split(maxsplit=1)[1].strip()
    mt = re.fullmatch(r"(adabiyot|onatili)-([a-z0-9_]+)", arg or "")
    if not mt:
        await m.answer("Masalan: /hide adabiyot-oybek")
        return
    if not GH_TOKEN:
        await m.answer("GITHUB_TOKEN berilmagan.")
        return
    try:
        ok = await hide_topic(mt.group(1), mt.group(2))
    except Exception:
        logging.exception("hide failed")
        await m.answer("❌ Saqlab bo‘lmadi. GITHUB_TOKEN va GITHUB_REPO ni tekshiring.")
        return
    await m.answer("✅ Yashirildi. Render 1–2 daqiqada yangilaydi." if ok else "Bunday mavzu topilmadi (/topics).")


@dp.message(F.document)
async def upload(m: Message, bot: Bot):
    if not is_admin(m):
        return
    if not GH_TOKEN:
        await m.answer("GITHUB_TOKEN berilmagan (Render > Environment).")
        return
    name = m.document.file_name or ""
    mt = re.fullmatch(r"(adabiyot|onatili)-([a-z0-9_]+)\.json", name)
    if not mt:
        await m.answer(NAME_HELP)
        return
    if (m.document.file_size or 0) > 1_000_000:
        await m.answer("Fayl juda katta (1 MB dan oshmasin).")
        return
    buf = io.BytesIO()
    await bot.download(m.document, destination=buf)
    try:
        data = json.loads(buf.getvalue().decode("utf-8"))
    except Exception:
        await m.answer("❌ Fayl JSON sifatida o‘qilmadi (UTF-8 va to‘g‘ri JSON bo‘lsin).")
        return
    errs = validate(data)
    if errs:
        await m.answer("❌ Faylda xatolar bor:\n\n" + "\n".join("• " + x for x in errs[:10]))
        return
    subject, tid = mt.group(1), mt.group(2)
    await m.answer(f"✔ Tekshirildi: «{data['title']}» — {len(data['disc'])} muhokama, "
                   f"{len(data['quiz'])} test.\n⏳ GitHub’ga saqlanmoqda…")
    try:
        res = await save_topic(subject, tid, data, (m.caption or "").strip() or None)
    except Exception:
        logging.exception("save failed")
        await m.answer("❌ Saqlab bo‘lmadi. GITHUB_TOKEN (Contents: Read and write) va GITHUB_REPO ni tekshiring.")
        return
    await m.answer(f"✅ Mavzu {res}. Render 1–2 daqiqada yangilaydi, shundan keyin botda ochiladi. "
                   "Shu vaqt ichida bot qisqa vaqt javob bermasligi mumkin.")


# ---------------------------------------------------------------- server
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
    logging.basicConfig(level=logging.INFO)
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
