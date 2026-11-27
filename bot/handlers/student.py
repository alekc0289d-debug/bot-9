"""O'quvchi handlerlari: baholar, jadval, davomat, uy vazifasi, reyting, kunlik baholar, yutuqlar."""

import logging
from datetime import timedelta

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.types import CallbackQuery, Message

from bot.locales.loader import t
from bot.utils.btn_texts import variants
from bot.utils.db_helpers import (
    calc_complex_rating,
    calc_student_stats,
    get_rating,
    get_schedule,
    get_student_by_tg,
)
from bot.utils.helpers import days_uz, lesson_num, today_uz
from bot.utils.role_guard import RoleIs

log = logging.getLogger(__name__)
router = Router()

GRADE_BTNS = variants("btn_grades")
SCHED_BTNS = variants("btn_schedule")
ATT_BTNS = variants("btn_attendance")
HW_BTNS = variants("btn_homework")
RATE_BTNS = variants("btn_rating")
ACH_BTNS = variants("btn_achievements")
DAILY_GRADES_BTNS = variants("btn_daily_grades")

_ROLE = RoleIs("student")


def _student(message: Message):
    return get_student_by_tg(message.from_user.id)


@router.message(Command("baholarim", "baholar", "grades"), _ROLE)
@router.message(F.text.in_(GRADE_BTNS), _ROLE)
async def show_grades(message: Message):
    st = _student(message)
    if not st:
        await message.answer("❌ Siz topilmadingiz. /start ni bosing.")
        return

    from bot.scheduler.daily_grades import today_grades_text
    await message.answer(today_grades_text(st, message.from_user.id))


@router.message(Command("jadvalim", "jadval"), _ROLE)
@router.message(F.text.in_(SCHED_BTNS), _ROLE)
async def show_schedule(message: Message):
    st = _student(message)
    if not st:
        await message.answer("❌ Siz topilmadingiz. /start ni bosing.")
        return

    class_id = st.get("classId", "9-A")
    lessons = get_schedule(class_id)
    if not lessons:
        await message.answer(
            f"📅 <b>{class_id} jadvali</b>\n\n⚠️ Jadval hozircha yuklanmagan."
        )
        return

    by_day: dict = {}
    for l in lessons:
        day = l.get("dayOfWeek") or l.get("day") or "—"
        by_day.setdefault(day, []).append(l)

    today = today_uz()
    text = f"❄️📅 <b>{class_id} — Haftalik jadval</b>\n\n"
    for day in days_uz():
        if day not in by_day:
            continue
        mark = " 🔸" if day == today else ""
        text += f"<b>{day}{mark}</b>\n"
        for l in sorted(by_day[day], key=lesson_num):
            num = lesson_num(l) or "—"
            subj = l.get("subject") or l.get("name") or "—"
            teacher = l.get("teacher", "")
            room = l.get("room") or l.get("cabinet") or ""
            line = f"  {num}. {subj}"
            if teacher:
                line += f" ({teacher})"
            if room:
                line += f" — {room}"
            text += line + "\n"
        text += "\n"

    await message.answer(text)


@router.message(Command("davomatim", "davomat"), _ROLE)
@router.message(F.text.in_(ATT_BTNS), _ROLE)
async def show_attendance(message: Message):
    st = _student(message)
    if not st:
        await message.answer("❌ Siz topilmadingiz. /start ni bosing.")
        return

    try:
        from firebase_client import db
        snap = list(
            db().collection("attendance")
            .where("studentId", "==", st["id"])
            .stream()
        )
        records = [{"id": s.id, **s.to_dict()} for s in snap]
    except Exception:
        records = []

    if not records:
        await message.answer(
            "📔 <b>Davomat</b>\n\nℹ️ Davomat ma'lumotlari hozircha yuklanmagan."
        )
        return

    records.sort(key=lambda x: x.get("date", ""), reverse=True)
    text = f"📔 <b>{st.get('fullName', '—')} — Davomat</b>\n\n"
    for r in records[:20]:
        status = r.get("status", "—")
        emoji = {
            "present": "✅",
            "absent": "❌",
            "late": "⏰",
            "excused": "🟡",
        }.get(status, "⚪️")
        text += f"{emoji} {r.get('date', '—')} — {status}\n"

    await message.answer(text)


@router.message(Command("uyvazifam", "uyvazifa"), _ROLE)
@router.message(F.text.in_(HW_BTNS), _ROLE)
async def show_homework(message: Message):
    st = _student(message)
    if not st:
        await message.answer("❌ Siz topilmadingiz. /start ni bosing.")
        return

    try:
        from firebase_client import db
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


@router.message(Command("reytingim", "reyting"), _ROLE)
@router.message(F.text.in_(RATE_BTNS), _ROLE)
async def show_rating(message: Message):
    st = _student(message)
    if not st:
        await message.answer("❌ Siz topilmadingiz. /start ni bosing.")
        return

    class_id = st.get("classId", "9-A")
    rating = get_rating(class_id)
    if not rating:
        await message.answer("🏆 Reyting hozircha mavjud emas.")
        return

    my_rank = next(
        (i + 1 for i, r in enumerate(rating) if r["id"] == st["id"]),
        None,
    )
    mine = next((r for r in rating if r["id"] == st["id"]), None)

    text = f"🏆 <b>{class_id} — Kompleks reyting</b>\n\n"
    if my_rank and mine:
        text += (
            f"🎯 Sizning o'rningiz: <b>#{my_rank}</b> — <b>{mine['totalPoints']} ball</b>\n"
            f"<i>Kunlik: {mine['dailyPoints']} · BSB: {mine['bsbPoints']} · "
            f"CHSB: {mine['chsbPoints']} · Topshiriq: {mine['questPoints']} · "
            f"Test: {mine['quizPoints']}</i>\n\n"
        )

    medals = ["🥇", "🥈", "🥉"]
    for i, r in enumerate(rating[:10]):
        prefix = medals[i] if i < 3 else f"{i + 1}."
        me = " ← <b>siz</b>" if r["id"] == st["id"] else ""
        text += f"{prefix} {r['fullName']} — <b>{r['totalPoints']}</b> ball{me}\n"

    text += "\n💰 Oy g'olibiga — <b>Pul mukofoti</b>!"
    await message.answer(text)


@router.message(F.text.in_(DAILY_GRADES_BTNS), _ROLE)
async def daily_grades_pick_day(message: Message):
    from bot.keyboards.inline import day_picker
    await message.answer(
        t("pick_day", tg_id=message.from_user.id),
        reply_markup=day_picker(),
    )


@router.callback_query(F.data.startswith("dgrades:"))
async def daily_grades_show_day(callback: CallbackQuery):
    from bot.scheduler.daily_grades import _build_text, _subjects_for_day
    from bot.utils.db_helpers import week_start

    tg_id = callback.from_user.id
    st = get_student_by_tg(tg_id)
    if not st:
        await callback.answer("❌ Siz topilmadingiz.", show_alert=True)
        return

    idx = int(callback.data.split(":")[1])
    day_name = days_uz()[idx]
    date = week_start() + timedelta(days=idx)
    date_str = date.strftime("%Y-%m-%d")
    class_id = st.get("classId", "9-A")

    subjects = _subjects_for_day(class_id, day_name)
    if not subjects:
        await callback.message.edit_text(
            f"📅 <b>{day_name}, {date.strftime('%d.%m.%Y')}</b>\n\n"
            "Bu kuni jadvalda dars yo'q."
        )
        await callback.answer()
        return

    text = _build_text(
        st["id"],
        subjects,
        date_str,
        tg_id,
        date_label=date.strftime("%d.%m.%Y"),
        title=f"📅 <b>{day_name}, {date.strftime('%d.%m.%Y')}</b>",
    )
    await callback.message.edit_text(text)
    await callback.answer()


@router.message(Command("yutuqlarim", "yutuqlar"), _ROLE)
@router.message(F.text.in_(ACH_BTNS), _ROLE)
async def show_achievements(message: Message):
    st = _student(message)
    if not st:
        await message.answer("❌ Siz topilmadingiz. /start ni bosing.")
        return

    stats = calc_student_stats(st["id"])
    comp = calc_complex_rating(st["id"])
    text = (
        f"🎖 <b>{st.get('fullName')} — Yutuqlar</b>\n\n"
        f"🏆 Jami reyting balli: <b>{comp['totalPoints']}</b>\n"
        f"📊 Kunlik o'rtacha: <b>{stats['avg']}</b> ({stats['count']} baho)\n"
        f"🎯 Topshiriqlar balli: <b>{comp['questPoints']}</b>\n"
        f"📝 Testlar balli: <b>{comp['quizPoints']}</b>\n"
        f"🔥 Eng yuqori baho: <b>{stats['best']}</b>\n"
    )

    badges = []
    if stats["avg"] >= 8:
        badges.append("🏅 A'lochi")
    if stats["avg"] >= 9:
        badges.append("⭐️ Ajoyib natija")
    if comp["questPoints"] >= 50:
        badges.append("🎯 Topshiriq ustasi")
    if comp["quizPoints"] >= 40:
        badges.append("📝 Test chempioni")
    if stats["best"] == 10:
        badges.append("💯 Yuz foiz")

    if badges:
        text += "\n<b>🎁 Nishonlar:</b>\n" + "\n".join(f"• {b}" for b in badges)
    else:
        text += "\n💪 Topshiriqlar va testlar orqali nishonlar to'plang!"

    await message.answer(text)
