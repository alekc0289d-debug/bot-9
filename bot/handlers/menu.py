"""Asosiy menyu — barcha rol tugmalarini marshrutlash (3 tilda)."""

import logging

from aiogram import F, Router
from aiogram.enums import ChatType
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup, Message

from bot.keyboards import inline, reply
from bot.locales.loader import get_user_lang, t
from bot.utils.btn_texts import variants
from bot.utils.db_helpers import get_rating, get_schedule, get_settings, resolve_user
from bot.utils.helpers import days_uz, format_phone, lesson_num, today_uz

log = logging.getLogger(__name__)
router = Router()

AI_BTNS = variants("btn_ai")
SETTINGS_BTNS = variants("btn_settings")


def _resolve_user(tg_id: int) -> dict | None:
    return resolve_user(tg_id)


@router.message(Command("menu"))
async def cmd_menu(message: Message):
    tg_id = message.from_user.id
    user = _resolve_user(tg_id)
    if not user:
        await message.answer(t("user_not_found", tg_id=tg_id))
        return
    role = user.get("role", "student")
    name = user.get("fullName") or user.get("name") or "Foydalanuvchi"
    class_name = user.get("classId", "9-A")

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
    await message.answer(text, reply_markup=reply.get_menu_by_role(role, tg_id))


@router.message(Command("help"))
async def cmd_help(message: Message):
    tg_id = message.from_user.id
    if message.chat.type in (ChatType.GROUP, ChatType.SUPERGROUP):
        await message.answer(t("help_group", tg_id=tg_id))
        return

    lang = get_user_lang(tg_id)
    if lang == "ru":
        text = (
            "❄️ <b>Помощь</b>\n\n"
            "• /start — запуск\n"
            "• /menu — главное меню\n"
            "• /qanday — как работает бот и рейтинг\n"
            "• /topshiriqlar — последовательные задания\n"
            "• /testlar — тесты по предметам\n"
            "• /language — сменить язык (uz / ўз / ru)\n"
            "• /help — помощь"
        )
    elif lang == "uz-cyrl":
        text = (
            "❄️ <b>Ёрдам</b>\n\n"
            "• /start — бошлаш\n"
            "• /menu — асосий меню\n"
            "• /qanday — бот ва рейтинг қандай ишлаши\n"
            "• /topshiriqlar — кетма-кет топшириқлар\n"
            "• /testlar — билим тестлари\n"
            "• /language — тилни ўзгартириш (uz / ўз / ru)\n"
            "• /help — ёрдам"
        )
    else:
        text = (
            "❄️ <b>Yordam</b>\n\n"
            "• /start — boshlash\n"
            "• /menu — asosiy menyu\n"
            "• /qanday — bot va reyting qanday ishlashi\n"
            "• /topshiriqlar — ketma-ket topshiriqlar\n"
            "• /testlar — bilim testlari\n"
            "• /language — tilni o'zgartirish (uz / ўз / ru)\n"
            "• /help — yordam"
        )
    await message.answer(text)


@router.message(Command("jadval"), F.chat.type.in_({ChatType.GROUP, ChatType.SUPERGROUP}))
async def cmd_group_schedule(message: Message):
    s = get_settings()
    class_id = s.get("className", "9-A")
    lessons = get_schedule(class_id)
    if not lessons:
        await message.answer(f"📅 {class_id} jadvali hozircha yuklanmagan.")
        return

    by_day: dict = {}
    for l in lessons:
        day = l.get("dayOfWeek") or l.get("day") or "—"
        by_day.setdefault(day, []).append(l)

    today = today_uz()
    text = f"❄️ <b>{class_id} — Haftalik jadval</b>\n\n"
    for day in days_uz():
        if day not in by_day:
            continue
        mark = " 🔸" if day == today else ""
        text += f"<b>{day}{mark}</b>\n"
        for l in sorted(by_day[day], key=lesson_num):
            text += f"  {lesson_num(l) or '—'}. {l.get('subject')}\n"
        text += "\n"

    await message.answer(text)


@router.message(Command("reyting"), F.chat.type.in_({ChatType.GROUP, ChatType.SUPERGROUP}))
async def cmd_group_rating(message: Message):
    s = get_settings()
    rating = get_rating(s.get("className", "9-A"))
    if not rating:
        await message.answer("🏆 Reyting hozircha mavjud emas.")
        return

    medals = ["🥇", "🥈", "🥉"]
    text = "🏆 <b>Sinf reytingi (Kunlik + BSB + CHSB + Topshiriq + Test)</b>\n\n"
    for i, r in enumerate(rating[:10]):
        prefix = medals[i] if i < 3 else f"{i + 1}."
        text += (
            f"{prefix} {r['fullName']} — <b>{r['totalPoints']} ball</b> "
            f"(o'rt. {r['avg']})\n"
        )
    text += "\n💰 Oy g'olibiga — <b>Pul mukofoti</b>!"
    await message.answer(text)


@router.message(Command("language"))
async def cmd_language(message: Message):
    await message.answer(
        "🌐 <b>Tilni tanlang</b> / <b>Выберите язык</b>",
        reply_markup=inline.language_keyboard(),
    )


@router.message(F.text.in_(SETTINGS_BTNS))
async def handle_settings(message: Message):
    tg_id = message.from_user.id
    lang = get_user_lang(tg_id)
    user = _resolve_user(tg_id)
    role = (user or {}).get("role", "student")

    text = (
        f"{t('settings_title', tg_id=tg_id)}\n\n"
        f"🌐 Til: <b>{lang}</b>\n"
        f"👤 Rol: <b>{role}</b>\n"
    )
    if user:
        text += f"📛 Ism: <b>{user.get('fullName', '—')}</b>\n"
        if user.get("classId"):
            text += f"🏫 Sinf: <b>{user['classId']}</b>\n"
        if user.get("phone"):
            text += f"📞 Telefon: <b>{format_phone(user['phone'])}</b>\n"

    kb = InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(
                text=t("change_language", tg_id=tg_id),
                callback_data="settings:lang",
            )
        ],
        [
            InlineKeyboardButton(
                text="🔄 Menyu yangilash",
                callback_data="settings:menu",
            )
        ],
    ])
    await message.answer(text, reply_markup=kb)


@router.callback_query(F.data == "settings:lang")
async def settings_lang(callback):
    await callback.message.answer(
        "🌐 <b>Tilni tanlang</b> / <b>Выберите язык</b>",
        reply_markup=inline.language_keyboard(),
    )
    await callback.answer()


@router.callback_query(F.data == "settings:menu")
async def settings_menu(callback):
    user = _resolve_user(callback.from_user.id)
    role = (user or {}).get("role", "student")
    await callback.message.answer(
        "✅ Menyu yangilandi",
        reply_markup=reply.get_menu_by_role(role, callback.from_user.id),
    )
    await callback.answer()


@router.message(F.text.in_(AI_BTNS))
async def handle_ai_button(message: Message, state: FSMContext):
    from bot.handlers.ai import start_ai_chat
    await start_ai_chat(message, state)
