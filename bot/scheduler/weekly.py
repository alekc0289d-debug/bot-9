"""Haftalik vazifalar — bonus ballar va haftalik hisobot (ta'tilda jadval to'xtaydi)."""

import logging

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger

from bot.config import ADMIN_TG_ID
from bot.utils.db_helpers import (
    award_weekly_bonus,
    get_settings,
    is_holiday_active,
    weekly_ranking,
)
from bot.utils.helpers import TASHKENT_TZ

log = logging.getLogger(__name__)
_scheduler: AsyncIOScheduler | None = None


def _get_bot():
    from bot.instance import bot
    return bot


async def weekly_bonus_and_report():
    try:
        s = get_settings()
        if is_holiday_active(s):
            log.info("weekly_bonus o'tkazib yuborildi — ta'til rejimi")
            return
        class_id = s.get("className", "9-A")
        group_id = s.get("classGroupId")

        ranking = weekly_ranking(class_id)
        if not ranking:
            return

        awarded = award_weekly_bonus(ranking)

        text = "❄️📊 <b>Haftalik reyting</b>\n\n"
        medals = ["🥇", "🥈", "🥉"]
        for i, r in enumerate(ranking[:10]):
            prefix = medals[i] if i < 3 else f"{i + 1}."
            bonus = f" (+{(10, 5, 1)[i]} ball 💰)" if i < 3 else ""
            text += f"{prefix} {r['fullName']} — <b>{r['totalPoints']}</b> ball{bonus}\n"

        if awarded:
            text += (
                "\n💰 Yuqoridagi 3 nafar o'quvchiga oylik <b>Pul mukofoti</b> "
                "tanlovi uchun bonus ball qo'shildi."
            )

        if group_id:
            try:
                await _get_bot().send_message(int(group_id), text)
            except Exception as e:
                log.error("weekly report guruhga yuborilmadi: %s", e)

        if ADMIN_TG_ID:
            try:
                await _get_bot().send_message(ADMIN_TG_ID, text)
            except Exception as e:
                log.error("weekly report adminga yuborilmadi: %s", e)
    except Exception as e:
        log.error("weekly_bonus_and_report xato: %s", e)


async def monday_schedule():
    try:
        s = get_settings()
        if is_holiday_active(s):
            log.info("monday_schedule o'tkazib yuborildi — ta'til rejimi")
            return
        gid = s.get("classGroupId")
        if not gid:
            return
        from bot.utils.db_helpers import get_schedule
        from bot.utils.helpers import days_uz, lesson_num

        lessons = get_schedule(s.get("className", "9-A"))
        if not lessons:
            return

        text = "❄️📅 <b>Haftalik jadval</b>\n\n"
        by_day: dict = {}
        for l in lessons:
            day = l.get("dayOfWeek") or l.get("day") or "—"
            by_day.setdefault(day, []).append(l)

        for day in days_uz():
            if day not in by_day:
                continue
            text += f"<b>{day}</b>\n"
            for l in sorted(by_day[day], key=lesson_num):
                text += f"  {lesson_num(l) or '—'}. {l.get('subject')}\n"
            text += "\n"

        await _get_bot().send_message(int(gid), text)
    except Exception as e:
        log.error("monday_schedule xato: %s", e)


def start():
    global _scheduler
    if _scheduler:
        return _scheduler
    _scheduler = AsyncIOScheduler(timezone=TASHKENT_TZ)
    _scheduler.add_job(monday_schedule, CronTrigger(day_of_week="mon", hour=8, timezone=TASHKENT_TZ), id="monday_schedule")
    _scheduler.add_job(weekly_bonus_and_report, CronTrigger(day_of_week="sun", hour=20, timezone=TASHKENT_TZ), id="weekly_bonus_and_report")
    _scheduler.start()
    return _scheduler


def stop():
    global _scheduler
    if _scheduler:
        _scheduler.shutdown()
        _scheduler = None
