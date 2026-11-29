"""
Eski (himoyalanmagan) test ballarini bir martalik tozalash va
foydalanuvchilarga xabar yuborish.

'system/quiz_reset_miniapp' hujjati orqali FAQAT BIR MARTA bajariladi —
yangi himoyalangan Mini App ballariga hech qachon tegmaydi.
"""

import asyncio
import logging
from datetime import datetime, timezone

from aiogram import Bot
from aiogram.exceptions import TelegramForbiddenError

from bot.utils.db_helpers import get_student, mark_bot_blocked
from bot.utils.helpers import escape_html
from firebase_client import db

log = logging.getLogger(__name__)


async def reset_legacy_quiz_scores(bot: Bot):
    client = db()
    flag_ref = client.collection("system").document("quiz_reset_miniapp")
    flag_snap = flag_ref.get()
    if flag_snap.exists and flag_snap.to_dict().get("done") is True:
        return

    log.info("🧹 Eski test ballari tekshirilmoqda va tozalanmoqda...")
    now = datetime.now(timezone.utc)
    reset_count = 0
    notified_count = 0

    try:
        quiz_docs = list(client.collection("quiz_results").stream())
        for qdoc in quiz_docs:
            sid = qdoc.id
            data = qdoc.to_dict() or {}
            best = data.get("bestByTopic") or {}
            attempts = int(data.get("attemptsCount") or 0)

            has_legacy = (
                bool(best) and any((v or {}).get("mode") != "miniapp" for v in best.values())
            ) or (attempts > 0 and data.get("mode") != "miniapp")

            if not has_legacy:
                continue

            # 1) Test ballarini 0 ga tushirish
            qdoc.reference.set({
                "studentId": sid,
                "bestByTopic": {},
                "attemptsCount": 0,
                "mode": "miniapp",
                "legacyResetAt": now,
            })

            # 2) Testga bog'liq topshiriq ballarini (q2, q7) ham yechish
            qst_ref = client.collection("student_quests").document(sid)
            qst_snap = qst_ref.get()
            if qst_snap.exists:
                qst_data = qst_snap.to_dict() or {}
                completed = dict(qst_data.get("completed") or {})
                changed = False
                for qid in ("q2", "q7"):
                    if qid in completed:
                        completed.pop(qid, None)
                        changed = True
                if changed:
                    total_pts = sum(int(v.get("points") or 0) for v in completed.values())
                    qst_ref.set({
                        "studentId": sid,
                        "completed": completed,
                        "totalPoints": total_pts,
                        "updatedAt": now,
                    }, merge=True)

            reset_count += 1

            # 3) O'quvchiga Telegram orqali xabar yuborish
            st = get_student(sid)
            if not st:
                continue
            tg_id = st.get("tgId")
            if not tg_id:
                continue

            full_name = escape_html(st.get("fullName") or "o'quvchi")
            msg_text = (
                f"Assalomu alaykum, hurmatli <b>{full_name}</b>.\n\n"
                "Sizning test ishlayotganda AI dan foydalanganingizni payqab qoldik "
                "va sizning balingizni olib tashladik.\n\n"
                "🔒 Bundan buyon barcha testlar faqat himoyalangan "
                "<b>Telegram Mini App</b> orqali qat'iy nazorat ostida topshiriladi."
            )

            try:
                await bot.send_message(
                    chat_id=int(tg_id),
                    text=msg_text,
                    protect_content=True,
                )
                notified_count += 1
            except TelegramForbiddenError:
                mark_bot_blocked(int(tg_id), True)
            except Exception as e:
                log.warning("reset xabari yuborilmadi (%s): %s", tg_id, e)

            await asyncio.sleep(0.08)

        flag_ref.set({
            "done": True,
            "resetCount": reset_count,
            "notifiedCount": notified_count,
            "executedAt": now,
        })
        log.info(
            "✅ Eski test ballari tozalandi: %s o'quvchi, xabar yuborildi: %s ta",
            reset_count,
            notified_count,
        )
    except Exception as e:
        log.error("reset_legacy_quiz_scores xato: %s", e)
