"""Ota-ona handlerlari."""

import logging

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.types import Message

from bot.utils.btn_texts import variants
from bot.utils.db_helpers import (
    calc_complex_rating,
    calc_student_stats,
    get_rating,
    get_recent_grades,
    get_schedule,
    get_student_by_tg,
)
from bot.utils.helpers import days_uz, format_score, lesson_num, score_emoji, today_uz
from bot.utils.role_guard import RoleIs

log = logging.getLogger(__name__)
router = Router()

CHILD_BTNS = variants("btn_child")
PARENT_GRADES = variants("btn_parent_grades")
PARENT_ATT = variants("btn_parent_attendance")
PARENT_SCHED = variants("btn_parent_schedule")
PARENT_HW = variants("btn_homework")
PARENT_RATE = variants("btn_parent_rating")
PARENT_CONTACT = variants("btn_contact")

_ROLE = RoleIs("parent")


def _child(message: Message):
    st = get_student_by_tg(message.from_user.id)
    if st:
        return st
    from firebase_client import db
    try:
        snap = list(
            db().collection("students")
            .where("parentTgId", "==", message.from_user.id)
            .limit(1)
            .stream()
        )
        if snap:
            d = snap[0].to_dict()
            d["id"] = snap[0].id
            return d
    except Exception:
        pass
    return None


@router.message(Command("farzandim"), _ROLE)
@router.message(F.text.in_(CHILD_BTNS), _ROLE)
async def show_child(message: Message):
    st = _child(message)
    if not st:
        await message.answer(
            "❌ Farzandingiz topilmadi. Iltimos, /start orqali ro'yxatdan o'ting."
        )
        return

    stats = calc_student_stats(st["id"])
    comp = calc_complex_rating(st["id"])
    recent = get_recent_grades(st["id"], days=7)

    text = (
        f"👦 <b>{st.get('fullName', '—')}</b>\n"
        f"🏫 Sinf: {st.get('classId', '—')}\n\n"
        f"🏆 Kompleks ball: <b>{comp['totalPoints']}</b>\n"
        f"📈 Kunlik o'rtacha: <b>{stats['avg']}</b> ({stats['count']} ta)\n"
        f"🎯 Topshiriq: <b>{comp['questPoints']}</b> · 📝 Test: <b>{comp['quizPoints']}</b>\n\n"
    )
    if recent:
        text += "🕒 <b>So'nggi 7 kun:</b>\n"
        for g in recent[:5]:
            emoji = score_emoji(g.get("score"))
            text += (
                f"{emoji} {g.get('date')} — {g.get('subject')}: "
                f"<b>{format_score(g)}</b>\n"
            )
    else:
        text += "ℹ️ So'nggi 7 kunda yangi baho yo'q."

    await message.answer(text)


@router.message(Command("baholar"), _ROLE)
@router.message(F.text.in_(PARENT_GRADES), _ROLE)
async def show_child_grades(message: Message):
    st = _child(message)
    if not st:
        await message.answer("❌ Farzandingiz topilmadi.")
        return

    from bot.scheduler.daily_grades import today_grades_text
    title = f"📊 <b>{st.get('fullName')} — bugungi baholar</b>"
    await message.answer(today_grades_text(st, message.from_user.id, title=title))


@router.message(F.text.in_(PARENT_ATT), _ROLE)
async def show_child_attendance(message: Message):
    st = _child(message)
    if not st:
        await message.answer("❌ Farzandingiz topilmadi.")
        return

    from firebase_client import db
    try:
        snap = list(
            db().collection("attendance")
            .where("studentId", "==", st["id"])
            .stream()
        )
        records = [{"id": s.id, **s.to_dict()} for s in snap]
    except Exception:
        records = []

    if not records:
        await message.answer("📔 Davomat ma'lumotlari hozircha yo'q.")
        return

    records.sort(key=lambda x: x.get("date", ""), reverse=True)
    present = sum(1 for r in records if r.get("status") == "present")
    absent = sum(1 for r in records if r.get("status") == "absent")

    text = (
        f"📔 <b>{st.get('fullName')} — Davomat</b>\n\n"
        f"✅ Kelgan: <b>{present}</b>\n"
        f"❌ Kelmagan: <b>{absent}</b>\n\n"
    )
    for r in records[:15]:
        status = r.get("status", "—")
        emoji = {
            "present": "✅",
            "absent": "❌",
            "late": "⏰",
            "excused": "🟡",
        }.get(status, "⚪️")
        text += f"{emoji} {r.get('date')} — {status}\n"

    await message.answer(text)


@router.message(F.text.in_(PARENT_SCHED), _ROLE)
async def show_child_schedule(message: Message):
    st = _child(message)
    if not st:
        await message.answer("❌ Farzandingiz topilmadi.")
        return

    class_id = st.get("classId", "9-A")
    lessons = get_schedule(class_id)
    if not lessons:
        await message.answer(f"📅 {class_id} jadvali hozircha yuklanmagan.")
        return

    by_day: dict = {}
    for l in lessons:
        day = l.get("dayOfWeek") or l.get("day") or "—"
        by_day.setdefault(day, []).append(l)

    text = f"📅 <b>{st.get('fullName')} — {class_id}</b>\n\n"
    today = today_uz()
    for day in days_uz():
        if day not in by_day:
            continue
        mark = " 🔸" if day == today else ""
        text += f"<b>{day}{mark}</b>\n"
        for l in sorted(by_day[day], key=lesson_num):
            text += f"  {lesson_num(l) or '—'}. {l.get('subject') or '—'}\n"
        text += "\n"

    await message.answer(text)


@router.message(F.text.in_(PARENT_HW), _ROLE)
async def show_child_homework(message: Message):
    st = _child(message)
    if not st:
        await message.answer("❌ Farzandingiz topilmadi.")
        return

    from firebase_client import db
    try:
        snap = list(
            db().collection("homework")
            .where("classId", "==", st.get("classId", "9-A"))
            .stream()
        )
        hw = [{"id": s.id, **s.to_dict()} for s in snap]
    except Exception:
        hw = []

    if not hw:
        await message.answer("📚 Hozircha uy vazifasi yo'q.")
        return

    hw.sort(key=lambda x: x.get("date", ""), reverse=True)
    text = f"📚 <b>{st.get('classId')} — Uy vazifalari</b>\n\n"
    for h in hw[:15]:
        task = h.get("task") or h.get("text") or "—"
        text += f"📖 <b>{h.get('subject', '—')}</b> ({h.get('date', '—')})\n{task}\n\n"

    await message.answer(text)


@router.message(F.text.in_(PARENT_RATE), _ROLE)
async def show_child_rating(message: Message):
    st = _child(message)
    if not st:
        await message.answer("❌ Farzandingiz topilmadi.")
        return

    rating = get_rating(st.get("classId", "9-A"))
    if not rating:
        await message.answer("🏆 Reyting hozircha yo'q.")
        return

    my_rank = next(
        (i + 1 for i, r in enumerate(rating) if r["id"] == st["id"]),
        None,
    )
    text = f"🏆 <b>{st.get('classId')} — Kompleks reyting</b>\n\n"
    if my_rank:
        text += f"🎯 Farzandingiz: <b>#{my_rank}</b>\n\n"

    medals = ["🥇", "🥈", "🥉"]
    for i, r in enumerate(rating[:10]):
        prefix = medals[i] if i < 3 else f"{i + 1}."
        me = " ← <b>farzandingiz</b>" if r["id"] == st["id"] else ""
        text += f"{prefix} {r['fullName']} — <b>{r['totalPoints']} ball</b>{me}\n"

    text += "\n💰 Oy g'olibiga — <b>Pul mukofoti</b>!"
    await message.answer(text)


@router.message(F.text.in_(PARENT_CONTACT), _ROLE)
async def show_contact(message: Message):
    from bot.utils.db_helpers import get_settings
    s = get_settings()

    text = "📞 <b>Aloqa</b>\n\n"
    if s.get("curatorName"):
        text += f"👩‍🏫 Sinf rahbari: <b>{s['curatorName']}</b>\n"
    if s.get("curatorPhone"):
        text += f"📱 Telefon: <code>{s['curatorPhone']}</code>\n"
    if s.get("adminName"):
        text += f"\n👨‍💼 Admin: <b>{s['adminName']}</b>\n"
    if s.get("adminPhone"):
        text += f"📱 Telefon: <code>{s['adminPhone']}</code>\n"
    if s.get("schoolPhone"):
        text += f"\n🏫 Maktab: <code>{s['schoolPhone']}</code>\n"

    await message.answer(text)
