"""Bot buyruqlari (/ menyusi) — shaxsiy chat, guruh va admin uchun alohida."""

import logging

from aiogram import Bot
from aiogram.types import (
    BotCommand,
    BotCommandScopeAllGroupChats,
    BotCommandScopeAllPrivateChats,
    BotCommandScopeChat,
    BotCommandScopeDefault,
)

from bot.config import ADMIN_TG_ID

log = logging.getLogger(__name__)

DEFAULT_COMMANDS = [
    BotCommand(command="start", description="Botni ishga tushirish"),
    BotCommand(command="menu", description="Asosiy menyu"),
    BotCommand(command="mafia", description="Qishki Mafia o'yini (ro'yxatdan o'tishsiz)"),
    BotCommand(command="qanday", description="Bot va reyting qanday ishlaydi?"),
    BotCommand(command="help", description="Yordam"),
    BotCommand(command="language", description="Tilni o'zgartirish"),
]

PRIVATE_COMMANDS = DEFAULT_COMMANDS + [
    BotCommand(command="kabinet", description="Shaxsiy kabinet (Mini App)"),
    BotCommand(command="tatil", description="Qishki Ta'til o'yinlari"),
    BotCommand(command="baholarim", description="Baholarim"),
    BotCommand(command="jadvalim", description="Dars jadvalim"),
    BotCommand(command="topshiriqlar", description="Ketma-ket topshiriqlar"),
    BotCommand(command="testlar", description="Himoyalangan testlar"),
    BotCommand(command="viktorina", description="Viktorina Arena"),
    BotCommand(command="reytingim", description="Kompleks reytingim"),
    BotCommand(command="tolov", description="Oylik to'lov holati"),
    BotCommand(command="davomatim", description="Davomatim"),
    BotCommand(command="uyvazifam", description="Uy vazifam"),
    BotCommand(command="yutuqlarim", description="Yutuqlarim"),
    BotCommand(command="ai", description="AI yordamchi"),
    BotCommand(command="farzandim", description="Farzandim (ota-ona uchun)"),
]

GROUP_COMMANDS = [
    BotCommand(command="bugun", description="Bugungi darslar"),
    BotCommand(command="jadval", description="Haftalik jadval"),
    BotCommand(command="reyting", description="Kompleks sinf reytingi"),
    BotCommand(command="viktorina", description="Viktorina Arena"),
    BotCommand(command="mafia", description="Qishki Mafia (sinf guruhidan tashqarida)"),
    BotCommand(command="topshiriqlar", description="Topshiriqlar peshqadamlari"),
    BotCommand(command="savol", description="Guruhda AI ga savol berish"),
    BotCommand(command="qanday", description="Bot va reyting qanday ishlaydi?"),
    BotCommand(command="menu", description="Botni shaxsiy chatda ochish"),
    BotCommand(command="help", description="Guruh yordami"),
]

ADMIN_COMMANDS = PRIVATE_COMMANDS + [
    BotCommand(command="statistika", description="Sinf statistikasi"),
    BotCommand(command="oquvchilar", description="Barcha o'quvchilar"),
    BotCommand(command="sinflar", description="Sinf ma'lumoti"),
    BotCommand(command="xodimlar", description="Xodimlar ro'yxati"),
    BotCommand(command="hisobot", description="Hisobot"),
    BotCommand(command="premium", description="Oylik pul mukofoti ballari"),
    BotCommand(command="elon", description="Guruhga e'lon yuborish"),
    BotCommand(command="sync", description="eMaktab bilan qo'lda sinxronlash"),
    BotCommand(command="viktorina_boshla", description="Viktorinani darhol boshlash"),
    BotCommand(command="test_och", description="Test blokini yechish"),
    BotCommand(command="broadcast", description="Barcha guruhlarga xabar"),
]


async def setup_commands(bot: Bot):
    try:
        await bot.set_my_commands(DEFAULT_COMMANDS, scope=BotCommandScopeDefault())
        await bot.set_my_commands(PRIVATE_COMMANDS, scope=BotCommandScopeAllPrivateChats())
        await bot.set_my_commands(GROUP_COMMANDS, scope=BotCommandScopeAllGroupChats())
    except Exception as e:
        log.error("setup_commands xato: %s", e)

    if ADMIN_TG_ID:
        try:
            await bot.set_my_commands(
                ADMIN_COMMANDS, scope=BotCommandScopeChat(chat_id=ADMIN_TG_ID)
            )
        except Exception as e:
            log.warning("Admin buyruqlari o'rnatilmadi (admin hali /start bosmagan): %s", e)
    log.info("✅ Bot buyruqlari o'rnatildi")
