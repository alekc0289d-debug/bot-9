"""Maktab Telegram Bot — aiogram v3.

Ishga tushirish: python run_bot.py
"""

import asyncio

from bot.commands import setup_commands
from bot.handlers import (
    admin,
    ai,
    block_tracking,
    group,
    menu,
    parent,
    quests_and_tests,
    start,
    student,
    teacher,
)
from bot.instance import bot, dp, log
from bot.scheduler import daily, daily_grades, monthly, weekly
from bot.utils.lang_mw import LangMiddleware
from bot.utils.menu_refresh import auto_refresh_menus
from bot.utils.quiz_reset import reset_legacy_quiz_scores

dp.update.outer_middleware(LangMiddleware())

dp.include_router(start.router)
dp.include_router(menu.router)
dp.include_router(quests_and_tests.router)
dp.include_router(admin.router)
dp.include_router(student.router)
dp.include_router(parent.router)
dp.include_router(teacher.router)
dp.include_router(ai.router)
dp.include_router(group.router)
dp.include_router(block_tracking.router)


async def main():
    log.info("❄️ Bot ishga tushmoqda...")
    await bot.delete_webhook(drop_pending_updates=True)

    me = await bot.get_me()
    log.info("✅ Bot: @%s (%s)", me.username, me.full_name)

    await setup_commands(bot)
    await reset_legacy_quiz_scores(bot)
    asyncio.create_task(auto_refresh_menus(bot))

    daily.start()
    daily_grades.start()
    weekly.start()
    monthly.start()

    try:
        await dp.start_polling(bot)
    finally:
        for mod in (daily, daily_grades, weekly, monthly):
            try:
                mod.stop()
            except Exception:
                pass
        await bot.session.close()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except (KeyboardInterrupt, SystemExit):
        log.info("🛑 Bot to'xtatildi")
