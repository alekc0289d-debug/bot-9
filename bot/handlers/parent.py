"""Ota-ona handlerlari."""

import logging

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup, Message, WebAppInfo

from bot.config import STUDENT_APP_URL
from bot.locales.loader import get_user_lang
from bot.scheduler.daily_grades import grade_message_with_payment, payment_reminder_kb
from bot.utils.btn_texts import variants
from bot.utils.db_helpers import (
    calc_complex_rating,
    calc_student_stats,
    get_all_students,
    get_rating,
    get_recent_grades,
    get_schedule,
    get_settings,
    get_student_by_tg,
)
from bot.utils.helpers import days_uz, format_score, lesson_num, now_tashkent, score_emoji, today_uz
from bot.utils.role_guard import RoleIs

log = logging.getLogger(__name__)
router = Router()

PROFILE_BTNS = variants("btn_profile")
PAY_BTNS = variants("btn_payments")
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
        snap = list(db().collection("students").where("parentTgId", "==", message.from_user.id).limit(1).stream())
        if snap:
            d = snap[0].to_dict()
            d["id"] = snap[0].id
            return d
    except Exception:
        pass
    return None


@router.message(Command("profil", "kabinet"), _ROLE)
@router.message(F.text.in_(PROFILE_BTNS), _ROLE)
async def open_parent_cabinet(message: Message):
    st = _child(message)
    if not st:
        await message.answer("❌ Farzandingiz topilmadi. /start bosing.")
        return
    lang = get_user_lang(message.from_user.id)
    btn_txt = (
        "📱 Кабинет ребёнка" if lang == "ru"
        else ("📱 Фарзанд кабинетини очиш" if lang == "uz-cyrl" else "📱 Farzand kabinetini ochish")
    )
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=btn_txt, web_app=WebAppInfo(url=STUDENT_APP_URL))]
    ])
    await message.answer(
        f"👪 <b>{st.get('fullName')}</b> — baholar, davomat, uy vazifasi va to'lovlar kabineti 👇",
        reply_markup=kb,
    )


@router.message(Command("tolov"), _ROLE)
@router.message(F.text.in_(PAY_BTNS), _ROLE)
async def show_parent_payment(message: Message):
    st = _child(message)
    if not st:
        await message.answer("❌ Farzandingiz topilmadi.")
        return
    from firebase_client import db

    month = now_tashkent().strftime("%Y-%m")
    cfg = get_settings()
    fee = int(cfg.get("monthlyFee") or 2000)
    srv_cost = int(cfg.get("serverCost") or 0)
    class_id = st.get("classId", "9-A")

    client = db()
    my_doc = client.collection("payments").document(f"{month}_{st['id']}").get()
    paid = bool(my_doc.exists and (my_doc.to_dict() or {}).get("paid"))

    all_p = [d.to_dict() for d in client.collection("payments").where("month", "==", month).stream()]
    paid_cnt = sum(1 for p in all_p if p.get("paid"))
    collected = sum(int(p.get("amount") or fee) for p in all_p if p.get("paid"))
    prize_fund = max(0, collected - srv_cost)
    total_st = len(get_all_students(class_id))

    status_line = "✅ <b>To'langan</b>" if paid else "⏳ <b>To'lov kutilmoqda</b>"
    kb = None if paid else payment_reminder_kb("parent", message.from_user.id)
    await message.answer(
        f"💰 <b>Oylik to'lov ({month})</b>\n\n"
        f"👦 Farzandingiz: <b>{st.get('fullName', '—')}</b>\n"
        f"💳 Holat: {status_line}\n"
        f"💵 Oylik obuna: <b>{fee:,} so'm</b>\n\n"
        f"📊 <b>Sinf G'aznasi:</b>\n"
        f"• To'laganlar: <b>{paid_cnt}/{total_st}</b>\n"
        f"• Yig'ilgan: <b>{collected:,} so'm</b>\n"
        f"• 🏆 Pul mukofoti fondi: <b>{prize_fund:,} so'm</b>",
        reply_markup=kb,
    )


@router.message(Command("farzandim"), _ROLE)
@router.message(F.text.in_(CHILD_BTNS), _ROLE)
async def show_child(message: Message):
    st = _child(message)
    if not st:
        await message.answer("❌ Farzandingiz topilmadi. Iltimos, /start orqali ro'yxatdan o'ting.")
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
            text += f"{score_emoji(g.get('score'))} {g.get('date')} — {g.get('subject')}: <b>{format_score(g)}</b>\n"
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
    text, kb = grade_message_with_payment(
        st,
        message.from_user.id,
        role="parent",
        title=f"📊 <b>{st.get('fullName')} — bugungi baholar</b>",
    )
    await message.answer(text, reply_markup=kb)


@router.message(F.text.in_(PARENT_ATT), _ROLE)
async def show_child_attendance(message: Message):
    st = _child(message)
    if not st:
        await message.answer("❌ Farzandingiz topilmadi.")
        return
    from firebase_client import db
    try:
        snap = list(db().collection("attendance").where("studentId", "==", st["id"]).stream())
        records = [{"id": s.id, **s.to_dict()} for s in snap]
    except Exception:
        records = []
    if not records:
        await message.answer("📔 Davomat ma'lumotlari hozircha yo'q.")
        return
    records.sort(key=lambda x: x.get("date", ""), reverse=True)
    present = sum(1 for r in records if r.get("status") == "present")
    absent = sum(1 for r in records if r.get("status") == "absent")
    text = f"📔 <b>{st.get('fullName')} — Davomat</b>\n\n✅ Kelgan: <b>{present}</b>\n❌ Kelmagan: <b>{absent}</b>\n\n"
    for r in records[:15]:
        status = r.get("status", "—")
        emoji = {"present": "✅", "absent": "❌", "late": "⏰", "excused": "🟡"}.get(status, "⚪️")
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
        by_day.setdefault(l.get("dayOfWeek") or l.get("day") or "—", []).append(l)
    text = f"📅 <b>{st.get('fullName')} — {class_id}</b>\n\n"
    today = today_uz()
    for day in days_uz():
        if day not in by_day:
            continue
        text += f"<b>{day}{' 🔸' if day == today else ''}</b>\n"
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
        snap = list(db().collection("homework").where("classId", "==", st.get("classId", "9-A")).stream())
        hw = [{"id": s.id, **s.to_dict()} for s in snap]
    except Exception:
        hw = []
    if not hw:
        await message.answer("📚 Hozircha uy vazifasi yo'q.")
        return
    hw.sort(key=lambda x: x.get("date", ""), reverse=True)
    text = f"📚 <b>{st.get('classId')} — Uy vazifalari</b>\n\n"
    for h in hw[:15]:
        src = "eMaktab" if h.get("source") == "emaktab" else "Admin"
        text += f"📖 <b>{h.get('subject', '—')}</b> ({h.get('date', '—')} · {src})\n{h.get('task') or h.get('text') or '—'}\n\n"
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
    my_rank = next((i + 1 for i, r in enumerate(rating) if r["id"] == st["id"]), None)
    text = f"🏆 <b>{st.get('classId')} — Kompleks reyting</b>\n\n"
    if my_rank:
        text += f"🎯 Farzandingiz: <b>#{my_rank}</b>\n\n"
    medals = ["🥇", "🥈", "🥉"]
    for i, r in enumerate(rating[:10]):
        me = " ← <b>farzandingiz</b>" if r["id"] == st["id"] else ""
        text += f"{medals[i] if i < 3 else f'{i + 1}.'} {r['fullName']} — <b>{r['totalPoints']} ball</b>{me}\n"
    text += "\n💰 Oy g'olibiga — <b>Pul mukofoti</b>!"
    await message.answer(text)


@router.message(F.text.in_(PARENT_CONTACT), _ROLE)
async def show_contact(message: Message):
    s = get_settings()
    text = "📞 <b>Aloqa</b>\n\n"
    if s.get("curatorName"): text += f"👩‍🏫 Sinf rahbari: <b>{s['curatorName']}</b>\n"
    if s.get("curatorPhone"): text += f"📱 Telefon: <code>{s['curatorPhone']}</code>\n"
    if s.get("adminName"): text += f"\n👨‍💼 Admin: <b>{s['adminName']}</b>\n"
    if s.get("adminPhone"): text += f"📱 Telefon: <code>{s['adminPhone']}</code>\n"
    if s.get("schoolPhone"): text += f"\n🏫 Maktab: <code>{s['schoolPhone']}</code>\n"
    await message.answer(text)
