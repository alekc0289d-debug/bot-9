"""Guruh boshqaruvi — tanishtirish, Viktorina Arena, Qishki Mafia, AI savol va bugungi darslar."""

import logging
from datetime import datetime, timezone

from aiogram import F, Router
from aiogram.enums import ChatType
from aiogram.filters import (
    ChatMemberUpdatedFilter,
    Command,
    CommandObject,
    IS_MEMBER,
    IS_NOT_MEMBER,
)
from aiogram.types import (
    ChatMemberUpdated,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
    WebAppInfo,
)

from bot.config import MAFIA_APP_URL, VIKTORINA_APP_URL
from bot.keyboards import inline
from bot.utils.db_helpers import (
    get_all_students,
    get_schedule,
    get_settings,
    get_student_by_tg,
)
from bot.utils.helpers import lesson_num, today_uz
from firebase_client import db

log = logging.getLogger(__name__)
router = Router()

INTRO_TEXT = """❄️ <b>Assalomu alaykum, hurmatli o'qituvchilar, o'quvchilar va ota-onalar!</b>

Men — <b>Maktab Boshqaruv Boti</b> 🤖 (Qishki mavsum)
Sizga maktab hayotini qiziqarli va qulay qilish uchun yaratilganman.

━━━━━━━━━━━━━━━━━━━━━━
<b>📚 MEN NIMA QILA OLAMAN?</b>
━━━━━━━━━━━━━━━━━━━━━━

📊 Kunlik, BSB va CHSB baholari
🎯 Ketma-ket topshiriqlar (zanjirli ball tizimi)
🔒 Himoyalangan Mini App testlar va ⚡ Viktorina Arena
📅 Dars jadvali va kunlik eslatmalar
🏆 5 yo'nalishli sinf reytingi
🤖 AI o'qituvchi (guruhda /savol)

━━━━━━━━━━━━━━━━━━━━━━
<b>💰 OYLIK PUL MUKOFOTI</b>
━━━━━━━━━━━━━━━━━━━━━━

🏆 Har oy yakunida eng yuqori ball to'plagan o'quvchi <b>Pul mukofoti 💰</b> bilan taqdirlanadi!

━━━━━━━━━━━━━━━━━━━━━━
Pastdagi tugmani bosing yoki guruhda /help yozing 👇
"""


@router.my_chat_member(ChatMemberUpdatedFilter(IS_NOT_MEMBER >> IS_MEMBER))
async def bot_added(event: ChatMemberUpdated):
    from bot.instance import bot

    chat = event.chat
    added_by = event.from_user

    try:
        db().collection("bot_groups").document(str(chat.id)).set({
            "chatId": chat.id,
            "title": chat.title,
            "type": chat.type,
            "addedBy": added_by.id,
            "addedByName": added_by.full_name,
            "addedAt": datetime.now(timezone.utc),
            "active": True,
        }, merge=True)
    except Exception as e:
        log.error("Guruh saqlash xato: %s", e)

    try:
        me = await bot.get_me()
        await bot.send_message(
            chat_id=chat.id,
            text=INTRO_TEXT,
            reply_markup=inline.intro_start_button(me.username),
            disable_web_page_preview=True,
        )
    except Exception as e:
        log.error("Tanishtirish xato: %s", e)


@router.my_chat_member(ChatMemberUpdatedFilter(IS_MEMBER >> IS_NOT_MEMBER))
async def bot_removed(event: ChatMemberUpdated):
    try:
        db().collection("bot_groups").document(str(event.chat.id)).set(
            {"active": False}, merge=True
        )
    except Exception as e:
        log.error("Yangilash xato: %s", e)


@router.message(Command("bugun"), F.chat.type.in_({ChatType.GROUP, ChatType.SUPERGROUP}))
async def cmd_group_today(message: Message):
    s = get_settings()
    class_id = s.get("className", "9-A")
    today = today_uz()
    lessons = [
        l for l in get_schedule(class_id)
        if (l.get("dayOfWeek") or l.get("day")) == today
    ]
    if not lessons:
        await message.answer(
            f"❄️ Bugun <b>{today}</b> — dars jadvali bo'sh (dam olish kuni)."
        )
        return

    lessons.sort(key=lesson_num)
    text = f"❄️ <b>{class_id} — Bugungi darslar ({today})</b>\n\n"
    for l in lessons:
        num = lesson_num(l) or "—"
        subj = l.get("subject") or "—"
        room = l.get("room") or ""
        t_str = f" ({l['startTime']})" if l.get("startTime") else ""
        r_str = f" — 🚪 {room}" if room else ""
        text += f"<b>{num}.</b> {subj}{t_str}{r_str}\n"

    await message.answer(text)


@router.message(Command("viktorina", "quiz"), F.chat.type.in_({ChatType.GROUP, ChatType.SUPERGROUP}))
async def cmd_group_viktorina(message: Message):
    me = await message.bot.get_me()
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(
                text="⚡ Viktorina Arenaga kirish",
                url=f"https://t.me/{me.username}?start=viktorina",
            )
        ]
    ])
    await message.answer(
        "⚡ <b>VIKTORINA ARENA BOSHLANMOQDA!</b>\n\n"
        "🎮 <b>Qoidalar:</b>\n"
        "• 30 soniyalik kutish xonasida personaj (🐺🦊🐉) tanlaysiz\n"
        "• O'yin rejimiga ovoz berasiz: 🪙 Oltin Xazina · 💻 Kiber-Hujum · ❄️ Qor Bo'roni\n"
        "• 20 ta savol · har biriga 30 soniya\n"
        "• Nusxa olish va chiqish qat'iyan taqiqlanadi (10 daq cheklov!)\n\n"
        "Kirish uchun tugmani bosing 👇",
        reply_markup=kb,
    )


@router.message(Command("viktorina", "quiz"), F.chat.type == ChatType.PRIVATE)
async def cmd_private_viktorina(message: Message):
    st = get_student_by_tg(message.from_user.id)
    if not st:
        await message.answer("❌ Avval /start orqali ro'yxatdan o'ting.")
        return

    kb = InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(
                text="⚡ Viktorina Arenani ochish",
                web_app=WebAppInfo(url=VIKTORINA_APP_URL),
            )
        ]
    ])
    await message.answer(
        "⚡ <b>Viktorina Arena</b>\n\n"
        "30 soniya kutish xonasi, personaj tanlash (🐺🦊🐉) va Blooket o'yinlari tayyor!\n"
        "Kirish uchun tugmani bosing 👇",
        reply_markup=kb,
        protect_content=True,
    )


# ============================================================
# QISHKI MAFIA (/mafia) — Rasmiy sinf guruhida TAQIQLANGAN,
# boshqa har qanday guruhda va shaxsiy chatda RO'YXATDAN O'TISHSIZ ochiq!
# ============================================================
@router.message(Command("mafia"), F.chat.type.in_({ChatType.GROUP, ChatType.SUPERGROUP}))
async def cmd_group_mafia(message: Message):
    s = get_settings()
    class_gid = str(s.get("classGroupId") or "").strip()
    if class_gid and str(message.chat.id) == class_gid:
        await message.answer(
            "⚠️ <b>Mafia o'yini rasmiy sinf guruhida taqiqlangan!</b>\n\n"
            "Sinf guruhida faqat darslar, baholar va viktorina o'ynaladi.\n"
            "Mafiani boshqa istalgan guruhda yoki botning shaxsiy chatida (/mafia) "
            "xona ochib o'ynashingiz mumkin 🎭"
        )
        return

    me = await message.bot.get_me()
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(
                text="🕵️‍♂️ Mafia o'yiniga qo'shilish",
                url=f"https://t.me/{me.username}?start=mafia_{message.chat.id}",
            )
        ]
    ])
    await message.answer(
        "🕵️‍♂️❄️ <b>QISHKI MAFIA: SIRLI SHAHARCHA</b>\n\n"
        "🎭 <b>Rollar:</b> Don, Mafiya, Komissar, Doktor, Chalg'ituvchi, Qasoskor, Qishki Maniak!\n"
        "🔎 <b>Muzli Iz:</b> Har tongda dalillar tahlili\n"
        "👻 <b>Arvohlar:</b> O'lganlar uchun maxfiy chat va kuzatuv\n"
        "✅ <b>Ro'yxatdan o'tish shart emas</b> — hamma o'ynay oladi!\n\n"
        "Kirish uchun tugmani bosing 👇",
        reply_markup=kb,
    )


@router.message(Command("mafia"), F.chat.type == ChatType.PRIVATE)
async def cmd_private_mafia(message: Message):
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(
                text="🕵️‍♂️ Qishki Mafiani ochish",
                web_app=WebAppInfo(url=MAFIA_APP_URL),
            )
        ]
    ])
    await message.answer(
        "🕵️‍♂️❄️ <b>Qishki Mafia: Sirli Shaharcha</b>\n\n"
        "• Yangi xona ochib 6 xonali kodni do'stlaringizga yuboring\n"
        "• Yoki mavjud xona kodi bilan kiring (ro'yxatdan o'tish shart emas!)",
        reply_markup=kb,
    )


@router.message(Command("topshiriqlar"), F.chat.type.in_({ChatType.GROUP, ChatType.SUPERGROUP}))
async def cmd_group_quests(message: Message):
    s = get_settings()
    class_id = s.get("className", "9-A")
    students = get_all_students(class_id)
    quests_snap = {d.id: d.to_dict() for d in db().collection("student_quests").stream()}

    rows = []
    for st in students:
        qd = quests_snap.get(st["id"]) or {}
        pts = int(qd.get("totalPoints") or 0)
        cnt = len(qd.get("completed") or {})
        if pts > 0 or cnt > 0:
            rows.append((pts, cnt, st.get("fullName", "—")))

    rows.sort(key=lambda x: (-x[0], -x[1], x[2]))
    if not rows:
        await message.answer("🎯 Hali hech kim topshiriq bajarmagan!")
        return

    medals = ["🥇", "🥈", "🥉"]
    lines = ["🎯 <b>Topshiriqlar bo'yicha peshqadamlar</b>\n"]
    for i, (pts, cnt, name) in enumerate(rows[:10]):
        prefix = medals[i] if i < 3 else f"{i + 1}."
        lines.append(f"{prefix} {name} — <b>{pts} ball</b> ({cnt} ta)")
    await message.answer("\n".join(lines))


@router.message(Command("savol"), F.chat.type.in_({ChatType.GROUP, ChatType.SUPERGROUP}))
async def cmd_group_ai(message: Message, command: CommandObject):
    if not command.args or not command.args.strip():
        await message.answer(
            "🤖 Savolingizni buyruqdan keyin yozing.\n"
            "Misol: <code>/savol Pifagor teoremasi nima?</code>"
        )
        return
    from bot.handlers.ai import _ask_ai
    await _ask_ai(message, command.args.strip())
