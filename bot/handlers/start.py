"""Handler: /start, /start mafia, /start viktorina, til tanlash, telefon raqam, rol aniqlash."""

import asyncio
import logging
from datetime import datetime, timezone

from aiogram import Bot, F, Router
from aiogram.enums import ChatType
from aiogram.filters import CommandObject, CommandStart
from aiogram.types import (
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
    WebAppInfo,
)

from bot.config import CLASS_NAME, MAFIA_APP_URL, VIKTORINA_APP_URL
from bot.keyboards import inline, reply
from bot.locales.loader import set_user_lang, t
from bot.utils.db_helpers import (
    get_settings,
    invalidate_user_cache,
    resolve_user,
    save_user_lang,
)
from bot.utils.helpers import format_phone, normalize_phone
from bot.utils.quests import evaluate_quests
from firebase_client import db

log = logging.getLogger(__name__)
router = Router()


@router.message(CommandStart())
async def cmd_start(message: Message, command: CommandObject, bot: Bot):
    if message.chat.type in (ChatType.GROUP, ChatType.SUPERGROUP):
        me = await bot.get_me()
        await message.answer(
            "❄️ Botni shaxsiy chatda ishga tushiring — guruhda shaxsiy menyu ko'rsatilmaydi.",
            reply_markup=inline.intro_start_button(me.username),
        )
        return

    tg_id = message.from_user.id
    args = (command.args or "").strip()

    # MAFIA — ro'yxatdan o'tish MAJBURIY EMAS (hamma darhol kira oladi!)
    if args == "mafia" or args.startswith("mafia_"):
        sub = args.split("_", 1)[1] if "_" in args else ""
        if sub.startswith("r") and len(sub) > 1:
            url = f"{MAFIA_APP_URL}?room={sub[1:]}"
        elif sub:
            class_gid = str((get_settings() or {}).get("classGroupId") or "").strip()
            if class_gid and sub == class_gid:
                await message.answer("⚠️ Mafia o'yini rasmiy sinf guruhida taqiqlangan!")
                return
            url = f"{MAFIA_APP_URL}?group={sub}"
        else:
            url = MAFIA_APP_URL

        kb = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="🕵️‍♂️ Qishki Mafiani ochish", web_app=WebAppInfo(url=url))]
        ])
        await message.answer(
            "🕵️‍♂️❄️ <b>Qishki Mafia: Sirli Shaharcha</b>\n\n"
            "O'yin xonasiga kirish uchun pastdagi tugmani bosing (ro'yxatdan o'tish shart emas!) 👇",
            reply_markup=kb,
        )
        return

    existing = await asyncio.to_thread(find_user_by_tg, tg_id)

    if args == "viktorina" and existing:
        kb = InlineKeyboardMarkup(inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="⚡ Viktorina Arenani ochish",
                    web_app=WebAppInfo(url=VIKTORINA_APP_URL),
                )
            ]
        ])
        await message.answer(
            "⚡ <b>Viktorina Arena</b>\n\n"
            "30 soniya kutish xonasi, personaj tanlash (🐺🦊🐉) va Blooket o'yinlari tayyor!\n"
            "Kirish uchun tugmani bosing 👇",
            reply_markup=kb,
            protect_content=True,
        )
        return

    if existing:
        await show_role_menu(message, existing)
        return

    await message.answer(
        "❄️ <b>Assalomu alaykum!</b>\n\n"
        "Qishki mavsumdagi Maktab Boshqaruv Botiga xush kelibsiz.\n\n"
        "🌐 Iltimos, tilni tanlang:",
    )
    await message.answer(
        "🌐 <b>Tilni tanlang</b> / <b>Выберите язык</b>",
        reply_markup=inline.language_keyboard(),
    )


@router.callback_query(F.data.startswith("lang:"))
async def handle_lang(callback: CallbackQuery):
    lang = callback.data.split(":")[1]
    tg_id = callback.from_user.id

    set_user_lang(tg_id, lang)
    await asyncio.to_thread(save_user_lang, tg_id, lang)
    await callback.message.edit_text(t("lang_selected", tg_id=tg_id))

    existing = await asyncio.to_thread(find_user_by_tg, tg_id)
    if existing:
        role = existing.get("role", "student")
        await callback.message.answer(
            t("menu_title", tg_id=tg_id),
            reply_markup=reply.get_menu_by_role(role, tg_id),
        )
    else:
        await callback.message.answer(
            t("share_phone_prompt", tg_id=tg_id),
            reply_markup=reply.phone_keyboard(tg_id),
        )
    await callback.answer()


@router.message(F.contact)
async def handle_contact(message: Message):
    tg_id = message.from_user.id
    phone = message.contact.phone_number

    if message.contact.user_id != tg_id:
        await message.answer(t("share_own_phone", tg_id=tg_id))
        return

    normalized = normalize_phone(phone)
    await message.answer(
        t("phone_received", tg_id=tg_id, phone=format_phone(normalized))
    )

    user = await asyncio.to_thread(find_user_by_phone, normalized)
    if not user:
        await message.answer(t("user_not_found", tg_id=tg_id))
        return

    await asyncio.to_thread(
        save_user_tg,
        user["id"],
        tg_id,
        normalized,
        user.get("role", "student"),
        user.get("_coll"),
    )
    invalidate_user_cache(tg_id)
    await show_role_menu(message, user, normalized)


async def show_role_menu(message_or_user, user: dict, phone: str = None):
    from_user = getattr(message_or_user, "from_user", None)
    tg_id = from_user.id if from_user else user.get("tgId")
    role = user.get("role", "student")
    name = user.get("fullName") or user.get("name") or "Foydalanuvchi"
    class_name = user.get("classId") or CLASS_NAME

    role_key = {
        "student": "role_student",
        "parent": "role_parent",
        "teacher": "role_teacher",
        "admin": "role_admin",
    }.get(role, "role_student")

    text = (
        f"{t(role_key, tg_id=tg_id)}\n\n"
        + t("welcome_user", tg_id=tg_id, name=name, class_name=class_name)
        + "\n\n"
        + t("menu_title", tg_id=tg_id)
    )
    menu = reply.get_menu_by_role(role, tg_id)
    await message_or_user.answer(text, reply_markup=menu)


def find_user_by_tg(tg_id: int):
    return resolve_user(tg_id)


def find_user_by_phone(phone: str):
    try:
        client = db()
        for field in ("phone", "motherPhone", "fatherPhone"):
            snap = list(
                client.collection("students")
                .where(field, "==", phone)
                .limit(1)
                .stream()
            )
            if snap:
                data = snap[0].to_dict()
                data["id"] = snap[0].id
                data["_coll"] = "students"
                data["role"] = "student" if field == "phone" else "parent"
                return data

        snap = list(
            client.collection("staff")
            .where("phone", "==", phone)
            .limit(1)
            .stream()
        )
        if snap:
            data = snap[0].to_dict()
            data["id"] = snap[0].id
            data["_coll"] = "staff"
            data["role"] = data.get("role") or "teacher"
            return data
    except Exception as e:
        log.error("find_user_by_phone xato: %s", e)
    return None


def save_user_tg(
    user_id: str,
    tg_id: int,
    phone: str,
    role: str = "student",
    coll: str | None = None,
):
    try:
        client = db()
        now = datetime.now(timezone.utc)
        colls = (coll,) if coll else ("students", "staff", "users")

        for c in colls:
            ref = client.collection(c).document(user_id)
            snap = ref.get()
            if not snap.exists:
                continue
            if role == "parent":
                data = {
                    "parentTgId": tg_id,
                    "parentBotBlocked": False,
                    "parentRegisteredAt": now,
                }
            else:
                data = {
                    "tgId": tg_id,
                    "botBlocked": False,
                    "phone": phone,
                    "registeredAt": now,
                }
            ref.set(data, merge=True)

            if c == "students":
                st = snap.to_dict()
                st["id"] = user_id
                st.update(data)
                try:
                    evaluate_quests(st, attempt_advance=False)
                except Exception as qe:
                    log.warning("save_user_tg quest check xato: %s", qe)
            return
    except Exception as e:
        log.error("save_user_tg xato: %s", e)
