"""O'quvchi handlerlari: kabinet, qishki ta'til, baholar, jadval, davomat, uy vazifasi, reyting, to'lov."""

import logging
from datetime import timedelta

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message, WebAppInfo

from bot.config import STUDENT_APP_URL, TATIL_APP_URL
from bot.locales.loader import get_user_lang, t
from bot.scheduler.daily_grades import grade_message_with_payment, payment_reminder_kb
from bot.utils.btn_texts import variants
from bot.utils.db_helpers import (
    calc_complex_rating,
    calc_student_stats,
    get_all_students,
    get_rating,
    get_schedule,
    get_settings,
    get_student_by_tg,
)
from bot.utils.helpers import days_uz, escape_html, lesson_num, now_tashkent, today_uz
from bot.utils.role_guard import RoleIs

log = logging.getLogger(__name__)
router = Router()

PROFILE_BTNS = variants("btn_profile")
TATIL_BTNS = variants("btn_tatil")
PAY_BTNS = variants("btn_payments")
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


def _find_any_linked_student(tg_id: int) -> dict | None:
    st = get_student_by_tg(tg_id)
    if st:
        return st
    from firebase_client import db
    try:
        snap = list(db().collection("students").where("parentTgId", "==", tg_id).limit(1).stream())
        if snap:
            d = snap[0].to_dict()
            d["id"] = snap[0].id
            return d
    except Exception:
        pass
    return None


@router.callback_query(F.data.startswith("pay_info:"))
async def cb_payment_instructions(callback: CallbackQuery):
    role = callback.data.split(":", 1)[1]
    tg_id = callback.from_user.id
    lang = get_user_lang(tg_id)
    cfg = get_settings()
    fee = int(cfg.get("monthlyFee") or 2000)

    st = _find_any_linked_student(tg_id)
    has_penalty = False
    penalty_amt = int(cfg.get("penaltyAmount") or 20000)
    deadline = str(cfg.get("penaltyDeadline") or "").strip()

    if st:
        from firebase_client import db
        month = now_tashkent().strftime("%Y-%m")
        pdoc = db().collection("payments").document(f"{month}_{st['id']}").get()
        if pdoc.exists:
            pdata = pdoc.to_dict() or {}
            if pdata.get("penaltyApplied") and not pdata.get("paid"):
                has_penalty = True
                penalty_amt = int(pdata.get("penaltyAmount") or penalty_amt)
                deadline = str(pdata.get("penaltyDeadline") or deadline).strip()

    extra_uz = f"\n💸 Jarima: <b>{penalty_amt:,} so'm</b>" if has_penalty else ""
    if has_penalty and deadline:
        extra_uz += f"\n📅 Oxirgi muddat: <b>{escape_html(deadline)}</b> gacha"

    if role == "parent":
        if lang == "ru":
            txt = (
                f"💳 <b>Ежемесячная оплата ({fee:,} сум)</b>{extra_uz}\n\n"
                "Уважаемый родитель! <b>Ваш ребёнок должен передать оплату администратору или старосте класса.</b>\n\n"
                "💰 После подтверждения вам придёт официальный чек в Telegram."
            )
        elif lang == "uz-cyrl":
            txt = (
                f"💳 <b>Ойлик тўлов ({fee:,} сўм)</b>{extra_uz}\n\n"
                "Ҳурматли ота-она! <b>Фарзандингиз тўловни админга ёки синф сардорига топшириши керак.</b>\n\n"
                "💰 Тасдиқлангач сизга расмий чек келади."
            )
        else:
            txt = (
                f"💳 <b>Oylik to'lov ({fee:,} so'm)</b>{extra_uz}\n\n"
                "Hurmatli ota-ona! <b>Farzandingiz to'lovni adminga yoki sinf sardoriga topshirishi kerak.</b>\n\n"
                "💰 Tasdiqlangach sizga rasmiy chek keladi."
            )
    else:
        if lang == "ru":
            txt = (
                f"💳 <b>Ежемесячная оплата ({fee:,} сум)</b>{extra_uz}\n\n"
                "<b>Оплату необходимо передать администратору или старосте класса.</b>\n"
                "После подтверждения вам придёт чек!"
            )
        elif lang == "uz-cyrl":
            txt = (
                f"💳 <b>Ойлик тўлов ({fee:,} сўм)</b>{extra_uz}\n\n"
                "<b>Тўловни админга ёки синф сардорига топширишингиз керак.</b>\n"
                "Тасдиқлангач сизга чек келади!"
            )
        else:
            txt = (
                f"💳 <b>Oylik to'lov ({fee:,} so'm)</b>{extra_uz}\n\n"
                "<b>To'lovni adminga yoki sinf sardoriga topshirishingiz kerak.</b>\n"
                "Tasdiqlangach sizga chek keladi!"
            )

    await callback.message.answer(txt)
    await callback.answer()


@router.message(Command("tatil"), _ROLE)
@router.message(F.text.in_(TATIL_BTNS), _ROLE)
async def open_tatil_hub(message: Message):
    tg_id = message.from_user.id
    st = _student(message)
    if not st:
        await message.answer("❌ Siz topilmadingiz. /start ni bosing.")
        return

    lang = get_user_lang(tg_id)
    btn_txt = (
        "☃️ Открыть Зимние игры"
        if lang == "ru"
        else ("☃️ Қишки Таътил ўйинларини очиш" if lang == "uz-cyrl" else "☃️ Qishki Ta'til o'yinlarini ochish")
    )
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=btn_txt, web_app=WebAppInfo(url=TATIL_APP_URL))]
    ])
    await message.answer(
        f"☃️❄️ <b>Qishki Ta'til Lageri — {st.get('fullName', '')}</b>\n\n"
        "Ta'tilda zerikmaslik uchun maxsus o'yinlar (sinf guruhini bezovta qilmasdan):\n"
        "🎁 <b>Kunlik Qishki Sovg'a</b> (har kuni ball + streak)\n"
        "🔢 <b>45s Tezkor Hisob</b> (matematik sprint)\n"
        "🔤 <b>Qishki So'z Topish</b> (anagrammalar)\n"
        "🏆 <b>Ta'til Top-15 Reytingi</b>\n\n"
        "Boshlash uchun tugmani bosing 👇",
        reply_markup=kb,
    )


@router.message(Command("profil", "kabinet"), _ROLE)
@router.message(F.text.in_(PROFILE_BTNS), _ROLE)
async def open_student_cabinet(message: Message):
    tg_id = message.from_user.id
    st = _student(message)
    if not st:
        await message.answer("❌ Siz topilmadingiz. /start ni bosing.")
        return

    lang = get_user_lang(tg_id)
    btn_txt = (
        "📱 Личный кабинет" if lang == "ru"
        else ("📱 Шахсий кабинетни очиш" if lang == "uz-cyrl" else "📱 Shaxsiy kabinetni ochish")
    )
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=btn_txt, web_app=WebAppInfo(url=STUDENT_APP_URL))]
    ])
    await message.answer(
        f"❄️ <b>{st.get('fullName', '')}</b> — shaxsiy kabinetingiz tayyor 👇",
        reply_markup=kb,
    )


@router.message(Command("tolov"), _ROLE)
@router.message(F.text.in_(PAY_BTNS), _ROLE)
async def show_student_payment(message: Message):
    st = _student(message)
    if not st:
        await message.answer("❌ Siz topilmadingiz. /start ni bosing.")
        return

    from firebase_client import db

    month = now_tashkent().strftime("%Y-%m")
    cfg = get_settings()
    fee = int(cfg.get("monthlyFee") or 2000)
    srv_cost = int(cfg.get("serverCost") or 0)
    class_id = st.get("classId", "9-A")

    client = db()
    my_doc = client.collection("payments").document(f"{month}_{st['id']}").get()
    pdata = my_doc.to_dict() if my_doc.exists else {}
    paid = bool(pdata.get("paid"))
    has_pen = not paid and bool(pdata.get("penaltyApplied"))

    all_p = [d.to_dict() for d in client.collection("payments").where("month", "==", month).stream()]
    paid_cnt = sum(1 for p in all_p if p.get("paid"))
    collected = sum(int(p.get("amount") or fee) for p in all_p if p.get("paid"))
    prize_fund = max(0, collected - srv_cost)
    total_st = len(get_all_students(class_id))

    status_line = "✅ <b>To'langan</b>" if paid else "⏳ <b>To'lov kutilmoqda</b>"
    pen_line = f"\n⚠️ Jarima: <b>{int(pdata.get('penaltyAmount') or 20000):,} so'm</b>" if has_pen else ""
    kb = None if paid else payment_reminder_kb("student", message.from_user.id)
    await message.answer(
        f"💰 <b>Oylik to'lov ({month})</b>\n\n"
        f"👤 {st.get('fullName', '—')}\n"
        f"💳 Holat: {status_line}{pen_line}\n"
        f"💵 Oylik obuna: <b>{fee:,} so'm</b>\n\n"
        f"📊 <b>Sinf G'aznasi:</b>\n"
        f"• To'laganlar: <b>{paid_cnt}/{total_st}</b>\n"
        f"• Yig'ilgan: <b>{collected:,} so'm</b>\n"
        f"• 🏆 Pul mukofoti fondi: <b>{prize_fund:,} so'm</b>",
        reply_markup=kb,
    )


@router.message(Command("baholarim", "baholar", "grades"), _ROLE)
@router.message(F.text.in_(GRADE_BTNS), _ROLE)
async def show_grades(message: Message):
    st = _student(message)
    if not st:
        await message.answer("❌ Siz topilmadingiz. /start ni bosing.")
        return
    text, kb = grade_message_with_payment(st, message.from_user.id, role="student")
    await message.answer(text, reply_markup=kb)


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
        await message.answer(f"📅 <b>{class_id} jadvali</b>\n\n⚠️ Jadval hozircha yuklanmagan.")
        return

    by_day: dict = {}
    for l in lessons:
        by_day.setdefault(l.get("dayOfWeek") or l.get("day") or "—", []).append(l)

    today = today_uz()
    text = f"❄️📅 <b>{class_id} — Haftalik jadval</b>\n\n"
    for day in days_uz():
        if day not in by_day:
            continue
        mark = " 🔸" if day == today else ""
        text += f"<b>{day}{mark}</b>\n"
        for l in sorted(by_day[day], key=lesson_num):
            line = f"  {lesson_num(l) or '—'}. {l.get('subject') or l.get('name') or '—'}"
            if l.get("teacher"):
                line += f" ({l['teacher']})"
            if l.get("room") or l.get("cabinet"):
                line += f" — {l.get('room') or l.get('cabinet')}"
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
        snap = list(db().collection("attendance").where("studentId", "==", st["id"]).stream())
        records = [{"id": s.id, **s.to_dict()} for s in snap]
    except Exception:
        records = []

    if not records:
        await message.answer("📔 <b>Davomat</b>\n\nℹ️ Davomat ma'lumotlari hozircha yuklanmagan.")
        return
    records.sort(key=lambda x: x.get("date", ""), reverse=True)
    text = f"📔 <b>{st.get('fullName', '—')} — Davomat</b>\n\n"
    for r in records[:20]:
        status = r.get("status", "—")
        emoji = {"present": "✅", "absent": "❌", "late": "⏰", "excused": "🟡"}.get(status, "⚪️")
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
    my_rank = next((i + 1 for i, r in enumerate(rating) if r["id"] == st["id"]), None)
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
        me = " ← <b>siz</b>" if r["id"] == st["id"] else ""
        text += f"{medals[i] if i < 3 else f'{i + 1}.'} {r['fullName']} — <b>{r['totalPoints']}</b> ball{me}\n"
    text += "\n💰 Oy g'olibiga — <b>Pul mukofoti</b>!"
    await message.answer(text)


@router.message(F.text.in_(DAILY_GRADES_BTNS), _ROLE)
async def daily_grades_pick_day(message: Message):
    from bot.keyboards.inline import day_picker
    await message.answer(t("pick_day", tg_id=message.from_user.id), reply_markup=day_picker())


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
    subjects = _subjects_for_day(st.get("classId", "9-A"), day_name)
    if not subjects:
        await callback.message.edit_text(f"📅 <b>{day_name}, {date.strftime('%d.%m.%Y')}</b>\n\nBu kuni jadvalda dars yo'q.")
        await callback.answer()
        return
    text = _build_text(st["id"], subjects, date.strftime("%Y-%m-%d"), tg_id, date_label=date.strftime("%d.%m.%Y"), title=f"📅 <b>{day_name}, {date.strftime('%d.%m.%Y')}</b>")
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
    if stats["avg"] >= 8: badges.append("🏅 A'lochi")
    if stats["avg"] >= 9: badges.append("⭐️ Ajoyib natija")
    if comp["questPoints"] >= 50: badges.append("🎯 Topshiriq ustasi")
    if comp["quizPoints"] >= 40: badges.append("📝 Test chempioni")
    if stats["best"] == 10: badges.append("💯 Yuz foiz")
    text += "\n<b>🎁 Nishonlar:</b>\n" + "\n".join(f"• {b}" for b in badges) if badges else "\n💪 Topshiriqlar va testlar orqali nishonlar to'plang!"
    await message.answer(text)
