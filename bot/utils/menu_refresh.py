"""Bot versiyasi oshganda barcha faol foydalanuvchilar menyusini avtomatik yangilash."""

import asyncio
import logging
from datetime import datetime, timezone

from aiogram import Bot
from aiogram.exceptions import TelegramForbiddenError

from bot.config import ADMIN_TG_ID, BOT_VERSION
from bot.keyboards import reply
from bot.locales.loader import get_user_lang, set_user_lang
from bot.utils.db_helpers import mark_bot_blocked
from firebase_client import db

log = logging.getLogger(__name__)


def _update_msg(tg_id: int) -> str:
    lang = get_user_lang(tg_id)
    if lang == "ru":
        return f"❄️ <b>Бот обновлён (v{BOT_VERSION})!</b>\n\nНовые кнопки и зимние игры добавлены в ваше меню 👇"
    if lang == "uz-cyrl":
        return f"❄️ <b>Бот янгиланди (v{BOT_VERSION})!</b>\n\nЯнги тугмалар ва қишки таътил ўйинлари менюингизга қўшилди 👇"
    return f"❄️ <b>Bot yangilandi (v{BOT_VERSION})!</b>\n\nYangi tugmalar va Qishki Ta'til o'yinlari menyuingizga qo'shildi 👇"


async def auto_refresh_menus(bot: Bot):
    """
    Firestore 'system/bot_menu_version' orqali har yangi BOT_VERSION da
    faqat 1 marta barcha foydalanuvchilarning Reply-menyusini yangilaydi.
    """
    client = db()
    ref = client.collection("system").document("bot_menu_version")
    try:
        snap = ref.get()
        if snap.exists and (snap.to_dict() or {}).get("version") == BOT_VERSION:
            return
    except Exception as e:
        log.warning("bot_menu_version o'qishda xato: %s", e)
        return

    targets: list[tuple[int, str]] = []
    seen_tg: set[int] = set()

    try:
        for d in client.collection("students").stream():
            st = d.to_dict() or {}
            st_tg = st.get("tgId")
            if st_tg and not st.get("botBlocked") and int(st_tg) not in seen_tg:
                seen_tg.add(int(st_tg))
                if st.get("lang"):
                    set_user_lang(int(st_tg), st["lang"])
                targets.append((int(st_tg), "student"))

            p_tg = st.get("parentTgId")
            if p_tg and not st.get("parentBotBlocked") and int(p_tg) not in seen_tg:
                seen_tg.add(int(p_tg))
                if st.get("parentLang"):
                    set_user_lang(int(p_tg), st["parentLang"])
                targets.append((int(p_tg), "parent"))

        for d in client.collection("staff").stream():
            sf = d.to_dict() or {}
            s_tg = sf.get("tgId")
            if s_tg and not sf.get("botBlocked") and int(s_tg) not in seen_tg:
                seen_tg.add(int(s_tg))
                if sf.get("lang"):
                    set_user_lang(int(s_tg), sf["lang"])
                targets.append((int(s_tg), sf.get("role") or "teacher"))

        if ADMIN_TG_ID and ADMIN_TG_ID not in seen_tg:
            seen_tg.add(ADMIN_TG_ID)
            targets.append((ADMIN_TG_ID, "admin"))
    except Exception as e:
        log.warning("auto_refresh_menus ro'yxat xato: %s", e)
        return

    sent = 0
    for tg_id, role in targets:
        try:
            await bot.send_message(
                tg_id,
                _update_msg(tg_id),
                reply_markup=reply.get_menu_by_role(role, tg_id),
            )
            sent += 1
            await asyncio.sleep(0.06)
        except TelegramForbiddenError:
            mark_bot_blocked(tg_id, True)
        except Exception as e:
            log.debug("Menyu yangilanmadi (%s): %s", tg_id, e)

    try:
        ref.set({
            "version": BOT_VERSION,
            "refreshedCount": sent,
            "updatedAt": datetime.now(timezone.utc),
        })
        log.info("✅ Avto-menyu yangilandi (v%s): %s ta foydalanuvchi", BOT_VERSION, sent)
    except Exception as e:
        log.warning("bot_menu_version saqlashda xato: %s", e)
