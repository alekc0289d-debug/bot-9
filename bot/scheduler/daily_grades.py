"""Kunlik baholar hisoboti + To'lov eslatmasi (ta'til paytida to'xtaydi)."""

import asyncio
import logging

from aiogram.exceptions import TelegramForbiddenError
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger

from bot.locales.loader import get_user_lang, t
from bot.utils.db_helpers import (
    get_all_students,
    get_grades,
    get_schedule,
    get_settings,
    is_holiday_active,
    mark_bot_blocked,
)
from bot.utils.helpers import TASHKENT_TZ, format_score, lesson_num, now_tashkent, today_uz
from firebase_client import db

log = logging.getLogger(__name__)
_scheduler: AsyncIOScheduler | None = None


def _get_bot():
    from bot.instance import bot
    return bot


def _subjects_for_day(class_id: str, day_name: str) -> list[str]:
    lessons = [
        l for l in get_schedule(class_id)
        if (l.get("dayOfWeek") or l.get("day")) == day_name
    ]
    lessons.sort(key=lesson_num)
    seen, subjects = set(), []
    for l in lessons:
        subj = l.get("subject") or l.get("name")
        if subj and subj not in seen:
            seen.add(subj)
            subjects.append(subj)
    return subjects


def _build_text(
    student_id: str,
    subjects: list[str],
    date_str: str,
    tg_id: int | None,
    date_label: str,
    title: str | None = None,
) -> str:
    all_grades = get_grades(student_id, limit=None)
    by_subj: dict[str, list[str]] = {}
    for g in all_grades:
        if g.get("date") == date_str and g.get("subject") in subjects:
            by_subj.setdefault(g["subject"], []).append(format_score(g))

    no_grade = t("no_grade_today", tg_id=tg_id)
    header = title or f"📊 <b>Bugungi baholar</b> ({date_label})"
    lines = [header, ""]
    for subj in subjects:
        scores = by_subj.get(subj)
        val = ", ".join(scores) if scores else no_grade
        lines.append(f"• {subj}: <b>{val}</b>")
    return "\n".join(lines)


def _is_month_paid(student_id: str) -> tuple[bool, int]:
    month = now_tashkent().strftime("%Y-%m")
    cfg = get_settings()
    fee = int(cfg.get("monthlyFee") or 2000)
    try:
        doc = db().collection("payments").document(f"{month}_{student_id}").get()
        if doc.exists and (doc.to_dict() or {}).get("paid"):
            return True, fee
    except Exception:
        pass
    return False, fee


def payment_reminder_kb(role: str, tg_id: int | None) -> InlineKeyboardMarkup:
    lang = get_user_lang(tg_id) if tg_id else "uz"
    btn_txt = (
        "💳 Оплатить"
        if lang == "ru"
        else ("💳 Тўлов қилиш" if lang == "uz-cyrl" else "💳 To'lov qilish")
    )
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=btn_txt, callback_data=f"pay_info:{role}")]
    ])


def grade_message_with_payment(
    st: dict,
    tg_id: int | None,
    role: str = "student",
    title: str | None = None,
) -> tuple[str, InlineKeyboardMarkup | None]:
    text = today_grades_text(st, tg_id, title=title)
    paid, fee = _is_month_paid(st["id"])
    if paid:
        return text, None

    lang = get_user_lang(tg_id) if tg_id else "uz"
    if lang == "ru":
        note = f"\n\n💳 <i>Напоминание: ежемесячный взнос {fee:,} сум ещё не оплачен.</i>"
    elif lang == "uz-cyrl":
        note = f"\n\n💳 <i>Эслатма: жорий ой учун {fee:,} сўм тўлов ҳали қилинмаган.</i>"
    else:
        note = f"\n\n💳 <i>Eslatma: joriy oy uchun {fee:,} so'm to'lov hali qilinmagan.</i>"

    return text + note, payment_reminder_kb(role, tg_id)


def today_grades_text(st: dict, tg_id: int | None, title: str | None = None) -> str:
    now = now_tashkent()
    date_str = now.strftime("%Y-%m-%d")
    date_label = now.strftime("%d.%m.%Y")
    day_name = today_uz()
    class_id = st.get("classId", "9-A")

    subjects = _subjects_for_day(class_id, day_name)
    if not subjects:
        header = title or f"📊 <b>Bugungi baholar</b> ({date_label})"
        return f"{header}\n\nBugun dars jadvali yo'q."

    return _build_text(st["id"], subjects, date_str, tg_id, date_label=date_label, title=title)


async def send_daily_grades():
    try:
        s = get_settings()
        if is_holiday_active(s):
            log.info("send_daily_grades o'tkazib yuborildi — ta'til rejimi faol")
            return

        class_id = s.get("className", "9-A")
        day_name = today_uz()
        subjects = _subjects_for_day(class_id, day_name)
        if not subjects:
            log.info("send_daily_grades: bugun (%s) dars yo'q", day_name)
            return

        now = now_tashkent()
        date_str = now.strftime("%Y-%m-%d")
        date_label = now.strftime("%d.%m.%Y")

        bot = _get_bot()
        sent = 0
        for st in get_all_students(class_id):
            st_tg = st.get("tgId")
            p_tg = st.get("parentTgId")
            targets = []
            if st_tg and not st.get("botBlocked"):
                targets.append((int(st_tg), "student", None))
            if p_tg and not st.get("parentBotBlocked") and p_tg != st_tg:
                targets.append((int(p_tg), "parent", f"📊 <b>{st.get('fullName')} — bugungi baholar</b> ({date_label})"))
            if not targets:
                continue

            paid, fee = _is_month_paid(st["id"])

            for chat_id, role, title in targets:
                text = _build_text(st["id"], subjects, date_str, chat_id, date_label=date_label, title=title)
                kb = None
                if not paid:
                    lang = get_user_lang(chat_id)
                    if lang == "ru":
                        text += f"\n\n💳 <i>Напоминание: ежемесячный взнос {fee:,} сум ещё не оплачен.</i>"
                    elif lang == "uz-cyrl":
                        text += f"\n\n💳 <i>Эслатма: жорий ой учун {fee:,} сўм тўлов ҳали қилинмаган.</i>"
                    else:
                        text += f"\n\n💳 <i>Eslatma: joriy oy uchun {fee:,} so'm to'lov hali qilinmagan.</i>"
                    kb = payment_reminder_kb(role, chat_id)

                try:
                    await bot.send_message(chat_id, text, reply_markup=kb)
                    sent += 1
                    await asyncio.sleep(0.05)
                except TelegramForbiddenError:
                    mark_bot_blocked(chat_id, True)
                except Exception as e:
                    log.warning("daily_grades yuborilmadi (%s): %s", chat_id, e)

        log.info("✅ Kunlik baholar yuborildi: %s ta xabar", sent)
    except Exception as e:
        log.error("send_daily_grades xato: %s", e)


def start():
    global _scheduler
    if _scheduler:
        return _scheduler
    _scheduler = AsyncIOScheduler(timezone=TASHKENT_TZ)
    _scheduler.add_job(
        send_daily_grades,
        CronTrigger(hour=13, minute=0, timezone=TASHKENT_TZ),
        id="daily_grades_report",
    )
    _scheduler.start()
    return _scheduler


def stop():
    global _scheduler
    if _scheduler:
        _scheduler.shutdown()
        _scheduler = None
