"""Kunlik vazifalar + Davomat, To'lov va Saytdan kelgan buyruqlar."""

import asyncio
import logging
from datetime import datetime, timezone

from aiogram.exceptions import TelegramForbiddenError
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.interval import IntervalTrigger

from bot.config import ADMIN_TG_ID
from bot.utils.db_helpers import (
    calc_student_stats,
    get_all_students,
    get_schedule,
    get_settings,
    get_student,
    is_holiday_active,
    mark_bot_blocked,
)
from bot.utils.helpers import TASHKENT_TZ, lesson_num, now_tashkent, today_uz
from firebase_client import db

log = logging.getLogger(__name__)
_scheduler: AsyncIOScheduler | None = None


def _get_bot():
    from bot.instance import bot
    return bot


async def _safe_send(bot, tg_id: int, text: str):
    try:
        await bot.send_message(int(tg_id), text)
    except TelegramForbiddenError:
        mark_bot_blocked(int(tg_id), True)
    except Exception as e:
        log.warning("Xabar yuborilmadi (%s): %s", tg_id, e)


async def dispatch_pending_notifications():
    """Davomat, To'lov cheklari va Admin paneldan kelgan buyruqlarni bajaradi."""
    bot = _get_bot()
    client = db()

    # 1. Davomat xabarlari
    try:
        att_docs = list(client.collection("attendance").where("notified", "==", False).limit(50).stream())
        for doc in att_docs:
            data = doc.to_dict() or {}
            sid = data.get("studentId")
            st = get_student(sid) if sid else None
            status = data.get("status", "")
            date_str = data.get("date", "—")
            status_uz = {
                "absent": "❌ Darsga kelmadi",
                "late": "⏰ Darsga kechikdi",
                "excused": "🟡 Sababli kelmadi",
                "present": "✅ Darsga keldi",
            }.get(status, status)

            if st and st.get("parentTgId") and not st.get("parentBotBlocked"):
                await _safe_send(
                    bot,
                    st["parentTgId"],
                    f"📔 <b>Davomat xabarnomasi</b>\n\n"
                    f"👦 Farzandingiz: <b>{st.get('fullName', '—')}</b>\n"
                    f"📅 Sana: <b>{date_str}</b>\n"
                    f"Holat: <b>{status_uz}</b>",
                )
                await asyncio.sleep(0.05)
            doc.reference.set({"notified": True}, merge=True)
    except Exception as e:
        log.warning("dispatch attendance xato: %s", e)

    # 2. To'lov cheklari
    try:
        pay_docs = list(client.collection("payments").where("notified", "==", False).limit(50).stream())
        for doc in pay_docs:
            data = doc.to_dict() or {}
            if data.get("paid"):
                sid = data.get("studentId")
                st = get_student(sid) if sid else None
                month = data.get("month", "—")
                amount = int(data.get("amount") or 2000)
                if st:
                    msg = (
                        f"✅ <b>Oylik to'lov qabul qilindi!</b>\n\n"
                        f"👤 O'quvchi: <b>{st.get('fullName', '—')}</b>\n"
                        f"🗓 Oy: <b>{month}</b>\n"
                        f"💰 Summa: <b>{amount:,} so'm</b>\n\n"
                        "Rahmat! Mablag' server va oylik Pul mukofoti fondiga yo'naltirildi."
                    )
                    for tg in (st.get("tgId"), st.get("parentTgId")):
                        if tg:
                            await _safe_send(bot, tg, msg)
                            await asyncio.sleep(0.05)
            doc.reference.set({"notified": True}, merge=True)
    except Exception as e:
        log.warning("dispatch payments xato: %s", e)

    # 3. Admin paneldan yuborilgan tezkor buyruqlar (masalan: To'lamaganlarga jarima xabari)
    try:
        cmd_docs = list(client.collection("bot_commands_queue").where("done", "==", False).limit(10).stream())
        for cdoc in cmd_docs:
            cdata = cdoc.to_dict() or {}
            if cdata.get("type") == "send_unpaid_penalties":
                from bot.scheduler.monthly import send_unpaid_month_end_penalties
                await send_unpaid_month_end_penalties(target_month=cdata.get("month"), force=True)
            cdoc.reference.set({"done": True, "executedAt": datetime.now(timezone.utc)}, merge=True)
    except Exception as e:
        log.warning("bot_commands_queue xato: %s", e)


async def send_morning_schedule():
    try:
        s = get_settings()
        if is_holiday_active(s):
            log.info("send_morning_schedule o'tkazib yuborildi — ta'til rejimi")
            return
        gid = s.get("classGroupId")
        if not gid:
            return
        lessons = get_schedule(s.get("className", "9-A"))
        today = today_uz()
        today_lessons = [l for l in lessons if (l.get("dayOfWeek") or l.get("day")) == today]
        if not today_lessons:
            return

        text = f"❄️🌅 <b>Xayrli tong!</b>\n\n📅 <b>Bugun ({today}):</b>\n\n"
        for l in sorted(today_lessons, key=lesson_num):
            text += f"{lesson_num(l) or '—'}. {l.get('subject') or '—'}\n"
        await _get_bot().send_message(int(gid), text)
    except Exception as e:
        log.error("send_morning_schedule xato: %s", e)


async def send_evening_report():
    if not ADMIN_TG_ID:
        return
    try:
        s = get_settings()
        if is_holiday_active(s):
            return
        students = get_all_students(s.get("className", "9-A"))
        avgs = [calc_student_stats(st["id"])["avg"] for st in students]
        avgs = [a for a in avgs if a > 0]
        avg = round(sum(avgs) / len(avgs), 2) if avgs else 0
        text = (
            f"📊 <b>Kunlik hisobot</b>\n"
            f"🗓 {now_tashkent().strftime('%d.%m.%Y')}\n\n"
            f"👥 O'quvchilar: {len(students)}\n"
            f"📈 O'rtacha: {avg}\n"
        )
        await _get_bot().send_message(ADMIN_TG_ID, text)
    except Exception as e:
        log.error("send_evening_report xato: %s", e)


async def send_homework_reminder():
    try:
        s = get_settings()
        if is_holiday_active(s):
            return
        students = get_all_students(s.get("className", "9-A"))
        for st in students:
            tg = st.get("tgId")
            if not tg or st.get("botBlocked"):
                continue
            await _safe_send(
                _get_bot(),
                tg,
                "📚 <b>Uy vazifasini unutmang!</b>\nBugungi vazifalarni tekshiring.",
            )
            await asyncio.sleep(0.25)
    except Exception as e:
        log.error("send_homework_reminder xato: %s", e)


def start():
    global _scheduler
    if _scheduler:
        return _scheduler

    _scheduler = AsyncIOScheduler(timezone=TASHKENT_TZ)
    _scheduler.add_job(send_morning_schedule, CronTrigger(hour=7, minute=0, timezone=TASHKENT_TZ), id="morning_schedule")
    _scheduler.add_job(send_evening_report, CronTrigger(hour=16, minute=0, timezone=TASHKENT_TZ), id="evening_report")
    _scheduler.add_job(send_homework_reminder, CronTrigger(hour=18, minute=0, timezone=TASHKENT_TZ), id="homework_reminder")
    _scheduler.add_job(dispatch_pending_notifications, IntervalTrigger(minutes=1), id="pending_notifications", max_instances=1, coalesce=True)
    _scheduler.start()
    return _scheduler


def stop():
    global _scheduler
    if _scheduler:
        _scheduler.shutdown()
        _scheduler = Noneass
