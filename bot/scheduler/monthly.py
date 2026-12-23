"""Oylik vazifalar — Pul mukofoti g'olibini e'lon qilish va To'lamaganlarga jarima xabari."""

import asyncio
import logging
from datetime import datetime, timezone

from aiogram.exceptions import TelegramForbiddenError
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger

from bot.config import ADMIN_TG_ID
from bot.keyboards import inline
from bot.locales.loader import get_user_lang
from bot.scheduler.daily_grades import payment_reminder_kb
from bot.utils.db_helpers import (
    get_all_students,
    get_monthly_points,
    get_settings,
    get_student,
    mark_bot_blocked,
    uz_month_name,
)
from bot.utils.helpers import TASHKENT_TZ, escape_html, now_tashkent
from firebase_client import db

log = logging.getLogger(__name__)
_scheduler: AsyncIOScheduler | None = None

WINNER_NOTE = (
    "\n\n💰 <b>Pul mukofoti</b> administrator tomonidan tez orada beriladi va "
    "tasdiqlovchi hisobot guruhga yuboriladi."
)


def _get_bot():
    from bot.instance import bot
    return bot


async def send_unpaid_month_end_penalties(target_month: str | None = None, force: bool = False):
    """
    Oy oxirgi kunida (yoki admin saytdan qo'lda bossa) to'lov qilmagan
    o'quvchi va ota-onasiga shartlar buzilgani va jarima haqida xabar yuboradi.
    """
    try:
        s = get_settings()
        if not force and not s.get("penaltyEnabled", True):
            log.info("send_unpaid_month_end_penalties o'chirilgan")
            return

        now = now_tashkent()
        month_str = target_month or now.strftime("%Y-%m")
        try:
            m_num = int(month_str.split("-")[1])
        except Exception:
            m_num = now.month
        month_uz = uz_month_name(m_num)

        class_id = s.get("className", "9-A")
        fee = int(s.get("monthlyFee") or 2000)
        penalty_amount = int(s.get("penaltyAmount") or 20000)
        deadline = str(s.get("penaltyDeadline") or "").strip() or f"{month_str} oxirigacha"
        terms_url = str(s.get("termsUrl") or "https://school-65-uz.netlify.app/terms").strip()

        client = db()
        bot = _get_bot()
        students = get_all_students(class_id)

        unpaid_students = 0
        sent_msgs = 0

        for st in students:
            sid = st["id"]
            p_ref = client.collection("payments").document(f"{month_str}_{sid}")
            p_snap = p_ref.get()
            pdata = p_snap.to_dict() if p_snap.exists else {}

            if pdata.get("paid"):
                continue
            if not force and pdata.get("penaltyNotified"):
                continue

            unpaid_students += 1
            p_ref.set({
                "studentId": sid,
                "fullName": st.get("fullName", ""),
                "classId": class_id,
                "month": month_str,
                "paid": False,
                "penaltyApplied": True,
                "penaltyAmount": penalty_amount,
                "penaltyDeadline": deadline,
                "penaltyNotified": True,
                "updatedAt": datetime.now(timezone.utc),
            }, merge=True)

            name_html = escape_html(st.get("fullName") or "o'quvchi")

            # 1) Ota-onaga xabar
            p_tg = st.get("parentTgId")
            if p_tg and not st.get("parentBotBlocked"):
                lang = get_user_lang(int(p_tg))
                if lang == "ru":
                    p_txt = (
                        f"⚠️ <b>Нарушены условия использования!</b>\n\n"
                        f"Ваш ребёнок (<b>{name_html}</b>) не произвёл оплату за <b>{month_uz}</b> ({fee:,} сум), "
                        f"поэтому условия пользования сайтом нарушены.\n\n"
                        f"📜 Условия: {terms_url}\n"
                        f"💸 Штраф: <b>{penalty_amount:,} сум</b>\n"
                        f"📅 Крайний срок: до <b>{escape_html(deadline)}</b>"
                    )
                elif lang == "uz-cyrl":
                    p_txt = (
                        f"⚠️ <b>Фойдаланувчи шартлари бузилди!</b>\n\n"
                        f"Сизнинг фарзандингиз (<b>{name_html}</b>) <b>{month_uz}</b> ойи тўловини ({fee:,} сўм) "
                        f"амалга оширмагани учун сайт фойдаланувчи шартларини бузди.\n\n"
                        f"📜 Сайт фойдаланувчи шартлари: {terms_url}\n"
                        f"💸 Жарима: <b>{penalty_amount:,} сўм</b>\n"
                        f"📅 Охирги муддат: <b>{escape_html(deadline)}</b> гача"
                    )
                else:
                    p_txt = (
                        f"⚠️ <b>Foydalanuvchi shartlari buzildi!</b>\n\n"
                        f"Sizning farzandingiz (<b>{name_html}</b>) <b>{month_uz}</b> oyi to'lovini ({fee:,} so'm) "
                        f"amalga oshirmagani uchun sayt foydalanuvchi shartlarini buzdi.\n\n"
                        f"📜 Sayt foydalanuvchi shartlari: {terms_url}\n"
                        f"💸 Jarima: <b>{penalty_amount:,} so'm</b>\n"
                        f"📅 Oxirgi muddat: <b>{escape_html(deadline)}</b> gacha"
                    )
                try:
                    await bot.send_message(
                        int(p_tg),
                        p_txt,
                        reply_markup=payment_reminder_kb("parent", int(p_tg)),
                        disable_web_page_preview=True,
                    )
                    sent_msgs += 1
                    await asyncio.sleep(0.06)
                except TelegramForbiddenError:
                    mark_bot_blocked(int(p_tg), True)
                except Exception as e:
                    log.warning("penalty parent xato (%s): %s", p_tg, e)

            # 2) O'quvchiga xabar
            s_tg = st.get("tgId")
            if s_tg and not st.get("botBlocked") and s_tg != p_tg:
                lang = get_user_lang(int(s_tg))
                if lang == "ru":
                    s_txt = (
                        f"⚠️ <b>Нарушены условия использования!</b>\n\n"
                        f"Уважаемый(ая) <b>{name_html}</b>, вы не оплатили подписку за <b>{month_uz}</b> ({fee:,} сум) "
                        f"и нарушили условия пользования сайтом.\n\n"
                        f"📜 Условия: {terms_url}\n"
                        f"💸 Штраф: <b>{penalty_amount:,} сум</b>\n"
                        f"📅 Крайний срок: до <b>{escape_html(deadline)}</b>"
                    )
                elif lang == "uz-cyrl":
                    s_txt = (
                        f"⚠️ <b>Фойдаланувчи шартлари бузилди!</b>\n\n"
                        f"Ҳурматли <b>{name_html}</b>, сиз <b>{month_uz}</b> ойи тўловини ({fee:,} сўм) "
                        f"амалга оширмаганингиз учун сайт фойдаланувчи шартларини буздингиз.\n\n"
                        f"📜 Сайт фойдаланувчи шартлари: {terms_url}\n"
                        f"💸 Жарима: <b>{penalty_amount:,} сўм</b>\n"
                        f"📅 Охирги муддат: <b>{escape_html(deadline)}</b> гача"
                    )
                else:
                    s_txt = (
                        f"⚠️ <b>Foydalanuvchi shartlari buzildi!</b>\n\n"
                        f"Hurmatli <b>{name_html}</b>, siz <b>{month_uz}</b> oyi to'lovini ({fee:,} so'm) "
                        f"amalga oshirmaganingiz uchun sayt foydalanuvchi shartlarini buzdingiz.\n\n"
                        f"📜 Sayt foydalanuvchi shartlari: {terms_url}\n"
                        f"💸 Jarima: <b>{penalty_amount:,} so'm</b>\n"
                        f"📅 Oxirgi muddat: <b>{escape_html(deadline)}</b> gacha"
                    )
                try:
                    await bot.send_message(
                        int(s_tg),
                        s_txt,
                        reply_markup=payment_reminder_kb("student", int(s_tg)),
                        disable_web_page_preview=True,
                    )
                    sent_msgs += 1
                    await asyncio.sleep(0.06)
                except TelegramForbiddenError:
                    mark_bot_blocked(int(s_tg), True)
                except Exception as e:
                    log.warning("penalty student xato (%s): %s", s_tg, e)

        if ADMIN_TG_ID:
            try:
                await bot.send_message(
                    ADMIN_TG_ID,
                    f"⚠️ <b>Jarima xabarnomasi ({month_uz})</b>\n\n"
                    f"To'lamagan o'quvchilar: <b>{unpaid_students}</b> ta\n"
                    f"Yuborilgan xabarlar: <b>{sent_msgs}</b> ta\n"
                    f"Jarima: <b>{penalty_amount:,} so'm</b> · Muddat: <b>{escape_html(deadline)}</b>",
                )
            except Exception:
                pass
    except Exception as e:
        log.error("send_unpaid_month_end_penalties xato: %s", e)


async def find_monthly_winner():
    try:
        s = get_settings()
        gid = s.get("classGroupId")
        month = now_tashkent().strftime("%B %Y")
        points = get_monthly_points()

        if not points:
            text = f"💰 <b>Oylik Pul mukofoti — {month}</b>\n\nBu oy hali hech kim bonus ball to'plamadi."
            if gid:
                await _get_bot().send_message(int(gid), text)
            return

        top = points[0]
        try:
            db().collection("premium_candidates").document(now_tashkent().strftime("%Y-%m")).set({
                "studentId": top["id"],
                "fullName": top["fullName"],
                "points": top.get("points", 0),
                "rewardType": "cash_prize",
                "month": month,
                "createdAt": datetime.now(timezone.utc),
                "status": "pending",
            })
        except Exception as e:
            log.error("premium_candidates saqlash xato: %s", e)

        group_text = (
            f"❄️🎉 <b>Oylik Pul mukofoti g'olibi — {month}</b>\n\n"
            f"🥇 <b>{top['fullName']}</b>\n"
            f"⭐️ To'plagan bonus ball: <b>{top.get('points', 0)}</b>\n\n"
            f"<b>Top 5:</b>\n"
        )
        for i, r in enumerate(points[:5], 1):
            group_text += f"{i}. {r['fullName']} — {r.get('points', 0)} ball\n"
        group_text += WINNER_NOTE

        if gid:
            try:
                await _get_bot().send_message(int(gid), group_text)
            except Exception as e:
                log.error("monthly winner guruhga yuborilmadi: %s", e)

        winner_student = get_student(top["id"])
        winner_tg = (winner_student or {}).get("tgId")
        if winner_tg:
            try:
                await _get_bot().send_message(
                    int(winner_tg),
                    f"🎉 Tabriklaymiz! Siz <b>{month}</b> oyining eng faol o'quvchisi bo'ldingiz!" + WINNER_NOTE,
                )
            except TelegramForbiddenError:
                mark_bot_blocked(int(winner_tg), True)
            except Exception as e:
                log.error("monthly winner o'quvchiga yuborilmadi: %s", e)

        if ADMIN_TG_ID:
            admin_text = (
                f"💰 <b>Oylik Pul mukofoti g'olibi — {month}</b>\n\n"
                f"🥇 <b>{top['fullName']}</b>\n"
                f"⭐️ Ball: <b>{top.get('points', 0)}</b>\n\n"
                f"<b>Top 5:</b>\n"
            )
            for i, r in enumerate(points[:5], 1):
                admin_text += f"{i}. {r['fullName']} — {r.get('points', 0)} ball\n"

            await _get_bot().send_message(
                ADMIN_TG_ID,
                admin_text,
                reply_markup=inline.prize_actions(top["id"]),
            )
    except Exception as e:
        log.error("find_monthly_winner xato: %s", e)


async def month_end_report():
    if not ADMIN_TG_ID:
        return
    try:
        from bot.utils.db_helpers import calc_student_stats

        s = get_settings()
        class_id = s.get("className", "9-A")
        students = get_all_students(class_id)
        total_avg, n = 0, 0
        for st in students:
            stats = calc_student_stats(st["id"])
            if stats["avg"] > 0:
                total_avg += stats["avg"]
                n += 1
        text = (
            f"📊 <b>Oy yakuni</b>\n🗓 {now_tashkent().strftime('%B %Y')}\n\n"
            f"👥 O'quvchilar: {len(students)}\n"
            f"📈 O'rtacha: {round(total_avg / n, 2) if n else 0}\n"
        )
        await _get_bot().send_message(ADMIN_TG_ID, text)
    except Exception as e:
        log.error("month_end_report xato: %s", e)


def start():
    global _scheduler
    if _scheduler:
        return _scheduler
    _scheduler = AsyncIOScheduler(timezone=TASHKENT_TZ)
    _scheduler.add_job(find_monthly_winner, CronTrigger(day="last", hour=13, timezone=TASHKENT_TZ), id="find_monthly_winner")
    _scheduler.add_job(send_unpaid_month_end_penalties, CronTrigger(day="last", hour=18, timezone=TASHKENT_TZ), id="send_unpaid_month_end_penalties")
    _scheduler.add_job(month_end_report, CronTrigger(day="last", hour=20, timezone=TASHKENT_TZ), id="month_end_report")
    _scheduler.start()
    return _scheduler


def stop():
    global _scheduler
    if _scheduler:
        _scheduler.shutdown()
        _scheduler = None
