"""Guruh boshqaruvi — tanishtirish, viktorina (Poll), AI savol, topshiriqlar va bugungi darslar."""

import asyncio
import logging
import random
from datetime import datetime, timezone

from aiogram import F, Router
from aiogram.enums import ChatType
from aiogram.filters import ChatMemberUpdatedFilter, Command, CommandObject, IS_MEMBER, IS_NOT_MEMBER
from aiogram.types import ChatMemberUpdated, Message, PollAnswer
from firebase_admin import firestore

from bot.data.quizzes import GROUP_TRIVIA
from bot.keyboards import inline
from bot.utils.db_helpers import (
    get_all_students,
    get_schedule,
    get_settings,
    get_student_by_tg,
    invalidate_user_cache,
)
from bot.utils.helpers import lesson_num, today_uz
from bot.utils.quests import evaluate_quests
from firebase_client import db

log = logging.getLogger(__name__)
router = Router()

_ACTIVE_POLLS: dict[str, int] = {}

INTRO_TEXT = """❄️ <b>Assalomu alaykum, hurmatli o'qituvchilar, o'quvchilar va ota-onalar!</b>

Men — <b>Maktab Boshqaruv Boti</b> 🤖 (Qishki mavsum)
Sizga maktab hayotini qiziqarli va qulay qilish uchun yaratilganman.

━━━━━━━━━━━━━━━━━━━━━━
<b>📚 MEN NIMA QILA OLAMAN?</b>
━━━━━━━━━━━━━━━━━━━━━━

📊 Kunlik, BSB va CHSB baholari
🎯 Ketma-ket topshiriqlar (zanjirli ball tizimi)
📝 Fanlardan bilim testlari va guruh viktorinalari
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
        kb = inline.intro_start_button(me.username)
        await bot.send_message(
            chat_id=chat.id,
            text=INTRO_TEXT,
            reply_markup=kb,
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
        await message.answer(f"❄️ Bugun <b>{today}</b> — dars jadvali bo'sh (dam olish kuni).")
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
async def cmd_group_trivia(message: Message):
    item = random.choice(GROUP_TRIVIA)
    try:
        msg = await message.bot.send_poll(
            chat_id=message.chat.id,
            question=item["question"][:300],
            options=item["options"],
            type="quiz",
            correct_option_id=item["correct"],
            explanation=item["explain"][:200],
            is_anonymous=False,
        )
        poll_id = msg.poll.id
        _ACTIVE_POLLS[poll_id] = item["correct"]
        if len(_ACTIVE_POLLS) > 500:
            _ACTIVE_POLLS.pop(next(iter(_ACTIVE_POLLS)))

        db().collection("group_polls").document(poll_id).set({
            "correct": item["correct"],
            "chatId": message.chat.id,
            "createdAt": datetime.now(timezone.utc),
        })
    except Exception as e:
        log.error("cmd_group_trivia xato: %s", e)
        await message.answer("❌ Viktorina yuborishda xatolik (guruhda poll ruxsatini tekshiring).")


@router.poll_answer()
async def on_poll_answer(event: PollAnswer):
    if not event.user or not event.option_ids:
        return
    poll_id = event.poll_id
    correct = _ACTIVE_POLLS.get(poll_id)
    if correct is None:
        doc = db().collection("group_polls").document(poll_id).get()
        if doc.exists:
            correct = doc.to_dict().get("correct")
    if correct is None or correct not in event.option_ids:
        return

    tg_id = event.user.id
    st = await asyncio.to_thread(get_student_by_tg, tg_id)
    if not st:
        return

    try:
        db().collection("students").document(st["id"]).set(
            {"groupQuizCorrect": firestore.Increment(1)}, merge=True
        )
        invalidate_user_cache(tg_id)
        st["groupQuizCorrect"] = (st.get("groupQuizCorrect") or 0) + 1
        await asyncio.to_thread(evaluate_quests, st, True)
    except Exception as e:
        log.warning("on_poll_answer xato: %s", e)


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
        await message.answer("🎯 Hali hech kim topshiriq bajarmagan. Botga o'tib «🎯 Topshiriqlar»ni boshlang!")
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
